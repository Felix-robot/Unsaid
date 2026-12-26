/* Tiro to Tiro (碰一下, backend app/bump): what one side may see of a matter, and the poll that notices a move.
   Hand-written types like api/org.ts (src/client is not regenerated). */
import { type QueryClient, useQuery } from "@tanstack/react-query"
import { useEffect, useRef } from "react"
import { orgCall } from "./org"

export type BumpStatus =
  | "INVITED"
  | "SLIP"
  | "STUCK"
  | "AGREED"
  | "DECLINED"
  | "CANCELLED"
  | "EXPIRED"
export interface Bump {
  id: string
  mode: "meet" | "team" | "peace"
  status: BumpStatus
  mine: boolean
  line: string
  /** asked without a name; I have not said the matter suits me */
  veiled: boolean
  /** a message handed over: nothing to agree to */
  tell?: boolean
  /** I asked without my name */
  blind: boolean
  /** the name was shown to me after I said the matter suits me */
  revealed: boolean
  /** what I asked for, 「看展」 */
  about: string
  word: string
  result: { date?: string; line: string; sub?: string; notes?: string[] } | null
  items: string[]
  nod: { me: boolean; peer: boolean }
  peer: {
    user_id: string
    name: string
    handle: string | null
    avatar_media_id: string | null
    look: Record<string, unknown>
  }
  chat: { contact_id: string; conversation_id: string } | null
  needs_me: boolean
  /** the day after: 还想再约吗, my answer */
  again: boolean | null
  /** no time fits yet, but the other side named this one */
  offer: string | null
  /** what my own calendar already has at that time */
  busy?: string | null
  /** the time I named is with the other side now */
  offered: boolean
}

export const bk = {
  /* not under "tiros": a poll must not make lib/persist.ts write the whole cache each time */
  active: ["bumps-active"] as const,
  one: (id: string) => ["tiros", "bumps", "one", id] as const,
  all: ["tiros", "bumps", "one"] as const,
}

const post = <T>(path: string, body: unknown = {}) =>
  orgCall<T>(path, { method: "POST", body: JSON.stringify(body) })

export const sendDraft = (
  mid: string,
  drop: number[],
  carry: number[],
  blind: boolean,
) => post<Bump>(`/bumps/drafts/${mid}:send`, { drop, carry, blind })
export const cancelDraft = (mid: string) =>
  post<{ ok: boolean }>(`/bumps/drafts/${mid}:cancel`)
export const startDraft = (
  user_id: string,
  text: string,
  session_id: string | null,
) =>
  post<{ message_id: string; session_id: string }>("/bumps/drafts", {
    user_id,
    text: text.slice(0, 500),
    session_id,
  })
export const actBump = (
  id: string,
  act: "accept" | "decline" | "nod" | "again" | "take",
  body: unknown = {},
) => post<Bump>(`/bumps/${id}:${act}`, body)

export const useBump = (id: string) =>
  useQuery({
    queryKey: bk.one(id),
    queryFn: () => orgCall<Bump>(`/bumps/${id}`),
    staleTime: 10_000,
    retry: 1,
  })

/** what is open with someone, from the poll below (no request of its own) */
export const useOpenBumps = (): string[] =>
  useQuery<{ open?: string[] }>({ queryKey: bk.active, enabled: false }).data
    ?.open ?? []

/** Polled while the app is in front: every 1.5 s while an answer may come any moment, else every 8 s. When the
    stamp moves, the chat and the cards are fetched again. Returns how many matters wait for me. */
export function useBumpsWaiting(qc: QueryClient, enabled: boolean): number {
  const q = useQuery({
    queryKey: bk.active,
    queryFn: () =>
      orgCall<{ stamp: string; waiting: number; hot: boolean; open: string[] }>(
        "/bumps/active",
      ),
    enabled,
    /* errors (offline, an older server): back off to a minute */
    refetchInterval: (x) =>
      x.state.status === "error" ? 60_000 : x.state.data?.hot ? 1_500 : 3_000,
    retry: false,
    staleTime: 1_000,
  })
  const stamp = q.data?.stamp
  const last = useRef<string | undefined>(undefined)
  useEffect(() => {
    if (stamp === undefined) return
    const first = last.current === undefined
    const moved = !first && last.current !== stamp
    last.current = stamp
    /* the invitation may have come between the list of conversations and this answer */
    if (first && stamp) {
      void qc.invalidateQueries({ queryKey: ["tiros", "agent", "sessions"] })
      /* a copy kept on the phone can be seconds old and pass for fresh, while its card has just changed */
      void qc.invalidateQueries({ queryKey: ["tiros", "agent", "messages"] })
    }
    if (!moved) return
    void qc.invalidateQueries({ queryKey: bk.all })
    void qc.invalidateQueries({ queryKey: ["tiros", "calendar"] })
    void qc.invalidateQueries({ queryKey: ["tiros", "agent", "messages"] })
    /* someone who never wrote to Tiro has no conversation until this one */
    void qc.invalidateQueries({ queryKey: ["tiros", "agent", "sessions"] })
  }, [stamp, qc])
  return q.data?.waiting ?? 0
}
