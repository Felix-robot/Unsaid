/* One world behind the first two tabs: one's own felt planet up close (Tiro), the same planet among the others
   (消息). One camera, nothing fades or slides. Groups live on a small moon that only its owner sees; settled things
   are in the little calendar. The picture is one canvas (./wool); the buttons here are for screen readers, the
   first-run guide and scripts. A line is drawn only where there already is a chat or an agreement; someone who was
   asked and has not answered never shows. */
import "../../styles/fonts/noto-serif-sc/serif.css"
import "./world.css"
import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useMemo, useRef, useState } from "react"
import { authFetch } from "../../api/base"
import { useCalendar } from "../../api/calendar"
import { useMe } from "../../api/me"
import { type Lamp, openThing, useShows, useSky } from "../../api/sky"
import atlas from "../../assets/wool/atlas.json"
import { confirmDialog, toast } from "../../core/layers"
import { sleep } from "../../core/motion"
import { useNav, useNavState } from "../../core/nav"
import { errText, openMutualDm } from "../contacts/people"
import { openGroupChat } from "../msgs/data"
import { useChatList } from "../msgs/rows"
import { ak } from "../tiros/data"
import { personRoute } from "../tiros/person"
import { isMom } from "./skin"
import { getWorld, setWorld, useWorld } from "./state"
import { WoolWorldRenderer } from "./wool/woolRenderer"
import type { EmotionKind, SkyPerson, WoolAtlas } from "./wool/woolTypes"

const FILES = import.meta.glob("../../assets/wool/*.webp", {
  eager: true,
  query: "?url",
  import: "default",
}) as Record<string, string>
const ATLAS = {
  ...atlas,
  assets: Object.fromEntries(
    Object.entries(atlas.assets).map(([k, f]) => [
      k,
      FILES[`../../assets/wool/${f}`],
    ]),
  ),
} as unknown as WoolAtlas

/** which thing a sentence becomes; the first that fits. What one cannot say lies there as a stone */
const MEANS: [RegExp, EmotionKind][] = [
  [/气死|生气|火大|烦死|讨厌|凭什么|过分|吵/, "kettle"],
  [
    /委屈|难过|难受|想哭|失落|伤心|怕|不敢|没说|说不出口|憋|算了|累|压力/,
    "stone",
  ],
  [/喜欢|心动|开心|高兴|幸福|太好了/, "flower"],
  [/想|要|希望|期待|好久没|在乎/, "kite"],
]
const thingOf = (l: Lamp) => MEANS.find(([re]) => re.test(l.t))?.[1] ?? "stone"
/** the map stays readable; everyone else is in the plain list */
const MOST = 12

/* ---------- who is on the map ---------- */
interface Node {
  key: string
  kind: "person" | "group"
  /** user id or community id */
  id: string
  name: string
  media?: string | null
  unread: number
  tied: boolean
}
const ORDER = "tiros.world.order"
/** places are given once and kept: someone new takes the next free one */
function placeOf(keys: string[]): Map<string, number> {
  let old: string[] = []
  try {
    old = JSON.parse(localStorage.getItem(ORDER) || "[]") as string[]
  } catch {
    /* this visit only */
  }
  const have = new Set(old)
  const next = [...old, ...keys.filter((k) => !have.has(k))].slice(-200)
  if (next.length !== old.length)
    try {
      localStorage.setItem(ORDER, JSON.stringify(next))
    } catch {
      /* this visit only */
    }
  const live = new Set(keys)
  return new Map(next.filter((k) => live.has(k)).map((k, i) => [k, i]))
}
function useNodes() {
  const people = useSky().data?.people
  const { rows } = useChatList()
  return useMemo(() => {
    const out = new Map<string, Node>()
    for (const p of people ?? [])
      out.set(p.id, {
        key: p.id,
        kind: "person",
        id: p.id,
        name: p.name,
        media: p.avatar,
        unread: 0,
        tied: p.line,
      })
    for (const r of rows) {
      if (r.hidden) continue
      const id = r.kind === "group" ? r.id : r.peerId
      if (!id) continue
      const old = out.get(id)
      out.set(id, {
        key: id,
        kind: r.kind === "group" ? "group" : "person",
        id,
        name: old?.name ?? r.title,
        media: r.media ?? old?.media,
        unread: (old?.unread ?? 0) + r.badge,
        tied: true,
      })
    }
    const at = placeOf([...out.keys()])
    return [...out.values()].sort(
      (a, b) => (at.get(a.key) ?? 0) - (at.get(b.key) ?? 0),
    )
  }, [people, rows])
}

