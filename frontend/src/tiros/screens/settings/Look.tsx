/* 外观 (V9 look): motion, and the larger chat text step. The colours are the night's, on every page.
   Everything here is stored on this device only (core/prefs.ts). */
import { NavBar, TRow } from "../../core/kit"
import { setPrefs, usePrefs } from "../../core/prefs"
import "./settings.css"

export function LookScreen() {
  const p = usePrefs()
  const sysReduce = window.matchMedia(
    "(prefers-reduced-motion: reduce)",
  ).matches
  return (
    <>
      <NavBar t="外观" />
      <div className="scroll set-scroll">
        <div className="glist set">
          <TRow
            t="动态效果"
            sub={
              sysReduce
                ? "系统已开启「减弱动态效果」，Tiros 会跟随系统"
                : undefined
            }
            on={p.motion && !sysReduce}
            disabled={sysReduce}
            onChange={(v) => setPrefs({ motion: v })}
          />
          <TRow
            t="大号聊天文字"
            on={p.textSize === 1}
            onChange={(v) => setPrefs({ textSize: v ? 1 : 0 })}
          />
        </div>
      </div>
    </>
  )
}
