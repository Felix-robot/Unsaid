/* 碰一下 in the Tiro chat (content_json.type "bump_draft" / "bump" / "bump_split" / "bump_who", backend app/bump).
   The draft shows what would be passed on and what stays; nothing leaves before 带去说. The other person's Tiro
   brings it up in their own chat; both sides see the same slip and nod. Agreed: on to the usual 私信. */

import { type QueryClient, useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useRef, useState } from "react"
import {
  actBump,
  type Bump,
  bk,
  cancelDraft,
  sendDraft,
  startDraft,
  useBump,
} from "../../api/bumps"
import { useMe } from "../../api/me"
import { useSky, wording } from "../../api/sky"
import { AgentAv, parseLook } from "../../core/bot"
import { Ico } from "../../core/icons"
import { toast } from "../../core/layers"
import { useNav } from "../../core/nav"
import { errText, openMutualDm } from "../contacts/people"
import { feltTiro, isMom } from "../world/skin"
import { ak } from "./data"
import { useAgentIdentity } from "./look"

interface Item {
  kind: string
  text: string
}
export interface BumpDraftCard {
  type: "bump_draft"
  status: "draft" | "sent" | "cancelled" | "replaced"
  who: string
  name: string
  mode: Bump["mode"]
  take: Item[]
  keep: Item[]
  bump_id: string | null
  /** false: a stranger, who must be told who asks */
  known?: boolean
}
export interface BumpSplitCard {
  type: "bump_split"
  saw: string[]
  guess: string[]
  want?: string
  /** what to take along if they choose to ask; empty: nothing to ask */
  ask?: string
  name?: string | null
  who: string | null
}
export interface BumpWhoCard {
  type: "bump_who"
  options?: { id: string; name: string }[]
  text?: string
}

function refresh(qc: QueryClient, sid: string | null, b?: Bump) {
  if (b) qc.setQueryData(bk.one(b.id), b)
  void qc.invalidateQueries({ queryKey: ["tiros", "calendar"] })
  void qc.invalidateQueries({ queryKey: bk.active })
  void qc.invalidateQueries({ queryKey: bk.all })
  if (sid) return qc.invalidateQueries({ queryKey: ak.messages(sid) })
}

/** 让 Tiro 去问: the need becomes a draft in the chat */
export async function askThrough(
  qc: QueryClient,
  userId: string,
  text: string,
  sid: string | null,
) {
  try {
    const r = await startDraft(userId, text, sid)
    await refresh(qc, r.session_id)
    return true
  } catch (e) {
    toast(errText(e))
    return false
  }
}

export function useBusy() {
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  const run = async (f: () => Promise<unknown>) => {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    try {
      await f()
    } catch (e) {
      toast(errText(e))
    } finally {
      lock.current = false
      setBusy(false)
    }
  }
  return [busy, run] as const
}

function Toggles({
  items,
  on,
  tap,
  label,
}: {
  items: Item[]
  on: (i: number) => boolean
  tap: (i: number) => void
  label: string
}) {
  return (
    <fieldset className="qz-q">
      <legend>{label}</legend>
      <div className="qz-opts">
        {items.map((it, i) =>
          /* 「想约」 next to 「想看展」 says nothing */
          it.kind === "want" && items.length > 1 ? null : (
            <button
              type="button"
              key={i}
              className={`qz-opt press bp-chip${on(i) ? " on" : ""}`}
              aria-pressed={on(i)}
              onClick={() => tap(i)}
            >
              {it.text}
            </button>
          ),
        )}
      </div>
    </fieldset>
  )
}

const flip = (list: number[], i: number) =>
  list.includes(i) ? list.filter((x) => x !== i) : [...list, i]

