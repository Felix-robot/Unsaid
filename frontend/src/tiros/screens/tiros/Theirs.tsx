/* A word with someone else's Tiro, from their planet. It knows what is on their page and nothing more (backend
   app/bump/theirs.py). Kept on this phone for the visit; the person does not get it. */
import { useLayoutEffect, useRef, useState } from "react"
import { type Turn, theirTiro } from "../../api/sky"
import { Composer, NavBar } from "../../core/kit"
import { toast } from "../../core/layers"
import type { Route } from "../../core/nav"
import { useRise } from "../../core/rise"
import { errText } from "../contacts/people"
import { feltTiro } from "../world/skin"
import { Thinking } from "./feed"

const kept = new Map<string, Turn[]>()

export function TheirTiroScreen({ r }: { r: Route }) {
  const id = String(r.id)
  const name = String((r.p as { name?: string } | undefined)?.name ?? "TA")
  const [turns, setTurns] = useState<Turn[]>(() => kept.get(id) ?? [])
  const [busy, setBusy] = useState(false)
  const scroll = useRef<HTMLDivElement>(null)
  useRise(scroll, id, true)
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new line is the reason
  useLayoutEffect(() => {
    const sc = scroll.current
    if (sc) sc.scrollTop = sc.scrollHeight
  }, [turns.length, busy])
  const put = (t: Turn[]) => {
    kept.set(id, t)
    setTurns(t)
  }
  const say = async (text: string) => {
    const next: Turn[] = [...turns, { who: "me", text: text.trim() }]
    put(next)
    setBusy(true)
    try {
      const got = await theirTiro(id, next.slice(-19))
      put([...next, { who: "tiro", text: got.say }])
    } catch (e) {
      put(turns)
      toast(errText(e))
      return false
    } finally {
      setBusy(false)
    }
  }
  return (
    <>
      <NavBar t={`${name}的 Tiro`} />
      <div className="scroll" ref={scroll}>
        <div className="feed">
          <div className="their-top">
            <img src={feltTiro(name)} alt="" />
          </div>
          <div className="t-text">
            <p>
              我是{name}的 Tiro。想知道{name}什么？
            </p>
          </div>
          {turns.map((t, i) =>
            t.who === "me" ? (
              // biome-ignore lint/suspicious/noArrayIndexKey: lines are only ever added at the end
              <div className="me-msg" key={i}>
                <div className="me-text">{t.text}</div>
              </div>
            ) : (
              // biome-ignore lint/suspicious/noArrayIndexKey: as above
              <div className="t-text" key={i}>
                <p>{t.text}</p>
              </div>
            ),
          )}
          {busy ? <Thinking /> : null}
        </div>
      </div>
      <div className="dock">
        <Composer
          placeholder={`问问${name}的 Tiro`}
          max={400}
          disabled={busy}
          onSend={say}
        />
      </div>
    </>
  )
}
