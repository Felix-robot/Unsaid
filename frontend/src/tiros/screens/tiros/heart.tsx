/* 碰心意 (a wish about someone in the room, kept to oneself until it is returned) and 偶尔问问 (Tiro asks about
   someone now and then). The question card looks the same whatever made Tiro ask; the client is never told. */
import { type QueryClient, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { bk } from "../../api/bumps"
import {
  answerAsk,
  type HeartAction,
  type HeartKind,
  type HeartNow,
  hk,
  holdWish,
  setAgreed,
  takeBack,
  useHearts,
} from "../../api/hearts"
import { Loading } from "../../core/kit"
import { closeLayer, openSheet, toast } from "../../core/layers"
import { useNav } from "../../core/nav"
import { openMutualDm } from "../contacts/people"
import { askThrough, TwoWays, useBusy } from "./bump"
import { ak } from "./data"

const KEPT = "到点了，TA 也这么想，我告诉你们俩。"

const moved = (qc: QueryClient, sid?: string | null) => {
  void qc.invalidateQueries({ queryKey: hk })
  void qc.invalidateQueries({ queryKey: bk.active })
  return sid
    ? qc.invalidateQueries({ queryKey: ak.messages(sid) })
    : qc.invalidateQueries({ queryKey: ["tiros", "agent", "messages"] })
}

const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  })
const when = (iso: string) => {
  const d = new Date(iso)
  return d.toDateString() === new Date().toDateString()
    ? clock(iso)
    : `${d.getMonth() + 1} 月 ${d.getDate()} 日 ${clock(iso)}`
}

export interface HeartAskCard extends HeartNow {
  card_id: string
  allowed_actions: Record<HeartAction, string>
  expiry_bucket: string
  note: string
}
export function HeartAsk({
  card,
  sid,
}: {
  card: HeartAskCard
  sid: string | null
}) {
  const qc = useQueryClient()
  const [busy, run] = useBusy()
  const [mine, setMine] = useState<HeartNow | null>(null)
  const [edit, setEdit] = useState(false)
  /* closed by the server: that wins over what this phone still remembers */
  const over = (x: HeartNow) =>
    x.state === "CLOSED_NO_MATCH" || x.state === "MUTUAL_ACCEPT"
  const got = over(card) || !mine ? card : mine
  const act = card.allowed_actions
  const say = (action: HeartAction) =>
    void run(async () => {
      setMine(await answerAsk(card.card_id, action))
      setEdit(false)
      await moved(qc, sid)
    })
  if (over(got)) return <p className="bp-past">{got.say}</p>
  if (got.state === "WAITING" && !edit)
    return (
      <div className="pa-quiz bp">
        <p className="qz-use">
          {got.choice ? `你选了「${act[got.choice]}」。` : ""}
          {got.say}
        </p>
        <button
          type="button"
          className="bp-swap press"
          onClick={() => setEdit(true)}
        >
          改一下
        </button>
      </div>
    )
  return (
    <TwoWays
      note={`${card.note}最晚 ${when(card.expiry_bucket)} 一起揭晓。`}
      no={act.no}
      yes={act.want}
      busy={busy}
      onNo={() => say("no")}
      onYes={() => say("want")}
    >
      <div className="ht-more">
        {(["later", "never"] as const).map((k) => (
          <button
            type="button"
            key={k}
            className="bp-swap press"
            disabled={busy}
            onClick={() => say(k)}
          >
            {act[k]}
          </button>
        ))}
      </div>
    </TwoWays>
  )
}

/** asked once: whether to be part of it at all */
export function HeartInvite({ sid }: { sid: string | null }) {
  const qc = useQueryClient()
  const on = useHearts().data?.agreed
  const [said, setSaid] = useState<boolean | null>(null)
  const [busy, run] = useBusy()
  const say = (yes: boolean) =>
    void run(async () => {
      setSaid((await setAgreed(yes)).agreed)
      await moved(qc, sid)
    })
  if (on || said !== null)
    return (
      <p className="bp-past">
        {(said ?? on)
          ? "好，算你一个。想退出，在「碰心意」里关掉。"
          : "好，不问你。改主意了，在「碰心意」里打开。"}
      </p>
    )
  return (
    <TwoWays
      note="选了「可以」，我也可能去问别人想不想和你继续联系。你跟我说过的话不会带出去。"
      no="不用了"
      yes="可以"
      busy={busy}
      onNo={() => say(false)}
      onYes={() => say(true)}
    />
  )
}

/** both said so: on to the usual ways */
export function HeartMatch({
  peer,
  name,
  sid,
}: {
  peer: string
  name: string
  sid: string | null
}) {
  const qc = useQueryClient()
  const nav = useNav()
  const [busy, run] = useBusy()
  return (
    <div className="pa-quiz bp">
      <p className="qz-use">你们俩都点过头，我才说的。</p>
      <div className="row2">
        <button
          type="button"
          className="btn line sm press"
          disabled={busy}
          onClick={() =>
            void run(() => askThrough(qc, peer, "想约你聊聊", sid))
          }
        >
          让我递句话
        </button>
        <button
          type="button"
          className="btn primary sm press"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              const c = await openMutualDm(qc, peer)
              void nav.push({
                n: "chat",
                id: String(c.conversation_id),
                p: { kind: "dm", contactId: c.id },
              })
            })
          }
        >
          私信{name}
        </button>
      </div>
    </div>
  )
}

