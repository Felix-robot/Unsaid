/* Sign-in, sign-up and password pages on the night side of the felt planet (Night.tsx).
   Accounts are email + password for this release; SMS and Apple sign-in come later. */
import "./auth.css"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { Link, useNavigate } from "@tanstack/react-router"
import {
  type FormEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useMemo,
  useState,
} from "react"
import type { EmailCodeRequest, UserRegister } from "@/client"
import { LoginService, UsersService } from "../api/authCalls"
import { usePublicConfig } from "../api/config"
import { Ico } from "../core/icons"
import { errorText } from "../core/kit"
import { closeLayer, openLayer } from "../core/layers"
import { TirosSurface } from "../core/surface"
import {
  clearGooglePending,
  GoogleButton,
  GoogleOneTap,
  type GooglePending,
  readGooglePending,
  useGoogleCredential,
} from "./google"
import { CONTACT, LEGAL_VERSION } from "./legalMeta"
import { Night } from "./Night"
import { OrgButtons, OrgReturn, useOrgSend } from "./org"
import { Wordmark } from "./Wordmark"

/* said when the button is pressed with the box empty; the row lights up too */
const TICK = "请先勾选下面这个框"

function Check({
  on,
  set,
  label,
  miss,
  children,
}: {
  on: boolean
  set: (v: boolean) => void
  label: string
  miss?: boolean
  children: ReactNode
}) {
  return (
    // biome-ignore lint/a11y/useKeyWithClickEvents lint/a11y/noStaticElementInteractions: tapping the sentence also ticks the box (the button itself is the keyboard target)
    <div
      className={`lg-agree${miss && !on ? " nudge" : ""}`}
      onClick={(e) => {
        const t = e.target as HTMLElement
        if (!t.closest("button")) set(!on)
      }}
    >
      {/* biome-ignore lint/a11y/useSemanticElements: V9 draws its own check mark */}
      <button
        type="button"
        className={`lg-check${on ? " on" : ""}`}
        role="checkbox"
        aria-checked={on}
        aria-label={label}
        onClick={() => set(!on)}
      >
        <Ico n="check" />
      </button>
      <span>{children}</span>
    </div>
  )
}

/* the texts are fetched when first opened (they are most of the sign-in pages' weight otherwise) */
const openLegal = (kind: "terms" | "privacy") =>
  void import("./legal").then(({ LegalSheet }) =>
    openLayer(<LegalSheet kind={kind} />, "sheet"),
  )

export function LegalLinks() {
  return (
    <>
      <button
        type="button"
        className="lg-link"
        onClick={() => openLegal("terms")}
      >
        用户协议
      </button>{" "}
      和{" "}
      <button
        type="button"
        className="lg-link"
        onClick={() => openLegal("privacy")}
      >
        隐私政策
      </button>
    </>
  )
}

function Agree({
  on,
  set,
  miss,
}: {
  on: boolean
  set: (v: boolean) => void
  miss: boolean
}) {
  return (
    <Check on={on} set={set} miss={miss} label="同意用户协议和隐私政策">
      我已阅读并同意 <LegalLinks />
    </Check>
  )
}

function LgField({
  children,
  bad = false,
}: {
  children: ReactNode
  bad?: boolean
}) {
  return <div className={`lg-field${bad ? " bad" : ""}`}>{children}</div>
}

function shortPasswordText(len: number, prefix = "密码") {
  return `${prefix}至少需要 8 位（当前 ${len} 位，还差 ${8 - len} 位）`
}

function PasswordField({
  value,
  set,
  placeholder,
  label,
  autoComplete,
  minHint = false,
  bad = false,
  onBlurShort,
}: {
  value: string
  set: (v: string) => void
  placeholder: string
  label: string
  autoComplete: string
  minHint?: boolean
  bad?: boolean
  onBlurShort?: (msg: string) => void
}) {
  const short = minHint && value.length > 0 && value.length < 8
  return (
    <LgField bad={bad}>
      <input
        type="password"
        autoComplete={autoComplete}
        placeholder={placeholder}
        aria-label={label}
        maxLength={128}
        value={value}
        onChange={(e) => set(e.target.value)}
        onBlur={() => {
          if (short) onBlurShort?.(shortPasswordText(value.length, label))
        }}
      />
      {short ? (
        <span className="lg-pw-hint">还差 {8 - value.length} 位</span>
      ) : null}
    </LgField>
  )
}

