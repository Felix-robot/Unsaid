/**
 * Framework-agnostic Canvas 2D renderer for 《碰一下》's handcrafted wool-felt world.
 * Ports 100% of the verified visual design:
 *  - Needle-felted horizon & circular knit/patchwork planets on velvet navy sky
 *  - Tail-end pastel stardust connections (no giant starburst heads) + golden surge
 *  - 2.5D animated Tiro with smooth forward <-> up-right gaze, blink & bounce
 *  - Felt indentation dimple + opposite-temperature localized underfoot contrast
 *  - 3-stage glowing tulip + floating pollen, live wooden flip-calendar + due dot
 *  - Refined `Noto Serif SC` tracked planet labels
 */

import { type Mat3, WoolPlanets } from "./woolPlanets"
import type {
  EmotionKind,
  GazeMode,
  PlanetTemp,
  SkyEmotion,
  SkyPerson,
  WoolAtlas,
  WorldViewMode,
} from "./woolTypes"

const TAU = Math.PI * 2
const SERIF_STACK =
  '"Noto Serif SC", "Source Han Serif SC", "Songti SC", "STSong", "Noto Serif CJK SC", Georgia, serif'
const PASTEL_COLORS = ["#FFF3BF", "#B8E6FF", "#FFD2E2", "#FFFFFF"]
const GOLD_COLORS = ["#FFE9A8", "#FFD071", "#FFBE5C", "#FFF4D0"]
const PLANET_SPRITES = [
  "planet_aqing",
  "planet_ahe",
  "planet_zhouran",
  "planet_far",
] as const

const cl = (x: number, a = 0, b = 1) => (x < a ? a : x > b ? b : x)
const mix = (a: number, b: number, k: number) => a + (b - a) * k
const ss = (a: number, b: number, x: number) => {
  const u = cl((x - a) / (b - a))
  return u * u * (3 - 2 * u)
}
const ez = (x: number) => (x < 0.5 ? 4 * x * x * x : 1 - (-2 * x + 2) ** 3 / 2)
const hash = (a: number, b: number) => {
  const s = Math.sin(a * 127.1 + b * 311.7) * 43758.5453123
  return s - Math.floor(s)
}
const rgba = (rgb: string, a: number) => `rgba(${rgb},${cl(a).toFixed(3)})`

function smoothEnd(u: number, margin: number) {
  return ss(0, margin, u) * ss(0, margin, 1 - u)
}

function bezPt(
  a: [number, number],
  c1: [number, number],
  c2: [number, number],
  b: [number, number],
  u: number,
): [number, number] {
  const v = 1 - u
  return [
    v * v * v * a[0] +
      3 * v * v * u * c1[0] +
      3 * v * u * u * c2[0] +
      u * u * u * b[0],
    v * v * v * a[1] +
      3 * v * v * u * c1[1] +
      3 * v * u * u * c2[1] +
      u * u * u * b[1],
  ]
}

function bezTan(
  a: [number, number],
  c1: [number, number],
  c2: [number, number],
  b: [number, number],
  u: number,
): [number, number, number, number] {
  const eps = 0.01
  const p0 = bezPt(a, c1, c2, b, cl(u - eps))
  const p1 = bezPt(a, c1, c2, b, cl(u + eps))
  const dx = p1[0] - p0[0]
  const dy = p1[1] - p0[1]
  const L = Math.hypot(dx, dy) || 1
  return [dx / L, dy / L, -dy / L, dx / L]
}

function fillTextTracked(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  tracking = 0,
) {
  if (!text) return
  if (!tracking || text.length <= 1) {
    ctx.fillText(text, x, y)
    return
  }
  const chars = Array.from(text)
  const widths = chars.map((ch) => ctx.measureText(ch).width)
  const total =
    widths.reduce((sum, w) => sum + w, 0) + tracking * (chars.length - 1)
  const prev = ctx.textAlign
  ctx.textAlign = "left"
  let cx = x - total / 2
  for (let i = 0; i < chars.length; i++) {
    ctx.fillText(chars[i], cx, y)
    cx += widths[i] + tracking
  }
  ctx.textAlign = prev
}

function computeBlink(t: number, phase = 0): number {
  const cyc = (((t + phase) % 5.2) + 5.2) % 5.2
  if (cyc > 4.92 && cyc < 5.06) {
    const u = (cyc - 4.92) / 0.14
    return 1 - 0.88 * Math.sin(u * Math.PI)
  }
  return 1
}

function halo(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  r0: number,
  r1: number,
  rgbStr: string,
  a: number,
) {
  if (a < 0.008 || r1 <= r0) return
  const gr = ctx.createRadialGradient(x, y, Math.max(0, r0), x, y, r1)
  for (let i = 0; i <= 7; i++) {
    const u = i / 7
    gr.addColorStop(u, rgba(rgbStr, a * 0.34 * (1 - u) ** 2.2))
  }
  ctx.save()
  ctx.fillStyle = gr
  ctx.beginPath()
  ctx.arc(x, y, r1, 0, TAU)
  ctx.fill()
  ctx.restore()
}

function drawFourSpark(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  r: number,
  color: string,
  a: number,
  rot = 0,
) {
  if (a < 0.015 || r < 0.4) return
  ctx.save()
  ctx.translate(x, y)
  ctx.rotate(rot)
  ctx.globalAlpha = cl(a)
  ctx.fillStyle = color
  const inner = r * 0.19
  ctx.beginPath()
  ctx.moveTo(0, -r)
  ctx.quadraticCurveTo(inner * 0.7, -inner * 0.7, r, 0)
  ctx.quadraticCurveTo(inner * 0.7, inner * 0.7, 0, r)
  ctx.quadraticCurveTo(-inner * 0.7, inner * 0.7, -r, 0)
  ctx.quadraticCurveTo(-inner * 0.7, -inner * 0.7, 0, -r)
  ctx.fill()
  ctx.restore()
}

function drawFiveStar(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  r: number,
  color: string,
  a: number,
  rot = 0,
) {
  if (a < 0.015 || r < 0.5) return
  ctx.save()
  ctx.translate(x, y)
  ctx.rotate(rot)
  ctx.globalAlpha = cl(a)
  ctx.fillStyle = color
  ctx.beginPath()
  for (let i = 0; i < 10; i++) {
    const ang = -Math.PI / 2 + (i * Math.PI) / 5
    const rad = i % 2 === 0 ? r : r * 0.46
    const px = Math.cos(ang) * rad
    const py = Math.sin(ang) * rad
    if (i === 0) ctx.moveTo(px, py)
    else ctx.lineTo(px, py)
  }
  ctx.closePath()
  ctx.fill()
  ctx.restore()
}

type V3 = [number, number, number]

/** 临界阻尼弹簧：速度连续，换目标也不会跳 */
class Spring {
  x: number
  v = 0
  g: number
  constructor(
    x: number,
    public w: number,
  ) {
    this.x = this.g = x
  }
  step(dt: number) {
    const e = Math.exp(-this.w * dt)
    const d = this.x - this.g
    const q = (this.v + this.w * d) * dt
    this.x = this.g + (d + q) * e
    this.v = (this.v - this.w * q) * e
    return this.x
  }
  set(x: number) {
    this.x = this.g = x
    this.v = 0
  }
}

interface SpaceNode {
  person: SkyPerson
  idx: number
  /** 固定的三维位置，单位是自己星球的半径。x 右、y 下、z 远 */
  p: V3
  r: number
  tied: boolean
  sprite: string
  spin: number
  /** 自己的卫星：群聊入口，只有自己看得到 */
  moon?: boolean
}

/** 卫星上的一间小屋 = 一个群 */
export interface WoolGroup {
  id: string
  name: string
  unread?: number
}

interface HitCircle {
  x: number
  y: number
  r: number
}

interface RendererCallbacks {
  onTapTiro?: () => void
  onTapCalendar?: () => void
  onTapEmotion?: (emotion: SkyEmotion) => void
  onVisitPerson?: (person: SkyPerson | null) => void
  onTapPersonTiro?: (person: SkyPerson) => void
  onTapMailbox?: (person: SkyPerson) => void
  onTapBasket?: (person: SkyPerson) => void
  onZoomChange?: (view: WorldViewMode) => void
  onOpenGroup?: (group: WoolGroup) => void
  onOpenAllGroups?: () => void
  onJoinGroup?: () => void
  onSparkArrive?: (person: SkyPerson) => void
  onReady?: () => void
}

function defaultPeople(): SkyPerson[] {
  return [
    {
      id: "aqing",
      name: "阿青",
      closeness: 0.96,
      tied: true,
      sprite: "planet_aqing",
    },
    {
      id: "ahe",
      name: "阿禾",
      closeness: 0.72,
      tied: true,
      sprite: "planet_ahe",
    },
    {
      id: "zhouran",
      name: "周然",
      closeness: 0.5,
      tied: true,
      sprite: "planet_zhouran",
    },
    {
      id: "mom",
      name: "妈妈",
      closeness: 0.88,
      tied: true,
      sprite: "planet_mom",
      role: "mom",
      hasBasket: true,
    },
    {
      id: "chenke",
      name: "陈可",
      closeness: 0.34,
      tied: false,
      sprite: "planet_far",
    },
    {
      id: "mia",
      name: "米娅",
      closeness: 0.32,
      tied: false,
      sprite: "planet_zhouran",
    },
    {
      id: "laoqin",
      name: "老秦",
      closeness: 0.24,
      tied: false,
      sprite: "planet_far",
    },
    {
      id: "linyi",
      name: "林一",
      closeness: 0.26,
      tied: false,
      sprite: "planet_aqing",
    },
  ]
}

/** 方位角（0=正前方，90°=右）、高度（负=上）、离得多近；前 8 个人手摆，保证一打开就好看 */
const PLACE: Array<[number, number]> = [
  [62, -1.15],
  [-48, 1.35],
  [118, 1.05],
  [-74, -1.0],
  [160, -1.7],
  [18, 1.45],
  [-128, 0.35],
  [-168, 1.2],
  [96, -2.0],
  [-104, -2.1],
]
const D0 = 10
const MOON_ID = "__groups"
/* 和 App 的聊天页同一套字 */
const UI_STACK =
  '"PingFang SC", -apple-system, BlinkMacSystemFont, "Hiragino Sans GB", "Microsoft YaHei", "HarmonyOS Sans SC", "Noto Sans CJK SC", system-ui, sans-serif'
const RAD = Math.PI / 180
/** 自动张望：时长、向右、向下 */
const GLANCES: Array<[number, number, number]> = [
  [2.4, 0, 0],
  [2.3, 0.8, -0.65],
  [1.9, 0, 0],
  [1.7, -0.75, -0.2],
  [2.6, 0, 0.05],
  [1.8, 0.95, 0.05],
]

const mul = (a: Mat3, b: Mat3): Mat3 => {
  const o = [] as unknown as Mat3
  for (let i = 0; i < 3; i++)
    for (let j = 0; j < 3; j++)
      o[i * 3 + j] =
        a[i * 3] * b[j] + a[i * 3 + 1] * b[3 + j] + a[i * 3 + 2] * b[6 + j]
  return o
}
const app = (m: Mat3, p: V3): V3 => [
  m[0] * p[0] + m[1] * p[1] + m[2] * p[2],
  m[3] * p[0] + m[4] * p[1] + m[5] * p[2],
  m[6] * p[0] + m[7] * p[1] + m[8] * p[2],
]
const rotY = (a: number): Mat3 => {
  const c = Math.cos(a)
  const s = Math.sin(a)
  return [c, 0, s, 0, 1, 0, -s, 0, c]
}
const rotX = (a: number): Mat3 => {
  const c = Math.cos(a)
  const s = Math.sin(a)
  return [1, 0, 0, 0, c, -s, 0, s, c]
}
const rotZ = (a: number): Mat3 => {
  const c = Math.cos(a)
  const s = Math.sin(a)
  return [c, -s, 0, s, c, 0, 0, 0, 1]
}
/** 越界时像橡皮筋一样越拉越紧 */
const rubber = (x: number, a: number, b: number, k = 0.35) =>
  x < a ? a - (a - x) * k : x > b ? b + (x - b) * k : x
const wrap = (a: number) => a - TAU * Math.round(a / TAU)

