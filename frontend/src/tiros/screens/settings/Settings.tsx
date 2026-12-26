/* 设置: one row per page, all on one screen; 管理后台 for superusers. */
import { isIOSWeChat } from "@/lib/platform"
import { version } from "../../../../package.json"
import { useMe } from "../../api/me"
import { Blank, NavBar, NRow } from "../../core/kit"
import { useNav } from "../../core/nav"

import { useReplayGuide } from "../tiros/guide"
import "./settings.css"

/** the version shown in settings and 关于: package version plus the build's file hash (`开发版` when served by vite) */
export function appVersion() {
  const s = document.querySelector<HTMLScriptElement>(
    'script[type="module"][src*="/assets/"]',
  )
  const m = s?.src.match(/-([A-Za-z0-9_-]{6,})\.js$/)
  return { version, build: m ? m[1].slice(0, 8) : null }
}

export function SettingsScreen() {
  const me = useMe()
  const nav = useNav()
  const replay = useReplayGuide()
  const go = (n: string) => () => void nav.push({ n })
  return (
    <>
      <NavBar t="设置" />
      <div className="scroll set-scroll">
        <div className="glist set">
          <NRow icon="at" t="账号与安全" onClick={go("account")} />
          <NRow icon="lock" t="隐私" onClick={go("privacy")} />
          <NRow icon="bell" t="通知" onClick={go("notif")} />
          <NRow icon="palette" t="外观" onClick={go("look")} />
          <NRow icon="storage" t="存储" onClick={go("storage")} />
          <NRow icon="compass" t="重新看一遍引导" onClick={replay} />
          <NRow
            icon="info"
            t="关于 Tiros"
            val={appVersion().version}
            onClick={go("about")}
          />
          {me.isAdmin ? (
            <NRow icon="shield" t="管理后台" onClick={go("admin")} />
          ) : null}
        </div>
      </div>
    </>
  )
}

/** 管理后台: the admin pages are a separate site section (/admin) */
export function AdminScreen() {
  const me = useMe()
  return (
    <>
      <NavBar t="管理后台" />
      <div className="scroll set-scroll">
        {me.ready && !me.isAdmin ? (
          <Blank title="只有管理员可以使用">管理后台只对管理员账号开放。</Blank>
        ) : (
          <>
            <div className="glist set">
              <NRow
                icon="shield"
                t="打开管理后台"
                sub="用户、内容和举报的管理页面"
                onClick={() =>
                  /* iOS WeChat: no history entry (its toolbar would appear for good) */
                  isIOSWeChat
                    ? window.location.replace("/admin")
                    : window.location.assign("/admin")
                }
              />
            </div>
            <p className="foot">
              管理后台是单独的页面，用浏览器的返回键回到这里。
            </p>
          </>
        )}
      </div>
    </>
  )
}
