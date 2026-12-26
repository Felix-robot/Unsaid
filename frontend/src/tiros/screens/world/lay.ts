/* Where things stand. Both rules are pure: the same input always gives the same places.
   - own planet: a honeycomb seen in perspective. Every row is smaller by the same factor and shifted by half a
     step; the newest thing is in the middle of the front row and the oldest nearest to the horizon. However many there
     are, two never share a place, and what no longer fits is over the horizon.
   - the map: the sunflower spiral (Vogel): neighbours a golden angle apart, so any number fills evenly. */

export interface Spot {
  /** from the middle of the screen, px */
  x: number
  /** below the horizon, along the planet's radius, px */
  d: number
  /** height of a thing 1 unit tall, px */
  s: number
  row: number
}
const SHRINK = 0.82
const STEP = 0.78
/** a thing's share of a row, in its own height */
const WIDE = 1.14
const ROWS = 7

/** w: screen width; depth: px of ground between the horizon and the input; keep: px kept free on the right of the
    front row (Tiro stands there) */
export function honeycomb(w: number, depth: number, keep: number): Spot[] {
  const s0 = Math.min(96, (depth * (1 - SHRINK)) / STEP)
  const out: Spot[] = []
  let d = depth
  for (let row = 0; row < ROWS; row++) {
    const s = s0 * SHRINK ** row
    /* centres stay inside the screen */
    const half = w / 2 - s * 0.5 - 8
    const from = row % 2 ? 0.5 : 0
    const line: Spot[] = []
    for (let i = from; i * s * WIDE <= half; i++) {
      line.push({ x: i * s * WIDE, d, s, row })
      if (i > 0) line.push({ x: -i * s * WIDE, d, s, row })
    }
    out.push(...line.filter((p) => row > 1 || p.x + s / 2 < w / 2 - keep))
    d -= s * STEP
  }
  return out
}

const GOLDEN = Math.PI * (3 - Math.sqrt(5))
/** the place of the n-th neighbour on the map, own planet at 0,0. gap: least distance between two, px */
export function sunflower(n: number, gap: number): { x: number; y: number } {
  const r = gap * 0.6 * Math.sqrt(n + 3.6)
  const a = n * GOLDEN - 0.6
  return { x: Math.cos(a) * r * 0.9, y: Math.sin(a) * r * 1.12 }
}
