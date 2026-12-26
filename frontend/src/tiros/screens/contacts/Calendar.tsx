/* 我 → 日历: a month, the chosen day, and what comes next. Matters both sides nodded to are here by themselves
   (tap: 私信); one's own lines are added with ＋ or by telling Tiro 「周三下午三点考试，记到日历」. */
import { useQueryClient } from "@tanstack/react-query"
import { type FormEvent, useState } from "react"
import {
  addCal,
  type CalItem,
  calKey,
  removeCal,
  useCalendar,
} from "../../api/calendar"
import { Ico } from "../../core/icons"
import { Circle, ErrorBlank, errorText, Loading, NavBar } from "../../core/kit"
import { toast } from "../../core/layers"
import { type Route, useNav } from "../../core/nav"
import "./calendar.css"
import { openMutualDm } from "./people"

const two = (n: number) => String(n).padStart(2, "0")
const iso = (d: Date) =>
  `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`
const WEEK = "一二三四五六日"
const clock = (m: number) => `${two(Math.floor(m / 60))}:${two(m % 60)}`
const dayName = (s: string, today: string) => {
  const d = new Date(`${s}T00:00:00`)
  const w = `周${WEEK[(d.getDay() + 6) % 7]}`
  return `${d.getMonth() + 1}月${d.getDate()}日 ${s === today ? "今天" : w}`
}

function Line({
  it,
  day,
  onOpen,
  onRemove,
}: {
  it: CalItem
  day?: string
  onOpen: () => void
  onRemove: () => void
}) {
  const body = (
    <>
      <span className="cal-t">{it.s == null ? "全天" : clock(it.s)}</span>
      <span className="tx">
        <b>{it.title}</b>
        {day ? <small>{day}</small> : null}
      </span>
    </>
  )
  return it.own ? (
    <div className="row cal-row">
      {body}
      <button
        type="button"
        className="cal-x press"
        aria-label={`删掉「${it.title}」`}
        onClick={onRemove}
      >
        删掉
      </button>
    </div>
  ) : (
    <button type="button" className="row cal-row press" onClick={onOpen}>
      {body}
      <span className="val">私信</span>
      <Ico n="chev" c="chev" />
    </button>
  )
}