function AuthFrame({
  children,
  label,
}: {
  children: ReactNode
  label: string
}) {
  return (
    <TirosSurface>
      <section className="login wool" aria-label={label}>
        <Night small>
          <h1 className="wo-name">
            <Wordmark cls="lg-wm" />
          </h1>
        </Night>
        {children}
      </section>
    </TirosSurface>
  )
}

const EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
const CODE = /^\d{6}$/

type ApiError = {
  response?: {
    status?: number
    data?: { code?: string }
    headers?: Record<string, string | undefined>
  }
}

/** asks the server to email a 6-digit code; counts down until it may be asked again */
function useEmailCode(purpose: EmailCodeRequest["purpose"]) {
  const [until, setUntil] = useState(0)
  const [now, setNow] = useState(() => Date.now())
  const [sent, setSent] = useState(false)
  useEffect(() => {
    if (until <= now) return
    const t = window.setTimeout(() => setNow(Date.now()), 250)
    return () => window.clearTimeout(t)
  }, [until, now])
  const m = useMutation({
    mutationFn: (email: string) =>
      LoginService.requestEmailCode({
        body: { email, purpose },
        throwOnError: true,
      }),
  })
  const wait = useCallback((seconds: number) => {
    const t = Date.now()
    setNow(t)
    setUntil(t + seconds * 1000)
  }, [])
  const send = (email: string, onError: (text: string) => void) =>
    m.mutate(email, {
      onSuccess: (r) => {
        setSent(true)
        wait(r.data.resend_after || 60)
      },
      onError: (e) => {
        const res = (e as ApiError).response
        if (res?.data?.code === "EMAIL_CODE_COOLDOWN") {
          setSent(true)
          wait(Number(res.headers?.["retry-after"]) || 60)
        }
        onError(errorText(e))
      },
    })
  const left = Math.max(0, Math.ceil((until - now) / 1000))
  return { send, left, sent, pending: m.isPending }
}

function SendCode({
  code,
  email,
  onError,
}: {
  code: ReturnType<typeof useEmailCode>
  email: string
  onError: (text: string) => void
}) {
  const trimmed = email.trim()
  const ready = EMAIL.test(trimmed)
  return (
    <button
      type="button"
      className={`lg-send${code.pending ? " wait" : ""}${!ready && code.left === 0 ? " dim" : ""}`}
      disabled={code.left > 0 || code.pending}
      onClick={() => {
        if (!trimmed) {
          onError("请先填写邮箱地址")
          return
        }
        if (!ready) {
          onError("邮箱格式不对，请检查（注意不要包含空格或中文句号）")
          return
        }
        onError("")
        code.send(trimmed, onError)
      }}
    >
      {code.left > 0
        ? `${code.left} 秒后重发`
        : code.sent
          ? "重新发送"
          : "发送验证码"}
    </button>
  )
}

function CodeField({
  value,
  set,
}: {
  value: string
  set: (v: string) => void
}) {
  return (
    <LgField>
      <input
        inputMode="numeric"
        autoComplete="one-time-code"
        placeholder="验证码（6 位数字）"
        aria-label="邮箱验证码"
        maxLength={6}
        value={value}
        onChange={(e) => set(e.target.value.replace(/\D/g, "").slice(0, 6))}
      />
    </LgField>
  )
}

async function signIn(email: string, password: string) {
  const r = await LoginService.loginAccessToken({
    body: { username: email, password },
    throwOnError: true,
  })
  localStorage.setItem("access_token", r.data.access_token)
}

