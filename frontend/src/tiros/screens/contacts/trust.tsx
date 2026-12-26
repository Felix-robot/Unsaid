/* Trust marks on a profile (backend app.trust): every tag is 自述 by default, 「有作品」 with a work link,
   「N 人认可」 when people who know the owner vouch for it; the school line can carry 学校邮箱已认证.
   Tapping a tag opens a sheet: who vouched (with their one line), the work link, and the actions —
   认可 / 撤回认可 for others, 附作品链接 / 隐藏某条认可 for the owner. No single score is shown. */
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { authFetch } from "../../api/base"
import { closeLayer, openPrompt, openSheet, toast } from "../../core/layers"

export interface Endorser {
  id?: string | null
  display_name: string
  handle?: string | null
  note: string
  hidden: boolean
  at: string
}
export interface TagTrust {
  text: string
  level: "self" | "endorsed" | "work"
  endorse_count: number
  work_url?: string | null
  endorsed_by_me: boolean
  endorsers: Endorser[]
}
export interface ProfileTrust {
  user_id: string
  school_domain?: string | null
  can_endorse: boolean
  endorse_left_today: number
  tags: TagTrust[]
}

const key = (uid?: string | null) => ["tiros", "trust", uid ?? ""]

async function call(path: string, init: RequestInit = {}) {
  const res = await authFetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init.headers ?? {}) },
  })
  if (!res.ok) {
    let msg = "操作失败，请稍后再试"
    try {
      const body = (await res.json()) as { detail?: { message?: string } }
      msg = body.detail?.message ?? msg
    } catch {
      /* keep the generic text */
    }
    throw new Error(msg)
  }
  return res.status === 204 ? null : res.json()
}

export function useTrust(uid?: string | null) {
  return useQuery({
    queryKey: key(uid),
    enabled: !!uid,
    staleTime: 30_000,
    queryFn: async () => (await call(`/trust/users/${uid}`)) as ProfileTrust,
  })
}

/** the small mark after a tag's text */
export function markOf(t?: TagTrust): string {
  if (!t) return ""
  if (t.work_url) return "有作品"
  if (t.level === "endorsed") return `${t.endorse_count} 人认可`
  if (t.endorse_count) return `${t.endorse_count} 人认可`
  return ""
}

export function TrustTags({
  uid,
  tags,
  self,
}: {
  uid?: string | null
  tags: string[]
  self?: boolean
}) {
  const q = useTrust(uid)
  const qc = useQueryClient()
  if (!tags.length) return null
  const by = new Map(
    (q.data?.tags ?? []).map((t) => [t.text.toLowerCase(), t] as const),
  )
  return (
    <div className="ph-tags">
      {tags.map((text) => {
        const t = by.get(text.toLowerCase())
        const mark = markOf(t)
        return (
          <button
            type="button"
            key={text}
            className={`ptag press ${t && t.level !== "self" ? "trusted" : ""}`}
            onClick={() =>
              q.data &&
              openTagSheet({
                trust: q.data,
                tag: t ?? {
                  text,
                  level: "self",
                  endorse_count: 0,
                  endorsed_by_me: false,
                  endorsers: [],
                },
                self: !!self,
                refresh: () =>
                  void qc.invalidateQueries({ queryKey: key(uid) }),
              })
            }
          >
            {text}
            {mark ? <small className="tm">{mark}</small> : null}
          </button>
        )
      })}
    </div>
  )
}

function levelLine(t: TagTrust, self: boolean) {
  if (t.work_url) return "附了作品链接，可以点开看看。"
  if (t.level === "endorsed")
    return `${t.endorse_count} 位认识${self ? "你" : " ta "}的人认可了这项能力。`
  if (t.endorse_count)
    return "有人认可了，但还不够计入（新账号的认可、互相认可只算一半）。"
  return `目前是${self ? "你" : " ta "}的自述，还没有作品链接或他人认可。`
}