export function BumpDraft({
  id,
  card,
  sid,
}: {
  id: string
  card: BumpDraftCard
  sid: string | null
}) {
  const qc = useQueryClient()
  const [drop, setDrop] = useState<number[]>([])
  const [carry, setCarry] = useState<number[]>([])
  /* the matter first, the person later */
  const [blind, setBlind] = useState(true)
  const can = !card.bump_id && card.mode !== "peace" && card.known !== false
  const [busy, run] = useBusy()
  if (card.status !== "draft")
    return card.status === "cancelled" ? (
      <p className="bp-past">这次没去说</p>
    ) : null
  const empty =
    drop.length >= card.take.filter((x) => x.kind !== "want").length &&
    card.take.length > 1
  return (
    <div className="pa-quiz bp">
      <Toggles
        label={`带去跟${card.name}的 Tiro 说`}
        items={card.take}
        on={(i) => !drop.includes(i)}
        tap={(i) => setDrop((l) => flip(l, i))}
      />
      {card.keep.length ? (
        <Toggles
          label="只留在我这儿"
          items={card.keep}
          on={(i) => carry.includes(i)}
          tap={(i) => setCarry((l) => flip(l, i))}
        />
      ) : null}
      <p className="qz-use">
        {card.keep.length
          ? "点一下可以改：亮着的会带过去，灰的不会。"
          : "点一下可以去掉。哪里不对，直接跟我说。"}
      </p>
      {can ? (
        <div className="bp-veil">
          <button
            type="button"
            className={`qz-opt press bp-chip${blind ? " on" : ""}`}
            aria-pressed={blind}
            onClick={() => setBlind((v) => !v)}
          >
            先不说是我
          </button>
          <p className="qz-use">
            {blind
              ? `先只问这件事行不行。${card.name}说行，才会看到是你。`
              : `${card.name}一开始就知道是你。`}
          </p>
        </div>
      ) : null}
      <div className="row2">
        <button
          type="button"
          className="btn line sm press"
          onClick={() =>
            void run(async () => {
              await cancelDraft(id)
              await refresh(qc, sid)
            })
          }
        >
          先不去
        </button>
        <button
          type="button"
          className="btn primary sm press"
          disabled={empty}
          onClick={() =>
            void run(async () => {
              await refresh(
                qc,
                sid,
                await sendDraft(id, drop, carry, can && blind),
              )
            })
          }
        >
          {busy ? "正在去" : card.bump_id ? "带回去" : "带去说"}
        </button>
      </div>
    </div>
  )
}

/** the two Tiros: apart while waiting, together once both have spoken */
function Pair({ b }: { b: Bump }) {
  const me = useAgentIdentity()
  const met = b.status === "SLIP" || b.status === "AGREED"
  const mine = useMe().name
  const felt = !b.veiled && (isMom(mine) || isMom(b.peer.name))
  return (
    <div className={`bp-pair${met ? " met" : ""}`}>
      <span className="bp-l">
        {felt ? (
          <img className="felt" src={feltTiro(mine)} alt="你的 Tiro" />
        ) : (
          <AgentAv look={me.look} size={44} name="你的 Tiro" />
        )}
        <small>你的</small>
      </span>
      <span className="bp-r">
        {felt ? (
          <img
            className="felt"
            src={feltTiro(b.peer.name)}
            alt={`${b.peer.name}的 Tiro`}
          />
        ) : (
          <AgentAv
            look={parseLook(b.peer.look)}
            size={44}
            name={`${b.peer.name}的 Tiro`}
          />
        )}
        <small>{b.veiled ? "？" : `${b.peer.name}的`}</small>
      </span>
    </div>
  )
}

/** to 我 → 日历 */
export function CalendarBtn({ day }: { day?: string }) {
  const nav = useNav()
  return (
    <button
      type="button"
      className="btn line sm press"
      onClick={() => void nav.push({ n: "calendar", p: day ? { day } : {} })}
    >
      看日历
    </button>
  )
}

/** 「把相机借给你」 as the asker reads it: 把相机借给阿青 */
const turn = (act: string, name: string) =>
  act.startsWith("帮忙")
    ? `请${name}${act}`
    : act.replace(/你们?/g, name).replace(/我(?!们)/g, "你")