export function CalendarScreen({ r }: { r: Route }) {
  const nav = useNav()
  const qc = useQueryClient()
  const q = useCalendar()
  const today = iso(new Date())
  const first = typeof r.p?.day === "string" ? r.p.day : today
  const [day, setDay] = useState(first)
  const [month, setMonth] = useState(first.slice(0, 7))
  const [adding, setAdding] = useState(false)
  const [title, setTitle] = useState("")
  const [time, setTime] = useState("")
  const [busy, setBusy] = useState(false)
  const items = q.data ?? []
  const [y, m] = month.split("-").map(Number)
  const lead = (new Date(y, m - 1, 1).getDay() + 6) % 7
  const days = new Date(y, m, 0).getDate()
  const has = new Map<string, boolean>()
  for (const it of items) has.set(it.date, has.get(it.date) || !it.own)
  const move = (n: number) => {
    const d = new Date(y, m - 1 + n, 1)
    setMonth(iso(d).slice(0, 7))
  }
  const pick = (d: string) => {
    setDay(d)
    setMonth(d.slice(0, 7))
  }
  const save = async (e: FormEvent) => {
    e.preventDefault()
    if (busy) return
    if (!title.trim()) return toast("写一下是什么事")
    setBusy(true)
    try {
      const [h, mi] = time.split(":").map(Number)
      await addCal(title.trim(), day, time ? h * 60 + mi : null)
      setTitle("")
      setTime("")
      setAdding(false)
      await qc.invalidateQueries({ queryKey: calKey })
    } catch (x) {
      toast(errorText(x))
    } finally {
      setBusy(false)
    }
  }
  const remove = async (it: CalItem) => {
    const old = qc.getQueryData<CalItem[]>(calKey)
    qc.setQueryData<CalItem[]>(calKey, (l) => l?.filter((x) => x.id !== it.id))
    try {
      await removeCal(it.id)
      toast("删掉了")
    } catch (x) {
      qc.setQueryData(calKey, old)
      toast(errorText(x))
    }
  }
  const open = async (it: CalItem) => {
    if (!it.peer) return
    try {
      const c = await openMutualDm(qc, it.peer.user_id)
      void nav.push({
        n: "chat",
        id: String(c.conversation_id),
        p: { kind: "dm", contactId: c.id },
      })
    } catch (x) {
      toast(errorText(x))
    }
  }
  const line = (it: CalItem, d?: string) => (
    <Line
      key={it.id}
      it={it}
      day={d}
      onOpen={() => void open(it)}
      onRemove={() => void remove(it)}
    />
  )
  const now = items.filter((x) => x.date === day)
  const next = items.filter((x) => x.date >= today && x.date !== day)
  return (
    <>
      <NavBar
        t="日历"
        right={
          <Circle
            icon="plus"
            label="加一条"
            onClick={() => setAdding((v) => !v)}
          />
        }
      />
      <div className="scroll set-scroll">
        {q.isPending ? (
          <Loading />
        ) : q.isError ? (
          <ErrorBlank error={q.error} retry={() => void q.refetch()} />
        ) : (
          <>
            <div className="cal-h">
              <button
                type="button"
                className="press"
                aria-label="上个月"
                onClick={() => move(-1)}
              >
                <Ico n="back" />
              </button>
              <b>
                {y} 年 {m} 月
              </b>
              <button
                type="button"
                className="press nx"
                aria-label="下个月"
                onClick={() => move(1)}
              >
                <Ico n="back" />
              </button>
            </div>
            <div className="cal-g">
              {[...WEEK].map((w) => (
                <small key={w}>{w}</small>
              ))}
              {Array.from({ length: days }, (_, i) => {
                const d = `${month}-${two(i + 1)}`
                const cls = `${d === day ? " on" : ""}${d === today ? " now" : ""}`
                return (
                  <button
                    key={d}
                    type="button"
                    className={`press${cls}`}
                    style={i ? undefined : { gridColumnStart: lead + 1 }}
                    aria-pressed={d === day}
                    aria-label={`${m}月${i + 1}日${has.has(d) ? "，有安排" : ""}`}
                    onClick={() => pick(d)}
                  >
                    {i + 1}
                    {has.has(d) ? (
                      <i className={has.get(d) ? "with" : ""} />
                    ) : null}
                  </button>
                )
              })}
            </div>
            <div className="cap">{dayName(day, today)}</div>
            {adding ? (
              <form className="cal-add" onSubmit={(e) => void save(e)}>
                <input
                  className="input"
                  value={title}
                  maxLength={40}
                  placeholder="什么事"
                  aria-label="什么事"
                  onChange={(e) => setTitle(e.target.value)}
                />
                <div className="cal-two">
                  <input
                    className="input"
                    type="time"
                    value={time}
                    aria-label="几点，可以不填"
                    onChange={(e) => setTime(e.target.value)}
                  />
                  <button type="submit" className="btn primary press">
                    记下
                  </button>
                </div>
              </form>
            ) : null}
            {now.length ? (
              <div className="glist">{now.map((x) => line(x))}</div>
            ) : adding ? null : (
              <p className="foot">
                这天没有安排。两边点头定下来的事会自己进来，也可以跟 Tiro
                说「周三下午三点考试，记到日历」。
              </p>
            )}
            {next.length ? (
              <>
                <div className="cap">接下来</div>
                <div className="glist">
                  {next
                    .slice(0, 20)
                    .map((x) => line(x, dayName(x.date, today)))}
                </div>
              </>
            ) : null}
            <p className="foot">日历只有你自己能看到。</p>
          </>
        )}
      </div>
    </>
  )
}