interface Cam {
  m: Mat3
  own: Mat3
  f: V3
  d: number
  F: number
  cx: number
  cy: number
  ox: number
  oy: number
  Rs: number
}
interface Shot {
  X: number
  Y: number
  /** 这个深度上，1 个单位等于多少像素 */
  s: number
  den: number
  z: number
}
/** 贴在自己星球上的东西：近景的位置和大小、星图里的位置和大小 */
interface Prop {
  cx: number
  cz: number
  cs: number
  sx: number
  sz: number
  ss: number
}

export class WoolWorldRenderer {
  private canvas: HTMLCanvasElement
  private ctx: CanvasRenderingContext2D
  private atlasUrl: string
  private atlas: WoolAtlas | null = null
  private images: Record<string, HTMLImageElement> = {}
  private planets: WoolPlanets | null = null
  private grainPat: CanvasPattern | null = null
  private W = 1280
  private H = 720
  private dpr = 1
  private rafId = 0
  private disposed = false
  private ready = false
  private lastT = 0
  private ro: ResizeObserver | null = null
  private t = 0
  private calendarDay = new Date().getDate()

  private nodes: SpaceNode[] = []
  private stars: Array<[number, number, number, number, number]> = []
  private emotions: SkyEmotion[] = [
    { id: "kettle", kind: "kettle", intensity: 0.25 },
    { id: "kite", kind: "kite", intensity: 0.32 },
    { id: "stone", kind: "stone", intensity: 0.85 },
  ]
  private callbacks: RendererCallbacks = {}

  // 镜头：k 0=自己的星球 1=星图；yaw/pitch 绕着自己转；roll 近景时脚下的地面
  private k = new Spring(0, 3.1)
  private yaw = new Spring(0, 3.1)
  private pitch = new Spring(0.17, 3.4)
  private roll = new Spring(0, 5)
  private v = new Spring(0, 3)
  private duo = new Spring(0, 2.8)
  private open = new Spring(0.08, 2.2)
  private bond = new Spring(0, 2.4)
  private due = new Spring(0, 3)
  private kettle = new Spring(0, 2.6)
  private kite = new Spring(0.22, 2.6)
  private stone = new Spring(0.88, 2.6)
  private ex = new Spring(0, 15)
  private ey = new Spring(0, 15)
  private bx = new Spring(0, 5.2)
  private by = new Spring(0, 5.2)
  private sway = new Spring(0, 6)
  private flyA = new Spring(0, 5)
  private flyWarm = new Spring(0, 4)
  private flyU = 0
  private flyHeat = false
  private flyIdx = -1
  private bondIdx = -1
  private bondProg = 0
  private selIdx = -1
  private focus: V3 = [0, 0, 0]
  private bounce = 0
  private gazeMode: GazeMode = "auto"
  private glance = 0
  private glanceT = 0
  private idle = 0

  private groups: WoolGroup[] = []
  private moonA = 0.9
  private door = new Spring(0, 4.2)
  private doorIdx = 0
  private doorCall = false

  private hit: Record<string, HitCircle | null> = {}
  private pointers = new Map<number, [number, number]>()
  private drag: {
    x: number
    y: number
    lx: number
    ly: number
    t: number
    moved: boolean
  } | null = null
  private pinch: { d0: number; k0: number; from: number } | null = null
  private finger: [number, number] | null = null
  private spinV = 0
  private wheelT = 0
  private lastView: WorldViewMode = "closeup"
  private running = true
  private skin: "own" | "mom" = "own"
  private foot = 0

  constructor(
    canvas: HTMLCanvasElement,
    options: {
      atlasUrl?: string
      atlas?: WoolAtlas
      initialView?: WorldViewMode
      gazeMode?: GazeMode
      callbacks?: RendererCallbacks
      /** 不给就用演示用的几个人 */
      people?: SkyPerson[]
      /** 底部被输入框、标签栏占掉的高度 */
      foot?: number
    } = {},
  ) {
    this.canvas = canvas
    const ctx = canvas.getContext("2d")
    if (!ctx) throw new Error("Canvas 2D context unavailable")
    this.ctx = ctx
    this.atlasUrl = options.atlasUrl || "/assets/wool/atlas.json"
    this.callbacks = options.callbacks || {}
    if (options.initialView === "starmap") {
      this.k.set(1)
      this.lastView = "starmap"
    }
    if (options.gazeMode) this.gazeMode = options.gazeMode
    for (let i = 0; i < 2600; i++) {
      const z = hash(i, 1.7) * 2 - 1
      const a = hash(i, 2.9) * TAU
      const q = Math.sqrt(1 - z * z)
      const r = 26 + 64 * hash(i, 4.3)
      this.stars.push([
        q * Math.cos(a) * r,
        z * r,
        q * Math.sin(a) * r,
        hash(i, 5.1),
        hash(i, 6.7),
      ])
    }
    this.foot = options.foot || 0
    this.setPeople(options.people || defaultPeople())
    // 给了真名单就是正式界面：物件等真数据来了再冒出来
    if (options.people) for (const q of [this.kite, this.stone]) q.set(0)
    this.bindEvents()
    this.resize()
    if (typeof ResizeObserver !== "undefined") {
      this.ro = new ResizeObserver(() => this.resize())
      if (canvas.parentElement) this.ro.observe(canvas.parentElement)
    }
    window.addEventListener("resize", this.resize)
    void this.loadAssets(options.atlas)
  }

  private async loadAssets(given?: WoolAtlas) {
    try {
      let atlas = given
      if (!atlas) {
        const res = await fetch(this.atlasUrl)
        if (!res.ok) return
        atlas = (await res.json()) as WoolAtlas
      }
      if (this.disposed) return
      this.atlas = atlas
      const font = document.fonts?.load
        ? Promise.race([
            Promise.allSettled([
              document.fonts.load('500 16px "Noto Serif SC"', "妈妈阿青"),
            ]),
            new Promise((r) => setTimeout(r, 1500)),
          ])
        : Promise.resolve()
      await Promise.all([
        ...Object.entries(atlas.assets).map(
          ([key, src]) =>
            new Promise<void>((resolve) => {
              /* the files come from another domain, and WebGL may only read a picture fetched with CORS.
                 ?w keeps it apart from the copy an <img> on the sign-in page left in the cache without
                 the CORS header. When that domain fails, the same file is on our own. */
              const load = (url: string, next?: string) => {
                const im = new Image()
                im.crossOrigin = "anonymous"
                im.onload = () => {
                  this.images[key] = im
                  resolve()
                }
                im.onerror = () => (next ? load(next) : resolve())
                im.src = url
              }
              if (src.startsWith("data:")) return load(src)
              const at = new URL(src, location.href)
              load(`${at.href}?w`, `${location.origin}${at.pathname}?w`)
            }),
        ),
        font,
      ])
      if (this.disposed) return
      this.planets = new WoolPlanets(this.images, atlas.ridge)
      this.ready = true
      this.callbacks.onReady?.()
      this.lastT = performance.now()
      if (this.running) this.rafId = requestAnimationFrame(this.tick)
      else this.render()
    } catch {
      // 离线或卸载中
    }
  }

  public setCallbacks(callbacks: RendererCallbacks) {
    this.callbacks = callbacks
  }

  public setPeople(people: SkyPerson[]) {
    const src = people
    const held = [this.selIdx, this.lastSel, this.flyIdx, this.bondIdx].map(
      (i) => this.nodes[i]?.person.id,
    )
    this.nodes = src.map((person, idx) => {
      const close = cl(
        person.closeness ?? (idx < 4 ? 0.85 - idx * 0.1 : 0.28),
        0.12,
        1,
      )
      const [deg, h] =
        idx < PLACE.length
          ? PLACE[idx]
          : [idx * 137.5, (hash(idx, 3.1) - 0.5) * 4]
      const ring = mix(4.9, 3.1, close)
      const a = deg * RAD
      return {
        person,
        idx,
        p: [Math.sin(a) * ring, h, -Math.cos(a) * ring] as V3,
        r: mix(0.36, 0.72, close),
        tied: person.tied ?? idx < 4,
        sprite:
          person.sprite ||
          (person.role === "mom"
            ? "planet_mom"
            : PLANET_SPRITES[idx % PLANET_SPRITES.length]),
        spin: hash(idx, 8.3) * 0.5 - 0.25,
      }
    })
    this.nodes.push({
      person: { id: MOON_ID, name: "群聊" },
      idx: this.nodes.length,
      p: [0, 0, 0],
      r: 0.21,
      tied: false,
      sprite: "planet_satellite",
      spin: 0,
      moon: true,
    })
    // 名单变了，正看着的那个人还是他
    const at = (id?: string) =>
      id ? this.nodes.findIndex((n) => n.person.id === id) : -1
    this.selIdx = at(held[0])
    this.lastSel = Math.max(0, at(held[1]))
    this.flyIdx = at(held[2])
    this.bondIdx = at(held[3])
  }

  public setGroups(groups: WoolGroup[]) {
    this.groups = groups
  }

  /** 走到卫星跟前；从群聊页退回来也用它 */
  public focusMoon() {
    this.door.g = 0
    this.doorCall = false
    this.visitPerson(MOON_ID)
  }

  /** 最多 5 间：4 个最近的群 + 一间「全部群聊」；没有群就一块牌子 */
  private houses(): Array<{
    name: string
    unread: number
    kind: "group" | "all" | "join"
    g?: WoolGroup
  }> {
    const G = this.groups
    if (!G.length) return [{ name: "扫码进群", unread: 0, kind: "join" }]
    const one = (g: WoolGroup) => ({
      name: g.name,
      unread: g.unread || 0,
      kind: "group" as const,
      g,
    })
    if (G.length <= 5) return G.map(one)
    const rest = G.slice(4).reduce((n, g) => n + (g.unread || 0), 0)
    return [
      ...G.slice(0, 4).map(one),
      { name: "全部群聊", unread: rest, kind: "all" as const },
    ]
  }

  private houseAngle(i: number, n: number) {
    return (i - (n - 1) / 2) * (n > 3 ? 27 : 32) * RAD
  }

  /** 一间毛毡小屋 = 一个群；窗灯亮 = 有未读。整件生图，屋顶五种颜色 */
  private drawMoon(
    ctx: CanvasRenderingContext2D,
    p: { X: number; Y: number; R: number },
    seen: number,
  ) {
    const hs = this.houses()
    const near = ss(0.35, 0.95, seen)
    const roofs = ["red", "blue", "mustard", "sage", "plum"]
    hs.forEach((h, i) => {
      const a = this.houseAngle(i, hs.length)
      const w = p.R * mix(0.42, hs.length > 3 ? 0.42 : 0.5, near)
      const at = (up: number): [number, number] => [
        p.X + Math.sin(a) * p.R * (0.985 + up),
        p.Y - Math.cos(a) * p.R * (0.985 + up),
      ]
      const [x, y] = at(-0.015)
      const top = at((w * 0.96) / p.R + 0.03)
      if (h.unread) {
        const g = at(0.14)
        halo(
          ctx,
          g[0],
          g[1],
          0,
          w * 1.05,
          "255,196,110",
          0.62 + 0.12 * Math.sin(this.t * 1.7 + i),
        )
      }
      if (h.kind === "join")
        this.sprite(ctx, "prop_mailbox", x, y, w * 0.9, a * 0.9, 1, 0.97)
      else {
        ctx.save()
        ctx.translate(x, y)
        ctx.rotate(a * 0.92)
        ctx.fillStyle = "rgba(20,24,48,0.4)"
        ctx.beginPath()
        ctx.ellipse(0, -w * 0.005, w * 0.5, w * 0.05, 0, 0, TAU)
        ctx.fill()
        ctx.restore()
        this.sprite(
          ctx,
          `hut_${roofs[i % roofs.length]}_${h.unread ? "on" : "off"}`,
          x,
          y,
          w,
          a * 0.92,
          1,
          0.985,
        )
      }
      const c = at((w * 0.48) / p.R)
      this.hit[`h${i}`] = { x: c[0], y: c[1], r: Math.max(24, w * 0.56) }
      const al = near * (1 - ss(0.2, 0.7, this.door.x))
      if (al < 0.02) return
      ctx.save()
      ctx.globalAlpha = al
      ctx.textAlign = "center"
      ctx.textBaseline = "alphabetic"
      ctx.font = `600 ${cl(p.R * 0.084, 13, 19).toFixed(1)}px ${UI_STACK}`
      const name = h.name.length > 6 ? `${h.name.slice(0, 5)}…` : h.name
      const tw = ctx.measureText(name).width
      const lx = cl(
        top[0] + Math.sin(a) * tw * 0.3,
        tw / 2 + 12,
        this.W - tw / 2 - (h.unread ? 30 : 12),
      )
      const ly = top[1] - 7
      ctx.shadowColor = "rgba(5,8,20,0.8)"
      ctx.shadowBlur = 6
      ctx.fillStyle = "#fbf4e8"
      ctx.fillText(name, lx, ly)
      if (h.unread) {
        const t = h.unread > 99 ? "99+" : String(h.unread)
        ctx.shadowBlur = 0
        ctx.font = `600 11px ${UI_STACK}`
        const bw = Math.max(17, ctx.measureText(t).width + 10)
        ctx.fillStyle = "#e5533d"
        ctx.beginPath()
        ctx.roundRect(lx + tw / 2 + 5, ly - 14, bw, 17, 8.5)
        ctx.fill()
        ctx.fillStyle = "#fff"
        ctx.fillText(t, lx + tw / 2 + 5 + bw / 2, ly - 1.5)
      }
      ctx.restore()
    })
  }