export function LoginPage() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [email, setEmail] = useState("")
  const [pw, setPw] = useState("")
  const [agreed, setAgreed] = useState(false)
  const [err, setErr] = useState("")
  const m = useMutation({
    mutationFn: () => signIn(email.trim(), pw),
    onSuccess: () => {
      qc.clear()
      void navigate({ to: "/" })
    },
    onError: (e) => {
      const any = e as { response?: { status?: number } }
      setErr(any.response?.status === 400 ? "邮箱或密码不对" : errorText(e))
    },
  })
  const clearErr = () => {
    if (err) setErr("")
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setErr("")
    const trimmedEmail = email.trim()
    if (!trimmedEmail) {
      setErr("请填写邮箱地址")
      return
    }
    if (!EMAIL.test(trimmedEmail)) {
      setErr("邮箱格式不对，请检查后再试")
      return
    }
    if (!pw) {
      setErr("请输入密码")
      return
    }
    if (pw.length < 8) {
      setErr("密码至少 8 位，请检查是否输完整")
      return
    }
    if (!agreed) {
      setErr(TICK)
      return
    }
    m.mutate()
  }
  return (
    <AuthFrame label="登录 Tiros">
      <GoogleOneTap onError={setErr} />
      <form className="lg-form" onSubmit={submit}>
        <OrgButtons verb="登录" onError={setErr} />
        <GoogleButton text="signin_with" onError={setErr} />
        <LgField>
          <input
            type="email"
            autoComplete="email"
            placeholder="邮箱"
            aria-label="邮箱"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value)
              clearErr()
            }}
          />
        </LgField>
        <div style={{ height: 10 }} />
        <PasswordField
          value={pw}
          set={(v) => {
            setPw(v)
            clearErr()
          }}
          placeholder="密码"
          label="密码"
          autoComplete="current-password"
        />
        <p className={`lg-err${err ? " on" : ""}`} role="alert">
          {err}
        </p>
        <Agree
          on={agreed}
          miss={err === TICK}
          set={(v) => {
            setAgreed(v)
            clearErr()
          }}
        />
        <button
          type="submit"
          className={`lg-btn ink press${m.isPending ? " wait" : ""}`}
          disabled={m.isPending}
          style={{ marginTop: 16 }}
        >
          {m.isPending ? "正在登录…" : "登录"}
        </button>
        <div className="lg-or">
          <span>还没有账号</span>
        </div>
        <Link to="/signup" className="lg-btn apple press">
          注册新账号
        </Link>
        <Link to="/recover-password" className="lg-local">
          忘记密码
        </Link>
      </form>
    </AuthFrame>
  )
}

/** the consent step of a first Google sign-in: same consents as the email form, then the account is created */
function GoogleConsent({
  pending,
  onCancel,
}: {
  pending: GooglePending
  onCancel: () => void
}) {
  const [agreed, setAgreed] = useState(false)
  const [err, setErr] = useState("")
  const google = useGoogleCredential(setErr)
  const org = useOrgSend(setErr)
  const busy = google.busy || org.busy
  const clearErr = () => {
    if (err) setErr("")
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setErr("")
    if (!agreed) {
      setErr(TICK)
      return
    }
    const consent = { terms_version: LEGAL_VERSION, cross_border_consent: true }
    if (pending.org)
      void org.send(pending.org, { ticket: pending.credential, ...consent })
    else void google.send(pending.credential, consent)
  }
  return (
    <form className="lg-form" onSubmit={submit}>
      <div className="lg-gwho">
        <span className="lg-gwho-k">
          用 {pending.orgName || "Google"} 账号注册
        </span>
        {pending.name ? <b>{pending.name}</b> : null}
        <span className="lg-gwho-e">{pending.email}</span>
      </div>
      <p className={`lg-err${err ? " on" : ""}`} role="alert">
        {err}
      </p>
      <Check
        on={agreed}
        miss={err === TICK}
        set={(v) => {
          setAgreed(v)
          clearErr()
        }}
        label="同意用户协议和隐私政策"
      >
        我已阅读并同意 <LegalLinks />
        ，信息存在中国香港的服务器上
      </Check>
      <button
        type="submit"
        className={`lg-btn ink press${busy ? " wait" : ""}`}
        disabled={busy}
        style={{ marginTop: 16 }}
      >
        {busy ? "正在注册…" : "同意并进入"}
      </button>
      <button type="button" className="lg-local" onClick={onCancel}>
        改用邮箱注册
      </button>
    </form>
  )
}

