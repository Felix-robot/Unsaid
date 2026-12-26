/* Screen stack and tabs (V9 navigation): two root tabs, and never more than three pages deep (MAX_PUSHED); pages push from the right, `up` pages rise from the
   bottom, `fade` pages fade in. The top page is shown; the pages under it and the other tabs' roots stay
   mounted but hidden, so back and tab switches show them at once. A new page first slides in empty and its
   content fills in right after (a transition), so a tap moves the screen within a frame or two.
   Scroll positions and composer drafts are kept per route. */
import {
  Component,
  type ComponentType,
  type CSSProperties,
  createContext,
  type ErrorInfo,
  memo,
  type ReactNode,
  startTransition,
  useContext,
  useEffect,
  useLayoutEffect,
  useState,
  useSyncExternalStore,
} from "react"
import { anim, reduce, sleep } from "./motion"

export type Tab = "tiros" | "msgs"
export const ROOTS: Tab[] = ["tiros", "msgs"]
/** pages above a root page: with the root itself that is three levels. A page opened from the third level takes
    its place, so back always reaches the root in two taps */
const MAX_PUSHED = 2
/** tab ids that were renamed: a tab id saved before the change (update reload, deep links) still lands right */
const TAB_ALIASES: Record<string, Tab> = {
  contacts: "tiros",
  mine: "tiros",
  feed: "tiros",
}
/** a saved or linked tab id → a current tab, or undefined when it is not one */
export function asTab(t: unknown): Tab | undefined {
  if (typeof t !== "string") return undefined
  const v = TAB_ALIASES[t] ?? t
  return (ROOTS as string[]).includes(v) ? (v as Tab) : undefined
}

export interface Route {
  /** screen name, a key of SCREENS */
  n: string
  /** the record the screen shows (person handle, room id, post id …) */
  id?: string
  /** anything else the screen needs; must be serialisable */
  p?: Record<string, unknown>
  up?: boolean
  fade?: boolean
}

export interface ScreenDef {
  C: ComponentType<{ r: Route }>
  /** extra class on the <section class="screen"> */
  cls?: (r: Route) => string
  /** opens scrolled to the end (chats, the agent conversation) */
  bottom?: boolean
}

export const SCREENS: Record<string, ScreenDef> = {}
export function defineScreens(defs: Record<string, ScreenDef>) {
  Object.assign(SCREENS, defs)
}

/* Screen groups that load on first use (screens/index.ts): navigating to a screen that is not registered yet
   waits for them, so a page never slides in empty. */
let lazyGroups: (() => Promise<unknown>) | null = null
let groupsLoad: Promise<boolean> | null = null
let groupsDone = false
export function setLazyScreens(load: () => Promise<unknown>) {
  lazyGroups = load
}
/** loads every lazy screen group; resolves false when the download failed (try again on the next tap) */
export function loadScreens(): Promise<boolean> {
  if (!lazyGroups || groupsDone) return Promise.resolve(true)
  groupsLoad ??= lazyGroups().then(
    () => {
      groupsDone = true
      return true
    },
    (e) => {
      console.error("screens failed to load", e)
      groupsLoad = null
      return false
    },
  )
  return groupsLoad
}
const missing = (n: string) => !SCREENS[n] && !!lazyGroups && !groupsDone

export const routeKey = (r: Route) => `${r.n}:${r.id ?? ""}`

interface Entry {
  uid: number
  r: Route
  root: boolean
  under?: boolean
  /** kept mounted but not shown (a page under the top one, another tab's root): going back or
      switching tabs shows it again instead of building it from scratch */
  hidden?: boolean
  /** kept and laid out right under the top page, but not painted (visibility:hidden) until a back starts:
      12-14 it was left painted and covered, and vivo's WeChat browser showed it through the top page's
      background (a profile mixed into a group chat). Revealing it is a paint only, no layout. */
  behind?: boolean
  style?: CSSProperties
}

interface NavSnapshot {
  tab: Tab
  stack: Route[]
  entries: Entry[]
  /** the tab bar is riding with its root page during a push or pop */
  riding: boolean
  version: number
}

