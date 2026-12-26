/* 「用组织账号登录」: an organization's own SSO (OAuth 2.0, the server holds the secret and does the exchange,
   backend app/core/org_login.py). The button sends the browser to the organization with a random state kept in
   sessionStorage; it comes back to /oauth/<key>?code&state (routes/oauth.$key.tsx → OrgReturn), which checks the
   state and hands the code to the server. A first sign-in with no account goes to /signup for the same consents
   as the email form, carrying the server's ticket (the code can't be used twice).
   The same return page binds the organization account to the signed-in account (mode "link", from 账号与安全). */
import { useQueryClient } from "@tanstack/react-query"
import { useNavigate } from "@tanstack/react-router"
import { useCallback, useEffect, useRef, useState } from "react"
import { API_BASE, authFetch } from "../api/base"
import { usePublicConfig } from "../api/config"
import type { GooglePending } from "./google"

export type OrgLogin = { key: string; name: string }
export type OrgLink = OrgLogin & {
  linked: boolean
  member: boolean
  linked_at: string | null
}
type OrgResult = {
  access_token?: string | null
  needs_consent?: boolean
  ticket?: string | null
  email?: string | null
  name?: string | null
  org_name: string
}
type Flow = { key: string; state: string; mode: "login" | "link"; at: number }

const FLOW = "tiros-org-flow"
const PENDING = "tiros-google-pending"
const FLOW_MS = 15 * 60_000

export function useOrgLogins(): OrgLogin[] {
  const cfg = usePublicConfig().data as { org_logins?: OrgLogin[] } | null
  return cfg?.org_logins ?? []
}

async function failText(res: Response): Promise<string> {
  try {
    const b = (await res.json()) as {
      message?: string
      detail?: string | { message?: string }
    }
    if (b.message) return b.message
    if (typeof b.detail === "string") return b.detail
    if (b.detail?.message) return b.detail.message
  } catch {
    /* not JSON */
  }
  return "没有成功，请再试一次"
}

/** off to the organization's sign-in page */
export async function startOrg(
  key: string,
  mode: Flow["mode"],
): Promise<string | null> {
  const bytes = crypto.getRandomValues(new Uint8Array(24))
  const state = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join(
    "",
  )
  try {
    sessionStorage.setItem(
      FLOW,
      JSON.stringify({ key, state, mode, at: Date.now() } satisfies Flow),
    )
  } catch {
    return "浏览器不允许保存登录状态，请关掉无痕模式再试"
  }
  const res = await fetch(
    `${API_BASE}/login/org/${encodeURIComponent(key)}/authorize?state=${state}`,
  )
  if (!res.ok) return failText(res)
  const { url } = (await res.json()) as { url: string }
  window.location.assign(url)
  return null
}

/** one button per organization, with 「或」 under them; nothing when none is set up */
export function OrgButtons({
  verb,
  onError,
}: {
  verb: "登录" | "注册"
  onError: (text: string) => void
}) {
  const orgs = useOrgLogins()
  const [busy, setBusy] = useState("")
  if (!orgs.length) return null
  return (
    <div className="lg-orgs">
      {orgs.map((o) => (
        <button
          key={o.key}
          type="button"
          className={`lg-btn press lg-org${busy === o.key ? " wait" : ""}`}
          disabled={!!busy}
          onClick={async () => {
            setBusy(o.key)
            onError("")
            const err = await startOrg(o.key, "login")
            if (err) {
              onError(err)
              setBusy("")
            }
          }}
        >
          用 {o.name} 账号{verb}
        </button>
      ))}
      <div className="lg-or">
        <span>或</span>
      </div>
    </div>
  )
}