  public setEmotions(emotions: SkyEmotion[]) {
    this.emotions = emotions
    const find = (k: EmotionKind) => emotions.find((e) => e.kind === k)
    const ke = find("kettle")
    const ki = find("kite")
    const st = find("stone")
    this.kettle.g = ke ? cl(ke.intensity ?? 0.85) : 0
    this.kite.g = ki ? cl(ki.intensity ?? 0.25) : 0
    this.stone.g = st ? cl(st.intensity ?? 0.88) : 0
  }

  public setDue(due: boolean) {
    this.due.g = due ? 1 : 0
  }

  public setCalendarDay(day: number) {
    this.calendarDay = cl(Math.round(day), 1, 31)
  }

  public setFlowerOpen(open: number) {
    this.open.g = cl(open, 0, 1)
  }

  /** 物件现在在画面哪儿，给旁边冒出来的那句话定位 */
  public anchor(kind: EmotionKind) {
    return this.hit[kind]
  }

  /** 自己这颗星球和 Tiro 的样子 */
  public setSkin(skin: "own" | "mom") {
    this.skin = skin
  }

  public get view(): WorldViewMode {
    return this.lastView
  }

  /** 月亮、日历这些现在在哪儿（引导高亮、无障碍按钮用） */
  public spot(
    key: "moon" | "cal" | "tiro" | "box" | "her" | "basket",
  ): HitCircle | null {
    if (key !== "moon") return this.hit[key] ?? null
    const m = this.shots.find((q) => q.n.moon)
    return m ? { x: m.X, y: m.Y - m.R * 0.2, r: m.R * 1.45 } : null
  }

  /** 被别的页面盖住时停下来，省电 */
  public setRunning(on: boolean) {
    if (on === this.running) return
    this.running = on
    cancelAnimationFrame(this.rafId)
    if (on && this.ready) {
      this.lastT = performance.now()
      this.rafId = requestAnimationFrame(this.tick)
    }
  }

  public setGazeMode(mode: GazeMode) {
    this.gazeMode = mode
  }

  public triggerBounce() {
    this.bounce = 1
  }

  public focusCloseup() {
    const visiting = this.selIdx >= 0
    this.k.g = 0
    this.v.g = 0
    this.door.g = 0
    this.duo.g = 0
    this.spinV = 0
    this.selIdx = -1
    this.yaw.g = TAU * Math.round(this.yaw.x / TAU)
    this.pitch.g = 0.17
    this.roll.g = 0
    this.emitView("closeup")
    if (visiting) this.callbacks.onVisitPerson?.(null)
  }

  public focusStarMap() {
    const visiting = this.selIdx >= 0
    this.k.g = 1
    this.v.g = 0
    this.door.g = 0
    this.duo.g = 0
    this.roll.g = 0
    this.selIdx = -1
    this.yaw.g = this.yaw.x
    this.pitch.g = cl(this.pitch.g, 0.05, 0.4)
    this.emitView("starmap")
    if (visiting) this.callbacks.onVisitPerson?.(null)
  }

  /** 转到让 node 出现在方位 want（弧度，0=正前） */
  private turnTo(node: SpaceNode, want: number) {
    const p = this.pos(node)
    const a = Math.atan2(p[0], -p[2])
    this.yaw.g = this.yaw.x + wrap(a - want - this.yaw.x)
    this.spinV = 0
  }

  public visitPerson(personId: string) {
    const node = this.nodes.find((n) => n.person.id === personId)
    if (!node) return
    this.selIdx = node.idx
    if (!node.moon) this.door.g = 0
    this.turnTo(
      node,
      (node.moon ? (this.H > this.W ? 62 : 58) : this.H > this.W ? 34 : 46) *
        RAD,
    )
    this.pitch.g = 0.1
    this.k.g = 1
    this.v.g = 1
    this.duo.g = 0
    this.roll.g = 0
    this.emitView("starmap")
    this.callbacks.onVisitPerson?.(node.person)
  }

  private frameDuo(node: SpaceNode) {
    this.selIdx = -1
    this.turnTo(node, this.H > this.W ? -58 * RAD : -72 * RAD)
    this.pitch.g = 0.12
    this.k.g = 1
    this.v.g = 0
    this.duo.g = 1
    this.roll.g = 0
    this.emitView("starmap")
  }

  public playSparkTo(personId: string, warmOnArrival = false) {
    const node = this.nodes.find((n) => n.person.id === personId)
    if (!node) return
    this.flyIdx = node.idx
    this.flyU = 0
    this.flyA.set(0)
    this.flyA.g = 1
    this.flyWarm.set(0)
    this.flyHeat = warmOnArrival
    this.frameDuo(node)
  }

  public playMutualBloom(personId: string | null) {
    if (!personId) {
      this.bond.g = 0
      return
    }
    const node = this.nodes.find((n) => n.person.id === personId)
    if (!node) return
    this.bondIdx = node.idx
    this.bondProg = 0
    this.flyA.g = 0
    this.bond.g = 1
    this.open.g = 1
    this.due.g = 1
    this.frameDuo(node)
  }

  private emitView(view: WorldViewMode) {
    if (this.lastView !== view) {
      this.lastView = view
      this.callbacks.onZoomChange?.(view)
    }
  }

  private resize = () => {
    const parent = this.canvas.parentElement
    const box = parent || this.canvas
    const r = Math.min(window.devicePixelRatio || 1, 2)
    this.dpr = r
    this.W = Math.max(100, box.offsetWidth)
    this.H = Math.max(100, box.offsetHeight)
    const bw = Math.round(this.W * r)
    const bh = Math.round(this.H * r)
    if (this.canvas.width !== bw || this.canvas.height !== bh) {
      this.canvas.width = bw
      this.canvas.height = bh
    }
    this.ctx.setTransform(r, 0, 0, r, 0, 0)
    if (this.ready) this.render()
  }

  // ---------------------------------------------------------------- 镜头

  /** 竖屏把人排得窄而高，转一整圈都留在画面里 */
  private pos(n: SpaceNode): V3 {
    if (n.moon) {
      // 近景时挂在远处的天上，拉远以后绕着自己慢慢转
      const o = ss(0.1, 0.9, this.k.x)
      const r = this.H > this.W ? 1.36 : 1.5
      const home: V3 = this.H > this.W ? [-0.75, -2.5, 4] : [-1.55, -1.95, 4]
      // 转到自己星球背后时往下沉，从底下露出来：群聊的入口一直看得见、点得到
      const hid = ss(0.1, 0.75, -Math.cos(this.moonA - this.yaw.x))
      return [
        mix(home[0], Math.sin(this.moonA) * r, o),
        mix(home[1], mix(0.42 + 0.3 * Math.sin(this.moonA), 1.9, hid), o),
        mix(home[2], -Math.cos(this.moonA) * r, o),
      ]
    }
    return this.H > this.W
      ? [n.p[0] * 0.5, n.p[1] * 1.68, n.p[2] * 0.5]
      : [n.p[0], n.p[1] * 0.76, n.p[2]]
  }

  private camera(): Cam {
    const { W, H } = this
    const por = H > W
    const m = Math.min(W, H)
    const Rs = m * (por ? 0.158 : 0.142)
    const F = Rs * D0
    const hw = por ? Math.max(W * 2.15, H * 1.48) : Math.max(W * 1.04, H * 1.82)
    const Rc = (hw / 1280) * 1617
    const k = this.k.x
    const R = Math.exp(mix(Math.log(Rc), Math.log(Rs), k))
    // 二维上等价于绕一个固定点缩放，所以全程没有跳变
    const s = (R - Rs) / (Rc - Rs)
    const cx = W / 2
    const cy = H * (por ? 0.47 : 0.53) - this.foot * 0.12
    const yc =
      H - this.foot - hw * (264 / 1280) + 2 + 0.1477 * hw * (264 / 1280) + Rc
    const m3 = mul(rotX(this.pitch.x * ss(0, 0.75, k)), rotY(this.yaw.x))
    let d = F / R
    const f = this.focus
    const v = this.v.x
    if (v > 0.001) {
      const n = this.nodes[this.selIdx >= 0 ? this.selIdx : this.lastSel]
      if (n)
        d = Math.exp(
          mix(
            Math.log(d),
            Math.log(
              (F * n.r) /
                (m * (n.moon ? (por ? 0.42 : 0.34) : por ? 0.27 : 0.2)),
            ),
            v,
          ),
        )
      if (n?.moon) d *= mix(1, 0.3, this.door.x)
    }
    d *= mix(1, por ? 0.74 : 0.8, this.duo.x)
    return {
      m: m3,
      own: mul(m3, rotZ(this.roll.x)),
      f,
      d,
      F,
      cx,
      cy:
        cy +
        this.v.x *
          H *
          (this.nodes[this.lastSel]?.moon
            ? mix(por ? 0.1 : 0.17, 0, this.door.x)
            : por
              ? 0.03
              : 0.06),
      ox: 0,
      oy: -(mix(cy, yc, s) - cy) / R,
      Rs,
    }
  }
  private lastSel = 0

  private project(c: Cam, q: V3): Shot {
    const z = q[2] - c.f[2]
    const den = c.d + z
    const s = c.F / Math.max(den, 0.05)
    return {
      X: c.cx + (q[0] - c.f[0] - c.ox) * s,
      Y: c.cy + (q[1] - c.f[1] - c.oy) * s,
      s,
      den,
      z: q[2],
    }
  }

  // ---------------------------------------------------------------- 画面

  private drawSky(ctx: CanvasRenderingContext2D, c: Cam) {
    const gr = ctx.createLinearGradient(0, 0, 0, this.H)
    gr.addColorStop(0, "#0c0f1d")
    gr.addColorStop(0.54, "#151a2d")
    gr.addColorStop(1, "#20273e")
    ctx.fillStyle = gr
    ctx.fillRect(0, 0, this.W, this.H)
    halo(
      ctx,
      this.W * 0.52,
      this.H * 0.48,
      0,
      Math.max(this.W, this.H) * 0.62,
      "58,76,122",
      0.24,
    )
    // 星星也在三维里，转的时候近的快、远的慢
    for (let i = 0; i < this.stars.length; i++) {
      const [x, y, z, h1, h2] = this.stars[i]
      const q = app(c.m, [x, y, z])
      const den = c.d + q[2] - c.f[2]
      if (den < 4) continue
      const s = c.F / den
      const X = c.cx + (q[0] - c.f[0] - c.ox) * s
      const Y = c.cy + (q[1] - c.f[1] - c.oy) * s
      if (X < -8 || X > this.W + 8 || Y < -8 || Y > this.H + 8) continue
      const tw = 0.62 + 0.38 * Math.sin(this.t * (0.85 + h2 * 1.1) + i)
      const near = cl(40 / den, 0.35, 1.5)
      const col = h1 > 0.8 ? "#ffe8b8" : h1 > 0.55 ? "#cfe8ff" : "#dce2f0"
      if (h2 > 0.965) {
        drawFourSpark(ctx, X, Y, 3.2 + 3.4 * near, "#f5ddb6", 0.5 * tw)
        continue
      }
      ctx.globalAlpha = (0.12 + 0.5 * h2 * h2) * tw * Math.min(1, near * 1.2)
      ctx.fillStyle = col
      ctx.beginPath()
      ctx.arc(X, Y, 0.45 + 0.75 * near * (0.5 + h1 * 0.6), 0, TAU)
      ctx.fill()
    }
    ctx.globalAlpha = 1
  }

