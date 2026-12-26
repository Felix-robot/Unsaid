/* 对话记录: the conversations with Tiro. The home page does not show the conversation, so tapping one reads it in
   full in a sheet; 接着说 makes it the current one. Rename and delete (archive) need the version (If-Match). */
import { useQueryClient } from "@tanstack/react-query"
import { type ReactNode, useState } from "react"
import { AgentService, type AgentSessionPublic } from "@/client"
import { ifMatch } from "../../api/base"
import { Ico } from "../../core/icons"
import {
  Circle,
  ErrorBlank,
  Loading,
  NavBar,
  SearchField,
} from "../../core/kit"
import {
  closeLayer,
  openAlert,
  openContext,
  openPrompt,
  openSheet,
  phonePoint,
  toast,
} from "../../core/layers"
import { useNav } from "../../core/nav"
import { DAY, fmtTime, norm, startOfDay, toMs } from "../../core/util"
import {
  agentErrorText,
  ak,
  chooseSession,
  useCurrentSession,
  useMessages,
} from "./data"
import { Md } from "./md"

/** the matching part of a title, marked (V9 hlt) */
function hl(text: string, q: string): ReactNode {
  const n = q.trim()
  if (!n) return text
  const i = text.toLowerCase().indexOf(n.toLowerCase())
  if (i < 0) return text
  return (
    <>
      {text.slice(0, i)}
      <mark>{text.slice(i, i + n.length)}</mark>
      {text.slice(i + n.length)}
    </>
  )
}

/** the last line of the server's running summary ("role: text" per line) */
function snippet(s: AgentSessionPublic) {
  const last = (s.summary ?? "").trim().split("\n").pop() ?? ""
  return (
    last.replace(/^(user|assistant|system|tool)\s*:\s*/i, "").trim() ||
    "还没有内容"
  )
}

function groupOf(at: string) {
  const d = Math.round((startOfDay(Date.now()) - startOfDay(toMs(at))) / DAY)
  return d <= 0 ? "今天" : d === 1 ? "昨天" : d < 7 ? "最近 7 天" : "更早"
}

/** one conversation, words only: cards are answered where they came up, here they read as their text */
function Transcript({ sid }: { sid: string }) {
  const q = useMessages(sid)
  if (q.isPending) return <Loading />
  if (q.isError)
    return <ErrorBlank error={q.error} retry={() => void q.refetch()} />
  const rows = q.data.pages
    .flat()
    .filter((m) => m.content.trim() && /^(user|assistant)$/.test(m.role))
    .sort((a, b) => a.seq - b.seq)
  return (
    <div className="rec-full">
      {q.hasNextPage ? (
        <button
          type="button"
          className="more-row"
          onClick={() => void q.fetchNextPage()}
        >
          更早的内容
        </button>
      ) : null}
      {rows.length ? (
        rows.map((m) =>
          m.role === "user" ? (
            <div className="me-msg" key={m.id}>
              <div className="me-text">{m.content}</div>
            </div>
          ) : (
            <div className="t-text" key={m.id}>
              <Md text={m.content} />
            </div>
          ),
        )
      ) : (
        <div className="blank">还没有内容</div>
      )}
    </div>
  )
}

export function RecordsScreen() {
  const nav = useNav()
  const qc = useQueryClient()
  const [q, setQ] = useState("")
  const { sid, q: sessions } = useCurrentSession()

  const open = (id: string | null) => {
    chooseSession(id)
    /* Tiros reopens at the end of the chosen conversation, not where the last one was left */
    nav.forget({ n: "tiros" })
    void nav.pop()
  }
  const read = (s: AgentSessionPublic) =>
    openSheet({
      title: s.title || "新对话",
      left: { label: "完成" },
      right: {
        label: "接着说",
        onClick: () => {
          void closeLayer()
          open(s.id)
        },
      },
      snaps: [0.92],
      children: <Transcript sid={s.id} />,
    })
  const menu = (el: HTMLElement, s: AgentSessionPublic) => {
    const title = s.title || "新对话"
    const rect = (el.closest(".srow") ?? el).getBoundingClientRect()
    const p = phonePoint({ clientX: rect.right - 12, clientY: rect.bottom })
    openContext(
      p.x,
      p.y,
      [
        {
          icon: "edit",
          label: "重命名",
          onClick: async () => {
            const v = await openPrompt({
              title: "重命名对话",
              value: title,
              max: 24,
              validate: (x) => (x ? null : "名称不能为空"),
            })
            if (!v || v === s.title) return
            try {
              await AgentService.renameAgentSession({
                path: { session_id: s.id },
                body: { title: v },
                headers: ifMatch(s.version),
                throwOnError: true,
              })
              toast("已重命名")
            } catch (e) {
              toast(agentErrorText(e))
            } finally {
              void qc.invalidateQueries({ queryKey: ak.sessions })
            }
          },
        },
        {
          icon: "trash",
          label: "删除对话",
          danger: true,
          onClick: () =>
            openAlert("删除这个对话？", "只删除这段对话，记忆还在。", [
              { label: "取消" },
              {
                label: "删除",
                style: "danger",
                onClick: async () => {
                  try {
                    await AgentService.archiveAgentSession({
                      path: { session_id: s.id },
                      headers: ifMatch(s.version),
                      throwOnError: true,
                    })
                    toast("已删除对话")
                  } catch (e) {
                    toast(agentErrorText(e))
                  } finally {
                    void qc.invalidateQueries({ queryKey: ak.sessions })
                  }
                },
              },
            ]),
        },
      ],
      { label: `${title} 的操作` },
    )
  }

  let list: ReactNode
  if (sessions.isPending) list = <Loading />
  else if (sessions.isError)
    list = (
      <ErrorBlank
        error={sessions.error}
        retry={() => void sessions.refetch()}
      />
    )
  else {
    const n = norm(q)
    const rows = (sessions.data ?? []).filter(
      (s) => !n || norm(`${s.title ?? ""}\n${s.summary ?? ""}`).includes(n),
    )
    if (!rows.length)
      list = <div className="blank">{n ? "没有匹配的对话" : "还没有对话"}</div>
    else {
      const groups: [string, AgentSessionPublic[]][] = []
      for (const s of rows) {
        const k = groupOf(s.last_active_at)
        const g = groups.find((x) => x[0] === k)
        if (g) g[1].push(s)
        else groups.push([k, [s]])
      }
      list = groups.map(([k, items]) => (
        <div key={k}>
          <div className="sec-title">
            <span>{k}</span>
          </div>
          <div className="srows">
            {items.map((s) => {
              const on = s.id === sid
              const title = s.title || "新对话"
              return (
                <div className={`srow ${on ? "on" : ""}`} key={s.id}>
                  <button
                    type="button"
                    className="srow-main"
                    aria-current={on || undefined}
                    onClick={() => read(s)}
                  >
                    <b>{hl(title, q)}</b>
                    <small>{snippet(s)}</small>
                  </button>
                  <time>{fmtTime(s.last_active_at)}</time>
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={`${title} 的更多操作`}
                    onClick={(e) => menu(e.currentTarget, s)}
                  >
                    <Ico n="more" />
                  </button>
                </div>
              )
            })}
          </div>
        </div>
      ))
    }
  }

  return (
    <>
      <NavBar
        t="对话记录"
        right={
          <Circle icon="compose" label="新对话" onClick={() => open(null)} />
        }
      />
      <div className="scroll rec-scroll">
        <SearchField value={q} onChange={setQ} placeholder="搜索对话" />
        <div id="hres">{list}</div>
      </div>
    </>
  )
}