const codeOf = (e: unknown) =>
  (e as { response?: { data?: { code?: string } } } | null)?.response?.data
    ?.code

const today = () => {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`
}

/* a feeling is full on its day and slips into the background over the next nine */
const glow = (at?: string) => {
  const days = at ? (Date.now() - Date.parse(at)) / 864e5 : 0
  return Math.min(0.86, Math.max(0.36, 0.86 - 0.06 * (days - 1))) || 0.86
}

/* ---------- the world ---------- */
export function World() {
  const nav = useNav()
  const s = useNavState()
  const w = useWorld()
  const qc = useQueryClient()
  const sky = useSky().data
  const cal = useCalendar().data
  const far = s.tab === "msgs"
  /* something to read is in front */
  const soft = far ? w.list : w.talk
  const deep = s.stack.length > 0
  const nodes = useNodes()
  const mom = isMom(useMe().name)
  /* the planet one stands on, and whether its basket is open */
  const [at, setAt] = useState<SkyPerson | null>(null)
  const [near, setNear] = useState(false)
  const [open, setOpen] = useState<{ x: number; b: number } | null>(null)
  const shows = useShows(open && at ? at.id : null)
  const lines = [
    ...new Set(
      [shows.data?.doing, shows.data?.headline, shows.data?.bio].filter(
        (t): t is string => !!t,
      ),
    ),
  ]
  const box = useRef<HTMLDivElement>(null)
  const cv = useRef<HTMLCanvasElement>(null)
  const wool = useRef<WoolWorldRenderer | null>(null)
  /* where to look when a page over the world closes */
  const from = useRef<"moon" | "person" | null>(null)
  const busy = useRef(0)

  /* a planet keeps its place and its look: getting closer to someone moves nobody */
  const people = useMemo(() => {
    const all = nodes.filter((n) => n.kind === "person")
    const on = new Set(
      [...all]
        .sort((a, b) => Number(b.tied) - Number(a.tied))
        .slice(0, MOST)
        .map((n) => n.key),
    )
    return all
      .filter((n) => on.has(n.key))
      .map((n) => ({
        id: n.id,
        name: n.name,
        tied: n.tied,
        hasBasket: true,
        ...(isMom(n.name) ? { role: "mom" as const } : {}),
      }))
  }, [nodes])
  const groups = useMemo(
    () =>
      nodes
        .filter((n) => n.kind === "group")
        .map((n) => ({ id: n.id, name: n.name, unread: n.unread })),
    [nodes],
  )
  /* one thing for each feeling, newest sentence first */
  const things = useMemo(() => {
    const m = new Map<EmotionKind, Lamp[]>()
    for (const l of sky?.lamps ?? []) {
      const k = thingOf(l)
      m.set(k, [...(m.get(k) ?? []), l])
    }
    return m
  }, [sky?.lamps])

  /* the mailbox: a planet comes near, then its chat opens */
  const enter = async (id: string, name: string) => {
    const turn = ++busy.current
    from.current = "person"
    setWorld({ to: id })
    try {
      const [c] = await Promise.all([openMutualDm(qc, id), sleep(900)])
      if (turn !== busy.current) return
      await nav.push(
        {
          n: "chat",
          id: String(c.conversation_id),
          p: { kind: "dm", contactId: c.id },
        },
        { fade: true },
      )
    } catch (e) {
      if (turn !== busy.current) return
      setWorld({ to: null })
      /* who follows may write (messaging/contacts.py): offered here, in one tap */
      if (codeOf(e) !== "FOLLOW_REQUIRED") return toast(errText(e))
      const yes = await confirmDialog({
        title: `关注${name}，直接聊`,
        ok: "关注并去聊",
        cancel: "先不了",
      })
      if (!yes) return
      const r = await authFetch(`/users/${id}/follow`, { method: "PUT" })
      if (!r.ok) return toast("没连上，再点一次")
      void enter(id, name)
    } finally {
      if (turn === busy.current) setWorld({ to: null })
    }
  }
  const group = async (id: string) => {
    from.current = "moon"
    await openGroupChat(nav, qc, id)
    /* it could not be opened: stand in front of the moon again */
    if (!nav.stack.length) wool.current?.focusMoon()
  }
  const calendar = () => {
    from.current = null
    void nav.push({ n: "calendar" }, { fade: true })
  }
  /* a thing on my planet is a talk of its own */
  const note = async (kind: EmotionKind) => {
    const turn = ++busy.current
    try {
      const chat = await openThing(
        kind,
        (things.get(kind) ?? []).slice(0, 60).map((l) => l.m),
      )
      await qc.refetchQueries({ queryKey: ak.sessions })
      void qc.invalidateQueries({ queryKey: ak.messages(chat.id) })
      if (turn === busy.current && nav.tab === "tiros" && !nav.stack.length)
        setWorld({ talk: true, thing: chat.id })
    } catch (e) {
      toast(errText(e))
    }
  }
  /* on someone's planet */
  const theirs = (p: SkyPerson) => {
    from.current = "person"
    void nav.push(
      { n: "theirtiro", id: p.id, p: { name: p.name } },
      { fade: true },
    )
  }
  const basket = () => {
    const a = wool.current?.spot("basket")
    const el = box.current
    if (!a || !el) return
    setOpen((o) =>
      o
        ? null
        : {
            x: Math.max(16, Math.min(el.offsetWidth - 296, a.x - 140)),
            b: el.offsetHeight - a.y + a.r + 12,
          },
    )
  }

  const acts = useRef({ enter, group, calendar, note, theirs, basket })
  acts.current = { enter, group, calendar, note, theirs, basket }
  useEffect(() => {
    const c = cv.current
    const el = box.current
    if (!c || !el) return
    const foot = el.querySelector<HTMLElement>(".w-safe")?.offsetHeight ?? 14
    const r = new WoolWorldRenderer(c, {
      atlas: ATLAS,
      people: [],
      foot: foot + 58,
      initialView: nav.tab === "msgs" ? "starmap" : "closeup",
      callbacks: {
        onTapTiro: () => window.setTimeout(() => setWorld({ talk: true }), 380),
        onTapCalendar: () => acts.current.calendar(),
        onTapEmotion: (e) => void acts.current.note(e.kind),
        onVisitPerson: (p) => {
          setOpen(null)
          setNear(!!p)
          if (!p) {
            busy.current++
            setWorld({ to: null })
          }
          setAt(p && !p.id.startsWith("__") ? p : null)
        },
        onTapMailbox: (p) => void acts.current.enter(p.id, p.name),
        onTapPersonTiro: (p) => acts.current.theirs(p),
        onTapBasket: () => acts.current.basket(),
        onOpenGroup: (g) => void acts.current.group(g.id),
        onOpenAllGroups: () => {
          from.current = "moon"
          void nav.push({ n: "joined" }, { fade: true })
        },
        onJoinGroup: () => {
          wool.current?.focusMoon()
          void import("../msgs/join").then((m) => m.openScanner())
        },
        onZoomChange: (v) => {
          setOpen(null)
          const tab = v === "starmap" ? "msgs" : "tiros"
          if (!nav.stack.length && nav.tab !== tab) nav.switchTab(tab)
        },
      },
    })
    wool.current = r
    return () => {
      wool.current = null
      r.dispose()
    }
  }, [nav])

  useEffect(() => wool.current?.setSkin(mom ? "mom" : "own"), [mom])
  useEffect(() => wool.current?.setPeople(people), [people])
  useEffect(() => {
    void document.fonts?.load(
      '500 16px "Noto Serif SC"',
      people.map((p) => p.name).join("") || "群聊",
    )
  }, [people])
  useEffect(() => wool.current?.setGroups(groups), [groups])
  useEffect(() => {
    wool.current?.setEmotions(
      [...things]
        .filter(([kind]) => kind !== "flower")
        .map(([kind, l]) => ({ id: l[0].id, kind, intensity: glow(l[0].at) })),
    )
  }, [things])
  useEffect(() => {
    const due = !!cal?.some((x) => !x.own && x.date >= today())
    wool.current?.setDue(due)
    wool.current?.setFlowerOpen(due ? 1 : sky?.hand.length ? 0.35 : 0.08)
  }, [cal, sky?.hand.length])

  /* the camera follows the tab */
  const tab = s.tab
  useEffect(() => {
    setOpen(null)
    /* sent here from someone's chat to say something to them: straight to the talk */
    if (tab === "tiros") setWorld({ talk: getWorld().talk || !!getWorld().say })
    else setWorld({ talk: false, say: null })
    const r = wool.current
    const v = tab === "msgs" ? "starmap" : "closeup"
    if (!r || r.view === v) return
    if (v === "starmap") r.focusStarMap()
    else r.focusCloseup()
  }, [tab])
  /* back from a chat: out of the door, or away from that planet again */
  useEffect(() => {
    if (deep) {
      setOpen(null)
      return
    }
    if (!from.current) return
    const was = from.current
    from.current = null
    if (was === "moon") wool.current?.focusMoon()
    /* a person's planet: still standing there */
  }, [deep])
  const alive = !deep && !soft
  useEffect(() => {
    if (alive) return wool.current?.setRunning(true)
    /* let the camera arrive before it stops */
    const id = window.setTimeout(() => wool.current?.setRunning(false), 900)
    return () => window.clearTimeout(id)
  }, [alive])

  /* the moon and the calendar move: their buttons go with them */
  const moon = useRef<HTMLButtonElement>(null)
  const page = useRef<HTMLButtonElement>(null)
  const mail = useRef<HTMLButtonElement>(null)
  const tiro = useRef<HTMLButtonElement>(null)
  const bask = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    if (!alive) return
    const put = () => {
      for (const [ref, key] of [
        [moon, "moon"],
        [page, "cal"],
        [mail, "box"],
        [tiro, "her"],
        [bask, "basket"],
      ] as const) {
        const p = wool.current?.spot(key)
        const e = ref.current
        if (!p || !e) continue
        const r = Math.max(24, p.r)
        e.style.transform = `translate(${(p.x - r).toFixed(1)}px,${(p.y - r).toFixed(1)}px)`
        e.style.width = e.style.height = `${(r * 2).toFixed(1)}px`
      }
    }
    put()
    const id = window.setInterval(put, 200)
    return () => window.clearInterval(id)
  }, [alive])

  return (
    <div
      ref={box}
      className={`world${soft ? " soft" : ""}${far ? " far" : ""}${w.to ? " in" : ""}${near ? " near" : ""}`}
      inert={deep || soft}
    >
      <i className="w-safe" aria-hidden="true" />
      <canvas ref={cv} />
      <button
        type="button"
        ref={moon}
        className="w-spot"
        data-spot="moon"
        aria-label="群聊"
        onClick={() => wool.current?.focusMoon()}
      />
      <button
        type="button"
        ref={page}
        className="w-spot"
        data-spot="cal"
        aria-label="日历"
        hidden={far}
        onClick={calendar}
      />
      {far && at ? (
        <>
          <button
            type="button"
            ref={mail}
            className="w-spot"
            data-spot="box"
            aria-label={`和${at.name}聊天`}
            onClick={() => void enter(at.id, at.name)}
          />
          <button
            type="button"
            ref={tiro}
            className="w-spot"
            data-spot="her"
            aria-label={`和${at.name}的 Tiro 聊`}
            onClick={() => theirs(at)}
          />
          <button
            type="button"
            ref={bask}
            className="w-spot"
            data-spot="basket"
            aria-label={`${at.name}的近况`}
            onClick={basket}
          />
        </>
      ) : null}
      <div className="w-sr">
        {far
          ? [
              ...groups.map((g) => (
                <button
                  type="button"
                  key={g.id}
                  className="w-who group"
                  onClick={() => void group(g.id)}
                >
                  {`进群聊「${g.name}」${g.unread ? `，${g.unread} 条未读` : ""}`}
                </button>
              )),
              ...people.map((p) => (
                <button
                  type="button"
                  key={p.id}
                  className="w-who"
                  onClick={() => wool.current?.visitPerson(p.id)}
                >
                  {`去${p.name}的星球`}
                </button>
              )),
            ]
          : [...things].map(([k, l]) => (
              <button
                type="button"
                key={k}
                className="w-hit"
                onClick={() => void note(k)}
              >
                {l[0].t}
              </button>
            ))}
      </div>
      {far && at && open ? (
        <div className="w-note" style={{ left: open.x, bottom: open.b }}>
          <small>{at.name}的近况</small>
          {(shows.isPending
            ? ["正在看"]
            : lines.length
              ? lines
              : ["还没写什么"]
          ).map((t, i) => (
            <p key={t} className={i ? "bio" : undefined}>
              {t}
            </p>
          ))}
          {shows.data?.tags.length ? (
            <small>{shows.data.tags.join("　")}</small>
          ) : null}
          <div>
            <button type="button" onClick={() => setOpen(null)}>
              收起
            </button>
            <button
              type="button"
              className="main"
              onClick={() => {
                from.current = "person"
                void nav.push(personRoute({ userId: at.id, name: at.name }))
              }}
            >
              看名片
            </button>
          </div>
        </div>
      ) : null}
    </div>
  )
}