  private drawStardustConnection(
    ctx: CanvasRenderingContext2D,
    a: [number, number],
    b: [number, number],
    ctl: [[number, number], [number, number]],
    opt: {
      count?: number
      alpha?: number
      warm?: number
      seed?: number
      spreadMax?: number
      surge?: number
      bidirectional?: boolean
      speed?: number
    },
  ) {
    const {
      count = 36,
      alpha = 0.72,
      warm = 0,
      seed = 1,
      spreadMax = 11,
      surge = 1,
      bidirectional = false,
      speed = 0.022,
    } = opt
    const dx = b[0] - a[0]
    const dy = b[1] - a[1]
    const L = Math.hypot(dx, dy)
    if (L < 8) return
    const t = this.t
    const [c1, c2] = ctl
    const palette = warm > 0.5 ? GOLD_COLORS : PASTEL_COLORS

    ctx.save()
    ctx.lineCap = "round"
    ctx.globalCompositeOperation = "screen"
    const layers: Array<[number, string, number]> =
      warm > 0.5
        ? [
            [14, "246,204,132", 0.11 * alpha],
            [6, "255,228,166", 0.2 * alpha],
            [2, "255,214,128", 0.62 * alpha],
          ]
        : [
            [11, "172,206,245", 0.032 * alpha],
            [4.5, "196,222,250", 0.055 * alpha],
            [1.1, "220,234,252", 0.13 * alpha],
          ]
    for (const [lw, col, al] of layers) {
      const gr = ctx.createLinearGradient(a[0], a[1], b[0], b[1])
      gr.addColorStop(0, rgba(col, al * 0.25))
      gr.addColorStop(0.18, rgba(col, al))
      gr.addColorStop(0.82, rgba(col, al))
      gr.addColorStop(1, rgba(col, al * 0.25))
      ctx.strokeStyle = gr
      ctx.lineWidth = lw
      ctx.beginPath()
      if (bidirectional && surge < 0.99) {
        const half = cl(surge * 0.52)
        const steps = 18
        ctx.moveTo(a[0], a[1])
        for (let i = 1; i <= steps; i++) {
          const p = bezPt(a, c1, c2, b, half * (i / steps))
          ctx.lineTo(p[0], p[1])
        }
        ctx.stroke()
        ctx.beginPath()
        ctx.moveTo(b[0], b[1])
        for (let i = 1; i <= steps; i++) {
          const p = bezPt(a, c1, c2, b, 1 - half * (i / steps))
          ctx.lineTo(p[0], p[1])
        }
        ctx.stroke()
      } else {
        ctx.moveTo(a[0], a[1])
        ctx.bezierCurveTo(c1[0], c1[1], c2[0], c2[1], b[0], b[1])
        ctx.stroke()
      }
    }

    const scaleM = cl(Math.min(this.W, this.H) / 760, 0.58, 1.35)
    for (let i = 0; i < count; i++) {
      const baseU = hash(i + 1, seed * 7.13)
      const dir = i % 2 === 0 ? 1 : -1
      const uRaw = bidirectional
        ? baseU
        : (((baseU + t * speed * dir * (0.65 + 0.7 * hash(i, seed * 3.1))) %
            1) +
            1) %
          1
      const u = 0.03 + uRaw * 0.94
      if (bidirectional && surge < 0.99 && Math.min(u, 1 - u) > surge * 0.53) {
        continue
      }
      const p = bezPt(a, c1, c2, b, u)
      const tan = bezTan(a, c1, c2, b, u)
      const taper = Math.sin(u * Math.PI) ** 0.65
      const jitter =
        (hash(i + 3, seed * 11.7) - 0.5) * 2 * spreadMax * taper * scaleM
      const drift =
        Math.sin(t * (0.8 + hash(i, seed * 5.3) * 0.9) + i * 2.1) * 2.4 * taper
      const px = p[0] + tan[2] * (jitter + drift)
      const py = p[1] + tan[3] * (jitter + drift)
      const twinkle =
        0.45 +
        0.55 *
          (0.5 +
            0.5 * Math.sin(t * (1.4 + hash(i, seed * 2.9) * 2.2) + i * 3.7)) **
            1.4

      const pa = alpha * twinkle * smoothEnd(u, 0.08)
      const col = palette[(i + Math.floor(seed)) % palette.length]
      const kind = hash(i + 9, seed * 17.3)
      const rot = hash(i, seed * 19.1) * TAU + t * 0.08 * dir

      if (kind < 0.34) {
        drawFourSpark(
          ctx,
          px,
          py,
          (2.1 + hash(i, seed * 23.1) * 3.4) * scaleM * (0.72 + 0.38 * taper),
          col,
          pa * 0.92,
          rot * 0.25,
        )
      } else if (kind < 0.62) {
        drawFiveStar(
          ctx,
          px,
          py,
          (2.2 + hash(i, seed * 29.7) * 3.1) * scaleM * (0.75 + 0.32 * taper),
          col,
          pa * 0.88,
          rot,
        )
      } else if (kind < 0.74) {
        ctx.save()
        ctx.globalAlpha = pa * 0.72
        ctx.strokeStyle = col
        ctx.lineWidth = 0.85
        ctx.beginPath()
        ctx.arc(px, py, (1.3 + hash(i, seed * 31.3) * 1.4) * scaleM, 0, TAU)
        ctx.stroke()
        ctx.restore()
      } else {
        ctx.save()
        ctx.globalAlpha = pa * 0.85
        ctx.fillStyle = col
        ctx.beginPath()
        ctx.arc(px, py, (0.7 + hash(i, seed * 37.9) * 1.35) * scaleM, 0, TAU)
        ctx.fill()
        ctx.restore()
      }
    }
    ctx.restore()
  }

  private drawSparkTrail(
    ctx: CanvasRenderingContext2D,
    a: [number, number],
    c1: [number, number],
    c2: [number, number],
    b: [number, number],
    uHead: number,
    tailLen: number,
    warmMix: number,
    seed: number,
  ) {
    const u0 = cl(uHead - tailLen, 0, 1)
    const steps = 34
    const scaleM = cl(Math.min(this.W, this.H) / 760, 0.65, 1.35)
    ctx.save()
    ctx.globalCompositeOperation = "screen"
    for (let i = 0; i < steps; i++) {
      const f0 = i / steps
      const f1 = (i + 1) / steps
      const p0 = bezPt(a, c1, c2, b, mix(u0, uHead, f0))
      const p1 = bezPt(a, c1, c2, b, mix(u0, uHead, f1))
      ctx.strokeStyle = rgba(
        warmMix > 0.5 ? "255,214,138" : "212,232,255",
        f1 ** 1.8 * 0.24,
      )
      ctx.lineWidth = (1 + f1 ** 1.6 * 5.2) * scaleM
      ctx.lineCap = "round"
      ctx.beginPath()
      ctx.moveTo(p0[0], p0[1])
      ctx.lineTo(p1[0], p1[1])
      ctx.stroke()
    }
    const pal = warmMix > 0.5 ? GOLD_COLORS : PASTEL_COLORS
    const count = 30
    for (let i = 0; i < count; i++) {
      const f = (i + 0.5) / count
      const u = mix(u0, uHead, f)
      const p = bezPt(a, c1, c2, b, u)
      const tan = bezTan(a, c1, c2, b, u)
      const off =
        (hash(i + 4, seed * 13.3) - 0.5) * 2 * ((1 - f) * 14 * scaleM + 1.5)
      const px = p[0] + tan[2] * off
      const py = p[1] + tan[3] * off
      const pa = f ** 0.85 * (0.45 + 0.55 * Math.sin(this.t * 2.5 + i * 1.9))
      const col = pal[i % pal.length]
      if (i % 3 === 0) {
        drawFiveStar(
          ctx,
          px,
          py,
          (2.2 + 2.8 * f) * scaleM,
          col,
          pa * 0.88,
          this.t * 0.4 + i,
        )
      } else if (i % 3 === 1) {
        drawFourSpark(
          ctx,
          px,
          py,
          (2.4 + 3.2 * f) * scaleM,
          col,
          pa * 0.92,
          0.15,
        )
      } else {
        ctx.globalAlpha = pa * 0.8
        ctx.fillStyle = col
        ctx.beginPath()
        ctx.arc(px, py, (0.9 + 1.1 * f) * scaleM, 0, TAU)
        ctx.fill()
      }
    }
    const head = bezPt(a, c1, c2, b, uHead)
    halo(
      ctx,
      head[0],
      head[1],
      0,
      28 * scaleM,
      warmMix > 0.5 ? "255,212,130" : "236,244,255",
      0.95,
    )
    halo(ctx, head[0], head[1], 0, 12 * scaleM, "255,250,238", 1.4)
    ctx.globalAlpha = 0.96
    ctx.fillStyle = "#fffdf8"
    ctx.beginPath()
    ctx.arc(head[0], head[1], 3.8 * scaleM, 0, TAU)
    ctx.fill()
    drawFourSpark(ctx, head[0], head[1], 9 * scaleM, "#fffaf0", 0.85, 0)
    ctx.restore()
  }

  private drawTiroFootprint(
    ctx: CanvasRenderingContext2D,
    x: number,
    y: number,
    size: number,
    rot: number,
    press: number,
    temp: PlanetTemp,
    alpha: number,
  ) {
    if (alpha < 0.01) return
    const isCool = temp !== "warm"
    const rxPool = size * 0.48 * press
    const ryPool = size * 0.148 * press
    const rxCav = size * 0.285 * press
    const ryCav = size * 0.084 * press

    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(rot * 0.65)
    if (isCool) {
      ctx.save()
      ctx.globalCompositeOperation = "soft-light"
      ctx.scale(1, ryPool / rxPool)
      const wg = ctx.createRadialGradient(0, 0, rxPool * 0.05, 0, 0, rxPool)
      wg.addColorStop(0, rgba("255,204,134", 0.9 * alpha))
      wg.addColorStop(0.46, rgba("238,162,96", 0.56 * alpha))
      wg.addColorStop(0.8, rgba("196,132,90", 0.2 * alpha))
      wg.addColorStop(1, rgba("196,132,90", 0))
      ctx.fillStyle = wg
      ctx.beginPath()
      ctx.arc(0, 0, rxPool, 0, TAU)
      ctx.fill()
      ctx.restore()

      ctx.save()
      ctx.globalCompositeOperation = "screen"
      ctx.scale(1, ryPool / rxPool)
      const sg = ctx.createRadialGradient(
        0,
        2,
        rxPool * 0.04,
        0,
        2,
        rxPool * 0.88,
      )
      sg.addColorStop(0, rgba("255,198,122", 0.36 * alpha))
      sg.addColorStop(0.55, rgba("240,166,104", 0.16 * alpha))
      sg.addColorStop(1, rgba("240,166,104", 0))
      ctx.fillStyle = sg
      ctx.beginPath()
      ctx.arc(0, 2, rxPool * 0.88, 0, TAU)
      ctx.fill()
      ctx.restore()

      ctx.save()
      ctx.scale(1, ryCav / rxCav)
      const cg = ctx.createRadialGradient(
        0,
        -rxCav * 0.08,
        rxCav * 0.06,
        0,
        -rxCav * 0.08,
        rxCav,
      )
      cg.addColorStop(0, rgba("26,12,6", 0.86 * alpha))
      cg.addColorStop(0.54, rgba("28,14,10", 0.52 * alpha))
      cg.addColorStop(1, rgba("28,14,10", 0))
      ctx.fillStyle = cg
      ctx.beginPath()
      ctx.arc(0, -rxCav * 0.08, rxCav, 0, TAU)
      ctx.fill()
      ctx.restore()
    } else {
      ctx.save()
      ctx.globalCompositeOperation = "multiply"
      ctx.scale(1, ryPool / rxPool)
      const cg = ctx.createRadialGradient(0, 0, rxPool * 0.06, 0, 0, rxPool)
      cg.addColorStop(0, rgba("86,116,184", 0.86 * alpha))
      cg.addColorStop(0.5, rgba("116,148,208", 0.54 * alpha))
      cg.addColorStop(0.82, rgba("152,174,218", 0.22 * alpha))
      cg.addColorStop(1, rgba("152,174,218", 0))
      ctx.fillStyle = cg
      ctx.beginPath()
      ctx.arc(0, 0, rxPool, 0, TAU)
      ctx.fill()
      ctx.restore()

      ctx.save()
      ctx.globalCompositeOperation = "soft-light"
      ctx.scale(1, ryPool / rxPool)
      const wg = ctx.createRadialGradient(
        0,
        2,
        rxPool * 0.04,
        0,
        2,
        rxPool * 0.92,
      )
      wg.addColorStop(0, rgba("108,160,242", 0.56 * alpha))
      wg.addColorStop(0.62, rgba("124,166,232", 0.22 * alpha))
      wg.addColorStop(1, rgba("124,166,232", 0))
      ctx.fillStyle = wg
      ctx.beginPath()
      ctx.arc(0, 2, rxPool * 0.92, 0, TAU)
      ctx.fill()
      ctx.restore()

      ctx.save()
      ctx.scale(1, ryCav / rxCav)
      const dg = ctx.createRadialGradient(
        0,
        -rxCav * 0.08,
        rxCav * 0.06,
        0,
        -rxCav * 0.08,
        rxCav,
      )
      dg.addColorStop(0, rgba("8,16,44", 0.88 * alpha))
      dg.addColorStop(0.56, rgba("18,30,66", 0.5 * alpha))
      dg.addColorStop(1, rgba("18,30,66", 0))
      ctx.fillStyle = dg
      ctx.beginPath()
      ctx.arc(0, -rxCav * 0.08, rxCav, 0, TAU)
      ctx.fill()
      ctx.restore()
    }
    ctx.restore()
  }