export interface PushOpts {
  up?: boolean
  fade?: boolean
}

export class Nav {
  snap: NavSnapshot
  pos: Record<string, number> = {}
  drafts: Record<string, string> = {}
  els = new Map<number, HTMLElement>()
  busy = false
  /** set by the layer host: closes any open overlay before navigating */
  closeLayer: (now?: boolean) => void = () => {}
  private seq = 0
  /** hidden pages by place: `root:<tab>` or `<depth>:<routeKey>` */
  private kept = new Map<string, Entry>()
  /** a tap that came while a slide was running: done right after it instead of dropped */
  private pending: (() => void) | null = null
  private subs = new Set<() => void>()
  private waiters: (() => void)[] = []

  constructor(tab: Tab = "tiros") {
    this.snap = {
      tab,
      stack: [],
      entries: [{ uid: ++this.seq, r: { n: tab }, root: true }],
      riding: false,
      version: 0,
    }
  }

  subscribe = (f: () => void) => {
    this.subs.add(f)
    return () => {
      this.subs.delete(f)
    }
  }
  get = () => this.snap
  private set(patch: Partial<NavSnapshot>) {
    this.snap = { ...this.snap, ...patch, version: this.snap.version + 1 }
    for (const f of this.subs) f()
  }
  /** resolves once React has committed the last change (called from the stage's layout effect) */
  flushCommit() {
    const w = this.waiters
    this.waiters = []
    for (const f of w) f()
  }
  private committed() {
    return Promise.race([
      new Promise<void>((r) => this.waiters.push(r)),
      sleep(600),
    ])
  }

  get tab() {
    return this.snap.tab
  }
  get stack() {
    return this.snap.stack
  }
  cur(): Route {
    const s = this.snap.stack
    return s.length ? s[s.length - 1] : { n: this.snap.tab }
  }
  private top(): Entry {
    const e = this.snap.entries
    return e[e.length - 1]
  }
  /* the phone's size, kept up to date by a ResizeObserver: reading offsetWidth inside a tap forced a
     layout of the whole page that had just changed (~60 ms of a back tap at 6x CPU) */
  private size: { w: number; h: number } | null = null
  private sized: ResizeObserver | null = null
  phoneSize() {
    const phone = document.querySelector<HTMLElement>(".phone")
    if (!this.size && phone) {
      this.size = { w: phone.offsetWidth || 402, h: phone.offsetHeight || 874 }
      this.sized = new ResizeObserver(([e]) => {
        const b = e.borderBoxSize?.[0]
        this.size = b
          ? { w: b.inlineSize, h: b.blockSize }
          : { w: phone.offsetWidth, h: phone.offsetHeight }
      })
      this.sized.observe(phone)
    }
    return this.size ?? { w: 402, h: 874 }
  }
  private phoneW() {
    return this.phoneSize().w
  }
  private phoneH() {
    return this.phoneSize().h
  }

