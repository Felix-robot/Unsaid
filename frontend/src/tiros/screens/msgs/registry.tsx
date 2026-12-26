/* 人才库 (route registry, id = community id): what each member put on their card, for the group's owner and
   moderators (backend app/community/registry.py). Members who keep it private or have no card yet are listed by name
   only, so organisers know whom to remind. Export as CSV for Excel or a Feishu Bitable. Styles: .rg-* in org.css. */
import { useQuery } from "@tanstack/react-query"
import { useState } from "react"
import { authFetch } from "../../api/base"
import { orgCall } from "../../api/org"
import { ErrorBlank, errorText, Loading, NavBar, NRow } from "../../core/kit"
import { toast } from "../../core/layers"
import type { Route } from "../../core/nav"
import { useNav } from "../../core/nav"
import { personRoute } from "../tiros/person"
import "./org.css"

interface Row {
  user_id: string
  name: string
  handle: string | null
  state: "已登记" | "未公开" | "未登记"
  school: string
  headline: string
  city: string
  skills: string[]
  tags: string[]
  stage: string
  project: string
  progress: string
  role: string
  doing: string
  wants: string[]
  looking_for: string
  offers: string
  past: string[]
}
interface Registry {
  total: number
  registered: number
  private: number
  missing: number
  rows: Row[]
}

async function exportRegistry(cid: string) {
  const res = await authFetch(`/communities/${cid}/registry.csv`)
  if (!res.ok) {
    const data = await res.json().catch(() => null)
    throw { response: { status: res.status, data } }
  }
  const url = URL.createObjectURL(await res.blob())
  const a = document.createElement("a")
  a.href = url
  a.download = "人才库.csv"
  a.click()
  setTimeout(() => URL.revokeObjectURL(url), 5000)
}

const FILTERS = ["全部", "已登记", "未公开", "未登记"] as const

export function RegistryScreen({ r }: { r: Route }) {
  const cid = String(r.id ?? "")
  const nav = useNav()
  const q = useQuery({
    queryKey: ["tiros", "org", "registry", cid],
    queryFn: () => orgCall<Registry>(`/communities/${cid}/registry`),
  })
  const [busy, setBusy] = useState(false)
  const [f, setF] = useState<(typeof FILTERS)[number]>("全部")
  const [kw, setKw] = useState("")
  if (!q.data)
    return (
      <>
        <NavBar t="人才库" />
        {q.isError ? (
          <ErrorBlank error={q.error} retry={() => void q.refetch()} />
        ) : (
          <Loading />
        )}
      </>
    )
  const d = q.data
  const tiles: [string, number][] = [
    ["成员", d.total],
    ["已登记", d.registered],
    ["未公开", d.private],
    ["未登记", d.missing],
  ]
  const k = kw.trim().toLowerCase()
  const rows = d.rows.filter(
    (x) =>
      (f === "全部" || x.state === f) &&
      (!k ||
        [
          x.name,
          x.school,
          x.headline,
          x.city,
          x.project,
          x.role,
          x.doing,
          x.looking_for,
          x.offers,
          ...x.skills,
          ...x.tags,
          ...x.wants,
          ...x.past,
        ]
          .join(" ")
          .toLowerCase()
          .includes(k)),
  )
  return (
    <>
      <NavBar t="人才库" />
      <div className="scroll set-scroll" id="pg-registry">
        <div className="ts-tiles">
          {tiles.map(([t, n]) => (
            <div key={t} className="ts-tile">
              <b>{n}</b>
              <small>{t}</small>
            </div>
          ))}
        </div>
        <p className="foot">
          成员在 Tiro
          里写的名片和点选的资料。只显示本人公开、允许推荐的内容；「未公开」的人关了推荐或把主页设成了私密，「未登记」的人还没生成名片，可以在群里提醒一下。
        </p>
        <div className="glist set icons">
          <NRow
            icon="download"
            t="导出人才库"
            sub="CSV 表格，可用 Excel、WPS 打开，或导入飞书多维表格"
            onClick={async () => {
              if (busy) return
              setBusy(true)
              try {
                await exportRegistry(cid)
              } catch (e) {
                toast(errorText(e))
              } finally {
                setBusy(false)
              }
            }}
          />
        </div>
        <div className="rg-bar">
          <input
            className="rg-kw"
            value={kw}
            placeholder="搜技能、学校、项目…"
            aria-label="在人才库里搜索"
            onChange={(e) => setKw(e.target.value)}
          />
          <div className="rg-fs" role="tablist">
            {FILTERS.map((x) => (
              <button
                type="button"
                role="tab"
                aria-selected={f === x}
                key={x}
                className={`rg-f press${f === x ? " on" : ""}`}
                onClick={() => setF(x)}
              >
                {x}
              </button>
            ))}
          </div>
        </div>
        <div className="rg-list">
          {rows.length ? null : <p className="foot">没有符合条件的成员</p>}
          {rows.map((x) => (
            <button
              type="button"
              className="rg-card press"
              key={x.user_id}
              onClick={() =>
                void nav.push(
                  personRoute({
                    userId: x.user_id,
                    name: x.name,
                    handle: x.handle,
                  }),
                )
              }
            >
              <span className="rg-hd">
                <b>{x.name}</b>
                <span className={`ts-st s-${x.state}`}>{x.state}</span>
              </span>
              {x.state === "已登记" ? <Detail x={x} /> : null}
            </button>
          ))}
        </div>
      </div>
    </>
  )
}

function Detail({ x }: { x: Row }) {
  const line = (k: string, v: string) =>
    v ? (
      <span className="rg-ln" key={k}>
        <i>{k}</i>
        {v}
      </span>
    ) : null
  const stage = [x.stage, x.project, x.progress].filter(Boolean).join(" · ")
  return (
    <>
      {x.headline ? <span className="rg-head">{x.headline}</span> : null}
      {line("学校", x.school)}
      {line("城市", x.city)}
      {line("技能", x.skills.join("、"))}
      {line("标签", x.tags.join("、"))}
      {line("阶段", stage)}
      {line("角色", x.role)}
      {line("想要", x.wants.join("、"))}
      {line("在找", x.looking_for)}
      {line("能提供", x.offers)}
      {line("做过", x.past.join("；"))}
    </>
  )
}
