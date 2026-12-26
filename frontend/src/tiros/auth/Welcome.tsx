/* The first screen a signed-out visitor sees: the night sky, their Tiro, one sentence, one button. */
import { Link } from "@tanstack/react-router"
import { TirosSurface } from "../core/surface"
import { LegalLinks } from "./AuthPages"
import { GoogleOneTap } from "./google"
import { Night } from "./Night"
import { Wordmark } from "./Wordmark"

/* One Tap errors have no place on this page; the sign-in page shows them */
const quiet = () => {}

export function WelcomePage() {
  return (
    <TirosSurface>
      <GoogleOneTap onError={quiet} />
      <section className="login wool" aria-label="欢迎来到 Tiros">
        <Night>
          <h1 className="wo-name">
            <Wordmark />
          </h1>
          <p className="wo-line">不好开口的，让 Tiro 先去问一声</p>
          <p className="wo-desc">
            <span>你跟自己的 Tiro 说一句，</span>
            <span>它去问对方的 Tiro，两个人都点头就定下。</span>
          </p>
        </Night>
        <div className="wo-act">
          <Link to="/signup" className="wo-go press">
            注册
          </Link>
          <Link to="/login" className="wo-in">
            已有账号，登录
          </Link>
          <p className="wo-legal">
            注册时需阅读并同意 <LegalLinks />
          </p>
        </div>
      </section>
    </TirosSurface>
  )
}