export function SignupPage() {
  const [pending, setPending] = useState(readGooglePending)
  if (pending)
    return (
      <AuthFrame label="注册 Tiros">
        <GoogleConsent
          pending={pending}
          onCancel={() => {
            clearGooglePending()
            setPending(null)
          }}
        />
      </AuthFrame>
    )
  return <EmailSignup />
}

function EmailSignup() {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const needCode = usePublicConfig().data?.email_code_required === true
  const sender = useEmailCode("signup")
  const [name, setName] = useState("")
  const [email, setEmail] = useState("")
  const [code, setCode] = useState("")
  const [pw, setPw] = useState("")
  const [pwTouched, setPwTouched] = useState(false)
  const [agreed, setAgreed] = useState(false)
  const [err, setErr] = useState("")
  const m = useMutation({
    mutationFn: async () => {
      const body: UserRegister = {
        email: email.trim(),
        password: pw,
        full_name: name.trim() || null,
        terms_version: LEGAL_VERSION,
        cross_border_consent: true,
        ...(needCode ? { email_code: code } : {}),
      }
      await UsersService.registerUser({ body, throwOnError: true })
      await signIn(email.trim(), pw)
    },
    onSuccess: () => {
      qc.clear()
      void navigate({ to: "/" })
    },
    onError: (e) => {
      const res = (e as ApiError).response
      /* a plain 400 is the taken address; the code errors carry their own sentence */
      setErr(
        res?.status === 400 && !res.data?.code?.startsWith("EMAIL_")
          ? "这个邮箱已经注册过了，可以直接登录"
          : errorText(e),
      )
    },
  })
  const clearErr = () => {
    if (err) setErr("")
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    setErr("")
    const trimmedEmail = email.trim()
    if (!name.trim()) {
      setErr("请填写你的名字（别人看到的称呼）")
      return
    }
    if (!trimmedEmail) {
      setErr("请填写邮箱地址")
      return
    }
    if (!EMAIL.test(trimmedEmail)) {
      setErr("邮箱格式不对，请检查（注意不要包含空格或中文句号）")
      return
    }
    if (needCode && !code.trim()) {
      setErr(
        sender.sent
          ? "请填写邮箱收到的 6 位验证码"
          : "请先点击「发送验证码」，并填写收到的 6 位数字",
      )
      return
    }
    if (needCode && !CODE.test(code)) {
      setErr(`验证码应为 6 位数字（当前已输 ${code.length} 位）`)
      return
    }
    if (!pw) {
      setPwTouched(true)
      setErr("请设置登录密码（至少 8 位）")
      return
    }
    if (pw.length < 8) {
      setPwTouched(true)
      setErr(shortPasswordText(pw.length, "密码"))
      return
    }
    if (!agreed) {
      setErr(TICK)
      return
    }
    m.mutate()
  }
  return (
    <AuthFrame label="注册 Tiros">
      <form className="lg-form" onSubmit={submit}>
        <OrgButtons verb="注册" onError={setErr} />
        <GoogleButton text="signup_with" onError={setErr} />
        <LgField>
          <input
            autoComplete="nickname"
            placeholder="名字（别人看到的称呼）"
            aria-label="名字"
            maxLength={40}
            value={name}
            onChange={(e) => {
              setName(e.target.value)
              clearErr()
            }}
          />
        </LgField>
        <div style={{ height: 10 }} />
        <LgField>
          <input
            type="email"
            autoComplete="email"
            placeholder="邮箱"
            aria-label="邮箱"
            value={email}
            onChange={(e) => {
              setEmail(e.target.value)
              clearErr()
            }}
          />
          {needCode ? (
            <SendCode code={sender} email={email} onError={setErr} />
          ) : null}
        </LgField>
        {needCode ? (
          <>
            <div style={{ height: 10 }} />
            <CodeField
              value={code}
              set={(v) => {
                setCode(v)
                clearErr()
              }}
            />
          </>
        ) : null}
        <div style={{ height: 10 }} />
        <PasswordField
          value={pw}
          set={(v) => {
            setPw(v)
            clearErr()
          }}
          placeholder="密码（至少 8 位）"
          label="密码"
          autoComplete="new-password"
          minHint
          bad={pwTouched && pw.length < 8}
          onBlurShort={(msg) => {
            setPwTouched(true)
            if (!err) setErr(msg)
          }}
        />
        {needCode && sender.sent ? (
          <p className="lg-note">
            验证码已发到邮箱（发件人 Tiros），30
            分钟内有效。没收到请先查「垃圾箱 / 广告邮件」；60
            秒后点「重新发送」会自动切换备用发件通道。
          </p>
        ) : null}
        <p className={`lg-err${err ? " on" : ""}`} role="alert">
          {err}
        </p>
        <Check
          on={agreed}
          miss={err === TICK}
          set={(v) => {
            setAgreed(v)
            clearErr()
          }}
          label="同意用户协议和隐私政策"
        >
          我已阅读并同意 <LegalLinks />
          ，信息存在中国香港的服务器上
        </Check>
        <button
          type="submit"
          className={`lg-btn ink press${m.isPending ? " wait" : ""}`}
          disabled={m.isPending}
          style={{ marginTop: 16 }}
        >
          {m.isPending ? "正在注册…" : "注册并进入"}
        </button>
        <Link to="/login" className="lg-local">
          已有账号，去登录
        </Link>
      </form>
    </AuthFrame>
  )
}