  private drawTiroFootLip(
    ctx: CanvasRenderingContext2D,
    x: number,
    y: number,
    size: number,
    rot: number,
    press: number,
    temp: PlanetTemp,
    alpha: number,
  ) {
    if (alpha < 0.01) return
    const isCool = temp !== "warm"
    const rx = size * 0.27 * press
    const ry = size * 0.068 * press
    ctx.save()
    ctx.translate(x, y + size * 0.018)
    ctx.rotate(rot * 0.65)

    ctx.save()
    ctx.scale(1, ry / rx)
    const ag = ctx.createRadialGradient(
      0,
      -rx * 0.04,
      rx * 0.06,
      0,
      -rx * 0.04,
      rx,
    )
    if (isCool) {
      ag.addColorStop(0, rgba("42,24,18", 0.68 * alpha))
      ag.addColorStop(0.42, rgba("72,58,54", 0.44 * alpha))
      ag.addColorStop(0.76, rgba("104,92,86", 0.16 * alpha))
      ag.addColorStop(1, rgba("104,92,86", 0))
    } else {
      ag.addColorStop(0, rgba("26,38,74", 0.66 * alpha))
      ag.addColorStop(0.42, rgba("68,84,122", 0.42 * alpha))
      ag.addColorStop(0.76, rgba("112,126,158", 0.16 * alpha))
      ag.addColorStop(1, rgba("112,126,158", 0))
    }
    ctx.fillStyle = ag
    ctx.beginPath()
    ctx.arc(0, -rx * 0.04, rx, 0, TAU)
    ctx.fill()
    ctx.restore()

    ctx.save()
    ctx.globalCompositeOperation = "soft-light"
    ctx.scale(1, (ry * 0.65) / (rx * 0.85))
    const lg = ctx.createRadialGradient(
      0,
      ry * 0.9,
      rx * 0.04,
      0,
      ry * 0.9,
      rx * 0.85,
    )
    if (isCool) {
      lg.addColorStop(0, rgba("255,214,158", 0.56 * alpha))
      lg.addColorStop(1, rgba("255,214,158", 0))
    } else {
      lg.addColorStop(0, rgba("164,200,255", 0.54 * alpha))
      lg.addColorStop(1, rgba("164,200,255", 0))
    }
    ctx.fillStyle = lg
    ctx.beginPath()
    ctx.arc(0, ry * 0.9, rx * 0.85, 0, TAU)
    ctx.fill()
    ctx.restore()

    for (let i = 0; i < 7; i++) {
      const f = (i - 3) / 3.2
      const fx = f * rx * 0.64
      const fy =
        ry * (0.14 - Math.abs(f) * 0.12) + (hash(i, 9.4) - 0.5) * ry * 0.34
      ctx.fillStyle = isCool
        ? rgba("218,176,132", 0.24 * alpha)
        : rgba("154,182,226", 0.26 * alpha)
      ctx.beginPath()
      ctx.arc(fx, fy, Math.max(0.8, size * 0.0095), 0, TAU)
      ctx.fill()
    }
    ctx.restore()
  }

  private drawCalendar(
    ctx: CanvasRenderingContext2D,
    x: number,
    y: number,
    w: number,
    rot: number,
    due: number,
    alpha: number,
  ): HitCircle | null {
    const im = this.images.prop_calendar_blank
    if (!im) return null
    const hh = w * (im.height / im.width)
    const tiles = this.atlas?.calTiles || [
      [0.195, 0.15, 0.504, 0.604],
      [0.473, 0.19, 0.789, 0.653],
    ]
    ctx.save()
    ctx.globalAlpha = cl(alpha)
    ctx.translate(x, y)
    ctx.rotate(rot)
    ctx.save()
    ctx.globalAlpha *= 0.42
    ctx.fillStyle = "#070a14"
    ctx.beginPath()
    ctx.ellipse(0, -hh * 0.04, w * 0.44, hh * 0.11, 0, 0, TAU)
    ctx.fill()
    ctx.restore()
    ctx.drawImage(im, -w / 2, -hh * 0.93, w, hh)

    const dd = String(this.calendarDay).padStart(2, "0")
    const slope = Math.atan2(
      (tiles[1][1] + tiles[1][3]) / 2 - (tiles[0][1] + tiles[0][3]) / 2,
      (tiles[1][0] + tiles[1][2]) / 2 - (tiles[0][0] + tiles[0][2]) / 2,
    )
    ctx.textAlign = "center"
    ctx.textBaseline = "middle"
    ctx.fillStyle = "#3b3026"
    for (let i = 0; i < 2; i++) {
      const [x0, y0, x1, y1] = tiles[i]
      const tx = ((x0 + x1) / 2 - 0.5) * w
      const ty = ((y0 + y1) / 2 - 0.93) * hh
      const th = (y1 - y0) * hh
      ctx.save()
      ctx.translate(tx, ty)
      ctx.rotate(slope * 0.72)
      ctx.font = `600 ${Math.max(8, th * 0.62).toFixed(1)}px ${SERIF_STACK}`
      ctx.fillText(dd[i], 0, 1)
      ctx.restore()
    }
    if (due > 0.02) {
      const ly = -hh * 0.9
      halo(ctx, 0, ly, 0, w * 0.55 * due, "255,212,130", 1.45 * due)
      ctx.fillStyle = rgba("255,244,210", due)
      ctx.beginPath()
      ctx.arc(0, ly, Math.max(2, w * 0.042), 0, TAU)
      ctx.fill()
    }
    ctx.restore()
    return { x, y: y - hh * 0.45, r: w * 0.58 }
  }

  private drawFlower(
    ctx: CanvasRenderingContext2D,
    x: number,
    y: number,
    hSize: number,
    openVal: number,
    alpha: number,
    glowBoost = 1,
    rot = 0,
  ): HitCircle {
    const sway = Math.sin(this.t * 0.95) * 0.022 + rot
    const paint = (key: string, a: number) => {
      const im = this.images[key]
      if (!im || a < 0.01) return
      const w = hSize * (im.width / im.height)
      ctx.save()
      ctx.translate(x, y)
      ctx.rotate(sway)
      ctx.globalAlpha = cl(a * alpha)
      ctx.drawImage(im, -w / 2, -hSize * 0.89, w, hSize)
      ctx.restore()
    }
    const bA = 1 - ss(0.15, 0.52, openVal)
    const hA = ss(0.15, 0.48, openVal) * (1 - ss(0.55, 0.85, openVal))
    const fA = ss(0.55, 0.88, openVal)
    const headX =
      x + Math.sin(sway) * hSize * 0.68 + Math.cos(sway) * hSize * 0.06
    const headY = y - Math.cos(sway) * hSize * 0.68
    const breath = 0.92 + 0.08 * Math.sin(this.t * 1.5)
    halo(
      ctx,
      headX,
      headY,
      0,
      hSize * mix(0.85, 1.48, openVal) * glowBoost,
      "255,198,118",
      (0.78 + 0.55 * openVal) * breath * alpha * glowBoost,
    )
    halo(
      ctx,
      x,
      y + 6,
      0,
      hSize * mix(0.55, 1.05, openVal),
      "255,190,104",
      (0.52 + 0.4 * openVal) * breath * alpha * glowBoost,
    )
    paint("flower_bud", bA)
    paint("flower_half", hA)
    paint("flower_bloom", fA)
    if (openVal > 0.45) {
      const pa = ss(0.45, 0.9, openVal) * alpha
      ctx.save()
      ctx.globalCompositeOperation = "screen"
      for (let i = 0; i < 14; i++) {
        const ang = hash(i, 71.3) * TAU + this.t * 0.16
        const life = (this.t * 0.28 + hash(i, 72.1)) % 1
        const px = headX + Math.cos(ang) * hSize * 0.55 * (0.25 + 0.9 * life)
        const py = headY - life * hSize * 0.63 + Math.sin(this.t + i) * 5
        ctx.fillStyle = rgba(
          i % 2 ? "255,232,174" : "255,248,224",
          Math.sin(life * Math.PI) * 0.72 * pa,
        )
        ctx.beginPath()
        ctx.arc(px, py, 1.3 + hash(i, 73.7) * 1.8, 0, TAU)
        ctx.fill()
      }
      ctx.restore()
    }
    return { x: headX, y: headY, r: hSize * 0.38 }
  }

  private drawGrain(ctx: CanvasRenderingContext2D) {
    if (!this.grainPat) {
      const c = document.createElement("canvas")
      c.width = c.height = 192
      const q = c.getContext("2d")
      if (!q) return
      const d = q.createImageData(192, 192)
      for (let i = 0; i < 192 * 192; i++) {
        const v = Math.random()
        d.data[i * 4] =
          d.data[i * 4 + 1] =
          d.data[i * 4 + 2] =
            v > 0.5 ? 255 : 0
        d.data[i * 4 + 3] = Math.abs(v - 0.5) * 14
      }
      q.putImageData(d, 0, 0)
      this.grainPat = ctx.createPattern(c, "repeat")
    }
    if (!this.grainPat) return
    ctx.save()
    ctx.fillStyle = this.grainPat
    ctx.fillRect(0, 0, this.W, this.H)
    ctx.restore()
  }

