/* The first-run guide and the 「完善资料」 entry on the Tiros page. The guide itself is in coach.ts. */
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState, useSyncExternalStore } from "react"
import type { AgentSessionPublic } from "@/client"
import { authFetch } from "../../api/base"
import { useMe, useMyProfile } from "../../api/me"
import { Ico } from "../../core/icons"
import { openPrompt } from "../../core/layers"
import { useNav, useNavState } from "../../core/nav"
import { setWorld } from "../world/state"
import { Coach, guideDone, markGuideDone, profileIncomplete } from "./coach"
import { send } from "./runs"

/** whether my own profile still needs filling in; null while it loads */
export function useProfileIncomplete(): boolean | null {
  const prof = useMyProfile()
  if (prof.isPending || prof.isError) return null
  return profileIncomplete(prof.data)
}

/** start the guide once per account on this device, after the page and the profile have loaded */
export function useFirstRunGuide() {
  const nav = useNav()
  const me = useMe()
  const incomplete = useProfileIncomplete()
  /* wait until no page is on top (e.g. the group a QR code opened); starts once the user is back on the root */
  const onRoot = useNavState().stack.length === 0
  const local = !!me.id && guideDone(me.id)
  /* the account remembers it too, so a new device or a browser without storage doesn't replay it */
  const server = useQuery({
    queryKey: ["guide-done", me.id],
    enabled: !!me.id && !local,
    staleTime: Number.POSITIVE_INFINITY,
    queryFn: async () => {
      const res = await authFetch("/privacy/me")
      if (!res.ok) throw new Error(String(res.status))
      return !!((await res.json()) as { guide_done?: boolean }).guide_done
    },
  })
  useEffect(() => {
    if (
      !me.id ||
      incomplete === null ||
      local ||
      server.data === undefined ||
      !onRoot
    )
      return
    if (server.data) return void markGuideDone(me.id)
    Coach.start(nav, me.id)
  }, [nav, me.id, incomplete, local, server.data, onRoot])
}

/** the group a new account has just joined opens once its card is confirmed; true while the card is still missing */
export function useJoinedGroup(incomplete: boolean | null, ready: boolean) {
  const nav = useNav()
  const wait = useSyncExternalStore(Coach.watch, Coach.waiting)
  useEffect(() => {
    if (!wait || !ready || incomplete === null) return
    if (incomplete) return setWorld({ talk: true })
    /* the card says 已生效 first */
    const id = window.setTimeout(() => {
      Coach.wait(null)
      setWorld({ talk: false })
      void nav.push(wait)
    }, 1100)
    return () => window.clearTimeout(id)
  }, [wait, ready, incomplete, nav])
  return !!wait
}

/** 重新查看新手引导 (设置, 帮助中心) */
export function useReplayGuide() {
  const nav = useNav()
  const me = useMe()
  return () => Coach.replay(nav, me.id)
}

/** a line or two is enough to write a card from; talking to Tiro never waits for it */
export const MIN_INTRO = 10

const INTRO_EXAMPLE =
  "例：叫我阿青，平时做设计，喜欢看展和爬山。今天一个人来的，想认识几个能一起做点小东西的人。"

export async function promptAiCard(
  qc: ReturnType<typeof useQueryClient>,
  session: AgentSessionPublic | null,
) {
  const paragraph = await openPrompt({
    title: "写两句，让别人认得出你",
    placeholder: INTRO_EXAMPLE,
    max: 600,
    multiline: true,
    ok: "整理成名片",
    hint: "Tiro 帮你整理成名片，确认后大家就能找到你。",
    validate: (v) =>
      v.trim().length >= MIN_INTRO
        ? null
        : `再多写几个字（至少 ${MIN_INTRO} 个）`,
  })
  if (!paragraph?.trim()) return
  void send(qc, {
    session,
    text: `【生成我的名片】${paragraph.trim()}`,
  })
}

/** AI-Native onboarding card shown in empty Tiro chat when the user's profile is still empty */
export function AiCardStarter({
  agentName,
  session,
  disabled,
}: {
  agentName: string
  session: AgentSessionPublic | null
  disabled?: boolean
}) {
  const qc = useQueryClient()
  const nav = useNav()
  const [draft, setDraft] = useState("")
  const submit = () => {
    const t = draft.trim()
    if (t.length < MIN_INTRO || disabled) return
    setDraft("")
    void send(qc, { session, text: `【生成我的名片】${t}` })
  }
  return (
    <div className="pa-onboard">
      <div className="pa-ob-hd">
        <b>先认识一下</b>
        <p>写两句就行，{agentName} 帮你整理成名片，大家就能找到你。</p>
      </div>
      <textarea
        className="pa-ob-ta"
        rows={4}
        maxLength={600}
        value={draft}
        disabled={disabled}
        placeholder={INTRO_EXAMPLE}
        onChange={(e) => setDraft(e.target.value)}
      />
      <div className="pa-ob-acts">
        <button
          type="button"
          className="btn gray sm press"
          onClick={() => void nav.push({ n: "editme" })}
        >
          手动填表
        </button>
        <button
          type="button"
          className="btn primary sm press"
          disabled={disabled || draft.trim().length < MIN_INTRO}
          onClick={submit}
        >
          {draft.trim().length < MIN_INTRO
            ? `再写 ${MIN_INTRO - draft.trim().length} 个字`
            : "整理成名片"}
        </button>
      </div>
    </div>
  )
}

/** a chip above the composer while my profile is empty: opens the AI card prompt. It stays until the card exists. */
export function ProfileNudge({
  session = null,
}: {
  session?: AgentSessionPublic | null
}) {
  const qc = useQueryClient()
  const me = useMe()
  const incomplete = useProfileIncomplete()
  if (!me.id || !incomplete) return null
  return (
    <span className="chip glass pa-nudge">
      <button
        type="button"
        className="pa-nudge-go"
        onClick={() => void promptAiCard(qc, session)}
      >
        <Ico n="spark" />
        写两句自我介绍，别人好认得你
      </button>
    </span>
  )
}