/** sends the code or (consent step) the ticket: signs in, or hands over to /signup for the consents */
export function useOrgSend(onError: (text: string) => void) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [busy, setBusy] = useState(false)
  const send = useCallback(
    async (
      key: string,
      body: {
        code?: string
        ticket?: string
        terms_version?: string
        cross_border_consent?: boolean
      },
    ): Promise<boolean> => {
      setBusy(true)
      onError("")
      try {
        const res = await fetch(
          `${API_BASE}/login/org/${encodeURIComponent(key)}`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          },
        )
        if (!res.ok) {
          onError(await failText(res))
          return false
        }
        const r = (await res.json()) as OrgResult
        if (r.access_token) {
          sessionStorage.removeItem(PENDING)
          localStorage.setItem("access_token", r.access_token)
          qc.clear()
          void navigate({ to: "/" })
          return true
        }
        if (r.needs_consent && r.ticket) {
          sessionStorage.setItem(
            PENDING,
            JSON.stringify({
              credential: r.ticket,
              email: r.email ?? "",
              name: r.name ?? "",
              at: Date.now(),
              org: key,
              orgName: r.org_name,
            } satisfies GooglePending),
          )
          void navigate({ to: "/signup" })
          return true
        }
        onError("没有成功，请再试一次")
        return false
      } catch {
        onError("网络不太好，请再试一次")
        return false
      } finally {
        setBusy(false)
      }
    },
    [navigate, qc, onError],
  )
  return { send, busy }
}

export async function myOrgs(): Promise<OrgLink[]> {
  const res = await authFetch("/users/me/orgs")
  if (!res.ok) throw new Error(await failText(res))
  return (await res.json()) as OrgLink[]
}

export async function unlinkOrg(key: string): Promise<OrgLink[]> {
  const res = await authFetch(`/users/me/orgs/${encodeURIComponent(key)}`, {
    method: "DELETE",
  })
  if (!res.ok) throw new Error(await failText(res))
  return (await res.json()) as OrgLink[]
}

/** /oauth/<key>: back from the organization's sign-in page */
export function OrgReturn({ orgKey }: { orgKey: string }) {
  const navigate = useNavigate()
  const qc = useQueryClient()
  const [err, setErr] = useState("")
  const [linked, setLinked] = useState("")
  const { send } = useOrgSend(setErr)
  const once = useRef(false)
  useEffect(() => {
    if (once.current) return
    once.current = true
    const q = new URLSearchParams(window.location.search)
    const code = q.get("code") ?? ""
    let flow: Flow | null = null
    try {
      flow = JSON.parse(sessionStorage.getItem(FLOW) || "null") as Flow | null
      sessionStorage.removeItem(FLOW)
    } catch {
      flow = null
    }
    if (q.get("error")) {
      setErr("你在对方页面取消了登录")
      return
    }
    if (
      !code ||
      !flow ||
      flow.key !== orgKey ||
      flow.state !== q.get("state") ||
      Date.now() - flow.at > FLOW_MS
    ) {
      setErr("登录已过期或不是从这里发起的，请回到登录页重新点一次")
      return
    }
    if (flow.mode === "login") {
      void send(orgKey, { code })
      return
    }
    void (async () => {
      const res = await authFetch(
        `/users/me/orgs/${encodeURIComponent(orgKey)}`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ code }),
        },
      )
      if (!res.ok) {
        setErr(await failText(res))
        return
      }
      const links = (await res.json()) as OrgLink[]
      qc.setQueryData(["tiros", "orgs"], links)
      const mine = links.find((l) => l.key === orgKey)
      setLinked(
        `已绑定 ${mine?.name ?? "组织账号"}${mine?.member ? "，主页会显示会员身份" : ""}`,
      )
    })()
  }, [orgKey, send, qc])
  return (
    <div className="lg-return">
      {err ? (
        <>
          <p className="lg-err on" role="alert">
            {err}
          </p>
          <button
            type="button"
            className="lg-btn ink press"
            onClick={() => void navigate({ to: "/login" })}
          >
            回到登录页
          </button>
        </>
      ) : linked ? (
        <>
          <p className="lg-return-t">{linked}</p>
          <button
            type="button"
            className="lg-btn ink press"
            onClick={() => void navigate({ to: "/" })}
          >
            回到 Tiros
          </button>
        </>
      ) : (
        <p className="lg-return-t">正在登录…</p>
      )}
    </div>
  )
}