  /** Tiro：眼睛先动、挪得少；身体慢半拍，往眼睛看的反方向靠 */
  private drawTiroAnimated(
    ctx: CanvasRenderingContext2D,
    who: "tiro_own" | "tiro_mom",
    x: number,
    y: number,
    size: number,
    opt: {
      rot?: number
      temp?: PlanetTemp
      alpha?: number
      rimGlow?: number
      anchorY?: number
      blinkPhase?: number
      bounce?: number
      flip?: number
    } = {},
  ) {
    const {
      rot = 0,
      temp = "cool",
      alpha = 1,
      rimGlow = 0,
      anchorY = 0.825,
      blinkPhase = 0,
      bounce = 0,
      flip = 1,
    } = opt
    const rig = this.atlas?.tiroRig?.[who]
    const bodyIm = rig ? this.images[rig.body] : this.images[who]
    if (!bodyIm || alpha < 0.01 || size < 2) return
    const ex = this.ex.x * flip
    const ey = this.ey.x
    const bx = this.bx.x * flip
    const by = this.by.x
    const wave = bounce > 0 ? Math.sin(bounce * Math.PI * 3) * bounce : 0
    const breath = Math.sin(this.t * 1.65 + blinkPhase)
    const hop = -Math.abs(wave) * size * 0.13
    const press = cl(1 + breath * 0.03 - bounce * 0.48, 0.48, 1.12)
    const lean =
      -bx * 0.105 + this.sway.x + Math.sin(this.t * 0.85 + blinkPhase) * 0.012

    this.drawTiroFootprint(ctx, x, y, size, rot, press, temp, alpha)
    if (rimGlow > 0.02)
      halo(
        ctx,
        x + size * 0.24,
        y - size * 0.44,
        0,
        size * 0.56,
        who === "tiro_mom" ? "206,226,255" : "255,204,132",
        rimGlow * alpha,
      )

    ctx.save()
    ctx.globalAlpha = cl(alpha)
    ctx.translate(x, y + size * 0.02)
    ctx.rotate(rot)
    ctx.beginPath()
    ctx.rect(-size * 0.9, -size * 1.45, size * 1.8, size * 1.45)
    ctx.ellipse(0, 0, size * 0.34 * press, size * 0.042 * press, 0, 0, Math.PI)
    ctx.clip()
    ctx.translate(0, -size * 0.02 + hop)
    // 脚踩着不动，整个身体绕脚往后靠；看上面时略微挺高，呼吸只改高矮
    ctx.rotate(lean)
    ctx.scale(
      (1 - 0.02 * Math.abs(bx)) * (1 + wave * 0.14) * (1 - breath * 0.006),
      (1 - 0.03 * by) * (1 - wave * 0.16) * (1 + breath * 0.012),
    )
    const dx = -size / 2
    const dy = -size * anchorY
    ctx.drawImage(bodyIm, dx, dy, size, size)
    if (rig) {
      const blink = computeBlink(this.t, blinkPhase)
      const eye = (
        key: string,
        e: { crop_cx: number; crop_cy: number; w: number; h: number },
        side: number,
      ) => {
        const im = this.images[key]
        if (!im) return
        // 朝哪边看，那边的眼睛就转到侧面，稍微变窄
        const ew = e.w * size * (1 - 0.13 * cl(ex * side, 0, 1))
        const eh = Math.max(1.2, e.h * size * blink)
        const X = dx + (e.crop_cx + ex * 0.027) * size
        const Y = dy + (e.crop_cy + ey * 0.026) * size
        ctx.fillStyle =
          who === "tiro_mom" ? rgba("54,22,16", 0.24) : rgba("12,22,56", 0.3)
        ctx.beginPath()
        ctx.ellipse(
          X + size * 0.004,
          Y + eh * 0.08,
          ew * 0.44,
          eh * 0.46,
          0,
          0,
          TAU,
        )
        ctx.fill()
        ctx.drawImage(im, X - ew / 2, Y - eh / 2, ew, eh)
      }
      eye(rig.eye_l_key, rig.eye_l, -1)
      eye(rig.eye_r_key, rig.eye_r, 1)
    }
    ctx.restore()
    this.drawTiroFootLip(
      ctx,
      x,
      y,
      size,
      rot,
      press,
      temp,
      alpha * cl(1 - Math.abs(wave) * 0.85, 0.25, 1),
    )
  }

  private sprite(
    ctx: CanvasRenderingContext2D,
    key: string,
    x: number,
    y: number,
    w: number,
    rot: number,
    a: number,
    foot = 0.92,
  ) {
    const im = this.images[key]
    if (!im || a < 0.01) return
    const h = w * (im.height / im.width)
    ctx.save()
    ctx.globalAlpha = cl(a)
    ctx.translate(x, y)
    ctx.rotate(rot)
    const sh = ctx.createRadialGradient(0, 0, 0, 0, 0, w * 0.46)
    sh.addColorStop(0, "rgba(6,8,18,0.55)")
    sh.addColorStop(1, "rgba(6,8,18,0)")
    ctx.save()
    ctx.scale(1, 0.24)
    ctx.fillStyle = sh
    ctx.beginPath()
    ctx.arc(0, 0, w * 0.46, 0, TAU)
    ctx.fill()
    ctx.restore()
    ctx.drawImage(im, -w / 2, -h * foot, w, h)
    ctx.restore()
  }

  /** 自己星球上的东西：同一个落脚点从近景一直用到星图 */
  private ownProps(c: Cam, R: number) {
    const { W, H } = this
    const por = H > W
    const m = Math.min(W, H)
    const k = this.k.x
    const hw = por ? Math.max(W * 2.15, H * 1.48) : Math.max(W * 1.04, H * 1.82)
    const Rc = (hw / 1280) * 1617
    const hero = this.kettle.x
    const fly = this.kite.x > 0.75 ? 1 : 0
    const at = (x: number, drop: number) => [
      ((x - 0.5) * W) / Rc,
      -Math.sqrt((2 * drop) / Rc),
    ]
    const mk = (
      a: number[],
      px: number,
      sx: number,
      sz: number,
      ssz: number,
    ): Prop => ({
      cx: a[0],
      cz: a[1],
      cs: px / Rc,
      sx,
      sz,
      ss: ssz,
    })
    const P: Record<string, Prop> = {
      kite: mk(
        at(fly ? 0.65 : por ? 0.14 : 0.16, 2),
        m * (fly ? 0.25 : 0.1),
        -0.62,
        0.3,
        0.3,
      ),
      kettle: mk(
        at(por ? 0.13 : 0.24, por ? 20 : 18),
        m * mix(0.11, por ? 0.24 : 0.22, hero),
        -0.3,
        0.42,
        mix(0.26, 0.5, hero),
      ),
      flower: mk(
        at(por ? 0.71 : 0.67, por ? 10 : 14),
        m * (por ? 0.34 : 0.32),
        0.3,
        0.02,
        0.86,
      ),
      stone: mk(
        at(por ? 0.28 : 0.38, por ? 40 : 30),
        m * (por ? 0.19 : 0.13),
        -0.56,
        -0.2,
        0.32,
      ),
      tiro: mk(
        at(por ? 0.45 : 0.51, por ? 16 : 20),
        m * (por ? 0.26 : 0.23),
        -0.12,
        -0.34,
        0.6,
      ),
      cal: mk(
        at(por ? 0.77 : 0.81, por ? 34 : 40),
        m * (por ? 0.2 : 0.14),
        0.52,
        -0.36,
        0.34,
      ),
    }
    const out: Array<{
      key: string
      X: number
      Y: number
      size: number
      rot: number
      front: boolean
      z: number
    }> = []
    for (const [key, p] of Object.entries(P)) {
      const x = mix(p.cx, p.sx, k)
      const z = mix(p.cz, p.sz, k)
      const y = -Math.sqrt(Math.max(0, 1 - x * x - z * z))
      const q = app(c.own, [x, y, z])
      const g = this.project(c, [q[0], q[1], q[2] * 0])
      const o = this.project(c, [0, 0, 0])
      const size = Math.exp(mix(Math.log(p.cs), Math.log(p.ss), k)) * R
      const up = Math.atan2(g.X - o.X, o.Y - g.Y)
      out.push({
        key,
        X: g.X,
        Y: g.Y,
        size,
        rot: up * 0.8,
        front: q[2] < 0.03,
        z: q[2],
      })
    }
    return out.sort((a, b) => b.z - a.z)
  }

  private drawProp(
    ctx: CanvasRenderingContext2D,
    p: { key: string; X: number; Y: number; size: number; rot: number },
  ) {
    const { key, X, Y, size, rot } = p
    const near = 1 - this.k.x
    if (key === "flower") {
      this.hit.flower = this.drawFlower(
        ctx,
        X,
        Y,
        size,
        this.open.x,
        1 - this.kettle.x * 0.72,
        mix(1, 1.35, this.open.x),
        rot * 0.9 + this.sway.x * 0.8,
      )
    } else if (key === "tiro") {
      this.drawTiroAnimated(ctx, `tiro_${this.skin}`, X, Y, size, {
        rot,
        rimGlow: 0.42,
        bounce: this.bounce,
      })
      this.hit.tiro = { x: X, y: Y - size * 0.42, r: size * 0.42 }
    } else if (key === "cal") {
      this.hit.cal = this.drawCalendar(ctx, X, Y, size, rot, this.due.x, 1)
    } else if (key === "stone") {
      this.sprite(
        ctx,
        "prop_stone_paper",
        X,
        Y,
        size,
        rot - 0.06,
        this.stone.x,
        0.56,
      )
      this.hit.stone = { x: X, y: Y, r: size * 0.48 }
    } else if (key === "kettle") {
      const a = mix(0.42, 1, this.kettle.x) * ss(0, 0.12, this.kettle.x)
      this.sprite(ctx, "prop_kettle", X, Y, size, rot, a)
      this.hit.kettle = { x: X, y: Y - size * 0.45, r: size * 0.52 }
      if (this.kettle.x > 0.3)
        for (let i = 0; i < 7; i++) {
          const u = (this.t * 0.4 + i / 7) % 1
          halo(
            ctx,
            X + size * (0.32 + 0.06 * Math.sin(u * 5 + i)),
            Y - size * (0.66 + 0.5 * u),
            0,
            size * (0.05 + 0.14 * u),
            "232,236,244",
            Math.sin(u * Math.PI) * 0.8 * this.kettle.x,
          )
        }
    } else if (key === "kite" && this.kite.x > 0.02) {
      const hi = size * (1.5 + 0.1 * Math.sin(this.t * 1.1))
      const kx = X + Math.sin(rot) * hi + size * 0.1 * Math.sin(this.t * 0.7)
      const ky = Y - Math.cos(rot) * hi
      const a = this.kite.x > 0.75 ? 1 : 0.55
      ctx.save()
      ctx.globalAlpha = a * 0.5
      ctx.strokeStyle = "rgba(218,224,236,0.8)"
      ctx.lineWidth = mix(0.6, 1.1, near)
      ctx.beginPath()
      ctx.moveTo(kx - size * 0.05, ky + size * 0.15)
      ctx.quadraticCurveTo(kx - size * 0.3, (ky + Y) / 2, X, Y)
      ctx.stroke()
      ctx.globalAlpha = a
      ctx.translate(kx, ky)
      ctx.rotate(rot - 0.1 + Math.sin(this.t * 0.9) * 0.05)
      const im = this.images.prop_kite
      if (im)
        ctx.drawImage(
          im,
          -size / 2,
          (-size * im.height) / im.width / 2,
          size,
          (size * im.height) / im.width,
        )
      ctx.restore()
      this.hit.kite = { x: kx, y: ky, r: size * 0.55 }
    }
  }

