/* 帮助: one screen of questions. Tapping one opens its answer in place and closes the other, so there is no
   category or article page to go into. */
import { useState } from "react"
import { Ico } from "../../core/icons"
import { NavBar } from "../../core/kit"
import { usePublicConfig } from "./accountApi"
import { bodyText, HELP } from "./helpContent"
import "./settings.css"

export function HelpScreen() {
  const cfg = usePublicConfig().data ?? null
  const [open, setOpen] = useState<string | null>(HELP[0][0])
  return (
    <>
      <NavBar t="帮助" />
      <div className="scroll set-scroll">
        <div className="glist set qa">
          {HELP.map(([id, q, a]) => {
            const on = open === id
            return (
              <div key={id} className={`qa-i${on ? " on" : ""}`}>
                <button
                  type="button"
                  className="row press"
                  aria-expanded={on}
                  onClick={() => setOpen(on ? null : id)}
                >
                  <span className="tx">
                    <b>{q}</b>
                  </span>
                  <Ico n="chev" c="chev" />
                </button>
                {on
                  ? bodyText(a, cfg)
                      .split("\n")
                      .map((p) => <p key={p}>{p}</p>)
                  : null}
              </div>
            )
          })}
        </div>
      </div>
    </>
  )
}
