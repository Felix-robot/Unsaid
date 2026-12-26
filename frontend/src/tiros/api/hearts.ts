/* 碰心意 and 偶尔问问 (backend app/bump/heart.py). Only one's own wishes ever arrive here. */
import { useQuery } from "@tanstack/react-query"
import { orgCall } from "./org"

export interface HeartKind {
  id: string
  text: string
}
/** all that is ever told about a wish or a question. No match reads the same whatever the reason */
export type HeartState =
  | "IDLE"
  | "WAITING"
  | "MUTUAL_ACCEPT"
  | "CLOSED_NO_MATCH"
export type HeartAction = "want" | "later" | "no" | "never"
export interface HeartNow {
  state: HeartState
  say: string
  choice: HeartAction | null
}
export interface Hearts {
  /** null: not in a room that is open as an event */
  room: { id: string; name: string } | null
  /** 「可以问我」 is on */
  agreed: boolean
  kinds: HeartKind[]
  people: { id: string; name: string }[]
  mine: {
    id: string
    to: string
    name: string
    text: string
    state: HeartState
    say: string
    until: string
  }[]
}

/* not under "tiros": what one holds is not written to this device (lib/persist.ts) */
export const hk = ["hearts"] as const
export const useHearts = () =>
  useQuery({
    queryKey: hk,
    queryFn: () => orgCall<Hearts>("/hearts"),
    staleTime: 20_000,
    retry: 1,
  })

const post = <T>(path: string, body: unknown = {}) =>
  orgCall<T>(path, { method: "POST", body: JSON.stringify(body) })
export const holdWish = (to: string, kind: string) =>
  post<{ state: HeartState; say: string }>("/hearts", { to, kind })
export const setAgreed = (yes: boolean) =>
  post<{ agreed: boolean }>("/hearts/consent", { yes })
export const takeBack = (id: string) =>
  post<{ ok: boolean }>(`/hearts/${id}:withdraw`)
export const answerAsk = (id: string, action: HeartAction) =>
  post<HeartNow>(`/hearts/asks/${id}:answer`, { action })
