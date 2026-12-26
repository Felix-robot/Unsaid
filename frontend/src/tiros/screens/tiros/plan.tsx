/* What Tiro would ask someone, before it does (waits "plan", "ok", "unsure", "clash"; backend app/bump/sky.py).
   Nothing leaves without 去问. A piece Tiro thought of itself is marked and can be taken out. */
import { useQueryClient } from "@tanstack/react-query"
import { useState } from "react"
import { bk } from "../../api/bumps"
import { goNow, holdBack, planFrom } from "../../api/sky"
import { type BumpDraftCard, useBusy } from "./bump"
import { ak } from "./data"

export interface PlanCard extends BumpDraftCard {
  waits?: "ok" | "unsure" | "clash" | "plan" | null
  by?: ("me" | "tiro")[] | null
  clash?: string | null
  lacks?: "act" | null
  /** they will read who asks */
  named?: boolean | null
  /** the whole request, as it leaves: shown in full, can be rewritten */
  open?: string | null
  /** something small to offer in return; left out unless its owner adds it */
  give?: string | null
  /** true: asked without the name */
  hide?: boolean | null
}

/** Tiro thinks this one has to be asked of the person themselves; nothing happens unless it is tapped */
export function OfferAsk({
  id,
  name,
  sid,
}: {
  id: string
  name: string
  sid: string | null
}) {
  const qc = useQueryClient()
  const [busy, run] = useBusy()
  return (
    <button
      type="button"
      className="offer press"
      disabled={busy}
      onClick={() =>
        void run(async () => {
          await planFrom(id)
          await Promise.all([
            qc.invalidateQueries({ queryKey: bk.all }),
            sid
              ? qc.invalidateQueries({ queryKey: ak.messages(sid) })
              : Promise.resolve(),
          ])
        })
      }
    >
      {busy ? "正在整理…" : `要不要我去问问${name}？`}
    </button>
  )
}

/** 「别说」 is an instruction, not something that stays behind */
const HUSH = /^(这个|这句)?先?(别|不要|不用).{0,4}(说|讲|提)(出去)?(我)?$/

export function PlanDraft({
  id,
  card,
  sid,
}: {
  id: string
  card: PlanCard
  sid: string | null
}) {
  const qc = useQueryClient()
  const [cut, setCut] = useState<number[]>([])
  const [edit, setEdit] = useState(false)
  const [words, setWords] = useState(card.open ?? "")
  const [give, setGive] = useState(false)
  const [busy, run] = useBusy()
  if (card.status === "cancelled") return <p className="bp-past">先没去问</p>
  if (card.status !== "draft") return null
  const lines = card.take
    .map((x, i) => ({ ...x, i }))
    .filter((x) => (x.kind !== "want" && x.kind !== "yes") || !!card.by)
  if (card.lacks)
    return <p className="bp-past">想约{card.name}做什么？说一句就行</p>
  const go = (f: () => Promise<unknown>) =>
    void run(async () => {
      await f()
      await Promise.all([
        qc.invalidateQueries({ queryKey: bk.all }),
        qc.invalidateQueries({ queryKey: bk.active }),
        sid
          ? qc.invalidateQueries({ queryKey: ak.messages(sid) })
          : Promise.resolve(),
      ])
    })
  const signed = card.mode === "peace" || card.known === false
  const keep = card.keep
    .filter((k) => !HUSH.test(k.text))
    .slice(0, 2)
    .map((k) => `「${k.text}」`)
  const said = lines
    .filter((x) => !cut.includes(x.i))
    .map((x) => x.text.replace(/[。.]$/, ""))
    .join("，")
  const small = [
    card.bump_id
      ? ""
      : card.open
        ? card.hide
          ? "先不说是你"
          : "会说是你"
        : card.named
          ? "会写你的名字"
          : signed
            ? "会说是你"
            : "先不说是你",
    keep.length ? `${keep.join("")}留在你这儿` : "",
  ].filter(Boolean)
  const own = lines.filter((x) => card.by?.[x.i] === "tiro")
  return (
    <section className="pa-quiz bp" aria-label={`去问${card.name}之前看一眼`}>
      <p className="plan-t">
        我去{card.bump_id ? "回" : "跟"}
        {card.name}
        {card.open && !card.bump_id ? "的 Tiro " : ""}
        {card.bump_id ? "" : "说"}：「
        {(card.open ? words.trim().replace(/[。.]$/, "") || card.open : said) ||
          (card.mode === "peace" ? "想和好" : "可以")}
        。」
      </p>
      {small.length ? <p className="qz-use">{small.join(" · ")}</p> : null}
      {card.open && !card.bump_id ? (
        <p className="qz-use">怎么跟{card.name}开口，由 TA 的 Tiro 来定。</p>
      ) : null}
      {card.open && card.give ? (
        <button
          type="button"
          className="plan-l"
          aria-pressed={give}
          onClick={() => setGive((v) => !v)}
        >
          <span>{card.give}</span>
          <small>{give ? "不带了" : "带上这句"}</small>
        </button>
      ) : null}
      {edit && card.open ? (
        <textarea
          className="qz-in"
          aria-label="改要问的话"
          maxLength={200}
          rows={2}
          value={words}
          onChange={(e) => setWords(e.target.value)}
        />
      ) : edit ? (
        <>
          {own.map((x) => (
            <button
              type="button"
              className="plan-l"
              key={x.i}
              aria-pressed={!cut.includes(x.i)}
              onClick={() =>
                setCut((l) =>
                  l.includes(x.i) ? l.filter((v) => v !== x.i) : [...l, x.i],
                )
              }
            >
              <span>{x.text}</span>
              <small>{cut.includes(x.i) ? "加回来" : "去掉"}</small>
            </button>
          ))}
          <p className="qz-use">
            {own.length ? "这是我加的。" : ""}想改别的，直接跟我说。
          </p>
        </>
      ) : null}
      <div className="row2">
        <button
          type="button"
          className="btn primary sm press"
          disabled={busy}
          onClick={() =>
            go(() =>
              goNow(
                id,
                card.open ? { open: words.trim(), give } : { drop: cut },
              ),
            )
          }
        >
          {card.bump_id ? "回过去" : "去问"}
        </button>
        {edit ? (
          <button
            type="button"
            className="btn line sm press"
            disabled={busy}
            onClick={() => go(() => holdBack(id))}
          >
            先不问
          </button>
        ) : (
          <button
            type="button"
            className="btn line sm press"
            onClick={() => setEdit(true)}
          >
            改一下
          </button>
        )}
      </div>
    </section>
  )
}
