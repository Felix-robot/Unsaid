/* 我的二维码 ({n:"qr"}): a card with my name, Tiros 号 and a QR code that opens my page (`/?profile=<handle>`);
   save it as a PNG or share the link; scanning someone else's is in 消息 › ＋. Drawing and saving come from the messages
   group (screens/msgs/qr.tsx), so both QR pages look and read the same. */
import { useMe, useMyProfile } from "../../api/me"
import { Ico } from "../../core/icons"
import { Av, Blank, Loading, NavBar } from "../../core/kit"
import { useNav } from "../../core/nav"
import { QrSvg, saveQr } from "../msgs/qr"
import { openShare } from "../msgs/share"
import { profileLink } from "./people"

export function QrScreen() {
  const me = useMe()
  const nav = useNav()
  const prof = useMyProfile()
  const handle = prof.data?.handle ?? ""
  const link = handle ? profileLink(handle) : ""
  const share = () =>
    openShare({
      kind: "profile",
      id: handle,
      title: me.name,
      sub: `@${handle}`,
      link,
    })

  return (
    <>
      <NavBar t="我的二维码" />
      <div className="scroll qr-scroll">
        {prof.isPending ? (
          <Loading />
        ) : !handle ? (
          <Blank title="还没有 Tiros 号">
            设置 Tiros 号后，别人扫你的二维码就能打开你的主页。{" "}
            <button
              type="button"
              className="link"
              onClick={() => void nav.push({ n: "editme" })}
            >
              去设置
            </button>
          </Blank>
        ) : (
          <>
            <div className="qr-page">
              <div className="qr-who">
                <Av
                  name={me.name}
                  id={me.id}
                  src={me.avatarUrl}
                  cls="lg"
                  self
                />
                <span>
                  <b>{me.name}</b>
                  <small>
                    Tiros 号 {handle}
                    {me.institution ? ` · ${me.institution}（自填）` : ""}
                  </small>
                </span>
              </div>
              <div className="qr-box">
                <QrSvg text={link} size={248} />
              </div>
              <p className="qr-hint">用 Tiros 扫一扫，打开我的主页</p>
            </div>
            <div className="qr-acts">
              <button
                type="button"
                className="btn gray"
                onClick={() => saveQr(link, `${me.name}-二维码.png`, me.name)}
              >
                <Ico n="download" />
                保存图片
              </button>
              <button type="button" className="btn primary" onClick={share}>
                <Ico n="share" />
                分享
              </button>
            </div>
          </>
        )}
      </div>
    </>
  )
}