  private render() {
    const { ctx, W, H } = this
    const c = this.camera()
    this.cam = c
    const k = this.k.x
    this.drawSky(ctx, c)
    const o = this.project(c, [0, 0, 0])
    const R = o.s
    const star = ss(0.45, 0.95, k)

    const list = this.nodes.map((n) => {
      const q = app(c.m, this.pos(n))
      const g = this.project(c, q)
      return { n, q, ...g, R: n.r * g.s }
    })
    this.shots = list
    const biggest = [...list].sort((a, b) => b.R - a.R)
    const slot = new Map(biggest.map((p, i) => [p.n.idx, i]))
    this.planets?.begin()

    const line = (p: (typeof list)[number]) => {
      if (p.n.moon || p.den < 1.2 || star < 0.02) return
      const L = Math.hypot(...p.q)
      const u: V3 = [p.q[0] / L, p.q[1] / L, p.q[2] / L]
      const side: V3 = [u[2], 0, -u[0]]
      const b = (p.n.idx % 2 ? 1 : -1) * (0.1 + hash(p.n.idx, 2.7) * 0.07) * L
      const P = (t: number, w: number, sag: number) => {
        const g = this.project(c, [
          u[0] * t + side[0] * w,
          u[1] * t + side[1] * w + sag,
          u[2] * t + side[2] * w,
        ])
        return [g.X, g.Y] as [number, number]
      }
      const A = P(0.97, 0, 0)
      const B = P(L - p.n.r * 0.97, 0, 0)
      const ctl: [[number, number], [number, number]] = [
        P(L * 0.36, b, 0.24),
        P(L * 0.68, -b * 0.6, 0.18),
      ]
      const focus = p.n.idx === this.bondIdx || p.n.idx === this.flyIdx
      const dim = 1 - (focus ? 0 : 0.82 * this.duo.x)
      const depth = ss(c.d + 6, c.d - 3, p.den)
      const gold = p.n.idx === this.bondIdx ? this.bond.x * this.bondProg : 0
      const a =
        star *
        dim *
        (1 - 0.85 * gold) *
        (p.n.tied ? mix(0.42, 0.95, depth) : mix(0.2, 0.42, depth))
      if (a > 0.03)
        this.drawStardustConnection(ctx, A, B, ctl, {
          count: p.n.tied ? 34 : 14,
          alpha: a,
          seed: p.n.idx + 3,
          spreadMax: p.n.tied ? 9 : 6,
          speed: p.n.tied ? 0.022 : 0.012,
        })
      if (p.n.idx === this.bondIdx && this.bond.x > 0.02) {
        this.drawStardustConnection(ctx, A, B, ctl, {
          count: 64,
          alpha: this.bond.x * star,
          warm: 1,
          seed: 99,
          spreadMax: 14,
          surge: this.bondProg,
          bidirectional: true,
        })
        const meet = ss(0.82, 1, this.bondProg) * this.bond.x
        const mid = bezPt(A, ctl[0], ctl[1], B, 0.5)
        halo(ctx, mid[0], mid[1], 0, c.Rs * 1.1, "255,216,142", 0.9 * meet)
        drawFourSpark(ctx, mid[0], mid[1], c.Rs * 0.2, "#fff7dc", 0.8 * meet)
      }
    }
    const ball = (p: (typeof list)[number]) => {
      if (
        p.den < 0.12 ||
        p.X < -p.R * 2.5 ||
        p.X > W + p.R * 2.5 ||
        p.Y < -p.R * 2.5 ||
        p.Y > H + p.R * 2.5
      )
        return
      const { n } = p
      const warm = n.person.role === "mom" || n.sprite === "planet_mom"
      const bond = n.idx === this.bondIdx ? this.bond.x : 0
      const focus =
        n.idx === this.bondIdx || n.idx === this.flyIdx || n.idx === this.selIdx
      const fog = cl(
        ss(D0 - 1, D0 + 7, p.den) * 0.6 +
          (focus
            ? 0
            : 0.5 * this.duo.x +
              (this.nodes[this.lastSel]?.moon ? 0.6 : 0.25) * this.v.x) +
          (n.moon ? 0.3 : 0.66) * (1 - ss(0, 0.6, k)),
        0,
        0.84,
      )
      const blur =
        ss(D0 + 1, D0 + 8, p.den) * 1.3 +
        ss(5, 2.2, p.den) * (focus || n.moon ? 0 : 1.6)
      halo(
        ctx,
        p.X,
        p.Y,
        p.R * 0.75,
        p.R * 2.2,
        warm ? "236,200,156" : "150,178,226",
        (1 - fog) * 0.34,
      )
      if (bond > 0.03)
        halo(ctx, p.X, p.Y, p.R * 0.3, p.R * 2.9, "255,200,116", bond * 1.25)
      const i = slot.get(n.idx) ?? 99
      if (this.planets?.ok && i < WoolPlanets.SLOTS) {
        const spin = n.spin + (n.idx % 2 ? 1 : -1) * this.t * 0.035
        const [x, y, z] = this.planets.cell(i, {
          key: n.sprite.replace("planet_", "flat_"),
          m: mul(c.m, rotY(spin)),
          fog,
          blur,
          glow: bond * 0.6,
        })
        const s = p.R * 2.32
        ctx.drawImage(
          this.planets.atlas,
          x,
          y,
          z,
          z,
          p.X - s / 2,
          p.Y - s / 2,
          s,
          s,
        )
      } else {
        const im = this.images[n.sprite]
        if (im)
          ctx.drawImage(
            im,
            p.X - p.R * 1.13,
            p.Y - p.R * 1.13,
            p.R * 2.26,
            p.R * 2.26,
          )
      }
      const seen =
        n.idx === (this.selIdx >= 0 ? this.selIdx : this.lastSel) ? this.v.x : 0
      if (n.moon) this.drawMoon(ctx, p, seen)
      const gift = n.moon
        ? 0
        : Math.max(
            seen,
            bond,
            n.idx === this.flyIdx ? ss(0.75, 1, this.flyU) * this.flyA.x : 0,
          )
      if (gift > 0.02) this.visitProps(ctx, p, seen, gift)
      const la =
        star *
        (1 - ss(0.1, 0.5, seen)) *
        (1 - ss(D0 + 1.5, D0 + 5.5, p.den) * 0.75) *
        (focus ? 1 : (1 - this.duo.x * 0.9) * (1 - this.v.x * 0.85))
      if (la > 0.04 && p.den > 1.5) {
        ctx.save()
        ctx.globalAlpha = la
        ctx.fillStyle = "#f5ece0"
        ctx.font = `500 ${cl(c.Rs * 0.17 * (D0 / p.den) + 3, 11, 22).toFixed(1)}px ${SERIF_STACK}`
        ctx.textAlign = "center"
        ctx.textBaseline = "alphabetic"
        ctx.shadowColor = "rgba(5,8,20,0.92)"
        ctx.shadowBlur = 8
        fillTextTracked(
          ctx,
          n.person.name,
          p.X,
          n.moon ? p.Y - p.R * 1.5 - 5 : p.Y + p.R + cl(p.R * 0.42, 15, 28),
          2,
        )
        ctx.restore()
      }
    }

    // 从远到近画：背后的人会被自己的星球挡住
    const back = list.filter((p) => p.q[2] >= 0).sort((a, b) => b.den - a.den)
    const front = list.filter((p) => p.q[2] < 0).sort((a, b) => b.den - a.den)
    for (const p of back) line(p)
    for (const p of back) ball(p)

    const props = this.ownProps(c, R)
    const fp = props.find((p) => p.key === "flower")
    if (o.den > 0.3 || k < 0.5) {
      const bond = this.bond.x
      if (fp)
        halo(
          ctx,
          fp.X,
          fp.Y - fp.size * 0.3,
          0,
          mix(Math.min(W, H) * 0.72, R * 2.4, ss(0, 1, k)),
          "255,196,120",
          0.26 * (0.85 + 0.5 * this.open.x),
        )
      if (star > 0.02)
        halo(
          ctx,
          o.X,
          o.Y,
          R * 0.7,
          R * 2.3,
          "255,190,124",
          star * (0.3 + 0.7 * bond),
        )
      for (const p of props) if (!p.front) this.drawProp(ctx, p)
      if (this.planets?.ok) {
        const r = this.dpr
        this.planets.drawOwn(
          {
            key: this.skin === "mom" ? "flat_mom" : "flat_own",
            m: c.own,
            fog: 0.45 * this.v.x,
            blur: 0.5 * this.v.x,
            glow: bond * 0.35,
          },
          this.canvas.width,
          this.canvas.height,
          o.X * r,
          o.Y * r,
          R * r,
          1 - ss(0.1, 0.8, k),
        )
        ctx.drawImage(this.planets.own, 0, 0, W, H)
      } else if (this.images[`planet_${this.skin}`]) {
        ctx.drawImage(
          this.images[`planet_${this.skin}`],
          o.X - R * 1.13,
          o.Y - R * 1.13,
          R * 2.26,
          R * 2.26,
        )
      }
      for (const p of props) if (p.front) this.drawProp(ctx, p)
    }
    for (const p of front) {
      line(p)
      ball(p)
    }
    this.drawFly(ctx, c, list, fp)
    this.drawGrain(ctx)
  }
  private cam: Cam | null = null
  private shots: Array<{ n: SpaceNode; q: V3; R: number } & Shot> = []

  private drawFly(
    ctx: CanvasRenderingContext2D,
    c: Cam,
    list: Array<{ n: SpaceNode; q: V3; R: number } & Shot>,
    fp: { X: number; Y: number; size: number } | undefined,
  ) {
    const p = list.find((q) => q.n.idx === this.flyIdx)
    if (!p || !fp || this.flyA.x < 0.02) return
    const a: [number, number] = [
      this.hit.flower?.x ?? fp.X,
      this.hit.flower?.y ?? fp.Y,
    ]
    const b: [number, number] = [p.X + p.R * 0.12, p.Y - p.R * 1.2]
    const lift = c.Rs * 1.3
    const c1: [number, number] = [
      mix(a[0], b[0], 0.25),
      Math.min(a[1], mix(a[1], b[1], 0.3)) - lift,
    ]
    const c2: [number, number] = [
      mix(a[0], b[0], 0.75),
      Math.min(b[1], mix(a[1], b[1], 0.7)) - lift,
    ]
    const u = ez(this.flyU)
    ctx.save()
    ctx.globalAlpha = this.flyA.x
    if (this.flyU < 1) {
      this.drawSparkTrail(
        ctx,
        a,
        c1,
        c2,
        b,
        Math.max(0.02, u),
        0.3 * Math.sin(Math.PI * cl(u)),
        this.flyWarm.x,
        41,
      )
    } else {
      const pulse = 0.85 + 0.15 * Math.sin(this.t * 2.2)
      halo(
        ctx,
        b[0],
        b[1],
        0,
        p.R * 1.5,
        this.flyWarm.x > 0.5 ? "255,206,120" : "226,238,255",
        1.5 * pulse * this.flyA.x,
      )
      drawFourSpark(
        ctx,
        b[0],
        b[1],
        p.R * 0.17 * pulse,
        "#fffaf0",
        0.95 * this.flyA.x,
      )
    }
    ctx.restore()
  }

  /** 到了别人的星球：对方的 Tiro、信箱、菜篮子从地上长出来 */
  private visitProps(
    ctx: CanvasRenderingContext2D,
    p: { n: SpaceNode; R: number } & Shot,
    seen: number,
    gift: number,
  ) {
    const warm = p.n.person.role === "mom" || p.n.sprite === "planet_mom"
    const pop = ss(0.35, 1, seen)
    const spot = (deg: number, dep: number): [number, number, number] => {
      const a = deg * RAD
      return [
        p.X + Math.sin(a) * p.R * dep,
        p.Y - Math.cos(a) * p.R * dep,
        a * 0.8,
      ]
    }
    if (pop > 0.02) {
      const [x, y, r] = spot(34, 0.93)
      this.sprite(ctx, "prop_mailbox", x, y, p.R * 0.46 * pop, r, 1, 0.94)
      this.hit.box = { x, y: y - p.R * 0.24, r: p.R * 0.3 }
    }
    if (p.n.person.hasBasket || warm) {
      const g = ss(0.1, 0.9, gift)
      const [x, y, r] = spot(6, 0.94)
      this.sprite(ctx, "prop_basket", x, y, p.R * 0.5 * g, r, 1, 0.93)
      if (g > 0.4) this.hit.basket = { x, y: y - p.R * 0.2, r: p.R * 0.24 }
    }
    if (p.n.person.hasLamp) {
      const [x, y, r] = spot(8, 0.94)
      this.sprite(
        ctx,
        "prop_lamp",
        x,
        y,
        p.R * 0.44 * ss(0.1, 0.9, gift),
        r,
        1,
        0.95,
      )
    }
    const g = ss(0.1, 0.9, gift)
    const [x, y, r] = spot(-25, 0.92)
    this.drawTiroAnimated(
      ctx,
      warm ? "tiro_mom" : "tiro_own",
      x,
      y,
      p.R * 0.6 * g,
      {
        rot: r,
        temp: this.atlas?.planetTemp?.[p.n.sprite] || "cool",
        rimGlow: 0.28,
        blinkPhase: 1.7 + p.n.idx * 0.9,
      },
    )
    if (pop > 0.02) this.hit.her = { x, y: y - p.R * 0.26, r: p.R * 0.3 }
  }

  // ---------------------------------------------------------------- 每一帧

  /** 推进 dt 秒；录片时按固定步长调用，画面和实机完全一样 */
  public advance(dt: number, draw = true) {
    this.t += dt
    this.idle = this.drag || this.pinch ? 0 : this.idle + dt
    const n = Math.max(1, Math.ceil(dt / 0.02))
    const h = dt / n
    for (let i = 0; i < n; i++) this.substep(h)
    this.lookAround(dt)
    if (draw) this.render()
  }

