/* Tiros (root tab): the Personal Agent conversation. V9 header (menu · the bot and its name · records; calls are not in this release),
   the feed with day separators, and the composer. Messages, runs, research, memory proposals and find-people
   results all come from the Agent API; a run in progress shows in place and makes the agent look busy. */
import { useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useEffect, useLayoutEffect, useRef } from "react"
import type {
  AgentMessagePublic,
  MemoryProposalPublic,
  WebResearchCard,
} from "@/client"
import { useOpenBumps } from "../../api/bumps"
import { AgentAv } from "../../core/bot"
import {
  Blank,
  Circle,
  Composer,
  ErrorBlank,
  Hdr,
  Loading,
  MenuBtn,
} from "../../core/kit"
import { toast } from "../../core/layers"
import { reduce } from "../../core/motion"
import { useNav } from "../../core/nav"
import { dayLabel, startOfDay, toMs } from "../../core/util"
import {
  BumpAgain,
  BumpCard,
  BumpDraft,
  type BumpDraftCard,
  BumpSplit,
  type BumpSplitCard,
  BumpWho,
  type BumpWhoCard,
  CalendarBtn,
} from "./bump"
import { DailyAsk, type DailyCard } from "./daily"
import { useCurrentSession, useMessages, useProposals, useQuota } from "./data"
import {
  InsightNote,
  PendingRun,
  ProposalNote,
  RetryRun,
  Thinking,
} from "./feed"
import { PeopleFoundCard, type PeopleSearchCard } from "./found"
import {
  AiCardStarter,
  MIN_INTRO,
  ProfileNudge,
  useFirstRunGuide,
  useProfileIncomplete,
} from "./guide"
import {
  HeartAsk,
  type HeartAskCard,
  HeartChip,
  HeartDraft,
  type HeartDraftCard,
  HeartInvite,
  HeartMatch,
} from "./heart"
import { useAgentIdentity } from "./look"
import { MatchCard } from "./match"
import { Md } from "./md"
import { PicStrip, picMenu, SentPics, usePics, userParts } from "./pics"
import { ProfileQuiz, type QuizCard, useQuizNudge } from "./quiz"
import { ResearchCard } from "./research"
import { discard, resend, retry, send, useRuns } from "./runs"

/** a research retry is a new question: keep the user's words, asking for a search when they did not */
const retryPrompt = (q: string) =>
  /帮我查|查一下|搜一下|检索|上网查/.test(q) ? q : `帮我查一下：${q}`

/** ways into talking something over with one's own Tiro; the server knows them (bump/inner.py MIND) */
const OPENERS = [
  "想见 TA，又怕打扰",
  "那句话，我想了很久",
  "不知道我们现在算什么",
  "其实很想拒绝",
  "只是想说说",
]

const INTRO =
  /^(大家好|你好|hi|嗨)?[，,！!。\s]*(我是|我叫|叫我|本人)|我(的)?专业|我(平时|擅长)/i

/** 「想约周然周六吃饭」 as the very first message is not a self-introduction */
/* something on their mind is not an introduction, whatever its length */
const ON_MY_MIND =
  /^(?!.*(我是|我叫|专业|擅长)).*(挺喜欢|喜欢上|喜欢(他|她|TA)|暗恋|在乎|算什么|是不是|没回我?|不理我|怕|不敢|拒绝|难过|委屈|好累|很累|好烦|烦我|睡不着|孤独|吵架|冷战|分手|想他|想她|想了很久|说说话?|心里)/
/* also a favour: 想跟阿青借相机, 想让小满教我游泳. An introduction starts with who I am, or runs long. */
const ABOUT_SOMEONE =
  /(想|要|帮我|替我|去)(约|喊|叫|问)|和好|说开|^(?!.*我是)(?=.{0,60}$).*(想|要|能不能|帮我)(跟|让|请|拉|陪|帮|教|送|接|替|借|把|给).{1,20}(借|还|教|学|帮|陪|送|接|替|买|卖|带|做|看|听|讲|拍|去|来)/