function openTagSheet({
  trust,
  tag,
  self,
  refresh,
}: {
  trust: ProfileTrust
  tag: TagTrust
  self: boolean
  refresh: () => void
}) {
  const uid = trust.user_id
  const done = (msg: string) => {
    refresh()
    void closeLayer()
    toast(msg, "check")
  }
  const fail = (e: unknown) =>
    toast(e instanceof Error ? e.message : "操作失败")

  const endorse = async () => {
    const note = await openPrompt({
      title: `认可「${tag.text}」`,
      placeholder: "一句话说说你怎么知道的（可以不填）",
      max: 60,
      ok: "认可",
      hint: "只有同群、联系人或互相关注的人才能认可。",
    })
    if (note === null) return
    try {
      await call(`/trust/users/${uid}/endorsements`, {
        method: "POST",
        body: JSON.stringify({ tag: tag.text, note }),
      })
      done("已认可")
    } catch (e) {
      fail(e)
    }
  }
  const withdraw = async () => {
    try {
      await call(
        `/trust/users/${uid}/endorsements?tag=${encodeURIComponent(tag.text)}`,
        { method: "DELETE" },
      )
      done("已撤回认可")
    } catch (e) {
      fail(e)
    }
  }
  const setWork = async () => {
    const url = await openPrompt({
      title: `「${tag.text}」的作品链接`,
      value: tag.work_url ?? "",
      placeholder: "https://github.com/… 或作品集、上线的产品",
      max: 300,
      ok: "保存",
      validate: (v) =>
        /^https?:\/\/\S+$/i.test(v.trim())
          ? null
          : "请填 http:// 或 https:// 开头的链接",
    })
    if (url === null) return
    try {
      await call("/trust/me/work", {
        method: "PUT",
        body: JSON.stringify({ tag: tag.text, url: url.trim() }),
      })
      done("已附上作品")
    } catch (e) {
      fail(e)
    }
  }
  const clearWork = async () => {
    try {
      await call(`/trust/me/work?tag=${encodeURIComponent(tag.text)}`, {
        method: "DELETE",
      })
      done("已去掉作品链接")
    } catch (e) {
      fail(e)
    }
  }
  const toggle = async (e: Endorser) => {
    if (!e.id) return
    try {
      await call(`/trust/me/endorsements/${e.id}`, {
        method: "PUT",
        body: JSON.stringify({ hidden: !e.hidden }),
      })
      done(e.hidden ? "已重新显示" : "已隐藏，这条不再计入")
    } catch (err) {
      fail(err)
    }
  }

  openSheet({
    title: tag.text,
    left: null,
    cls: "trust-sheet",
    children: (
      <div className="tr-body">
        <p className="tr-level">{levelLine(tag, self)}</p>
        {tag.work_url ? (
          <a
            className="tr-work"
            href={tag.work_url}
            target="_blank"
            rel="noopener noreferrer nofollow"
          >
            {tag.work_url}
          </a>
        ) : null}
        {tag.endorsers.length ? (
          <ul className="tr-list">
            {tag.endorsers.map((e) => (
              <li
                key={`${e.id ?? e.display_name}-${e.at}`}
                className={e.hidden ? "off" : ""}
              >
                <b>{e.display_name}</b>
                {e.note ? <span>「{e.note}」</span> : null}
                {self && e.id ? (
                  <button
                    type="button"
                    className="link"
                    onClick={() => void toggle(e)}
                  >
                    {e.hidden ? "显示" : "隐藏"}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
        <div className="tr-acts">
          {self ? (
            <>
              <button
                type="button"
                className="btn primary"
                onClick={() => void setWork()}
              >
                {tag.work_url ? "换作品链接" : "附作品链接"}
              </button>
              {tag.work_url ? (
                <button
                  type="button"
                  className="btn gray"
                  onClick={() => void clearWork()}
                >
                  去掉作品链接
                </button>
              ) : null}
            </>
          ) : tag.endorsed_by_me ? (
            <button
              type="button"
              className="btn gray"
              onClick={() => void withdraw()}
            >
              撤回我的认可
            </button>
          ) : trust.can_endorse ? (
            <button
              type="button"
              className="btn primary"
              disabled={trust.endorse_left_today <= 0}
              onClick={() => void endorse()}
            >
              {trust.endorse_left_today > 0
                ? "认可这项能力"
                : "今天的认可次数用完了"}
            </button>
          ) : (
            <p className="tr-hint">
              同群、联系人或互相关注之后，可以认可 ta 的能力。
            </p>
          )}
        </div>
      </div>
    ),
  })
}

/** 学校邮箱认证: two prompts (mailbox, then the code) */
export async function verifySchool(onDone: () => void) {
  const email = await openPrompt({
    title: "认证学校邮箱",
    placeholder: "例如 xxx@hust.edu.cn",
    ok: "发验证码",
    hint: "只记录邮箱的学校域名，不公开邮箱地址。",
    validate: (v) =>
      /@[^@\s]+\.(edu(\.[a-z]{2})?|ac\.[a-z]{2})$/i.test(v.trim())
        ? null
        : "请用学校邮箱（以 .edu.cn、.edu 等结尾）",
  })
  if (!email) return
  try {
    await call("/trust/me/school/code", {
      method: "POST",
      body: JSON.stringify({ email: email.trim() }),
    })
  } catch (e) {
    toast(e instanceof Error ? e.message : "发送失败")
    return
  }
  const code = await openPrompt({
    title: "输入验证码",
    placeholder: "6 位数字",
    max: 6,
    ok: "认证",
    hint: `验证码已发到 ${email.trim()}，30 分钟内有效。`,
  })
  if (!code) return
  try {
    const r = (await call("/trust/me/school/verify", {
      method: "POST",
      body: JSON.stringify({ email: email.trim(), code: code.trim() }),
    })) as { domain: string }
    toast(`已认证 ${r.domain}`, "check")
    onDone()
  } catch (e) {
    toast(e instanceof Error ? e.message : "认证失败")
  }
}

export const trustKey = key
