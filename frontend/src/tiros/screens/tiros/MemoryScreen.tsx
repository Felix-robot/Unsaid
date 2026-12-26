/* 记忆 (confirmed memories by kind, then 待确认: the agent's proposals), 人设 (the agent's communication style,
   one private text of at most 600 characters, shown line by line as V9 does) and their full-text editor. */
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { Fragment, type ReactNode } from "react"
import {
  AgentService,
  type MemoryItemPublic,
  type MemoryProposalPublic,
} from "@/client"
import { orgCall } from "../../api/org"
import { Circle, ErrorBlank, Loading, NavBar } from "../../core/kit"
import {
  type MenuItem,
  openAlert,
  openMenu,
  openPrompt,
  toast,
} from "../../core/layers"
import { fmtDate } from "../../core/util"
import { agentErrorText, ak, memText, useMemories, useProposals } from "./data"
import { useAgentIdentity } from "./look"

function download(name: string, text: string) {
  const url = URL.createObjectURL(
    new Blob([text], { type: "text/markdown;charset=utf-8" }),
  )
  const a = document.createElement("a")
  a.href = url
  a.download = name
  a.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
}

const KINDS: [string, string][] = [
  ["SEMANTIC", "关于我"],
  ["EPISODIC", "经历"],
  ["RELATIONSHIP", "关系"],
]
const PENDING = "待确认"
const ASIDE = ["memories-aside"]

function memoryMarkdown(
  mems: MemoryItemPublic[],
  pending: MemoryProposalPublic[],
) {
  const out: string[] = []
  for (const [k, title] of KINDS) {
    const rows = mems.filter(
      (m) =>
        m.memory_type === k ||
        (k === "SEMANTIC" && !KINDS.some(([x]) => x === m.memory_type)),
    )
    if (!rows.length && k !== "SEMANTIC") continue
    out.push(
      `${out.length ? "\n## " : "# "}${title}`,
      ...rows.map((m) => `- ${memText(m.content)}`),
    )
  }
  if (pending.length)
    out.push(
      `\n## ${PENDING}`,
      ...pending.map((p) => `- ${memText(p.content)}`),
    )
  return `${out.join("\n")}\n`
}

function Rows({ children, empty }: { children: ReactNode[]; empty?: boolean }) {
  if (empty || !children.length)
    return (
      <div className="row">
        <span className="tx">
          <b className="dim">暂无</b>
        </span>
      </div>
    )
  return <>{children}</>
}