export function TirosScreen() {
  const nav = useNav()
  const qc = useQueryClient()
  const pics = usePics()
  const agent = useAgentIdentity()
  const { session, sid, q: sessions } = useCurrentSession()
  const msgs = useMessages(sid)
  const pendingP = useProposals("PENDING")
  const approvedP = useProposals("APPROVED")
  const rejectedP = useProposals("REJECTED")
  const quota = useQuota()
  const { runs, out } = useRuns()
  const scroll = useRef<HTMLDivElement>(null)
  const incomplete = useProfileIncomplete()
  useQuizNudge(sid, incomplete !== null)
  useFirstRunGuide()

  const all: AgentMessagePublic[] = msgs.data
    ? [...msgs.data.pages].reverse().flat()
    : []
  const mine = out.filter((o) => o.sessionId === sid)
  const working =
    Object.values(runs).some(
      (r) => r.sessionId === sid && (r.live || r.busy),
    ) || mine.some((o) => !o.error)

  /* keep the newest in view: on opening a conversation, and when something arrives while the user is near the end */
  const seen = useRef<{ sid: string | null; tail: string; shown: boolean }>({
    sid: null,
    tail: "",
    shown: false,
  })
  /* h: the feed's height last handled; keep: distance from the bottom to hold while older messages load */
  const pin = useRef({ h: 0, keep: -1, opened: 0 })
  const stick = useRef(true)
  const sending = mine.length > 0
  const tail = `${all.length}:${mine.length}:${working}`
  useLayoutEffect(() => {
    const sc = scroll.current
    const was = seen.current
    if (!sc || (was.tail === tail && was.sid === sid)) return
    const p = pin.current
    /* a conversation counts as opened once its messages are on screen */
    const fresh = was.sid !== sid || !was.shown
    /* what the user just sent, and the answer to it, always come into view */
    const near =
      stick.current ||
      sc.scrollHeight - sc.scrollTop - sc.clientHeight < 240 ||
      sending
    if (near) stick.current = true
    if (p.keep >= 0 && !fresh) {
      sc.scrollTop = sc.scrollHeight - p.keep
      p.keep = -1
    } else if (fresh || near) {
      if (fresh || reduce()) sc.scrollTop = sc.scrollHeight
      else sc.scrollTo({ top: sc.scrollHeight, behavior: "smooth" })
    }
    if (fresh) p.opened = performance.now()
    p.h = (sc.firstElementChild as HTMLElement | null)?.offsetHeight ?? 0
    seen.current = { sid, tail, shown: tail !== "0:0:false" }
  }, [sid, tail, sending])
  /* cards fill in after they arrive (results, sources): stay at the end if the user was there */
  useEffect(() => {
    const sc = scroll.current
    const feed = sc?.firstElementChild as HTMLElement | null | undefined
    if (!sc || !feed) return
    const ro = new ResizeObserver(() => {
      const p = pin.current
      const h = feed.offsetHeight
      const grew = h - p.h
      p.h = h
      if (grew <= 0) return
      if (p.keep >= 0) {
        sc.scrollTop = sc.scrollHeight - p.keep
        p.keep = -1
        return
      }
      if (
        !stick.current &&
        sc.scrollHeight - grew - sc.scrollTop - sc.clientHeight > 240
      )
        return
      if (reduce() || performance.now() - p.opened < 1500)
        sc.scrollTop = sc.scrollHeight
      else sc.scrollTo({ top: sc.scrollHeight, behavior: "smooth" })
    })
    ro.observe(feed)
    /* only the user's own scrolling lets go of the end (a smooth scroll still under way does not) */
    const own = () => {
      window.setTimeout(() => {
        stick.current = sc.scrollHeight - sc.scrollTop - sc.clientHeight < 240
      }, 250)
    }
    sc.addEventListener("wheel", own, { passive: true })
    sc.addEventListener("touchmove", own, { passive: true })
    return () => {
      ro.disconnect()
      sc.removeEventListener("wheel", own)
      sc.removeEventListener("touchmove", own)
    }
  }, [])

  const openBumps = useOpenBumps()
  const name = agent.name
  const head = (
    <Hdr
      cls="root tiros-hd pa-hd"
      l={
        <div className="hdr-side">
          <MenuBtn />
        </div>
      }
      c={
        <button
          type="button"
          className="pa-head"
          aria-label={`${name}，形象、人设与记忆`}
          onClick={() => void nav.push({ n: "agent" })}
        >
          <AgentAv look={agent.look} size={64} cls="pa" name={name} />
          <b>{name}</b>
        </button>
      }
      r={
        <div className="hdr-side r">
          <Circle
            icon="history"
            label="对话记录"
            onClick={() => void nav.push({ n: "records" })}
          />
        </div>
      }
    />
  )

  /* who asked what in each run, and the proposals made while it ran */
  const asked = new Map<string, AgentMessagePublic>()
  const replied = new Set<string>()
  for (const m of all)
    if (m.run_id) {
      if (m.role === "user") asked.set(m.run_id, m)
      else replied.add(m.run_id)
    }
  const props = new Map<string, MemoryProposalPublic[]>()
  const proposals = [
    ...(pendingP.data ?? []),
    ...(approvedP.data ?? []),
    ...(rejectedP.data ?? []),
  ]
  for (const p of proposals) {
    const t = toMs(p.created_at)
    let at: AgentMessagePublic | null = null
    for (const m of all) {
      if (m.role !== "assistant" || !m.run_id) continue
      const u = asked.get(m.run_id)
      if (u && toMs(u.created_at) <= t && t <= toMs(m.created_at) + 1000) at = m
    }
    if (at) props.set(at.id, [...(props.get(at.id) ?? []), p])
  }
  const lastFailure = [...all]
    .reverse()
    .find(
      (m) =>
        m.role === "assistant" &&
        (m.content_json as { failure_code?: unknown })?.failure_code,
    )

  const items: ReactNode[] = []
  let day = -1
  const add = (at: string | number, node: ReactNode) => {
    const d = startOfDay(toMs(at))
    if (d !== day) {
      items.push(
        <div className="day" key={`day-${d}`}>
          {dayLabel(at)}
        </div>,
      )
      day = d
    }
    items.push(node)
  }
  const lastUser = [...all].reverse().find((m) => m.role === "user")
  const lastReply = [...all].reverse().find((m) => m.role === "assistant")
  /* one matter, one card: under the newest message about it */
  const bumpAt = new Map<string, string>()
  for (const m of all) {
    const c = m.content_json as { type?: string; bump_id?: string } | null
    if (c?.type === "bump" && c.bump_id) bumpAt.set(c.bump_id, m.id)
  }
  for (const m of all) {
    if (m.role === "user") {
      const parts = userParts(
        m as { content: string; content_json?: Record<string, unknown> },
      )
      add(
        m.created_at,
        <div className="me-msg" key={m.id}>
          <SentPics ids={parts.ids} />
          {parts.text ? <div className="me-text">{parts.text}</div> : null}
        </div>,
      )
      if (m.run_id && !replied.has(m.run_id) && session)
        items.push(
          <PendingRun
            key={`run-${m.id}`}
            runId={m.run_id}
            session={session}
            text={m.content}
            last={m === lastUser}
          />,
        )
      continue
    }
    if (m.role !== "assistant") continue
    const cj = (m.content_json ?? {}) as Record<string, unknown>
    const nodes: ReactNode[] = []
    if (cj.type === "web_research") {
      const card = cj as unknown as WebResearchCard
      const runId = m.run_id
      const question =
        card.question || (runId ? asked.get(runId)?.content : "") || ""
      nodes.push(
        <ResearchCard
          key={m.id}
          card={card}
          onRetry={() => {
            const st = runId ? runs[runId] : undefined
            if (runId && sid && st?.status === "FAILED_RETRYABLE")
              void retry(qc, runId, sid)
            else void send(qc, { session, text: retryPrompt(question) })
          }}
        />,
      )
    } else {
      if (m.content.trim())
        nodes.push(
          <div className="t-text" key={m.id}>
            <Md text={m.content} />
            <p className="ai-mark">AI 生成</p>
          </div>,
        )
      if (cj.type === "profile_quiz")
        nodes.push(
          <ProfileQuiz
            key={`quiz-${m.id}`}
            id={m.id}
            card={cj as unknown as QuizCard}
            sid={sid}
          />,
        )
      if (cj.type === "daily_ask")
        nodes.push(
          <DailyAsk
            key={`dy-${m.id}`}
            id={m.id}
            card={cj as unknown as DailyCard}
            sid={sid}
          />,
        )
      if (cj.type === "bump_draft")
        nodes.push(
          <BumpDraft
            key={`bd-${m.id}`}
            id={m.id}
            card={cj as unknown as BumpDraftCard}
            sid={sid}
          />,
        )
      if (cj.type === "bump" && bumpAt.get(String(cj.bump_id)) === m.id)
        nodes.push(
          <BumpCard
            key={`bump-${m.id}`}
            id={String(cj.bump_id)}
            sid={sid}
            askNo={cj.ask_no === true}
          />,
        )
      if (cj.type === "calendar" && m === lastReply)
        nodes.push(
          <div key={`cal-${m.id}`} className="bp-go">
            <CalendarBtn />
          </div>,
        )
      if (cj.type === "bump_again")
        nodes.push(
          <BumpAgain key={`ba-${m.id}`} id={String(cj.bump_id)} sid={sid} />,
        )
      if (cj.type === "heart_ask")
        nodes.push(
          <HeartAsk
            key={`ha-${m.id}`}
            card={cj as unknown as HeartAskCard}
            sid={sid}
          />,
        )
      if (cj.type === "heart_invite")
        nodes.push(<HeartInvite key={`hi-${m.id}`} sid={sid} />)
      if (cj.type === "heart_draft" && m === lastReply)
        nodes.push(
          <HeartDraft
            key={`hd-${m.id}`}
            card={cj as unknown as HeartDraftCard}
            sid={sid}
          />,
        )
      if (cj.type === "heart_match")
        nodes.push(
          <HeartMatch
            key={`hm-${m.id}`}
            peer={String(cj.peer)}
            name={String(cj.name)}
            sid={sid}
          />,
        )
      if (cj.type === "bump_split")
        nodes.push(
          <BumpSplit
            key={`bs-${m.id}`}
            card={cj as unknown as BumpSplitCard}
            sid={sid}
            latest={m === lastReply && !working}
            onRest={() =>
              void send(qc, { session: sid ? session : null, text: "先放着吧" })
            }
          />,
        )
      if (cj.type === "bump_who" && m === lastReply)
        nodes.push(
          <BumpWho
            key={`bw-${m.id}`}
            card={cj as unknown as BumpWhoCard}
            sid={sid}
          />,
        )
      if (cj.type === "people_search")
        nodes.push(
          <PeopleFoundCard
            key={`found-${m.id}`}
            card={cj as unknown as PeopleSearchCard}
            session={session}
            latest={m === lastReply}
          />,
        )
      if (cj.match_run_id || cj.match_request_id)
        nodes.push(<MatchCard key={`match-${m.id}`} msg={m} />)
      if (cj.failure_code && m === lastFailure && m.run_id && sid)
        nodes.push(
          <RetryRun key={`retry-${m.id}`} runId={m.run_id} sessionId={sid} />,
        )
    }
    for (const p of props.get(m.id) ?? [])
      nodes.push(<ProposalNote key={`prop-${p.id}`} p={p} />)
    if (cj.insight_reminder && typeof cj.insight_reminder === "object")
      nodes.push(
        <InsightNote
          key={`ins-${m.id}`}
          r={cj.insight_reminder as Record<string, unknown>}
        />,
      )
    for (const [i, n] of nodes.entries()) {
      if (i === 0) add(m.created_at, n)
      else items.push(n)
    }
  }
  for (const o of mine) {
    add(
      o.at,
      <div className="me-msg" key={`out-${o.cmid}`}>
        <SentPics ids={o.mediaIds ?? []} />
        {o.text && o.text !== "[图片]" ? (
          <div className={`me-text${o.error ? " failed" : ""}`}>{o.text}</div>
        ) : null}
      </div>,
    )
    items.push(
      o.error ? (
        <div className="pa-state pa-out-err" key={`err-${o.cmid}`}>
          没有发出去：{o.error}
          <button
            type="button"
            className="link"
            onClick={() => resend(qc, o.cmid, session)}
          >
            重新发送
          </button>
          <button
            type="button"
            className="link"
            onClick={() => discard(o.cmid)}
          >
            删除
          </button>
        </div>
      ) : (
        <Thinking key={`think-${o.cmid}`} />
      ),
    )
  }

  /* something open with a person that this conversation does not show (it came into another one) */
  const loose = openBumps.filter((x) => !bumpAt.has(x))
  if (!sessions.isPending && !(sid && msgs.isPending))
    for (const x of loose)
      items.push(<BumpCard key={`loose-${x}`} id={x} sid={sid} />)

  let body: ReactNode
  if (sessions.isPending || (sid && msgs.isPending))
    body = <Loading skel="chat" />
  else if (sessions.isError)
    body = (
      <ErrorBlank
        error={sessions.error}
        retry={() => void sessions.refetch()}
      />
    )
  else if (msgs.isError)
    body = <ErrorBlank error={msgs.error} retry={() => void msgs.refetch()} />
  else if (!items.length)
    body = incomplete ? (
      <AiCardStarter
        agentName={name}
        session={sid ? session : null}
        disabled={working}
      />
    ) : (
      <Blank title="想约谁，或者缺什么人">
        告诉 {name}，它去问对方的 Tiro，或者帮你找人。
        <span className="pa-ai-line">
          回复由 AI 生成，可能有误，请注意核实。
        </span>
      </Blank>
    )
  else
    body = (
      <>
        {msgs.hasNextPage ? (
          <button
            type="button"
            className="link pa-earlier"
            disabled={msgs.isFetchingNextPage}
            onClick={() => {
              const sc = scroll.current
              if (sc) pin.current.keep = sc.scrollHeight - sc.scrollTop
              void msgs.fetchNextPage().finally(() =>
                setTimeout(() => {
                  pin.current.keep = -1
                }, 1000),
              )
            }}
          >
            {msgs.isFetchingNextPage ? "正在加载…" : "查看更早的消息"}
          </button>
        ) : (
          <p className="pa-ai-note">
            {name} 的回复由 AI 生成，可能有误，请注意核实
          </p>
        )}
        {items}
      </>
    )

  /* nothing said yet and no card */
  const starter = !items.length && !!incomplete && !working
  const left = quota.data?.remaining
  return (
    <>
      {head}
      <div className="scroll" ref={scroll}>
        <div className="feed">{body}</div>
      </div>
      <div className="dock root">
        <div className="chips" id="chips">
          {!items.length && !working
            ? OPENERS.map((t) => (
                <button
                  type="button"
                  key={t}
                  className="chip glass"
                  onClick={() =>
                    void send(qc, { session: sid ? session : null, text: t })
                  }
                >
                  {t}
                </button>
              ))
            : null}
          <HeartChip />
          <ProfileNudge session={sid ? session : null} />
          {left != null && left <= 5 ? (
            <span className="chip glass pa-quota">
              {left > 0 ? `今日检索剩余 ${left} 次` : "今天的检索次数已用完"}
            </span>
          ) : null}
        </div>
        <Composer
          placeholder={
            starter
              ? `想说什么都行，先跟 ${name} 说说`
              : `想约谁、缺什么人，告诉 ${name}`
          }
          label={`告诉 ${name} 你的需求`}
          draftKey="tiros:agent"
          disabled={working}
          onPlus={(el) =>
            pics.full
              ? toast("一次最多发 4 张图片")
              : picMenu(el, (f) => void pics.add(f))
          }
          plusLabel="发图片"
          canSendEmpty={pics.mediaIds.length > 0}
          attachments={
            pics.pics.length ? (
              <PicStrip pics={pics.pics} onRemove={pics.remove} />
            ) : undefined
          }
          onSend={(text) => {
            if (pics.busy) {
              toast("图片还在上传，稍等一下")
              return false
            }
            const mediaIds = pics.mediaIds
            /* no card yet, and this reads like an introduction: the card is written from it. Anything else is just talk */
            if (
              starter &&
              INTRO.test(text) &&
              text.trim().length >= MIN_INTRO &&
              !ABOUT_SOMEONE.test(text) &&
              !ON_MY_MIND.test(text)
            ) {
              void send(qc, {
                session: sid ? session : null,
                text: `【生成我的名片】${text.trim()}`,
                mediaIds,
              })
              pics.clear()
              return
            }
            void send(qc, {
              session: sid ? session : null,
              text: text.trim() || (mediaIds.length ? "[图片]" : text),
              mediaIds,
            })
            pics.clear()
          }}
        />
      </div>
    </>
  )
}
