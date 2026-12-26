/* The screen in the room (/stage/<group code>, backend app/bump/heart.py screen()). Two views: 摆摊 (the code to
   scan, who is in) and 路演 (what two hours made: who settled something with whom). Only what both sides agreed to
   is counted or named; someone waiting for an answer, or told no, is not here in any form.
   The host (signed in on this computer) switches it for every screen; the keys 1 and 2, or ?view=booth|show, switch
   only this one, for a projector nobody signed in on. */
import "../../auth/night.css"
import "./stage.css"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { API_BASE, authFetch } from "../../api/base"
import flower from "../../assets/wool/flower_bloom.webp"
import ground from "../../assets/wool/horizon_closeup.webp"
import far from "../../assets/wool/planet_ahe.webp"
import side from "../../assets/wool/planet_aqing.webp"
import near from "../../assets/wool/planet_mom.webp"
import friend from "../../assets/wool/tiro_mom.webp"
import tiro from "../../assets/wool/tiro_own.webp"
import { AgentBot, parseLook } from "../../core/bot"
import { TirosSurface } from "../../core/surface"
import { QrSvg } from "../msgs/qr"
import { feltTiro, isMom } from "../world/skin"

type View = "booth" | "show"
type Phase = View | "after"
interface Pair {
  id: string
  a: string
  b: string
  looks: unknown[]
}
interface Room {
  code: string
  name: string
  phase: Phase
  /** a round of questions is open until then */
  closes: string | null
  count: number
  names: string[]
  met: number
  hearts: number
  /** 碰心意 is on; put away: no third number, no rounds to run by hand */
  asks?: boolean
  pairs: Pair[]
}

const asked = (): View | null => {
  const v = new URLSearchParams(window.location.search).get("view")
  return v === "booth" || v === "show" ? v : null
}

