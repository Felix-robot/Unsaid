/**
 * Types for the unified wool-felt Canvas renderer (`woolRenderer.ts`) and its
 * React wrappers (`WoolWorldCanvas.tsx`, `WoolStageBackdrop.tsx`).
 * Aligned strictly with `feat/sky`'s `GET /sky` and `/venue/{code}/stage` shapes.
 */

export type PlanetTemp = "cool" | "warm"
export type GazeMode = "auto" | "forward" | "upright"
export type WorldViewMode = "closeup" | "starmap"

export interface EyeRigPart {
  cx: number
  cy: number
  crop_cx: number
  crop_cy: number
  w: number
  h: number
  eye_w: number
  eye_h: number
}

export interface TiroRigEntry {
  body: string
  eye_l_key: string
  eye_r_key: string
  eye_l: EyeRigPart
  eye_r: EyeRigPart
}

export interface WoolAtlas {
  version: number
  assets: Record<string, string>
  sizes: Record<string, [number, number]>
  ridge: number[]
  calTiles: [[number, number, number, number], [number, number, number, number]]
  tiroRig: Record<string, TiroRigEntry>
  planetTemp: Record<string, PlanetTemp>
}

export type EmotionKind = "kettle" | "kite" | "stone" | "flower"

export interface SkyEmotion {
  id: string
  kind: EmotionKind
  /** Optional snippet used when tapping the prop to resume that specific thread. */
  label?: string
  /** 0..1 visual presence/recency on the wool hill. */
  intensity?: number
}

/** Matches `feat/sky` `GET /sky` people items (extra fields tolerated). */
export interface SkyPerson {
  id: string
  name: string
  /** Normalized depth / closeness in [0, 1]; larger = closer & larger planet. */
  closeness?: number
  /** Whether this person is already connected with a visible stardust thread. */
  tied?: boolean
  /** Optional sprite override (`planet_mom`, `planet_aqing`, `planet_ahe`, etc.). */
  sprite?: string
  /** Marks the warm/yellow knitted planet (e.g. mom) with cool underfoot indentation. */
  role?: "mom" | "friend" | "far" | string
  /** Show woven basket prop on this planet (only visible on receiver side). */
  hasBasket?: boolean
  /** Show bedside lamp prop (e.g. night-shift contrast). */
  hasLamp?: boolean
  /** Whether this person's Tiro has a pending card/note. */
  pending?: boolean
  /** Never expose a dead button when `share_id` is absent or `PA_SHARE_ENABLED` is off. */
  share_id?: string | null
}

/** Matches `feat/sky` `GET /sky` `hand` object (initiator preview before sending). */
export interface SkyHand {
  id?: string
  open: string
  avoid?: string[]
  give?: string | boolean | null
  hide?: boolean
}

/** Matches `feat/sky` `moves` items (receiver sees `told ?? line`, never raw inner thoughts). */
export interface SkyMove {
  id: string
  told?: string | null
  line: string
  fromName?: string
  /** Must strictly check `offer === true` before rendering offer buttons. */
  offer?: boolean | "moved" | string
  s?: string | null
}

export interface SkyPayload {
  people?: SkyPerson[]
  emotions?: SkyEmotion[]
  hand?: SkyHand | null
  moves?: SkyMove[]
  due?: boolean
  dateLabel?: string
}

export interface StagePair {
  id: string
  a: string
  b: string
  looks?: unknown[]
}

export interface StageRoom {
  code: string
  name: string
  phase: "booth" | "show" | "after"
  closes: string | null
  count: number
  names: string[]
  met: number
  hearts: number
  pairs: StagePair[]
}

export interface WoolWorldProps {
  people?: SkyPerson[]
  emotions?: SkyEmotion[]
  /** Lights the golden dot on top of the wooden flip-calendar. */
  due?: boolean
  /** Overrides today's day-of-month shown on the flip-calendar (1..31). */
  calendarDay?: number
  /** 0 = bud, 0.5 = half, 1 = full glowing bloom. */
  flowerOpen?: number
  /** Person ID connected by the bidirectional golden stardust surge (Frame 6). */
  bondPersonId?: string | null
  /** Blurs the wool canvas softly behind the active chat overlay. */
  chatOpen?: boolean
  /** Starts in `closeup` or `starmap`. */
  initialView?: WorldViewMode
  gazeMode?: GazeMode
  /** Atlas manifest URL served from `public/assets/wool/atlas.json`. */
  atlasUrl?: string
  className?: string
  onTapTiro?: () => void
  onTapCalendar?: () => void
  onTapEmotion?: (emotion: SkyEmotion) => void
  onVisitPerson?: (person: SkyPerson | null) => void
  onZoomChange?: (view: WorldViewMode) => void
  onReady?: () => void
}

export interface WoolWorldHandle {
  focusCloseup: () => void
  focusStarMap: () => void
  visitPerson: (personId: string) => void
  /** Animates a pearl-white spark leaving the tulip toward `personId` (Frame 4/5). */
  playSparkTo: (personId: string, warmOnArrival?: boolean) => void
  /** Triggers the bidirectional golden stardust surge & tulip bloom (Frame 6). */
  playMutualBloom: (personId: string) => void
  triggerBounce: () => void
  setGazeMode: (mode: GazeMode) => void
}

export interface WoolStageBackdropProps {
  names?: string[]
  pairs?: StagePair[]
  phase?: "booth" | "show" | "after"
  atlasUrl?: string
  className?: string
}