export function MemoryScreen() {
  const qc = useQueryClient()
  const agent = useAgentIdentity()
  const mems = useMemories()
  const pend = useProposals("PENDING")
  const aside = new Set(
    useQuery({
      queryKey: ASIDE,
      queryFn: () => orgCall<string[]>("/agent/memories/aside"),
      retry: 1,
    }).data ?? [],
  )
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ak.memories })
    void qc.invalidateQueries({ queryKey: ak.proposals })
  }

  const add = async () => {
    const v = await openPrompt({
      title: "添加一条记忆",
      multiline: true,
      max: 300,
      placeholder: "如 更喜欢线下面对面讨论",
      hint: `${agent.name} 找人和回复时会参考`,
      ok: "添加",
      validate: (s) => (s ? null : "写点什么再添加"),
    })
    if (!v) return
    try {
      const p = (
        await AgentService.createMemoryProposal({
          body: {
            memory_type: "SEMANTIC",
            content: { text: v },
            source_type: "USER",
          },
          throwOnError: true,
        })
      ).data
      await AgentService.approveMemoryProposal({
        path: { proposal_id: p.id },
        throwOnError: true,
      })
      toast("已添加", "check")
    } catch (e) {
      toast(agentErrorText(e))
    } finally {
      refresh()
    }
  }
  const more = (el: HTMLElement) =>
    openMenu(
      el,
      [
        { icon: "plus", label: "添加一条", onClick: () => void add() },
        {
          icon: "download",
          label: "导出 .md",
          onClick: () =>
            download(
              "记忆.md",
              memoryMarkdown(mems.data ?? [], pend.data ?? []),
            ),
        },
      ],
      { label: "记忆的更多操作" },
    )

  const itemMenu = (el: HTMLElement, m: MemoryItemPublic) => {
    const text = memText(m.content)
    const off = aside.has(m.id)
    const items: MenuItem[] = [
      {
        icon: off ? "check" : "clock",
        label: off ? "接着用" : "这次先不用",
        onClick: async () => {
          try {
            await orgCall(`/agent/memories/${m.id}:aside?on=${!off}`, {
              method: "POST",
            })
            toast(off ? "接着用了" : "先不用，明天自动恢复", "check")
          } catch (e) {
            toast(agentErrorText(e))
          } finally {
            void qc.invalidateQueries({ queryKey: ASIDE })
          }
        },
      },
      {
        icon: "edit",
        label: "编辑",
        onClick: async () => {
          const v = await openPrompt({
            title: "编辑记忆",
            value: text,
            multiline: true,
            max: 300,
            hint: "改好的内容先放进「待确认」，确认后替换这一条",
            validate: (s) => (s ? null : "内容不能为空"),
          })
          if (!v || v === text) return
          try {
            await AgentService.correctMemory({
              path: { memory_id: m.id },
              body: { content: { text: v } },
              throwOnError: true,
            })
            toast("已放进待确认")
          } catch (e) {
            toast(agentErrorText(e))
          } finally {
            refresh()
          }
        },
      },
      {
        icon: "info",
        label: "为什么记得",
        onClick: async () => {
          try {
            const x = (
              await AgentService.getMemoryExplanation({
                path: { memory_id: m.id },
                throwOnError: true,
              })
            ).data
            openAlert(
              "为什么记得",
              `${x.why_remembered}\n记住于 ${fmtDate(x.valid_from ?? m.created_at)}`,
              [{ label: "好" }],
            )
          } catch (e) {
            toast(agentErrorText(e))
          }
        },
      },
      "sep",
      {
        icon: "trash",
        label: "删除",
        danger: true,
        onClick: () =>
          openAlert("删除这条记忆？", text, [
            { label: "取消" },
            {
              label: "删除",
              style: "danger",
              onClick: async () => {
                try {
                  await AgentService.revokeMemory({
                    path: { memory_id: m.id },
                    throwOnError: true,
                  })
                  toast("已删除")
                } catch (e) {
                  toast(agentErrorText(e))
                } finally {
                  refresh()
                }
              },
            },
          ]),
      },
    ]
    openMenu(el, items, { label: "这条记忆的操作" })
  }
  const pendMenu = (el: HTMLElement, p: MemoryProposalPublic) => {
    /* optimistic: the guess leaves the 待确认 list at once and comes back if the server says no */
    const decide = async (ok: boolean) => {
      const key = [...ak.proposals, "PENDING"]
      const before = qc.getQueryData<MemoryProposalPublic[]>(key)
      void qc.cancelQueries({ queryKey: key })
      if (before)
        qc.setQueryData(
          key,
          before.filter((x) => x.id !== p.id),
        )
      try {
        if (ok)
          await AgentService.approveMemoryProposal({
            path: { proposal_id: p.id },
            throwOnError: true,
          })
        else
          await AgentService.rejectMemoryProposal({
            path: { proposal_id: p.id },
            throwOnError: true,
          })
        toast(ok ? "已记住" : "已忽略", ok ? "check" : undefined)
      } catch (e) {
        if (before) qc.setQueryData(key, before)
        toast(agentErrorText(e))
      } finally {
        refresh()
      }
    }
    openMenu(
      el,
      [
        { icon: "check", label: "确认属实", onClick: () => void decide(true) },
        {
          icon: "close",
          label: "不对，忽略",
          danger: true,
          onClick: () => void decide(false),
        },
      ],
      { label: "这条猜测的操作" },
    )
  }

  let body: ReactNode
  if (mems.isPending || pend.isPending) body = <Loading />
  else if (mems.isError || pend.isError)
    body = <ErrorBlank error={mems.error ?? pend.error} retry={refresh} />
  else {
    const list = mems.data ?? []
    const known = new Set(KINDS.map(([k]) => k))
    body = (
      <>
        {KINDS.map(([k, title]) => {
          const rows = list.filter(
            (m) =>
              m.memory_type === k ||
              (k === "SEMANTIC" && !known.has(m.memory_type)),
          )
          if (!rows.length && k !== "SEMANTIC") return null
          return (
            <Fragment key={k}>
              <div className="cap">{title}</div>
              <div className="glist mem">
                <Rows>
                  {rows.map((m) => (
                    <button
                      type="button"
                      key={m.id}
                      className="row press"
                      onClick={(e) => itemMenu(e.currentTarget, m)}
                    >
                      <span className="tx">
                        <b className={aside.has(m.id) ? "dim" : undefined}>
                          {memText(m.content)}
                        </b>
                        {aside.has(m.id) ? <span>这次先不用</span> : null}
                      </span>
                    </button>
                  ))}
                </Rows>
              </div>
            </Fragment>
          )
        })}
        <div className="cap">
          {PENDING}
          <span className="cap-note">{agent.name} 的猜测，确认后才会使用</span>
        </div>
        <div className="glist mem pending">
          <Rows>
            {(pend.data ?? []).map((p) => (
              <button
                type="button"
                key={p.id}
                className="row press"
                onClick={(e) => pendMenu(e.currentTarget, p)}
              >
                <span className="tx">
                  <b>{memText(p.content)}</b>
                </span>
              </button>
            ))}
          </Rows>
        </div>
        <p className="foot">
          {agent.name} 记这些，是为了下次跟你聊天用得上。随时可以改、可以删。
        </p>
      </>
    )
  }
  return (
    <>
      <NavBar
        t="记忆"
        right={<Circle icon="more" label="更多" menu onClick={more} />}
      />
      <div className="scroll">{body}</div>
    </>
  )
}