  remember() {
    const t = this.top()
    const sc = this.els.get(t.uid)?.querySelector(".scroll")
    if (sc) this.pos[routeKey(t.r)] = sc.scrollTop
  }
  private restore(e: Entry) {
    const sc = this.els.get(e.uid)?.querySelector(".scroll")
    if (!sc) return
    const saved = this.pos[routeKey(e.r)]
    if (saved != null) sc.scrollTop = saved
    else if (SCREENS[e.r.n]?.bottom) sc.scrollTop = sc.scrollHeight
  }
  private keep(e: Entry, depth: number) {
    const k = depth ? `${depth}:${routeKey(e.r)}` : `root:${this.snap.tab}`
    this.kept.set(k, {
      ...e,
      under: false,
      style: undefined,
      hidden: true,
      behind: false,
    })
  }
  /* The page right under the top one stays laid out, like a UIKit navigation stack: revealing a
     content-visibility:hidden page cost a full layout + paint in the back tap's first frame (~300 ms at 6x
     CPU). It is not painted while covered (.behind, see Entry). Deeper pages and other tabs' roots stay
     hidden. Mutates kept; the caller sets. */
  private exposeUnder(tab: Tab, stack: Route[]) {
    const L = stack.length
    const want = !L
      ? ""
      : L === 1
        ? `root:${tab}`
        : `${L - 1}:${routeKey(stack[L - 2])}`
    for (const [k, e] of this.kept) {
      const on = k === want
      if (on !== !!e.behind) this.kept.set(k, { ...e, behind: on, hidden: !on })
    }
  }
  private take(k: string): Entry | undefined {
    const e = this.kept.get(k)
    this.kept.delete(k)
    return e && { ...e, hidden: false, behind: false }
  }
  /** drop kept pages deeper than `depth` in the current tab (0: every non-root page) */
  private dropBelow(depth: number) {
    for (const k of [...this.kept.keys()])
      if (!k.startsWith("root:") && Number(k.split(":")[0]) > depth)
        this.kept.delete(k)
  }
  /** what the stage renders: the kept pages (hidden) first, then the shown ones, the top page last */
  private view(shown: Entry[]): Entry[] {
    const ids = new Set(shown.map((e) => e.uid))
    return [...[...this.kept.values()].filter((e) => !ids.has(e.uid)), ...shown]
  }
  /* While a page slides, a transparent layer over the stage takes the taps (they run after, see later()).
     Pages are no longer made inert for that: inert, like hidden, is inherited style, and toggling it on a
     page restyled all of it inside the tap (~130 ms of the back tap's first frame at 6x CPU, 12-14). */
  private shield(on: boolean) {
    const el = document.getElementById("nav-shield")
    if (el) el.style.display = on ? "block" : "none"
    const at = this.tapAt
    if (on || !at) return
    this.tapAt = null
    /* a tap that landed on the shield runs once the page under it is in place */
    if (!this.pending)
      requestAnimationFrame(() =>
        (document.elementFromPoint(at.x, at.y) as HTMLElement | null)?.click(),
      )
  }
  private tapAt: { x: number; y: number } | null = null
  /** a tap on the shield during a slide */
  shieldTap(x: number, y: number) {
    this.tapAt = { x, y }
  }
  private later(f: () => void) {
    this.pending = f
  }
  private runPending() {
    const f = this.pending
    this.pending = null
    f?.()
  }

  /** a page's content has just mounted (it mounts a moment after the page itself): put its scroll back */
  settle(uid: number) {
    const e = this.snap.entries.find((x) => x.uid === uid)
    if (e && !e.hidden) this.restore(e)
  }

  forget(r: Route) {
    delete this.pos[routeKey(r)]
  }