/** same words as LATER in the backend */
const LATER = "换个时间可以"

const OVER: Record<string, string> = {
  CANCELLED: "这件事收回了",
  EXPIRED: "过了三天没回话，先放下了",
}

export function BumpCard({
  id,
  sid,
  askNo,
}: {
  id: string
  sid: string | null
  askNo?: boolean
}) {
  const qc = useQueryClient()
  const nav = useNav()
  const q = useBump(id)
  const [busy, run] = useBusy()
  const [no, setNo] = useState(!!askNo)
  const [word, setWord] = useState("")
  const [stop, setStop] = useState(false)
  const sky = useSky().data
  const mv = sky?.moves.find((x) => x.id === id)
  const b = q.data
  if (!b) return q.isError ? <p className="bp-past">这件事已经不在了</p> : null
  const name = b.peer.name
  const act = (a: "accept" | "decline" | "nod" | "take", body?: unknown) =>
    void run(async () => {
      await refresh(qc, sid, await actBump(id, a, body))
    })
  if (b.status in OVER) return <p className="bp-past">{OVER[b.status]}</p>
  if (b.status === "DECLINED")
    return (
      <div className="pa-quiz bp">
        <p className="bp-line">
          {b.mine
            ? `${b.about ? `${turn(b.about, name)}这事，` : ""}这次没成。`
            : "已经替你回了：这次不了。"}
        </p>
        {b.mine && b.word ? (
          <p className="bp-word">
            {name}说：{b.word}
          </p>
        ) : null}
      </div>
    )
  const open = b.status !== "AGREED"
  /* the whole proposal, once the name is known: one yes settles it */
  const plan = b.veiled || b.mine ? undefined : mv?.plan
  const told = b.mine ? undefined : mv?.told
  let body: ReactNode
  let main: ReactNode = null
  if (b.status === "INVITED") {
    body = b.mine ? (
      <>
        <p className="bp-line">
          {b.blind
            ? `已经去问${name}了，没说是你。等回话。`
            : `已经跟${name}的 Tiro 说了，等 TA 回话。`}
        </p>
      </>
    ) : (
      <>
        {b.revealed ? <p className="qz-use">是{name}在问。</p> : null}
        <p className="bp-line">
          {wording(sky, mv)
            ? b.veiled
              ? "有人的 Tiro 来说了件事…"
              : `${name}的 Tiro 来说了件事…`
            : told || (plan ?? b.line)}
        </p>
        {told && plan && !b.tell ? (
          <p className="qz-use">点头就定下：{plan}</p>
        ) : null}
        {b.veiled && mv?.plan_when ? (
          <p className="qz-use">{mv.plan_when}你有空。</p>
        ) : null}
        {b.word ? (
          <p className="bp-word">
            {name}还带了一句：{b.word}
          </p>
        ) : null}
        {b.tell ? null : (
          <p className="qz-use">
            {b.veiled
              ? "你说可以，我就告诉你是谁。"
              : b.mode === "peace"
                ? "想怎么说开，直接跟我说就行。"
                : "时间、地点想改，直接跟我说就行。"}
          </p>
        )}
      </>
    )
    /* nobody says yes to a sentence that is not there yet (at most 12 s, api/sky.ts) */
    if (!b.mine && !wording(sky, mv))
      main = (
        <button
          type="button"
          className="btn primary sm press"
          onClick={() => act("accept", plan ? { plan } : undefined)}
        >
          {b.tell
            ? "知道了"
            : b.mode === "peace"
              ? "我也想说开"
              : b.veiled
                ? "这事可以"
                : plan
                  ? "就这么定"
                  : "可以啊"}
        </button>
      )
  } else {
    body = (
      <>
        <p className="bp-line big">
          {b.offer
            ? `${name}说${b.offer}可以。`
            : b.offered
              ? `你给的时间带过去了，等${name}。`
              : b.result?.line}
        </p>
        {b.offer ? (
          <p className="qz-use">不合适就直接跟我说别的时间。</p>
        ) : b.result?.sub && !b.offered ? (
          <p className="qz-use">{b.result.sub}</p>
        ) : null}
        {b.result?.notes?.length ? (
          <p className="bp-word">{b.result.notes.join("；")}</p>
        ) : null}
        {b.word ? (
          <p className="bp-word">
            {name}带了一句：{b.word}
          </p>
        ) : null}
      </>
    )
    if (b.offer)
      main = (
        <button
          type="button"
          className="btn primary sm press"
          disabled={busy}
          onClick={() => act("take")}
        >
          那就这个时间
        </button>
      )
    if (b.status === "SLIP")
      main = b.nod.me ? (
        <span className="bp-wait">你点头了，等{name}</span>
      ) : (
        <button
          type="button"
          className="btn primary sm press"
          onClick={() => act("nod")}
        >
          就这么定
        </button>
      )
    else if (b.status === "AGREED")
      main = (
        <button
          type="button"
          className="btn primary sm press"
          onClick={() =>
            void run(async () => {
              const c = await openMutualDm(qc, b.peer.user_id)
              void nav.push({
                n: "chat",
                id: String(c.conversation_id),
                p: { kind: "dm", contactId: c.id },
              })
            })
          }
        >
          去私信
        </button>
      )
  }
  if (b.status === "SLIP" && !b.nod.me)
    body = (
      <>
        {body}
        <p className="qz-use">都点头了，这句会发到你们的私信里。</p>
      </>
    )
  return (
    <div className="pa-quiz bp" aria-busy={busy}>
      {b.status === "AGREED" ? <Pair b={b} /> : null}
      {body}
      {b.busy ? <p className="bp-word">你{b.busy}，别撞了。</p> : null}
      {b.status === "AGREED" && !b.tell ? (
        <p className="qz-done">
          <Ico n="check" /> 你们俩都点头了
          {b.result?.date ? "，已经在日历里" : ""}
        </p>
      ) : null}
      {b.status === "AGREED" && b.result?.date ? (
        <CalendarBtn day={b.result.date} />
      ) : null}
      {no && open ? (
        <div className="bp-no">
          {b.mine ? null : (
            <>
              {b.veiled ? null : (
                <input
                  className="qz-in"
                  maxLength={60}
                  value={word}
                  aria-label="想带的一句话"
                  placeholder="想带句话吗？不写也行"
                  onChange={(e) => setWord(e.target.value)}
                />
              )}
              <button
                type="button"
                className={`qz-opt press${word === LATER ? " on" : ""}`}
                aria-pressed={word === LATER}
                onClick={() => {
                  setWord((w) => (w === LATER ? "" : LATER))
                  setStop(false)
                }}
              >
                {LATER}
              </button>
              <button
                type="button"
                className={`qz-opt press${stop ? " on" : ""}`}
                aria-pressed={stop}
                onClick={() => {
                  setStop((v) => !v)
                  setWord((w) => (w === LATER ? "" : w))
                }}
              >
                {b.veiled ? "以后也别让这个人来约我" : "以后也先别来约我"}
              </button>
              <p className="qz-use">
                {b.veiled ? "对方" : name}只会看到「这次没成」
                {word === LATER
                  ? `和「${LATER}」`
                  : word.trim()
                    ? "和你写的这句"
                    : ""}
                。
              </p>
            </>
          )}
          <div className="row2">
            <button
              type="button"
              className="btn line sm press"
              onClick={() => setNo(false)}
            >
              再想想
            </button>
            <button
              type="button"
              className="btn tinted sm press"
              onClick={() => act("decline", { word, stop })}
            >
              {b.mine ? "算了" : "这次不了"}
            </button>
          </div>
        </div>
      ) : (
        <div className="row2">
          {open && !(b.tell && !b.mine) ? (
            <button
              type="button"
              className="btn line sm press"
              onClick={() => setNo(true)}
            >
              {b.mine ? (b.status === "INVITED" ? "撤回" : "算了") : "这次不了"}
            </button>
          ) : null}
          {main}
        </div>
      )}
    </div>
  )
}