export function RecoverPage() {
  const navigate = useNavigate()
  const cfg = usePublicConfig().data
  const sender = useEmailCode("reset")
  const [email, setEmail] = useState("")
  const [code, setCode] = useState("")
  const [pw, setPw] = useState("")
  const [pwTouched, setPwTouched] = useState(false)
  const [done, setDone] = useState(false)
  const [err, setErr] = useState("")
  const m = useMutation({
    mutationFn: () =>
      LoginService.resetPasswordWithCode({
        body: { email: email.trim(), code, new_password: pw },
        throwOnError: true,
      }),
    onSuccess: () => setDone(true),
    onError: (e) => setErr(errorText(e)),
  })
  const clearErr = () => {
    if (err) setErr("")
  }
  const plain = {
    height: "auto",
    marginBottom: 16,
    fontSize: "var(--t-body)",
    color: "var(--ink-2)",
  } as const
  return (
    <AuthFrame label="找回密码">
      <form
        className="lg-form"
        onSubmit={(e) => {
          e.preventDefault()
          setErr("")
          const trimmedEmail = email.trim()
          if (!trimmedEmail) {
            setErr("请填写注册时用的邮箱")
            return
          }
          if (!EMAIL.test(trimmedEmail)) {
            setErr("邮箱格式不对，请检查后再试")
            return
          }
          if (!code.trim()) {
            setErr(
              sender.sent
                ? "请填写邮箱收到的 6 位验证码"
                : "请先点击「发送验证码」，并填写收到的 6 位数字",
            )
            return
          }
          if (!CODE.test(code)) {
            setErr(`验证码应为 6 位数字（当前已输 ${code.length} 位）`)
            return
          }
          if (!pw) {
            setPwTouched(true)
            setErr("请设置新密码（至少 8 位）")
            return
          }
          if (pw.length < 8) {
            setPwTouched(true)
            setErr(shortPasswordText(pw.length, "新密码"))
            return
          }
          m.mutate()
        }}
      >
        {cfg && cfg.emails_enabled === false ? (
          <p className="lg-carrier" style={plain}>
            找回密码邮件还没有开通。请用注册时的邮箱写信到 {CONTACT}，说明你的
            Tiros 名字，我们核实后帮你重置密码。
          </p>
        ) : done ? (
          <>
            <p className="lg-carrier" style={plain}>
              密码已重置，请用新密码登录。
            </p>
            <button
              type="button"
              className="lg-btn ink press"
              onClick={() => void navigate({ to: "/login" })}
            >
              去登录
            </button>
          </>
        ) : (
          <>
            <LgField>
              <input
                type="email"
                autoComplete="email"
                placeholder="注册时用的邮箱"
                aria-label="邮箱"
                value={email}
                onChange={(e) => {
                  setEmail(e.target.value)
                  clearErr()
                }}
              />
              <SendCode code={sender} email={email} onError={setErr} />
            </LgField>
            <div style={{ height: 10 }} />
            <CodeField
              value={code}
              set={(v) => {
                setCode(v)
                clearErr()
              }}
            />
            <div style={{ height: 10 }} />
            <PasswordField
              value={pw}
              set={(v) => {
                setPw(v)
                clearErr()
              }}
              placeholder="新密码（至少 8 位）"
              label="新密码"
              autoComplete="new-password"
              minHint
              bad={pwTouched && pw.length < 8}
              onBlurShort={(msg) => {
                setPwTouched(true)
                if (!err) setErr(msg)
              }}
            />
            {sender.sent ? (
              <p className="lg-note">
                如果这个邮箱注册过 Tiros，验证码已发出，30
                分钟内有效。没收到请看看垃圾箱
              </p>
            ) : null}
            <p className={`lg-err${err ? " on" : ""}`} role="alert">
              {err}
            </p>
            <button
              type="submit"
              className={`lg-btn ink press${m.isPending ? " wait" : ""}`}
              disabled={m.isPending}
              style={{ marginTop: 16 }}
            >
              {m.isPending ? "正在重置…" : "重置密码"}
            </button>
          </>
        )}
        {done ? null : (
          <Link to="/login" className="lg-local">
            返回登录
          </Link>
        )}
      </form>
    </AuthFrame>
  )
}

