/* The small question every few days (backend app/bump/daily.py). Kept to oneself unless the second tap says
   otherwise; the answer is a normal memory, and who sees it can be changed here later. */
import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { authFetch } from "../../api/base"
import { toast } from "../../core/layers"
import { ak } from "./data"

export interface DailyCard {
  type: "daily_ask"
  qid: string
  options: string[]
  text?: string
  pick?: string
  share?: boolean
  passed?: boolean
}

export function DailyAsk({
  id,
  card,
  sid,
}: {
  id: string
  card: DailyCard
  sid: string | null
}) {
  const qc = useQueryClient()
  /* what I just tapped, until the messages are read again */
  const [mine, setNow] = useState<DailyCard | null>(null)
  const now = mine ?? card
  const [pick, setPick] = useState("")
  const [own, setOwn] = useState("")
  const said = own.trim() || pick
  const save = (text: string, share: boolean) => {
    const before = mine
    setNow({
      ...now,
      text: text || undefined,
      pick: text,
      share,
      passed: !text,
    })
    void authFetch(`/bumps/daily/${id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, share }),
    })
      .then(async (r) => {
        if (!r.ok) throw new Error()
        setNow((await r.json()) as DailyCard)
        if (sid) void qc.invalidateQueries({ queryKey: ak.messages(sid) })
      })
      .catch(() => {
        setNow(before)
        toast("没有保存上，再试一次")
      })
  }
  if (now.passed) return <p className="bp-past">这题跳过了</p>
  if (now.text)
    return (
      <p className="bp-past">
        记下了：{now.text}。{now.share ? "认识的人能看到" : "只有你能看到"}
        <button
          type="button"
          className="bp-swap press"
          onClick={() => save(now.pick ?? "", !now.share)}
        >
          {now.share ? "改成只给自己看" : "让认识的人看到"}
        </button>
      </p>
    )
  return (
    <div className="pa-quiz bp">
      <div className="qz-opts">
        {now.options.map((o) => (
          <button
            type="button"
            key={o}
            className={`qz-opt press${pick === o && !own.trim() ? " on" : ""}`}
            aria-pressed={pick === o && !own.trim()}
            onClick={() => {
              setOwn("")
              setPick(pick === o ? "" : o)
            }}
          >
            {o}
          </button>
        ))}
      </div>
      <input
        className="qz-in"
        maxLength={16}
        value={own}
        placeholder="或者自己填"
        aria-label="自己填"
        onChange={(e) => setOwn(e.target.value)}
      />
      <p className="qz-use">
        {said
          ? "让认识的人看到，他们的 Tiro 就能拿这个来约你。"
          : "默认只留在你这儿。"}
      </p>
      <div className="row2">
        <button
          type="button"
          className="btn line sm press"
          onClick={() => save(said, false)}
        >
          {said ? "只留给自己" : "跳过"}
        </button>
        <button
          type="button"
          className="btn primary sm press"
          disabled={!said}
          onClick={() => save(said, true)}
        >
          认识的人能看到
        </button>
      </div>
    </div>
  )
}
