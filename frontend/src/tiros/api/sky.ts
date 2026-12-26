/* The Tiro page (backend app/bump/sky.py): one call draws it, the rest are the moves. */
import { useQuery } from "@tanstack/react-query"
import type { AgentSessionPublic } from "@/client"
import { type Bump, bk } from "./bumps"
import { orgCall } from "./org"

export interface Lamp {
  id: string
  m: string
  i: number
  t: string
  k: "saw" | "guess" | "want" | "feel" | "keep"
  /** when it was said */
  at?: string
  who: string | null
  name: string | null
}
export interface SkyPerson {
  id: string
  name: string
  avatar: string | null
  /** both nodded to something once */
  line: boolean
}
/** something said that is waits for its owner before it goes */
export interface Hand {
  m: string
  bump_id?: string | null
  who?: string | null
  name?: string | null
  mode?: Bump["mode"]
  take?: string[]
  keep?: string[]
  /** false: a stranger, who is told the name at once */
  known?: boolean | null
  waits?: "ok" | "unsure" | "clash" | "plan" | null
  /** plan: whose idea each piece is */
  by?: ("me" | "tiro")[] | null
  clash?: string | null
  /** nothing to say yet: what to do is missing */
  lacks?: "act" | null
}
export interface Move extends Bump {
  updated_at: string
  /** the request as my own Tiro puts it to me; only the one who is asked has it */
  told?: string
  /** what a yes would settle */
  plan?: string
  /** still without a name: only when it would be */
  plan_when?: string
}
export interface SkyState {
  now: string
  lamps: Lamp[]
  people: SkyPerson[]
  moves: Move[]
  hand: Hand[]
  /** this phone's clock when it arrived */
  got: number
}

/** just arrived, and my own Tiro is still finding the words for it (2–6 s); after 12 s the plain line is shown */
export const wording = (s: SkyState | undefined, m: Move | undefined) => {
  if (!s || !m || m.mine || m.told || m.status !== "INVITED") return false
  const at = /(Z|[+-]\d\d:?\d\d)$/.test(m.updated_at)
    ? m.updated_at
    : `${m.updated_at}Z`
  return Date.parse(s.now) - Date.parse(at) < 12_000
}

/* under bk.all: refetched whenever the poll in api/bumps.ts notices a move */
export const sk = [...bk.all, "sky"] as const

export const useSky = () =>
  useQuery({
    queryKey: sk,
    queryFn: async () => ({
      ...(await orgCall<Omit<SkyState, "got">>("/sky")),
      got: Date.now(),
    }),
    staleTime: 5_000,
    /* the poll's stamp does not move when the words are ready */
    refetchInterval: (q) =>
      q.state.data?.moves.some((m) => wording(q.state.data, m)) ? 1_000 : false,
  })

/** what someone chose to show: the basket on their planet */
export interface Shows {
  name: string
  headline: string
  bio: string
  /** 名片上的「在做什么」 */
  doing: string
  tags: string[]
}
export const useShows = (id: string | null) =>
  useQuery({
    queryKey: ["tiros", "shows", id],
    enabled: !!id,
    queryFn: () => orgCall<Shows>(`/sky/people/${id}`),
    staleTime: 60_000,
  })
export interface Turn {
  who: "me" | "tiro"
  text: string
}

const post = <T>(path: string, body?: unknown) =>
  orgCall<T>(path, {
    method: "POST",
    ...(body ? { body: JSON.stringify(body) } : {}),
  })
export const goNow = (
  m: string,
  body: { drop?: number[]; open?: string; give?: boolean } = {},
) => post<Bump>(`/sky/${m}:go`, body)
/** the talk so far, made into one request to look at; takes the model 5–15 s */
export const planFrom = (m: string) => post<{ id: string }>(`/sky/${m}:plan`)
export const theirTiro = (id: string, turns: Turn[]) =>
  post<{ say: string }>(`/sky/people/${id}/tiro`, { turns })
/** one feeling as a talk of its own: made, or brought up to date, and returned */
export const openThing = (thing: string, about: string[]) =>
  post<AgentSessionPublic>("/agent/sessions", { thing, about })
export const holdBack = (m: string) => post<{ ok: boolean }>(`/sky/${m}:hold`)
export const blowOut = (l: Lamp) =>
  post<{ ok: boolean }>(`/sky/lamps/${l.m}/${l.i}:out`)