export function ResetPage() {
  const navigate = useNavigate()
  const token = useMemo(
    () => new URLSearchParams(window.location.search).get("token") ?? "",
    [],
  )
  const [pw, setPw] = useState("")
  const [pw2, setPw2] = useState("")
  const [pwTouched, setPwTouched] = useState(false)
  const [err, setErr] = useState("")
  const m = useMutation({
    mutationFn: () =>
      LoginService.resetPassword({
        body: { token, new_password: pw },
        throwOnError: true,
      }),
    onSuccess: () => void navigate({ to: "/login" }),
    onError: (e) => setErr(errorText(e)),
  })
  const clearErr = () => {
    if (err) setErr("")
  }
  return (
    <AuthFrame label="设置新密码">
      <form
        className="lg-form"
        onSubmit={(e) => {
          e.preventDefault()
          setErr("")
          if (!token) {
            setErr("链接不完整，请从邮件里重新打开")
            return
          }
          if (!pw) {
            setPwTouched(true)
            setErr("请设置新密码（至少 8 位）")
            return
          }
          if (pw.length < 8) {
            setPwTouched(true)
            setErr(shortPasswordText(pw.length, "新密码"))
            return
          }
          if (!pw2) {
            setErr("请再输入一次新密码")
            return
          }
          if (pw !== pw2) {
            setErr("两次输入的密码不一样")
            return
          }
          m.mutate()
        }}
      >
        {!token ? (
          <p className="lg-err on">链接不完整，请从邮件里重新打开。</p>
        ) : null}
        <PasswordField
          value={pw}
          set={(v) => {
            setPw(v)
            clearErr()
          }}
          placeholder="新密码（至少 8 位）"
          label="新密码"
          autoComplete="new-password"
          minHint
          bad={pwTouched && pw.length < 8}
          onBlurShort={(msg) => {
            setPwTouched(true)
            if (!err) setErr(msg)
          }}
        />
        <div style={{ height: 10 }} />
        <LgField>
          <input
            type="password"
            autoComplete="new-password"
            placeholder="再输入一次"
            aria-label="确认新密码"
            maxLength={128}
            value={pw2}
            onChange={(e) => {
              setPw2(e.target.value)
              clearErr()
            }}
          />
        </LgField>
        <p className={`lg-err${err ? " on" : ""}`} role="alert">
          {err}
        </p>
        <button
          type="submit"
          className={`lg-btn ink press${m.isPending ? " wait" : ""}`}
          disabled={m.isPending || !token}
          style={{ marginTop: 10 }}
        >
          {m.isPending ? "正在保存…" : "设置新密码"}
        </button>
        <Link
          to="/login"
          className="lg-local"
          onClick={() => void closeLayer(true)}
        >
          返回登录
        </Link>
      </form>
    </AuthFrame>
  )
}

/** /oauth/<key>: back from an organization's sign-in page (org.tsx) */
export function OrgReturnPage({ orgKey }: { orgKey: string }) {
  return (
    <AuthFrame label="登录 Tiros">
      <OrgReturn orgKey={orgKey} />
    </AuthFrame>
  )
}