/** a question only Tiro hears the answer to: two equal buttons (the day after a meeting, and 偶尔问问) */
export function TwoWays({
  note,
  no,
  yes,
  busy,
  onNo,
  onYes,
  children,
}: {
  note: string
  no: string
  yes: string
  busy?: boolean
  onNo: () => void
  onYes: () => void
  children?: ReactNode
}) {
  return (
    <div className="pa-quiz bp">
      <p className="qz-use">{note}</p>
      <div className="row2">
        <button
          type="button"
          className="btn line sm press"
          disabled={busy}
          onClick={onNo}
        >
          {no}
        </button>
        <button
          type="button"
          className="btn line sm press"
          disabled={busy}
          onClick={onYes}
        >
          {yes}
        </button>
      </div>
      {children}
    </div>
  )
}

/** the day after: one question; the other side hears of it only when both say yes */
export function BumpAgain({ id, sid }: { id: string; sid: string | null }) {
  const qc = useQueryClient()
  const b = useBump(id).data
  const [busy, run] = useBusy()
  if (!b) return null
  if (b.again !== null)
    return (
      <p className="bp-past">{b.again ? "TA 也想的话，我告诉你们" : "好"}</p>
    )
  const say = (want: boolean) =>
    void run(async () => {
      await refresh(qc, sid, await actBump(id, "again", { want }))
    })
  return (
    <TwoWays
      note="两个人都想，我就告诉你们。"
      no="先不了"
      yes="想"
      busy={busy}
      onNo={() => say(false)}
      onYes={() => say(true)}
    />
  )
}

