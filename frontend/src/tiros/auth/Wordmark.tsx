import { useEffect, useMemo, useState } from "react"
import { reduce } from "../core/motion"

const WORD = [
  "M12 21C30 15 52 15 72 18",
  "M42 19C41 40 41 60 43 80",
  "M93 43V80",
  "M118 43V80",
  "M118 59C120 47 131 41 145 43",
  "M196 61A19 19 0 1 1 158 61A19 19 0 1 1 196 61",
  "M246 47C240 40 223 40 219 49C215 58 245 60 244 71C243 82 221 84 212 75",
]

/** the wordmark: each letter one or two strokes, drawn in writing order once per install */
export function Wordmark({ cls = "" }: { cls?: string }) {
  const id = useMemo(() => `wm${Math.random().toString(36).slice(2, 8)}`, [])
  const [mode] = useState(() => {
    let seen = false
    try {
      seen =
        JSON.parse(localStorage.getItem("tiros-fx") || "{}").wordmark === true
      if (!seen)
        localStorage.setItem("tiros-fx", JSON.stringify({ wordmark: true }))
    } catch {
      seen = true
    }
    return seen || reduce() ? "done" : "write"
  })
  const [glint, setGlint] = useState(false)
  useEffect(() => {
    if (mode !== "write") return
    const t = window.setTimeout(() => setGlint(true), 1500)
    return () => window.clearTimeout(t)
  }, [mode])
  return (
    <svg
      className={`wordmark ${cls} ${mode}${glint ? " glint" : ""}`}
      viewBox="0 0 258 96"
      role="img"
      aria-label="Tiros"
    >
      <defs>
        <mask id={`${id}m`} maskUnits="userSpaceOnUse">
          <g
            fill="none"
            stroke="#fff"
            strokeWidth={15}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            {WORD.map((d) => (
              <path key={d} d={d} />
            ))}
          </g>
          <circle cx={93} cy={23} r={8.6} fill="#fff" />
        </mask>
        <linearGradient id={`${id}g`} x1="0" x2="1" y1="0" y2="0">
          <stop offset="0" stopColor="#fff" stopOpacity="0" />
          <stop offset=".5" stopColor="#fff" stopOpacity=".9" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <g
        className="wm-ink"
        fill="none"
        stroke="currentColor"
        strokeWidth={15}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {WORD.map((d, i) => (
          <path
            key={d}
            className="wm-s"
            style={{ ["--i" as string]: i }}
            pathLength={1}
            d={d}
          />
        ))}
      </g>
      <circle className="wm-dot" cx={93} cy={23} r={8.6} fill="currentColor" />
      <g mask={`url(#${id}m)`}>
        <rect
          className="wm-glint"
          x={-120}
          y={0}
          width={90}
          height={96}
          fill={`url(#${id}g)`}
        />
      </g>
    </svg>
  )
}
