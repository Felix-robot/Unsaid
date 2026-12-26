/* The signed-out pages stand on the felt planet at night: sky, two far planets, and your own Tiro on the ground.
   Pictures are the ones the world inside uses. */
import "./night.css"
import type { ReactNode } from "react"
import flower from "../assets/wool/flower_bud.webp"
import ground from "../assets/wool/horizon_closeup.webp"
import far from "../assets/wool/planet_ahe.webp"
import near from "../assets/wool/planet_mom.webp"
import friend from "../assets/wool/tiro_mom.webp"
import tiro from "../assets/wool/tiro_own.webp"

export function Night({
  children,
  small,
}: {
  children: ReactNode
  small?: boolean
}) {
  return (
    <div className={`wo-sky${small ? " small" : ""}`}>
      <div className="wo-stars" aria-hidden="true" />
      <span className="wo-near" aria-hidden="true">
        <img src={near} alt="" />
        <img className="wo-friend" src={friend} alt="" />
      </span>
      <img className="wo-far" src={far} alt="" />
      <div className="wo-text">{children}</div>
      <div className="wo-land" aria-hidden="true">
        <img className="wo-flower" src={flower} alt="" />
        <span className="wo-shade" />
        <img className="wo-tiro" src={tiro} alt="" />
        <img className="wo-ground" src={ground} alt="" />
      </div>
    </div>
  )
}
