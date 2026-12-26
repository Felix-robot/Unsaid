/* New lines in a conversation come up from below. What you send leaves the input and settles as a bubble; what
   arrives grows from its lower left corner; everything above moves up with it, on one clock. Works on the list
   itself (rows = its children), so the three talks share it. Only new rows play: not history, not an old
   conversation being opened, not a page coming back, and not the server's copy of a bubble already on its way. */
import { type RefObject, useEffect, useLayoutEffect, useRef } from "react"
import { reduce } from "./motion"

const UP = 300
const IN = 220
const EASE = "cubic-bezier(.2,.8,.2,1)"
/** nothing plays this soon after a conversation is opened, except what was just sent */
const QUIET = 600
const MINE = ".me-msg, .mline.out"
const BUBBLE = ".me-text, .msg, .msg-stk"

let sentAt = -1e9
if (typeof document !== "undefined")
  document.addEventListener(
    "submit",
    () => {
      sentAt = performance.now()
    },
    true,
  )

interface Left {
  mine: boolean
  waits: boolean
  words: string
  born: number
  at: number
}

const waits = (row: HTMLElement) =>
  row.matches(".t-think") ||
  (row.matches(".mline.in") && /正在回复…$/.test(row.textContent ?? ""))

const words = (row: HTMLElement) => {
  const b = row.querySelector(BUBBLE)
  const tm = b?.querySelector(".tm")?.textContent ?? ""
  const all = (b?.textContent ?? "").trim()
  return tm && all.endsWith(tm) ? all.slice(0, -tm.length).trim() : all
}

export class Rise {
  private tops = new Map<HTMLElement, number>()
  private born = new WeakMap<HTMLElement, number>()
  private left: Left[] = []
  private shifts: { at: number; d: number }[] = []
  private scroll = 0
  private shown = false
  private since = 0
  ready = false

  /** a picture loaded, a card filled in: the rows below or above it move too */
  private size = new ResizeObserver(() => this.flush())

  constructor(private sc: HTMLElement) {}

  stop() {
    this.size.disconnect()
    this.tops.clear()
  }

  opened() {
    this.since = performance.now()
  }

  scrolled = () => {
    this.scroll = this.sc.scrollTop
  }

  /** after rows came, went or grew, with the scroll position already where it should end up */
  flush = () => {
    const { sc } = this
    const now = performance.now()
    const list = sc.querySelector<HTMLElement>(":scope > .feed") ?? sc
    const rows = ([...list.children] as HTMLElement[]).filter(
      (x) => !x.matches(".chat-wall"),
    )
    const can =
      sc.clientHeight > 0 &&
      !sc.closest("[hidden]") &&
      document.visibilityState === "visible" &&
      !reduce()
    const back = can && !this.shown
    if (back) this.opened()

    const here = new Set(rows)
    this.left = this.left.filter((g) => now - g.at < 1500)
    for (const el of this.tops.keys())
      if (!here.has(el)) {
        this.size.unobserve(el)
        this.left.push({
          mine: el.matches(MINE),
          waits: waits(el),
          words: words(el),
          born: this.born.get(el) ?? 0,
          at: now,
        })
      }
    for (const el of rows) if (!this.tops.has(el)) this.size.observe(el)
    this.shifts = this.shifts.filter((s) => now - s.at < UP)

    const top = sc.scrollTop
    const first = rows.findIndex((x) => this.tops.has(x))
    if (can) {
      const fresh = rows.filter((x, i) => !this.tops.has(x) && i > first)
      const quiet = !this.ready || now - this.since < QUIET
      const sent = now - sentAt < 1500
      const plan: (() => void)[] = []
      const came: HTMLElement[] = []
      for (const [i, row] of fresh.entries()) {
        const mine = row.matches(MINE)
        const w = mine ? words(row) : ""
        const k = this.left.findIndex((g) =>
          mine ? g.mine && w.endsWith(g.words) : g.waits && now - g.at < 500,
        )
        const was = k < 0 ? null : this.left.splice(k, 1)[0]
        if (mine && was) {
          this.born.set(row, was.born)
          const gone = now - was.born
          if (gone < UP) plan.push(this.up(row, gone))
          for (const s of this.shifts)
            if (s.at > was.born)
              plan.push(() => this.slide(row, s.d, now - s.at))
          continue
        }
        if (was && waits(row)) continue
        if (quiet && !(mine && sent)) continue
        if (i < fresh.length - 4) continue
        this.born.set(row, now)
        if (mine) plan.push(this.up(row, 0))
        else {
          came.push(row)
          plan.push(() => this.grow(row, !!was))
        }
      }
      /* the rows that were already there, from where they were on screen */
      if (!back) {
        let most = 0
        for (const row of rows) {
          const old = this.tops.get(row)
          if (old == null) continue
          const y = row.offsetTop
          const d = old - this.scroll - (y - top)
          if (Math.abs(d) < 0.5 || Math.abs(d) > sc.clientHeight * 1.5) continue
          most = d
          if (
            y - top > sc.clientHeight * 2 ||
            y + row.offsetHeight < top - sc.clientHeight
          )
            continue
          plan.push(() => this.slide(row, d, 0))
        }
        if (most) {
          this.shifts.push({ at: now, d: most })
          /* what arrives travels with the lines above it, never across them */
          for (const row of came) plan.push(() => this.slide(row, most, 0))
        }
      }
      for (const f of plan) f()
    }
    this.tops = new Map(rows.map((x) => [x, x.offsetTop]))
    this.scroll = top
    this.shown = can
  }