function Host({
  code,
  view,
  closes,
  asks,
}: {
  code: string
  view: Phase
  closes: string | null
  asks: boolean
}) {
  const [said, setSaid] = useState("")
  const [busy, setBusy] = useState(false)
  const host = useQuery({
    queryKey: ["stage-host", code],
    enabled: !!localStorage.getItem("access_token"),
    retry: 1,
    staleTime: Number.POSITIVE_INFINITY,
    queryFn: async () => {
      const r = await authFetch(`/venue/${code}/host`)
      return r.ok && !!((await r.json()) as { host?: boolean }).host
    },
  }).data
  if (!host) return null
  const post = async (path: string, body: unknown) => {
    setBusy(true)
    try {
      const r = await authFetch(`/venue/${code}/${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      })
      if (!r.ok) throw new Error()
      return (await r.json()) as { asked?: number; released?: boolean }
    } catch {
      setSaid("没连上，再点一次")
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="stg-host">
      <button
        type="button"
        disabled={busy}
        onClick={() =>
          void post("phase", { phase: view === "booth" ? "show" : "booth" })
        }
      >
        {view === "booth" ? "切到路演" : "回到摆摊"}
      </button>
      {!asks ? null : closes ? (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void post("release", {}).then((r) => {
              if (r) setSaid(r.released ? "已揭晓" : "刚问出去，过一会儿再点")
            })
          }
        >
          现在揭晓
        </button>
      ) : (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            void post("ask", {}).then((r) => {
              if (r)
                setSaid(
                  r.asked ? `问了 ${r.asked} 个人` : "同意被问的人还不够 4 个",
                )
            })
          }
        >
          {busy ? "正在问" : "现在问一轮"}
        </button>
      )}
      {asks && view === "show" ? (
        <button
          type="button"
          disabled={busy}
          onClick={() => void post("phase", { phase: "after" })}
        >
          散场
        </button>
      ) : null}
      {said ? <span>{said}</span> : null}
    </div>
  )
}

/** the night behind both views; everything readable stays clear of the planets */
function Backdrop() {
  return (
    <div className="stg-sky" aria-hidden="true">
      <div className="wo-stars" />
      <span className="stg-near">
        <img src={near} alt="" />
        <img className="on" src={friend} alt="" />
      </span>
      <img className="stg-far" src={far} alt="" />
      <img className="stg-side" src={side} alt="" />
      <div className="stg-land">
        <img className="stg-flower" src={flower} alt="" />
        <img className="stg-tiro" src={tiro} alt="" />
        <img className="stg-ground" src={ground} alt="" />
      </div>
    </div>
  )
}

/** two Tiros coming together; the pairs take turns */
function Meeting({ pairs }: { pairs: Pair[] }) {
  const [at, setAt] = useState(0)
  const newest = pairs[0]?.id
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new pair is shown at once
  useEffect(() => {
    setAt(0)
    if (pairs.length < 2) return
    const t = window.setInterval(() => setAt((i) => i + 1), 7000)
    return () => window.clearInterval(t)
  }, [newest, pairs.length])
  const p = pairs[at % pairs.length]
  if (!p) return null
  const felt = isMom(p.a) || isMom(p.b)
  return (
    <div key={p.id} className="stg-pair">
      {[p.a, p.b].map((n, i) => (
        <span key={i === 0 ? "a" : "b"} className={i ? "r" : "l"}>
          {felt ? (
            <img className="felt" src={feltTiro(n)} alt="" />
          ) : (
            <AgentBot look={parseLook(p.looks[i])} size={200} live />
          )}
          <b>{n}</b>
        </span>
      ))}
    </div>
  )
}

export function StagePage({ code }: { code: string }) {
  const [mine, setMine] = useState<View | null>(asked)
  const q = useQuery({
    queryKey: ["stage", code],
    queryFn: async () => {
      const r = await fetch(`${API_BASE}/venue/${code}/stage`, {
        signal: AbortSignal.timeout(6000),
      })
      if (!r.ok) throw new Error(String(r.status))
      return (await r.json()) as Room
    },
    /* a missed beat is asked again at once and the last numbers stay up; only a closed screen waits */
    refetchInterval: (x) => (x.state.error?.message === "404" ? 30_000 : 2_000),
    refetchIntervalInBackground: true,
    placeholderData: keepPreviousData,
    retry: false,
  })
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if (e.key === "1") setMine("booth")
      else if (e.key === "2") setMine("show")
      else if (e.key === "0") setMine(null)
    }
    window.addEventListener("keydown", on)
    return () => window.removeEventListener("keydown", on)
  }, [])
  const d = q.data
  if (!d)
    return (
      <TirosSurface wide>
        <Backdrop />
        <div className="stg stg-empty">
          {q.error?.message === "404" ? "这个群没有打开大屏" : "正在打开"}
        </div>
      </TirosSurface>
    )
  const view = mine ?? (d.phase === "booth" ? "booth" : "show")
  const link = `${window.location.origin}/join/${d.code}`
  return (
    <TirosSurface wide>
      <Backdrop />
      {view === "booth" ? (
        <div className="stg">
          <section className="stg-l">
            <h1>{d.name}</h1>
            <div className="stg-qr">
              <QrSvg text={link} size={300} />
            </div>
            <p className="stg-how">扫码进来，先跟自己的 Tiro 说两句</p>
          </section>
          <section className="stg-r">
            <p className="stg-n">
              <b>{d.count}</b> 个人在里面
            </p>
            {d.met ? (
              <p className="stg-n small">
                <b>{d.met}</b> 次，两边都点了头
              </p>
            ) : null}
            {d.pairs.length ? (
              <Meeting pairs={d.pairs} />
            ) : (
              <p className="stg-idle">想找谁，跟自己的 Tiro 说一句</p>
            )}
            <p className="stg-names">{d.names.join("　")}</p>
          </section>
        </div>
      ) : (
        <div className="stg stg-show">
          <header>
            <h1>{d.name}</h1>
            <div className="stg-mini">
              <QrSvg text={link} size={96} />
            </div>
          </header>
          <div className="stg-nums">
            <p>
              <b>{d.count}</b>个人来过
            </p>
            <p>
              <b>{d.met}</b>次，两边都点了头
            </p>
            {d.asks === false ? null : (
              <p>
                <b>{d.hearts}</b>对，都想散场后继续联系
              </p>
            )}
          </div>
          {d.pairs.length ? <Meeting pairs={d.pairs} /> : null}
        </div>
      )}
      <Host
        code={code}
        view={d.phase}
        closes={d.closes}
        asks={d.asks !== false}
      />
    </TirosSurface>
  )
}
