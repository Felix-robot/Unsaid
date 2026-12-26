/* The hand-drawn line of the film (pengyixia/film_lang3/pen.js): pressure, small breaks, a little shake. */
export type Pt = [number, number]
export const rnd = (a: number, b: number) => {
  const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453
  return s - Math.floor(s)
}
const n1 = (x: number, s: number) => {
  const i = Math.floor(x)
  const f = x - i
  const u = f * f * (3 - 2 * f)
  return rnd(i, s) * (1 - u) + rnd(i + 1, s) * u
}
export function ribbon(
  a: Pt[],
  w: number,
  seed: number,
  o: { amp?: number; gap?: number } = {},
): Path2D {
  const amp = o.amp ?? 1.7
  const gap = o.gap ?? 0
  const P = new Path2D()
  const N = a.length
  let L: Pt[] = []
  let R: Pt[] = []
  const flush = () => {
    if (L.length > 1) {
      P.moveTo(...L[0])
      for (const q of L) P.lineTo(...q)
      for (let i = R.length - 1; i >= 0; i--) P.lineTo(...R[i])
      P.closePath()
    }
    L = []
    R = []
  }
  for (let i = 0; i < N; i++) {
    if (gap && n1(i * 0.09, seed + 5) < gap) {
      flush()
      continue
    }
    const s = i / (N - 1)
    const p = a[i]
    const q = a[Math.min(N - 1, i + 1)]
    const b = a[Math.max(0, i - 1)]
    const l = Math.hypot(q[0] - b[0], q[1] - b[1]) || 1
    const tx = (q[0] - b[0]) / l
    const ty = (q[1] - b[1]) / l
    const j =
      (n1(i * 0.11, seed) - 0.5) * 2 * amp +
      (n1(i * 0.035, seed + 9) - 0.5) * 2.6 * amp
    const press =
      (0.22 +
        0.78 *
          Math.max(0, Math.sin(Math.PI * Math.min(1, 0.04 + s * 0.95))) **
            0.5) *
      (0.55 + 0.95 * n1(i * 0.06, seed + 3))
    const r = w * press * 0.5
    const x = p[0] - ty * j
    const y = p[1] + tx * j
    L.push([x - ty * r, y + tx * r])
    R.push([x + ty * r, y - tx * r])
  }
  flush()
  return P
}