  /* the tab bar belongs to the root page: during a push or pop it rides with that page and is covered by the
     page on top (clipped at its edge), instead of fading over both */
  private trackDock(root?: HTMLElement, cover?: HTMLElement) {
    const dock = document.querySelector<HTMLElement>(".phone .tabdock")
    if (!dock || !root || !cover || reduce()) return () => {}
    dock.style.transition = "none"
    this.set({ riding: true })
    let on = true
    /* both pages fill the stage, so where each one is is just the x of the transform anim() writes:
       reading it costs nothing, where getBoundingClientRect forced a layout every frame (~120 ms of a back
       tap with CPU x6, 12-13) */
    const xOf = (e: HTMLElement) =>
      Number(/translateX?\((-?[\d.]+)px/.exec(e.style.transform)?.[1] ?? 0)
    const tick = () => {
      if (!on) return
      const rx = xOf(root)
      const cx = xOf(cover)
      dock.style.transform = `translateX(${rx}px)`
      dock.style.clipPath = `inset(0 max(0px, calc(100% - ${cx - rx}px)) 0 0)`
      requestAnimationFrame(tick)
    }
    tick()
    return () => {
      on = false
      dock.style.transform = ""
      dock.style.clipPath = ""
      this.set({ riding: false })
      requestAnimationFrame(() =>
        requestAnimationFrame(() => (dock.style.transition = "")),
      )
    }
  }

  async push(r: Route, o: PushOpts = {}) {
    if (missing(r.n) && !(await loadScreens())) return
    if (this.busy) return this.later(() => void this.push(r, o))
    /* a conversation opened from inside another page always sits right under 消息, wherever it was opened */
    if (r.n === "chat" && this.snap.stack.length)
      return this.switchTab("msgs", r)
    if (this.snap.stack.length >= MAX_PUSHED) return this.replace(r)
    this.busy = true
    this.shield(true)
    try {
      this.closeLayer(true)
      this.remember()
      const old = this.top()
      const depth = this.snap.stack.length
      const fromRoot = this.snap.stack.length === 0 && !o.up
      const route: Route = {
        ...r,
        ...(o.up ? { up: true } : {}),
        ...(o.fade ? { fade: true } : {}),
      }
      const ent: Entry = { uid: ++this.seq, r: route, root: false }
      const slide = !o.up && !o.fade
      this.set({
        stack: [...this.snap.stack, route],
        entries: this.view([{ ...old, under: slide }, ent]),
      })
      await this.committed()
      const el = this.els.get(ent.uid)
      const oldEl = this.els.get(old.uid)
      this.restore(ent)
      const undock = fromRoot && !o.fade ? this.trackDock(oldEl, el) : () => {}
      if (o.up && el) {
        el.style.zIndex = "5"
        await anim(el, { y: [this.phoneH(), 0] }, { k: 380, d: 39 })
        el.style.zIndex = ""
      } else if (o.fade) {
        await anim(el, { opacity: [0, 1] }, { css: true, dur: 160 })
      } else {
        const W = this.phoneW()
        await Promise.all([
          anim(el, { x: [W, 0] }, { k: 380, d: 40 }),
          anim(oldEl, { x: [0, -110] }, { k: 380, d: 40 }),
        ])
      }
      undock()
      if (el) el.style.transform = ""
      if (oldEl) oldEl.style.transform = ""
      this.keep(old, depth)
      if (slide) this.exposeUnder(this.snap.tab, this.snap.stack)
      this.set({ entries: this.view([ent]) })
    } finally {
      this.busy = false
      this.shield(false)
      this.runPending()
    }
  }

  async pop(n = 1) {
    if (this.busy) return this.later(() => void this.pop(n))
    if (!this.snap.stack.length) return
    this.busy = true
    this.shield(true)
    try {
      this.closeLayer(true)
      const leaving = this.top()
      const stack = this.snap.stack.slice(
        0,
        Math.max(0, this.snap.stack.length - n),
      )
      const r = stack.length ? stack[stack.length - 1] : { n: this.snap.tab }
      const lr = leaving.r
      const d = stack.length
      const back = this.take(
        d ? `${d}:${routeKey(r)}` : `root:${this.snap.tab}`,
      )
      this.dropBelow(d)
      const ent: Entry = {
        ...(back ?? { uid: ++this.seq, r, root: d === 0 }),
        style:
          lr.up || lr.fade ? undefined : { transform: "translateX(-110px)" },
      }
      this.set({ stack, entries: this.view([ent, leaving]) })
      await this.committed()
      const el = this.els.get(ent.uid)
      const lel = this.els.get(leaving.uid)
      /* a kept page still has its scroll; setting it again forced a layout inside the tap */
      if (!back) this.restore(ent)
      const undock =
        stack.length === 0 && !lr.up ? this.trackDock(el, lel) : () => {}
      if (lr.up && lel) {
        lel.style.zIndex = "5"
        await anim(lel, { y: [0, this.phoneH()] }, { k: 420, d: 41 })
      } else if (lr.fade && lel) {
        lel.style.zIndex = "5"
        await anim(lel, { opacity: [1, 0] }, { css: true, dur: 140 })
      } else {
        await Promise.all([
          anim(lel, { x: [0, this.phoneW()] }, { k: 380, d: 40 }),
          anim(el, { x: [-110, 0] }, { k: 380, d: 40 }),
        ])
      }
      undock()
      if (el) el.style.transform = ""
      this.set({ entries: this.view([{ ...ent, style: undefined }]) })
      /* draw the next page under this one once the slide is over, so the next back is instant too */
      setTimeout(() => {
        if (this.busy || this.snap.stack !== stack) return
        this.exposeUnder(this.snap.tab, stack)
        this.set({ entries: this.view([this.top()]) })
      }, 400)
    } finally {
      this.busy = false
      this.shield(false)
      this.runPending()
    }
  }

  /** back to the root page of the current tab */
  popToRoot() {
    return this.pop(this.snap.stack.length)
  }

  /** after finishing a flow: the page beneath is swapped in place, no slide */
  jump(r: Route, keepLayer = false) {
    if (missing(r.n)) {
      void loadScreens().then((ok) => ok && this.jump(r, keepLayer))
      return
    }
    this.remember()
    if (!keepLayer) this.closeLayer(true)
    const ent: Entry = { uid: ++this.seq, r, root: false }
    this.keep(this.top(), this.snap.stack.length)
    const stack = [...this.snap.stack, r]
    this.exposeUnder(this.snap.tab, stack)
    this.set({ stack, entries: this.view([ent]) })
    void this.committed().then(() => this.restore(ent))
  }

  /** replace the top page (e.g. a finished form turns into the thing it made) */
  replace(r: Route) {
    if (missing(r.n)) {
      void loadScreens().then((ok) => ok && this.replace(r))
      return
    }
    if (!this.snap.stack.length) return this.jump(r)
    if (r.n === "chat") return this.switchTab("msgs", r)
    this.closeLayer(true)
    const ent: Entry = { uid: ++this.seq, r, root: false }
    this.set({
      stack: [...this.snap.stack.slice(0, -1), r],
      entries: this.view([ent]),
    })
    void this.committed().then(() => this.restore(ent))
  }

  /** tab switches: no animation, scroll position kept per tab; tapping the current tab scrolls to its start */
  switchTab(t: Tab, then?: Route) {
    if (missing(t) || (then && missing(then.n))) {
      void loadScreens().then((ok) => ok && this.switchTab(t, then))
      return
    }
    if (t === this.snap.tab && !this.snap.stack.length && !then) {
      const sc = this.els.get(this.top().uid)?.querySelector(".scroll")
      sc?.scrollTo({
        top: t === "tiros" ? sc.scrollHeight : 0,
        behavior: reduce() ? "auto" : "smooth",
      })
      return
    }
    if (this.busy) return this.later(() => this.switchTab(t, then))
    this.remember()
    this.closeLayer(true)
    if (!this.snap.stack.length) this.keep(this.top(), 0)
    this.dropBelow(0)
    if (then) {
      const ent: Entry = { uid: ++this.seq, r: then, root: false }
      this.exposeUnder(t, [then])
      this.set({ tab: t, stack: [then], entries: this.view([ent]) })
      void this.committed().then(() => this.restore(ent))
      return
    }
    const kept = this.take(`root:${t}`)
    /* a push left it 110 px to the left, where a back would have slid it home from: there is no back here */
    const el = kept && this.els.get(kept.uid)
    if (el) el.style.transform = ""
    const root: Entry = kept ?? {
      uid: ++this.seq,
      r: { n: t },
      root: true,
    }
    this.exposeUnder(t, [])
    this.set({ tab: t, stack: [], entries: this.view([root]) })
    if (!kept) void this.committed().then(() => this.restore(root))
  }
}

const NavCtx = createContext<Nav | null>(null)
const RouteCtx = createContext<Route>({ n: "tiros" })

export function NavProvider({
  nav,
  children,
}: {
  nav: Nav
  children: ReactNode
}) {
  return <NavCtx.Provider value={nav}>{children}</NavCtx.Provider>
}

export function useNav(): Nav {
  const n = useContext(NavCtx)
  if (!n) throw new Error("useNav outside NavProvider")
  return n
}

export function useNavState(): NavSnapshot {
  const nav = useNav()
  return useSyncExternalStore(nav.subscribe, nav.get)
}

/** the route of the page this component is rendered in */
export const useRoute = () => useContext(RouteCtx)

class ScreenBoundary extends Component<
  { children: ReactNode; onBack: () => void },
  { err: Error | null }
> {
  state = { err: null as Error | null }
  static getDerivedStateFromError(err: Error) {
    return { err }
  }
  componentDidCatch(err: Error, info: ErrorInfo) {
    console.error("screen error", err, info.componentStack)
  }
  render() {
    if (!this.state.err) return this.props.children
    return (
      <div className="scroll">
        <div className="blank">
          <b>这个页面出错了</b>
          请返回后重试。
          <div style={{ marginTop: 16 }}>
            <button
              type="button"
              className="btn gray sm"
              onClick={this.props.onBack}
            >
              返回
            </button>
          </div>
        </div>
      </div>
    )
  }
}

/** renders its children one step after the page itself, as a transition: the page (header bar and
    background come from the screen's CSS) moves at once and the content fills in without holding it */
function Later({
  children,
  onShow,
}: {
  children: ReactNode
  onShow: () => void
}) {
  const [on, setOn] = useState(false)
  useEffect(() => startTransition(() => setOn(true)), [])
  // biome-ignore lint/correctness/useExhaustiveDependencies: once, when the content first mounts
  useLayoutEffect(() => {
    if (on) onShow()
  }, [on])
  return on ? children : null
}

/** the screen itself re-renders only when its route changes, not when the page around it moves */
const Body = memo(function Body({
  C,
  r,
}: {
  C: ComponentType<{ r: Route }>
  r: Route
}) {
  return <C r={r} />
})

/* memo: a navigation re-renders only the pages whose entry changed, not every kept page */
const Section = memo(function Section({ ent, nav }: { ent: Entry; nav: Nav }) {
  const def = SCREENS[ent.r.n] ?? SCREENS.notfound ?? SCREENS.tiros
  const cls = `screen ${def?.cls ? def.cls(ent.r) : ""}${ent.root ? " has-tabs" : ""}${ent.under ? " under" : ""}${ent.behind ? " behind" : ""}`
  const C = def?.C
  return (
    <section
      ref={(el) => {
        if (el) nav.els.set(ent.uid, el)
        else nav.els.delete(ent.uid)
      }}
      className={cls}
      data-key={routeKey(ent.r)}
      style={ent.style}
      hidden={ent.hidden || undefined}
      inert={ent.hidden || undefined}
      aria-hidden={ent.under || ent.behind || undefined}
    >
      <RouteCtx.Provider value={ent.r}>
        <ScreenBoundary
          onBack={() =>
            nav.stack.length ? void nav.pop() : nav.switchTab("tiros")
          }
        >
          <Later onShow={() => nav.settle(ent.uid)}>
            {C ? <Body C={C} r={ent.r} /> : null}
          </Later>
        </ScreenBoundary>
      </RouteCtx.Provider>
    </section>
  )
})

export function Stage() {
  const nav = useNav()
  const s = useNavState()
  // biome-ignore lint/correctness/useExhaustiveDependencies: run after every navigation commit (version changes)
  useLayoutEffect(() => {
    nav.flushCommit()
  }, [nav, s.version])
  /* measure the phone once while idle, not inside the first back tap */
  useEffect(() => {
    if (typeof requestIdleCallback !== "function") {
      const t = setTimeout(() => nav.phoneSize(), 800)
      return () => clearTimeout(t)
    }
    const id = requestIdleCallback(() => nav.phoneSize(), { timeout: 2000 })
    return () => cancelIdleCallback(id)
  }, [nav])
  return (
    <div id="stage">
      {s.entries.map((e) => (
        <Section key={e.uid} ent={e} nav={nav} />
      ))}
      {/* biome-ignore lint/a11y/noStaticElementInteractions: a transparent layer that only holds taps during a slide */}
      {/* biome-ignore lint/a11y/useKeyWithClickEvents: pointer taps only; keys are not blocked by it */}
      <div
        id="nav-shield"
        onClick={(e) => nav.shieldTap(e.clientX, e.clientY)}
      />
    </div>
  )
}