  private substep(h: number) {
    if (!this.pinch) this.k.step(h)
    if (this.selIdx >= 0) this.lastSel = this.selIdx
    const free = !this.drag && this.k.g > 0.5
    if (this.spinV && free) {
      this.yaw.set(this.yaw.x + this.spinV * h)
      this.spinV *= Math.exp(-h / 0.55)
      if (Math.abs(this.spinV) < 0.004) this.spinV = 0
    } else if (!this.drag) {
      if (
        free &&
        this.v.g < 0.5 &&
        this.duo.g < 0.5 &&
        this.idle > 2.5 &&
        Math.abs(this.yaw.v) < 0.02
      ) {
        // 没人动它时，整个星图极慢地转
        this.yaw.g += 0.045 * h * ss(2.5, 5, this.idle)
      }
      this.yaw.step(h)
    }
    if (!this.drag) {
      this.pitch.step(h)
      this.roll.step(h)
    }
    for (const s of [
      this.v,
      this.duo,
      this.open,
      this.bond,
      this.due,
      this.kettle,
      this.kite,
      this.stone,
      this.ex,
      this.ey,
      this.bx,
      this.by,
      this.sway,
      this.flyA,
      this.flyWarm,
      this.door,
    ])
      s.step(h)
    this.moonA += h * 0.11 * (1 - this.v.x) * (1 - this.duo.x)
    if (this.door.g > 0.5 && this.door.x > 0.93 && !this.doorCall) {
      this.doorCall = true
      const d = this.houses()[this.doorIdx]
      if (d?.g) this.callbacks.onOpenGroup?.(d.g)
      else if (d?.kind === "all") this.callbacks.onOpenAllGroups?.()
      else this.callbacks.onJoinGroup?.()
    }

    // 镜头对准谁：始终跟着转动后的真实位置走，不会甩开
    const m = mul(rotX(this.pitch.x), rotY(this.yaw.x))
    const f: V3 = [0, 0, 0]
    const vis = this.nodes[this.selIdx >= 0 ? this.selIdx : this.lastSel]
    if (vis && this.v.x > 0)
      app(m, this.pos(vis)).forEach((q, i) => {
        f[i] += q * this.v.x
      })
    if (vis?.moon && this.door.x > 0) {
      const hs = this.houses().length
      const a = this.houseAngle(this.doorIdx, hs)
      f[0] += Math.sin(a) * vis.r * 1.16 * this.door.x * this.v.x
      f[1] -= Math.cos(a) * vis.r * 1.16 * this.door.x * this.v.x
    }
    const duoN = this.nodes[this.bond.g > 0.5 ? this.bondIdx : this.flyIdx]
    if (duoN && this.duo.x > 0)
      app(m, this.pos(duoN)).forEach((q, i) => {
        f[i] += q * 0.5 * this.duo.x
      })
    this.focus = f

    if (
      this.flyA.g > 0 &&
      this.flyIdx >= 0 &&
      this.flyU < 1 &&
      this.duo.x > 0.55
    ) {
      this.flyU = Math.min(1, this.flyU + h / 2.6)
      if (this.flyU >= 1) {
        if (this.flyHeat) this.flyWarm.g = 1
        this.callbacks.onSparkArrive?.(this.nodes[this.flyIdx].person)
      }
    }
    if (this.bond.x > 0.05 && this.duo.x > 0.6 && this.bondProg < 1)
      this.bondProg = Math.min(1, this.bondProg + h / 1.8)
    if (this.bounce > 0) this.bounce = Math.max(0, this.bounce - h / 0.55)
    const spin = this.drag ? this.spinV : this.spinV || this.yaw.v
    this.sway.g =
      cl(spin * 0.09, -0.16, 0.16) * ss(0.4, 0.9, this.k.x) +
      cl(this.roll.v * 0.5, -0.1, 0.1)
  }

  private lookAround(dt: number) {
    let gx = 0
    let gy = 0
    const me = this.hit.tiro
    if (this.gazeMode === "upright") {
      gx = 0.8
      gy = -0.65
    } else if (this.gazeMode === "auto") {
      if (this.finger && me) {
        // 有人碰它，就看着手指
        const dx = this.finger[0] - me.x
        const dy = this.finger[1] - me.y
        const L = Math.hypot(dx, dy) || 1
        const q = Math.min(1, L / 90)
        gx = (dx / L) * q
        gy = (dy / L) * q * 0.8
      } else if (this.flyA.g > 0 && this.duo.x > 0.3) {
        const p = this.shots.find((q) => q.n.idx === this.flyIdx)
        if (p && me) {
          const L = Math.hypot(p.X - me.x, p.Y - me.y) || 1
          gx = (p.X - me.x) / L
          gy = (p.Y - me.y) / L
        }
      } else {
        this.glanceT += dt
        if (this.glanceT > GLANCES[this.glance][0]) {
          this.glanceT = 0
          this.glance = (this.glance + 1) % GLANCES.length
        }
        ;[, gx, gy] = GLANCES[this.glance]
      }
    }
    this.ex.g = this.bx.g = gx
    this.ey.g = this.by.g = gy
  }

  private tick = (now: number) => {
    if (this.disposed) return
    const dt = Math.min(0.05, Math.max(0, (now - this.lastT) / 1000))
    this.lastT = now
    this.advance(dt)
    this.rafId = requestAnimationFrame(this.tick)
  }

  /** 停掉自动播放，改由外面调用 advance() 逐帧录片 */
  public manual() {
    cancelAnimationFrame(this.rafId)
    this.tick = () => {}
  }

  // ---------------------------------------------------------------- 手势

  private at(e: PointerEvent): [number, number] {
    const r = this.canvas.getBoundingClientRect()
    return [
      ((e.clientX - r.left) * this.W) / r.width,
      ((e.clientY - r.top) * this.H) / r.height,
    ]
  }
  private pDist() {
    const [a, b] = [...this.pointers.values()]
    return Math.max(20, Math.hypot(a[0] - b[0], a[1] - b[1]))
  }

  private onPointerDown = (e: PointerEvent) => {
    const [x, y] = this.at(e)
    this.pointers.set(e.pointerId, [x, y])
    this.finger = [x, y]
    try {
      this.canvas.setPointerCapture(e.pointerId)
    } catch {
      // 合成事件没有真实指针
    }
    if (this.pointers.size === 2) {
      this.drag = null
      if (this.v.g > 0.5) this.v.g = 0
      this.pinch = {
        d0: this.pDist(),
        k0: this.k.x,
        from: this.k.x > 0.5 ? 1 : 0,
      }
      return
    }
    this.spinV = 0
    this.yaw.set(this.yaw.x)
    this.drag = { x, y, lx: x, ly: y, t: e.timeStamp, moved: false }
  }

  private onPointerMove = (e: PointerEvent) => {
    const [x, y] = this.at(e)
    if (!this.pointers.has(e.pointerId)) return
    this.pointers.set(e.pointerId, [x, y])
    this.finger = [x, y]
    if (this.pinch && this.pointers.size === 2) {
      const q =
        this.pinch.k0 + Math.log(this.pinch.d0 / this.pDist()) / Math.log(4.2)
      this.k.v = 0
      this.k.x = this.k.g = rubber(q, 0, 1, 0.22)
      return
    }
    const d = this.drag
    if (!d) return
    if (!d.moved && Math.hypot(x - d.x, y - d.y) < 7) return
    d.moved = true
    const dx = x - d.lx
    const dy = y - d.ly
    d.lx = x
    d.ly = y
    const dt = Math.max(0.004, (e.timeStamp - d.t) / 1000)
    d.t = e.timeStamp
    if (this.k.g > 0.5) {
      const rate =
        1 / (Math.min(this.W, this.H) * (this.H > this.W ? 0.52 : 0.46))
      const a = -dx * rate
      this.yaw.set(this.yaw.x + a)
      this.spinV = mix(this.spinV, cl(a / dt, -2.6, 2.6), 0.4)
      const over = this.pitch.x < -0.1 || this.pitch.x > 0.62 ? 0.3 : 1
      this.pitch.x = cl(this.pitch.x + dy * rate * 0.6 * over, -0.3, 0.85)
      this.pitch.v = 0
      this.pitch.g = cl(this.pitch.x, -0.1, 0.62)
    } else {
      // 近景：脚下的地面跟着手走一点，松手回正
      const lim = this.H > this.W ? 0.055 : 0.07
      const cam = this.cam
      const R = cam ? cam.F / cam.d : 1600
      const soft = Math.max(0.12, 1 - Math.abs(this.roll.x) / lim)
      this.roll.x = cl(this.roll.x + (dx / R) * soft, -lim, lim)
      this.roll.v = 0
      this.roll.g = 0
    }
  }

  private onPointerUp = (e: PointerEvent) => {
    const [x, y] = this.at(e)
    this.pointers.delete(e.pointerId)
    if (this.pinch) {
      const from = this.pinch.from
      this.pinch = null
      this.finger = null
      this.drag = null
      // 捏过三分之一就过去，不到就弹回来
      if (from ? this.k.x < 0.68 : this.k.x < 0.32) this.focusCloseup()
      else this.focusStarMap()
      return
    }
    this.finger = null
    const d = this.drag
    this.drag = null
    if (!d) return
    if (d.moved) {
      if (e.timeStamp - d.t > 90) this.spinV = 0
      return
    }
    if (e.type === "pointercancel") return
    this.tap(x, y)
  }

  private tap(x: number, y: number) {
    const hit = (k: string) => {
      const h = this.hit[k]
      return !!h && Math.hypot(x - h.x, y - h.y) < Math.max(22, h.r)
    }
    if (this.k.g < 0.5) {
      const mo = this.shots.find((q) => q.n.moon)
      if (mo && Math.hypot(x - mo.X, y - mo.Y) < Math.max(26, mo.R * 1.4))
        return this.focusMoon()
      const emo = (kind: EmotionKind): SkyEmotion =>
        this.emotions.find((em) => em.kind === kind) || { id: kind, kind }
      if (hit("tiro")) {
        this.triggerBounce()
        this.callbacks.onTapTiro?.()
      } else if (hit("cal")) this.callbacks.onTapCalendar?.()
      else {
        for (const k of ["flower", "stone", "kettle", "kite"] as const)
          if (
            (k === "flower" || this.emotions.some((e) => e.kind === k)) &&
            hit(k)
          )
            return this.callbacks.onTapEmotion?.(emo(k))
        this.focusStarMap()
      }
      return
    }
    const sel = this.selIdx >= 0 ? this.nodes[this.selIdx] : null
    if (sel?.moon && this.v.x > 0.6) {
      const i = this.houses().findIndex((_, q) => hit(`h${q}`))
      if (i >= 0) {
        this.doorIdx = i
        this.doorCall = false
        this.door.g = 1
        return
      }
    } else if (sel && this.v.x > 0.6) {
      if (hit("basket")) return this.callbacks.onTapBasket?.(sel.person)
      if (hit("box")) return this.callbacks.onTapMailbox?.(sel.person)
      if (hit("her")) return this.callbacks.onTapPersonTiro?.(sel.person)
    }
    const c = this.cam
    if (!c) return
    const o = this.project(c, [0, 0, 0])
    const cand = this.shots
      .filter(
        (p) =>
          p.den > 1 && Math.hypot(x - p.X, y - p.Y) < Math.max(26, p.R * 1.2),
      )
      .sort((a, b) => a.den - b.den)[0]
    const mine = Math.hypot(x - o.X, y - o.Y) < o.s * (cand?.n.moon ? 1 : 1.25)
    if (cand && !(mine && cand.den > o.den)) {
      if (cand.n.idx === this.selIdx) this.focusStarMap()
      else this.visitPerson(cand.n.person.id)
    } else if (mine) this.focusCloseup()
    else if (this.v.g > 0.5) this.focusStarMap()
  }

  private onWheel = (e: WheelEvent) => {
    e.preventDefault()
    this.idle = 0
    if (this.v.g > 0.5) {
      if (Math.abs(e.deltaY) > 4) this.focusStarMap()
      return
    }
    this.k.g = cl(this.k.g + e.deltaY * (e.ctrlKey ? 0.012 : 0.0022), 0, 1)
    if (this.k.g < 0.5) this.yaw.g = TAU * Math.round(this.yaw.x / TAU)
    window.clearTimeout(this.wheelT)
    this.wheelT = window.setTimeout(() => {
      if (this.k.g < 0.5) this.focusCloseup()
      else this.focusStarMap()
    }, 170)
  }

  private bindEvents() {
    this.canvas.addEventListener("pointerdown", this.onPointerDown)
    this.canvas.addEventListener("pointermove", this.onPointerMove)
    this.canvas.addEventListener("pointerup", this.onPointerUp)
    this.canvas.addEventListener("pointercancel", this.onPointerUp)
    this.canvas.addEventListener("wheel", this.onWheel, { passive: false })
  }

  public dispose() {
    this.disposed = true
    cancelAnimationFrame(this.rafId)
    window.clearTimeout(this.wheelT)
    this.ro?.disconnect()
    this.planets?.dispose()
    window.removeEventListener("resize", this.resize)
    this.canvas.removeEventListener("pointerdown", this.onPointerDown)
    this.canvas.removeEventListener("pointermove", this.onPointerMove)
    this.canvas.removeEventListener("pointerup", this.onPointerUp)
    this.canvas.removeEventListener("pointercancel", this.onPointerUp)
    this.canvas.removeEventListener("wheel", this.onWheel)
  }
}
