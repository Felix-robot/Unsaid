/* The drawer behind the top-left button of both world views: who I am (opens 编辑资料), then one row per place.
   Each of them has its only entry here; 我的 Tiro is the button on the right of one's own planet. */
import { useEffect, useLayoutEffect, useRef } from "react"
import { useMe, useMyProfile } from "../../api/me"
import { Av, Circle, NRow } from "../../core/kit"
import { closeLayer, openLayer, registerLayerCtl } from "../../core/layers"
import { clamp01, reduce, SPRING, spring } from "../../core/motion"
import { type Nav, type Route, useNav } from "../../core/nav"
import "./people.css"

function Drawer({ nav }: { nav: Nav }) {
  const me = useMe()
  const headline = useMyProfile().data?.headline?.trim()
  const box = useRef<HTMLElement>(null)
  const scrim = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = box.current
    const s = scrim.current
    if (!el || !s) return
    const sp = spring(0, SPRING.drawer, (v) => {
      el.style.transform = `translateX(${(Math.min(v, 1) - 1) * 102}%)`
      s.style.opacity = String(clamp01(v))
    })
    sp.set(1, reduce())
    registerLayerCtl({
      close: () =>
        new Promise<void>((res) => {
          sp.stop()
          const o: KeyframeAnimationOptions = {
            duration: 200,
            easing: "cubic-bezier(.32,.72,0,1)",
            fill: "forwards",
          }
          s.animate({ opacity: 0 }, o)
          el.animate({ transform: "translateX(-102%)" }, o).finished.then(
            () => res(),
            () => res(),
          )
        }),
      stop: () => sp.stop(),
    })
    return () => sp.stop()
  }, [])
  useEffect(() => box.current?.focus({ preventScroll: true }), [])
  const go = (r: Route) => () => {
    void closeLayer().then(() => nav.push(r, { fade: true }))
  }
  return (
    <>
      <div
        className="scrim"
        ref={scrim}
        aria-hidden="true"
        onClick={() => void closeLayer()}
      />
      <aside
        className="drawer"
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-label="菜单"
        tabIndex={-1}
      >
        <button
          type="button"
          className="mine-who press"
          aria-label={`${me.name}，编辑资料`}
          onClick={go({ n: "editme" })}
        >
          <Av name={me.name} src={me.avatarUrl} cls="lg" self />
          <span className="mine-id">
            <b>{me.name}</b>
            <span className={`mine-hl${headline ? "" : " ph"}`}>
              {headline || "写一句话，让别人认得出你"}
            </span>
          </span>
        </button>
        <div className="glist set icons">
          <NRow icon="qr" t="我的二维码" onClick={go({ n: "qr" })} />
          <NRow icon="users" t="认识的人" onClick={go({ n: "follows" })} />
          <NRow icon="calendar" t="日历" onClick={go({ n: "calendar" })} />
          <NRow icon="history" t="对话记录" onClick={go({ n: "records" })} />
          <NRow icon="gear" t="设置" onClick={go({ n: "settings" })} />
          <NRow icon="help" t="帮助" onClick={go({ n: "help" })} />
        </div>
      </aside>
    </>
  )
}

export function MenuBtn() {
  const nav = useNav()
  return (
    <Circle
      icon="menu"
      label="菜单"
      onClick={() => openLayer(<Drawer nav={nav} />, "drawer")}
    />
  )
}