export function BumpSplit({
  card,
  sid,
  latest,
  onRest,
}: {
  card: BumpSplitCard
  sid: string | null
  /** nothing said after it: the choice is still open */
  latest: boolean
  onRest: () => void
}) {
  const qc = useQueryClient()
  const [busy, run] = useBusy()
  const who = card.who
  const ask = card.ask ?? "找个时间聊聊"
  return (
    <div className="pa-quiz bp">
      {card.saw.length ? (
        <div>
          <p className="bp-k">发生了的</p>
          <ul className="qz-sum">
            {card.saw.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {card.guess.length ? (
        <div>
          <p className="bp-k">你猜的</p>
          <ul className="qz-sum">
            {card.guess.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {card.want ? (
        <div>
          <p className="bp-k">你想要的</p>
          <ul className="qz-sum">
            <li>{card.want}</li>
          </ul>
        </div>
      ) : null}
      {latest ? (
        <>
          <div className="row2">
            <button
              type="button"
              className="btn line sm press"
              disabled={busy}
              onClick={onRest}
            >
              先放着
            </button>
            {who && ask ? (
              <button
                type="button"
                className="btn line sm press"
                disabled={busy}
                onClick={() => void run(() => askThrough(qc, who, ask, sid))}
              >
                {busy ? "正在写" : card.name ? `问问${card.name}` : "问问 TA"}
              </button>
            ) : null}
          </div>
          {!who && ask ? (
            <p className="qz-use">想问的话，告诉我 TA 是谁。</p>
          ) : null}
        </>
      ) : null}
    </div>
  )
}

export function BumpWho({
  card,
  sid,
}: {
  card: BumpWhoCard
  sid: string | null
}) {
  const qc = useQueryClient()
  const [, run] = useBusy()
  if (!card.options?.length) return null
  return (
    <div className="pa-quiz bp">
      <div className="qz-opts">
        {card.options.map((o) => (
          <button
            type="button"
            key={o.id}
            className="qz-opt press"
            onClick={() =>
              void run(() => askThrough(qc, o.id, card.text ?? "", sid))
            }
          >
            {o.name}
          </button>
        ))}
      </div>
    </div>
  )
}