function Kinds({
  kinds,
  value,
  onPick,
}: {
  kinds: HeartKind[]
  value: string
  onPick: (id: string) => void
}) {
  return (
    <div className="qz-opts">
      {kinds.map((k) => (
        <button
          type="button"
          key={k.id}
          className={`qz-opt press${value === k.id ? " on" : ""}`}
          aria-pressed={value === k.id}
          onClick={() => onPick(k.id)}
        >
          {k.text}
        </button>
      ))}
    </div>
  )
}

export interface HeartDraftCard {
  who: string
  name: string
  kind: string
  kinds: HeartKind[]
}
/** said in the chat: nothing is kept before the button */
export function HeartDraft({
  card,
  sid,
}: {
  card: HeartDraftCard
  sid: string | null
}) {
  const qc = useQueryClient()
  const mine = useHearts().data?.mine
  const [kind, setKind] = useState(card.kind)
  const [busy, run] = useBusy()
  if (mine?.some((m) => m.to === card.who && m.state !== "CLOSED_NO_MATCH"))
    return <p className="bp-past">已经放在我这儿了。{KEPT}</p>
  return (
    <div className="pa-quiz bp">
      <Kinds kinds={card.kinds} value={kind} onPick={setKind} />
      <p className="qz-use">放了以后，到固定时间我也会来问你。</p>
      <button
        type="button"
        className="btn primary sm press"
        disabled={busy}
        onClick={() =>
          void run(async () => {
            await setAgreed(true)
            await holdWish(card.who, kind)
            await moved(qc, sid)
          })
        }
      >
        放在你这儿
      </button>
    </div>
  )
}

function HeartSheet() {
  const qc = useQueryClient()
  const q = useHearts()
  const [who, setWho] = useState("")
  const [kind, setKind] = useState("")
  const [find, setFind] = useState("")
  const [busy, run] = useBusy()
  const d = q.data
  if (!d)
    return q.isError ? <p className="foot">没连上，再试一次</p> : <Loading />
  const held = new Set(
    d.mine.filter((m) => m.state !== "CLOSED_NO_MATCH").map((m) => m.to),
  )
  const rest = d.people.filter((p) => !held.has(p.id))
  const shown = rest.filter((p) => p.name.includes(find.trim())).slice(0, 24)
  const allow = (
    <button
      type="button"
      className={`ht-allow press${d.agreed ? " on" : ""}`}
      aria-pressed={d.agreed}
      disabled={busy}
      onClick={() =>
        void run(async () => {
          await setAgreed(!d.agreed)
          await moved(qc)
        })
      }
    >
      <span>
        <b>可以问我</b>
        {d.agreed
          ? "关掉以后不再问你，放着的也会收回。"
          : "打开以后，到固定时间我会问你还想不想和某个人联系，也可能拿这句去问别人。"}
      </span>
      <i>{d.agreed ? "已打开" : "打开"}</i>
    </button>
  )
  if (!d.agreed)
    return (
      <div className="bp ht-sheet">
        {allow}
        <p className="qz-use">没打开，就不会问你，也不会拿你去问别人。</p>
      </div>
    )
  return (
    <div className="bp ht-sheet">
      <p className="ht-lead">
        选一个人，再选一句。只有你知道；TA 也这么想，我才告诉你们俩。
      </p>
      {rest.length > 12 ? (
        <input
          className="qz-in"
          value={find}
          maxLength={20}
          aria-label="找名字"
          placeholder="找名字"
          onChange={(e) => setFind(e.target.value)}
        />
      ) : null}
      <div className="qz-opts ht-people">
        {shown.map((p) => (
          <button
            type="button"
            key={p.id}
            className={`qz-opt press${who === p.id ? " on" : ""}`}
            aria-pressed={who === p.id}
            onClick={() => setWho(p.id)}
          >
            {p.name}
          </button>
        ))}
        {shown.length ? null : (
          <p className="qz-use">
            {rest.length ? "没有这个名字" : "群里还没有别的人"}
          </p>
        )}
      </div>
      <Kinds kinds={d.kinds} value={kind} onPick={setKind} />
      <button
        type="button"
        className="btn primary block press"
        disabled={busy || !who || !kind}
        onClick={() =>
          void run(async () => {
            await holdWish(who, kind)
            setWho("")
            await moved(qc)
            toast("放好了，只有你知道", "check")
          })
        }
      >
        放在 Tiro 这儿
      </button>
      <p className="qz-use">
        到期自动消失，之前随时能收回。我不看你们聊了什么。
      </p>
      {d.mine.length ? (
        <div className="ht-mine">
          <p className="bp-k">我放着的</p>
          {d.mine.map((m) => (
            <div key={m.id} className="ht-row">
              <span>
                <b>{m.name}</b>
                {m.state === "WAITING"
                  ? `${m.text}，留到 ${when(m.until)}`
                  : m.say}
              </span>
              {m.state !== "WAITING" ? null : (
                <button
                  type="button"
                  className="btn line sm press"
                  disabled={busy}
                  onClick={() =>
                    void run(async () => {
                      await takeBack(m.id)
                      await moved(qc)
                    })
                  }
                >
                  收回
                </button>
              )}
            </div>
          ))}
        </div>
      ) : null}
      {allow}
    </div>
  )
}

export function openHearts() {
  openSheet({
    title: "碰心意",
    left: null,
    right: { label: "完成", onClick: () => void closeLayer() },
    snaps: [0.82],
    children: <HeartSheet />,
  })
}

/** next to the ways into a talk, for people in an event's room */
export function HeartChip() {
  const d = useHearts().data
  if (!d?.room) return null
  return (
    <button type="button" className="chip glass" onClick={openHearts}>
      碰心意
    </button>
  )
}
