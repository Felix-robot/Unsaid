/* Tiro's follow-up questions (画像追问, backend app/persona/quiz.py): after the first card, Tiro posts one message
   with single/multiple-choice questions and short fill-ins for what the profile still lacks. Tapping answers and
   保存 writes them to the profile at once. Styles: .pa-quiz / .qz-* in tiros-agent.css. */
import { useQueryClient } from "@tanstack/react-query"
import { useEffect, useRef, useState } from "react"
import { authFetch } from "../../api/base"
import { qk } from "../../api/me"
import { Ico } from "../../core/icons"
import { toast } from "../../core/layers"
import { ak } from "./data"

interface Q {
  id: string
  kind: "one" | "many" | "fill"
  title: string
  options: string[]
  other: boolean
  required: boolean
  placeholder?: string
}
export interface QuizCard {
  type: "profile_quiz"
  questions: Q[]
  answered?: boolean
  summary?: string[]
}
type A = { pick: string[]; text: string }

const done = (q: Q, a: A | undefined) =>
  !q.required || !!a?.pick.length || !!a?.text.trim()

export function ProfileQuiz({
  id,
  card,
  sid,
}: {
  id: string
  card: QuizCard
  sid: string | null
}) {
  const qc = useQueryClient()
  const [ans, setAns] = useState<Record<string, A>>({})
  const [busy, setBusy] = useState(false)
  const [saved, setSaved] = useState<string[] | null>(null)
  const summary = saved ?? (card.answered ? (card.summary ?? []) : null)
  if (summary)
    return (
      <div className="pa-quiz done">
        <p className="qz-done">
          <Ico n="check" /> 已记到你的名片里
        </p>
        {summary.length ? (
          <ul className="qz-sum">
            {summary.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        ) : null}
      </div>
    )

  const set = (qid: string, f: (a: A) => A) =>
    setAns((m) => ({ ...m, [qid]: f(m[qid] ?? { pick: [], text: "" }) }))
  const tap = (q: Q, o: string) =>
    set(q.id, (a) => {
      if (q.kind === "one")
        return { pick: a.pick[0] === o ? [] : [o], text: "" }
      const on = a.pick.includes(o)
      return {
        ...a,
        pick: on ? a.pick.filter((x) => x !== o) : [...a.pick, o],
      }
    })
  const left = card.questions.filter((q) => !done(q, ans[q.id])).length
  const save = async () => {
    if (busy || left) return
    setBusy(true)
    try {
      const res = await authFetch(`/agent/profile-quiz/${id}:answer`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answers: ans }),
      })
      const body = (await res.json().catch(() => ({}))) as {
        detail?: unknown
        content_json?: { summary?: string[] }
      }
      if (!res.ok) {
        toast(
          typeof body.detail === "string"
            ? body.detail
            : "没有保存上，再试一次",
        )
        return
      }
      setSaved(body.content_json?.summary ?? [])
      toast("已记到你的名片里", "check")
      for (const queryKey of [qk.myProfile, ["tiros", "people"], ["person"]])
        void qc.invalidateQueries({ queryKey })
      if (sid) void qc.invalidateQueries({ queryKey: ak.messages(sid) })
    } catch {
      toast("网络不太好，没有保存上")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="pa-quiz">
      {card.questions.map((q, i) => {
        const a = ans[q.id] ?? { pick: [], text: "" }
        return (
          <fieldset className="qz-q" key={q.id}>
            <legend>
              <span className="qz-n">{i + 1}</span>
              {q.title}
            </legend>
            {q.options.length ? (
              <div className="qz-opts">
                {q.options.map((o) => (
                  <button
                    type="button"
                    key={o}
                    className={`qz-opt press${a.pick.includes(o) ? " on" : ""}`}
                    aria-pressed={a.pick.includes(o)}
                    onClick={() => tap(q, o)}
                  >
                    {o}
                  </button>
                ))}
              </div>
            ) : null}
            {q.kind === "fill" || q.other ? (
              <input
                className="qz-in"
                maxLength={q.kind === "fill" ? 60 : 20}
                value={a.text}
                placeholder={
                  q.placeholder ?? (q.kind === "fill" ? "" : "其他，自己填")
                }
                aria-label={`${q.title} 填写`}
                onChange={(e) => {
                  const text = e.target.value
                  set(q.id, (x) => ({
                    pick: q.kind === "one" && text ? [] : x.pick,
                    text,
                  }))
                }}
              />
            ) : null}
          </fieldset>
        )
      })}
      <p className="qz-use">
        保存后写进你的名片，用来帮你在群里和 Tiro
        找人；你所在社群的管理员整理人才库时也能看到。
        随时可以点左上角的头像那行修改，或在「设置 › 隐私」里关掉推荐。
      </p>
      <button
        type="button"
        className="btn primary sm press qz-go"
        disabled={busy || left > 0}
        onClick={() => void save()}
      >
        {busy ? "正在保存…" : left ? `还差 ${left} 题` : "保存到我的名片"}
      </button>
    </div>
  )
}

/** ask Tiro to post the questions the profile still lacks (once per question; the server decides) */
export function useQuizNudge(sid: string | null, ready: boolean) {
  const qc = useQueryClient()
  const asked = useRef<string | null>(null)
  useEffect(() => {
    if (!ready || !sid || asked.current === sid) return
    asked.current = sid
    const t = window.setTimeout(() => {
      void authFetch("/agent/profile-quiz:ensure", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: sid }),
      })
        .then((r) => (r.ok ? r.json() : null))
        .then((b: { posted?: boolean } | null) => {
          if (b?.posted)
            void qc.invalidateQueries({ queryKey: ak.messages(sid) })
        })
        .catch(() => {})
    }, 1200)
    return () => window.clearTimeout(t)
  }, [qc, sid, ready])
}