  /** added on top of whatever the row is doing, so lines sent in a hurry never jump */
  private slide(row: HTMLElement, d: number, from: number) {
    const a = row.animate(
      [{ transform: `translateY(${d}px)` }, { transform: "translateY(0px)" }],
      { duration: UP, easing: EASE, composite: "add" },
    )
    a.currentTime = from
  }

  private grow(row: HTMLElement, fromWaiting: boolean) {
    row.style.transformOrigin = fromWaiting ? "0 0" : "0 100%"
    row.animate(
      fromWaiting
        ? [
            { opacity: 0.35, transform: "scale(.92)" },
            { opacity: 1, transform: "none" },
          ]
        : [
            { opacity: 0, transform: "translateY(12px) scale(.92)" },
            { opacity: 1, transform: "none" },
          ],
      { duration: IN, easing: EASE },
    )
  }

  /** measured now, played with the rest */
  private up(row: HTMLElement, from: number): () => void {
    const field = this.sc.parentElement?.querySelector(".dock textarea")
    const box = field?.parentElement?.getBoundingClientRect()
    const b = row.querySelector<HTMLElement>(BUBBLE)
    if (!box?.width || !b) return () => this.grow(row, false)
    const r = b.getBoundingClientRect()
    if (!r.width) return () => undefined
    const css = getComputedStyle(b)
    const text = b.matches(".me-text, .msg.out:not(.media, .file)")
    const o = { duration: UP, easing: EASE }
    const dy = box.bottom - r.bottom
    const { backgroundColor, boxShadow, borderTopLeftRadius } = css
    return () => {
      const run = (el: Element, k: Keyframe[]) => {
        const a = el.animate(k, o)
        a.currentTime = from
        return a
      }
      for (const x of row.querySelectorAll(".m-av, .dots"))
        run(x, [{ opacity: 0 }, { opacity: 1 }])
      /* 未读 waits for its bubble to land */
      for (const x of row.querySelectorAll(".m-col > *"))
        if (!x.contains(b))
          run(x, [{ opacity: 0 }, { opacity: 0, offset: 0.7 }, { opacity: 1 }])
      if (!text) {
        run(b, [
          { transform: `translateY(${dy}px) scale(.9)` },
          { transform: "none" },
        ])
        return
      }
      const s = box.width / r.width
      const rad = Number.parseFloat(borderTopLeftRadius) || 18
      const skin = document.createElement("span")
      skin.setAttribute("aria-hidden", "true")
      skin.style.cssText = `position:absolute;inset:0;z-index:-1;pointer-events:none;transform-origin:0 50%;border-radius:${rad}px;background:${backgroundColor};box-shadow:${boxShadow}`
      b.style.position = "relative"
      b.style.isolation = "isolate"
      b.style.background = "none"
      b.style.boxShadow = "none"
      b.append(skin)
      run(skin, [{ transform: `scaleX(${s})` }, { transform: "none" }])
      run(skin, [
        { borderRadius: `${rad / s}px / ${rad}px` },
        { borderRadius: `${rad}px / ${rad}px` },
      ])
      const a = run(b, [
        { transform: `translate(${box.left - r.left}px, ${dy}px)` },
        { transform: "none" },
      ])
      const end = () => {
        skin.remove()
        b.style.position = ""
        b.style.isolation = ""
        b.style.background = ""
        b.style.boxShadow = ""
      }
      a.onfinish = end
      a.oncancel = end
    }
  }
}

/** key: which conversation; ready: its messages are on screen */
export function useRise(
  ref: RefObject<HTMLElement | null>,
  key: string,
  ready: boolean,
) {
  const rise = useRef<Rise | null>(null)
  // biome-ignore lint/correctness/useExhaustiveDependencies: another conversation counts as opened again
  useLayoutEffect(() => {
    if (!rise.current && ref.current) rise.current = new Rise(ref.current)
    if (!rise.current) return
    rise.current.ready = ready
    rise.current.opened()
  }, [ref, key, ready])
  useEffect(() => {
    const sc = ref.current
    const r = rise.current
    if (!sc || !r) return
    r.flush()
    const mo = new MutationObserver(r.flush)
    mo.observe(sc, { childList: true, attributeFilter: ["hidden"] })
    const feed = sc.querySelector(":scope > .feed")
    if (feed) mo.observe(feed, { childList: true })
    sc.addEventListener("scroll", r.scrolled, { passive: true })
    return () => {
      mo.disconnect()
      r.stop()
      sc.removeEventListener("scroll", r.scrolled)
    }
  }, [ref])
  return rise
}
