/* 群资料: one screen with everything about a group; members and invitations open as sheets over it, the rare things
   (备注, 背景, 清空, 退出) sit in its menu. 聊天设置 (chatinfo) is the same for direct and matching chats. */
import {
  type QueryClient,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query"
import { type ReactNode, useState } from "react"
import {
  CommunitiesService,
  type CommunityPublic,
  type CommunityUpdate,
  MessagingService,
} from "@/client"
import { useMe } from "../../api/me"
import { useOrg } from "../../api/org"
import { Ico } from "../../core/icons"
import {
  Av,
  Blank,
  Circle,
  ErrorBlank,
  Loading,
  NavBar,
  NRow,
  SearchField,
  TRow,
} from "../../core/kit"
import {
  type ActionBtn,
  closeLayer,
  openActions,
  openAlert,
  openLayer,
  openMenu,
  openPicker,
  openPrompt,
  openSheet,
  Sheet,
  toast,
} from "../../core/layers"
import { type Nav, type Route, useNav } from "../../core/nav"
import { azGroups, initialOf, norm } from "../../core/util"
import {
  chatKey,
  httpStatus,
  isAdmin,
  K,
  localOf,
  msgErr,
  patchDmSetting,
  patchGroupCache,
  patchMySetting,
  roleName,
  roomQuery,
  type ShareInfo,
  setLocal,
  shareJson,
  shareText,
  useDirectory,
  useGroup,
  useLocal,
  useMySetting,
} from "./data"
import { pickFile, QrSvg, saveQr } from "./qr"
import { useChatList } from "./rows"
import { openShare, refreshLists, sendToChat, useFriendRows } from "./share"
import { MAv } from "./ui"

/* ---------------- chat background (this device) ---------------- */
const BG_OPTS = [
  { id: "default", label: "默认" },
  { id: "warm", label: "暖灰" },
  { id: "tint", label: "强调色浅底" },
  { id: "dusk", label: "深灰" },
  { id: "img", label: "相册中的照片", sub: "从系统相册选择一张" },
]
export const bgLabel = (k?: string) =>
  BG_OPTS.find((o) => o.id === (k || "default"))?.label ?? "默认"
async function shrinkImage(f: File, max: number): Promise<string> {
  const bmp = await createImageBitmap(f)
  const s = Math.min(1, max / Math.max(bmp.width, bmp.height))
  const c = document.createElement("canvas")
  c.width = Math.round(bmp.width * s)
  c.height = Math.round(bmp.height * s)
  c.getContext("2d")?.drawImage(bmp, 0, 0, c.width, c.height)
  bmp.close()
  return c.toDataURL("image/jpeg", 0.8)
}
export async function chooseBackground(uid: string, key: string) {
  const v = await openPicker(
    "聊天背景",
    BG_OPTS,
    localOf(uid, key).bg ?? "default",
  )
  if (!v) return
  if (v === "img") {
    const f = await pickFile("image/png,image/jpeg,image/webp")
    if (!f) return
    try {
      setLocal(uid, key, { bg: "img", bgImg: await shrinkImage(f, 1080) })
    } catch {
      toast("无法读取这张图片")
      return
    }
  } else setLocal(uid, key, { bg: v, bgImg: undefined })
  toast("已设置聊天背景", "check")
}

/** 清空聊天记录 for a group: everything up to the newest message stays hidden on this device */
async function clearGroupChat(qc: QueryClient, uid: string, cid: string) {
  const room = await qc.fetchQuery(roomQuery(cid))
  if (!room) return
  const items = (
    await MessagingService.getMessages({
      path: { room_id: room.id },
      query: { limit: 1 },
    })
  ).data.items
  setLocal(uid, chatKey("group", cid), {
    clearedSeq: items[items.length - 1]?.seq ?? 0,
  })
  toast("已清空")
}

/* ---------------- saving group information (name, intro, permissions) ---------------- */
function applyGroup(qc: QueryClient, g: CommunityPublic) {
  patchGroupCache(qc, g.id, {
    name: g.name,
    description: g.description,
    version: g.version,
    allow_tiros: g.allow_tiros,
    history_visible_to_new_members: g.history_visible_to_new_members,
    invite_policy: g.invite_policy,
    member_count: g.member_count,
    status: g.status,
    updated_at: g.updated_at,
  })
}
async function saveGroup(
  qc: QueryClient,
  g: CommunityPublic,
  patch: CommunityUpdate,
) {
  const send = async (v: number) =>
    (
      await CommunitiesService.patchCommunity({
        path: { community_id: g.id },
        headers: { "if-match": `"${v}"` },
        body: patch,
      })
    ).data
  let res: CommunityPublic
  try {
    res = await send(g.version)
  } catch (e) {
    if (httpStatus(e) !== 412) throw e
    const fresh = (
      await CommunitiesService.getCommunity({ path: { community_id: g.id } })
    ).data
    res = await send(fresh.version)
  }
  applyGroup(qc, res)
}
const save = (
  qc: QueryClient,
  g: CommunityPublic,
  patch: CommunityUpdate,
  ok = "已保存",
) =>
  saveGroup(qc, g, patch).then(
    () => toast(ok, "check"),
    (e) => toast(msgErr(e)),
  )

function gone(qc: QueryClient, cid: string) {
  qc.setQueryData<CommunityPublic[]>(K.groups, (l) =>
    l?.filter((x) => x.id !== cid),
  )
  qc.removeQueries({ queryKey: K.group(cid) })
  refreshLists(qc)
}

/* ---------------- 群聊信息 ---------------- */
const MUTE_OPTS = [
  { id: "NONE", label: "全部", sub: "" },
  {
    id: "IMPORTANT",
    label: "只提醒重要的",
    sub: "@我、@所有人 的消息仍会提醒",
  },
  { id: "SILENT", label: "不提醒", sub: "" },
] as const

export function GroupScreen({ r }: { r: Route }) {
  const cid = String(r.id ?? "")
  const nav = useNav()
  const qc = useQueryClient()
  const me = useMe()
  const gq = useGroup(cid)
  const st = useMySetting(cid).data
  const org = useOrg(cid).data
  const g = gq.data
  if (!g || g.status === "ARCHIVED")
    return (
      <>
        <div className="scroll info-scroll">
          {gq.isLoading ? (
            <Loading />
          ) : (
            <Blank title="群聊不存在">群聊可能已解散，或你已退出。</Blank>
          )}
        </div>
        <NavBar t="" />
      </>
    )
  const admin = isAdmin(g)
  const owner = g.my_role === "OWNER"
  const alias = st?.alias ?? g.my_alias ?? ""
  const title = alias || g.name
  const pinned = st?.pinned ?? !!g.my_pinned
  const mute = st?.mute_mode ?? g.my_mute_mode ?? "NONE"
  const nickname = st?.nickname ?? ""

  const setting = (patch: Parameters<typeof patchMySetting>[2], ok?: string) =>
    patchMySetting(qc, cid, patch).then(
      () => {
        if (ok) toast(ok, "check")
      },
      (e) => toast(msgErr(e)),
    )
  const editAlias = async () => {
    const v = await openPrompt({
      title: "群备注",
      value: alias,
      placeholder: g.name,
      max: 30,
      hint: "会代替名称显示在你的消息列表里",
    })
    if (v != null) await setting({ alias: v.trim() }, "已保存")
  }
  const pickMute = async () => {
    const v = await openPicker(
      "消息提醒",
      MUTE_OPTS.map((o) => ({ id: o.id, label: o.label, sub: o.sub })),
      mute,
    )
    if (v && v !== mute) await setting({ mute_mode: v })
  }
  const editNick = async () => {
    const v = await openPrompt({
      title: "我在本群的昵称",
      value: nickname,
      placeholder: me.name,
      max: 20,
      hint: "本群成员会看到这个昵称",
    })
    if (v == null) return
    await setting({ nickname: v.trim() }, "已保存")
    void qc.invalidateQueries({ queryKey: K.dir(cid) })
  }
  const rename = async () => {
    const v = await openPrompt({
      title: "修改群聊名称",
      value: g.name,
      max: 30,
      hint: "所有成员都会看到新名称",
      validate: (x) => (x.trim() ? null : "请填写名称"),
    })
    if (v != null && v.trim() !== g.name) await save(qc, g, { name: v.trim() })
  }
  const editIntro = async () => {
    const v = await openPrompt({
      title: "群简介",
      value: g.description ?? "",
      multiline: true,
      max: 200,
      placeholder: "介绍一下这个群聊",
    })
    if (v != null) await save(qc, g, { description: v.trim() || null })
  }
  const leave = () =>
    openAlert(`退出「${title}」？`, "退出后将不再收到消息。", [
      { label: "取消" },
      {
        label: "退出群聊",
        style: "danger",
        onClick: () =>
          void CommunitiesService.postLeaveCommunity({
            path: { community_id: cid },
          }).then(
            () => {
              gone(qc, cid)
              nav.switchTab("msgs")
              toast("已退出群聊")
            },
            (e) => toast(msgErr(e)),
          ),
      },
    ])
  const dissolve = () =>
    openAlert(
      `解散「${g.name}」？`,
      "所有成员会被移出，聊天记录将无法查看，无法恢复。",
      [
        { label: "取消" },
        {
          label: "解散群聊",
          style: "danger",
          onClick: () =>
            void CommunitiesService.postArchiveCommunity({
              path: { community_id: cid },
            }).then(
              () => {
                gone(qc, cid)
                nav.switchTab("msgs")
                toast("群聊已解散")
              },
              (e) => toast(msgErr(e)),
            ),
        },
      ],
    )
  const clear = () =>
    openAlert(
      "清空聊天记录？",
      "这个对话里的消息会从这台设备删除，无法恢复。",
      [
        { label: "取消" },
        {
          label: "清空",
          style: "danger",
          onClick: () =>
            void clearGroupChat(qc, me.id, cid).catch((e) => toast(msgErr(e))),
        },
      ],
    )

  const more = (el: HTMLButtonElement) =>
    openMenu(
      el,
      [
        { icon: "edit", label: "群备注", onClick: () => void editAlias() },
        {
          icon: "wallpaper",
          label: "聊天背景",
          onClick: () => void chooseBackground(me.id, chatKey("group", cid)),
        },
        "sep",
        { icon: "trash", label: "清空聊天记录", danger: true, onClick: clear },
        {
          icon: "logout",
          label: owner ? "解散群聊" : "退出群聊",
          danger: true,
          onClick: owner ? dissolve : leave,
        },
      ],
      { label: "更多" },
    )

  return (
    <>
      <div className="scroll set-scroll">
        <div className="gi-top">
          <Av name={title} id={g.id} cls="lg" />
          <span>
            <b>{title}</b>
            <small>{alias ? g.name : `${g.member_count} 人`}</small>
          </span>
        </div>
        <div className="glist set">
          <NRow
            t="成员"
            val={`${g.member_count} 人`}
            onClick={() => openMembers(g, nav)}
          />
          <NRow
            t="邀请"
            val="二维码、邀请码"
            onClick={() => openInviteSheet(g)}
          />
          {admin ? (
            <NRow t="群名称" val={g.name} onClick={() => void rename()} />
          ) : null}
          {admin || g.description ? (
            <NRow
              t="群简介"
              val={g.description || "未填写"}
              onClick={() =>
                admin
                  ? void editIntro()
                  : openAlert("群简介", g.description ?? "", [{ label: "好" }])
              }
            />
          ) : null}
          {admin && org?.features.includes("announcements") ? (
            <NRow
              t="群公告"
              val={org.announcement ? "已设置" : "未设置"}
              onClick={() => void nav.push({ n: "announce", id: cid })}
            />
          ) : null}
          <NRow
            t="我在本群的昵称"
            val={nickname || me.name}
            onClick={() => void editNick()}
          />
          <NRow
            t="消息提醒"
            val={MUTE_OPTS.find((o) => o.id === mute)?.label ?? "全部"}
            onClick={() => void pickMute()}
          />
          <TRow
            t="置顶聊天"
            on={pinned}
            onChange={(v) =>
              void setting({ pinned: v }, v ? "已置顶" : "已取消置顶")
            }
          />
          {admin ? (
            <>
              <TRow
                t="新成员能看以前的消息"
                on={g.history_visible_to_new_members}
                onChange={(v) =>
                  void save(qc, g, { history_visible_to_new_members: v })
                }
              />
              <TRow
                t="群里可以 @Tiro 找人"
                on={g.allow_tiros}
                onChange={(v) => void save(qc, g, { allow_tiros: v })}
              />
            </>
          ) : null}
        </div>
      </div>
      <NavBar
        t="群资料"
        right={<Circle icon="more" label="更多" menu onClick={more} />}
      />
    </>
  )
}

/* ---------------- 成员 ---------------- */
function openMembers(g: CommunityPublic, nav: Nav) {
  openSheet({
    title: `成员 ${g.member_count}`,
    left: null,
    right: { label: "完成" },
    snaps: [0.92],
    children: <Members cid={g.id} nav={nav} />,
  })
}

function Members({ cid, nav }: { cid: string; nav: Nav }) {
  const qc = useQueryClient()
  const me = useMe()
  const g = useGroup(cid).data
  const dq = useDirectory(cid)
  const [q, setQ] = useState("")
  const manage = isAdmin(g)
  const owner = g?.my_role === "OWNER"
  const nq = norm(q)
  const all = dq.data ?? []
  const shown = nq
    ? all.filter(
        (m) =>
          norm(m.display_name + (m.handle ?? "")).includes(nq) ||
          initialOf(m.display_name).toLowerCase() === nq,
      )
    : all
  const groups = azGroups(shown, (m) => m.display_name)
  const setRole = (uid: string, role: "MODERATOR" | "MEMBER") =>
    void CommunitiesService.patchCommunityMember({
      path: { community_id: cid, user_id: uid },
      body: { role },
    }).then(
      () => {
        void qc.invalidateQueries({ queryKey: K.dir(cid) })
        toast(role === "MODERATOR" ? "已设为管理员" : "已取消管理员", "check")
      },
      (e) => toast(msgErr(e)),
    )
  const remove = (uid: string, name: string) =>
    openAlert(
      `将 ${name} 移出并禁止再加入？`,
      "对方会被移出群聊，并且不能再用邀请码加入。",
      [
        { label: "取消" },
        {
          label: "移出",
          style: "danger",
          onClick: () =>
            void CommunitiesService.postBanCommunityMember({
              path: { community_id: cid, user_id: uid },
            }).then(
              () => {
                void qc.invalidateQueries({ queryKey: K.dir(cid) })
                void qc.invalidateQueries({ queryKey: K.group(cid) })
                void qc.invalidateQueries({ queryKey: K.groups })
                toast("已移出")
              },
              (e) => toast(msgErr(e)),
            ),
        },
      ],
    )
  return (
    <div className="members-scr">
      <SearchField value={q} onChange={setQ} placeholder="搜索成员" />
      {dq.isLoading ? (
        <Loading />
      ) : dq.error ? (
        <ErrorBlank error={dq.error} retry={() => void dq.refetch()} />
      ) : !groups.length ? (
        <div className="blank">没有找到</div>
      ) : (
        groups.map(([L, ms]) => (
          <div className="az-sec" key={L}>
            <div className="az-h">{L}</div>
            <div className="list">
              {ms.map((m) => {
                const mine = m.user_id === me.id
                const rl = roleName(m.role)
                const items: ActionBtn[] = []
                if (!mine && owner && m.role !== "OWNER")
                  items.push(
                    m.role === "MODERATOR"
                      ? {
                          label: "取消管理员",
                          onClick: () => setRole(m.user_id, "MEMBER"),
                        }
                      : {
                          label: "设为管理员",
                          onClick: () => setRole(m.user_id, "MODERATOR"),
                        },
                  )
                if (
                  !mine &&
                  ((owner && m.role !== "OWNER") ||
                    (g?.my_role === "MODERATOR" && m.role === "MEMBER"))
                )
                  items.push({
                    label: "移出群聊",
                    style: "danger",
                    onClick: () => remove(m.user_id, m.display_name),
                  })
                return (
                  <div
                    className={`mrow ${manage ? "has-m" : ""}`}
                    key={m.user_id}
                  >
                    <button
                      type="button"
                      className="pcell press"
                      disabled={mine}
                      onClick={() =>
                        void nav.push(
                          m.handle
                            ? { n: "person", id: m.handle }
                            : { n: "person", p: { userId: m.user_id } },
                        )
                      }
                    >
                      {mine ? (
                        <Av name={me.name} self src={me.avatarUrl} />
                      ) : (
                        <MAv
                          name={m.display_name}
                          id={m.user_id}
                          media={m.avatar_media_id}
                        />
                      )}
                      <span className="nm">
                        <b>
                          <span className="n">{m.display_name}</span>
                          {mine ? <span className="kind">我</span> : null}
                          {rl ? <span className="role">{rl}</span> : null}
                        </b>
                        {m.institution || m.headline ? (
                          <small>
                            {[m.institution, m.headline]
                              .filter(Boolean)
                              .join(" · ")}
                          </small>
                        ) : m.handle ? (
                          <small>@{m.handle}</small>
                        ) : null}
                      </span>
                    </button>
                    <span className="mr-act" />
                    {manage ? (
                      <span className="mr-m">
                        {items.length ? (
                          <button
                            type="button"
                            className="icon-btn"
                            aria-label={`管理 ${m.display_name}`}
                            onClick={() =>
                              openActions(m.display_name, undefined, [
                                ...items,
                                { label: "取消" },
                              ])
                            }
                          >
                            <Ico n="more" />
                          </button>
                        ) : null}
                      </span>
                    ) : null}
                  </div>
                )
              })}
            </div>
          </div>
        ))
      )}
    </div>
  )
}

/* 邀请成员 (V9 openInvite): send the invitation to people I can message, or hand out the link, code and QR */
function InviteSheet({ g }: { g: CommunityPublic }) {
  const qc = useQueryClient()
  const list = useChatList()
  const dir = useDirectory(g.id).data
  const inv = useQuery({
    queryKey: K.invite(g.id),
    queryFn: async () =>
      (
        await CommunitiesService.getCurrentInviteCode({
          path: { community_id: g.id },
        })
      ).data,
  })
  const [q, setQ] = useState("")
  const [sel, setSel] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const members = new Set((dir ?? []).map((m) => m.user_id))
  const seen = new Set<string>()
  const people = list.rows.filter((r) => {
    if (
      r.kind === "group" ||
      !r.peerId ||
      !r.canSend ||
      members.has(r.peerId) ||
      seen.has(r.peerId)
    )
      return false
    seen.add(r.peerId)
    return true
  })
  /* 好友 (互相关注) I have not talked to yet: the invitation opens the conversation */
  const friends = useFriendRows(list.rows)
  for (const f of friends)
    if (!members.has(f.peerId ?? "") && !seen.has(f.peerId ?? "")) {
      seen.add(f.peerId ?? "")
      people.push(f)
    }
  const nq = norm(q)
  const shown = nq ? people.filter((r) => norm(r.title).includes(nq)) : people
  const link = inv.data?.join_url ?? ""
  const code = inv.data?.code ?? ""
  const copy = (t: string, ok: string) =>
    void navigator.clipboard?.writeText(t).then(
      () => toast(ok, "check"),
      () => toast("无法访问剪贴板，请手动复制"),
    )
  /* one alert replaces the sheet; the sheet comes back with the new code */
  const revoke = () =>
    openAlert("换一个邀请码？", "现在的二维码和邀请码马上失效。", [
      { label: "取消" },
      {
        label: "换一个",
        style: "danger",
        onClick: () =>
          void CommunitiesService.postRevokeInviteCode({
            path: { community_id: g.id },
          }).then(
            (res) => {
              qc.setQueryData(K.invite(g.id), res.data)
              openInviteSheet(g)
              toast("换好了", "check")
            },
            (e) => toast(msgErr(e)),
          ),
      },
    ])
  const send = async () => {
    if (busy || !sel.length || !link) return
    setBusy(true)
    /* an invitation is a group card, not a bare link */
    const info: ShareInfo = {
      kind: "group",
      id: g.id,
      title: g.name,
      sub: `群聊 · 邀请码 ${code}`,
      link,
      note: `邀请你加入群聊。也可以在「消息」右上角的加号里输入邀请码 ${code}`,
    }
    const text = shareText(info)
    const json = shareJson(info)
    const targets = people.filter((r) => sel.includes(r.key))
    const res = await Promise.allSettled(
      targets.map((r) => sendToChat(qc, r, text, json)),
    )
    refreshLists(qc)
    setBusy(false)
    const ok = res.filter((x) => x.status === "fulfilled").length
    const failed = res.find(
      (x): x is PromiseRejectedResult => x.status === "rejected",
    )
    if (!failed) {
      await closeLayer()
      toast(`已把邀请发给 ${ok} 位好友`, "check")
    } else
      toast(
        ok
          ? `已发给 ${ok} 位；其余没有发出：${msgErr(failed.reason)}`
          : msgErr(failed.reason),
      )
  }
  return (
    <SheetFrame
      title="邀请成员"
      right={{
        label: sel.length ? `邀请（${sel.length}）` : "邀请",
        disabled: !sel.length || busy || !link,
        onClick: () => void send(),
      }}
    >
      <SearchField value={q} onChange={setQ} placeholder="搜索好友" />
      <div className="glist checks">
        {shown.length ? (
          shown.map((r) => {
            const on = sel.includes(r.key)
            return (
              <label className="row check-row" key={r.key}>
                <input
                  className="sr"
                  type="checkbox"
                  checked={on}
                  onChange={() =>
                    setSel((s) =>
                      on ? s.filter((k) => k !== r.key) : [...s, r.key],
                    )
                  }
                />
                <span className="cbx" aria-hidden="true">
                  <Ico n="check" />
                </span>
                <Av name={r.title} id={r.avId} cls="sm" />
                <span className="tx">
                  <b>{r.title}</b>
                  {r.handle ? <small>@{r.handle}</small> : null}
                </span>
              </label>
            )
          })
        ) : (
          <div className="row">
            <span className="tx">
              <b className="dim">
                {q
                  ? "没有匹配的好友"
                  : people.length
                    ? ""
                    : "可以发消息的人都已在群里"}
              </b>
            </span>
          </div>
        )}
      </div>
      <div className="sec-title">
        <span>邀请链接</span>
      </div>
      <div className="glist icons">
        <div className="row">
          <span className="gi">
            <Ico n="link" />
          </span>
          <span className="tx">
            <b className="mono">{link.replace(/^https?:\/\//, "") || "…"}</b>
          </span>
          <button
            type="button"
            className="link"
            disabled={!link}
            onClick={() => copy(link, "链接已复制")}
          >
            复制
          </button>
        </div>
        <div className="row">
          <span className="gi">
            <Ico n="key" />
          </span>
          <span className="tx">
            <b>邀请码</b>
            <small>{code || "…"} · 在「消息」右上角的加号里输入</small>
          </span>
          <button
            type="button"
            className="link"
            disabled={!code}
            onClick={() => copy(code, "邀请码已复制")}
          >
            复制
          </button>
        </div>
      </div>
      <div className="sec-title">
        <span>二维码</span>
      </div>
      <div className="qr-inline card">
        {link ? <QrSvg text={link} size={168} /> : <span className="qr" />}
        <div>
          <b>{g.my_alias || g.name}</b>
          <small>扫码即可加入</small>
          <div className="row2">
            <button
              type="button"
              className="btn gray sm"
              disabled={!link}
              onClick={() => saveQr(link, `${g.name}-二维码.png`, g.name)}
            >
              <Ico n="download" />
              保存
            </button>
            <button
              type="button"
              className="btn tinted sm"
              disabled={!link}
              onClick={() =>
                void closeLayer().then(() =>
                  openShare({
                    kind: "group",
                    id: g.id,
                    title: g.my_alias || g.name,
                    sub: `群聊 · ${g.member_count} 位成员 · 邀请码 ${code}`,
                    link,
                  }),
                )
              }
            >
              <Ico n="share" />
              分享
            </button>
          </div>
        </div>
      </div>
      {inv.error ? <p className="foot">{msgErr(inv.error)}</p> : null}
      {inv.data?.can_revoke ? (
        <button type="button" className="more-row" onClick={revoke}>
          换一个邀请码
        </button>
      ) : null}
    </SheetFrame>
  )
}
/** a sheet whose header button follows the content's state */
function SheetFrame({
  title,
  right,
  children,
}: {
  title: string
  right: { label: string; disabled?: boolean; onClick: () => void }
  children: ReactNode
}) {
  return (
    <Sheet title={title} right={right} snaps={[0.92]}>
      {children}
    </Sheet>
  )
}
export function openInviteSheet(g: CommunityPublic) {
  openLayer(<InviteSheet g={g} />, "sheet")
}

/* ---------------- 聊天设置 (direct and matching chats) ---------------- */
export function ChatInfoScreen({ r }: { r: Route }) {
  const id = String(r.id ?? "")
  const kind = r.p?.kind === "conn" ? "conn" : "dm"
  const nav = useNav()
  const me = useMe()
  const local = useLocal()
  const key = chatKey(kind, id)
  const row = useChatList().rows.find((x) => x.key === key)
  const qc = useQueryClient()
  const L = local.get(key)
  const name = row?.title || "对方"
  /* direct chats keep pin and mute on the server; matching chats on this device */
  const dmSet = async (
    patch: { pinned?: boolean; mute_mode?: "NONE" | "SILENT" },
    done?: string,
  ) => {
    try {
      await patchDmSetting(qc, id, patch)
      if (done) toast(done)
    } catch (e) {
      toast(msgErr(e))
    }
  }
  const pinned = kind === "dm" ? !!row?.pinned : !!L.pinned
  const muted = kind === "dm" ? !!row?.muted : !!L.muted
  const clear = () =>
    openAlert(
      "清空聊天记录？",
      "这个对话里的消息会从这台设备删除，无法恢复。",
      [
        { label: "取消" },
        {
          label: "清空",
          style: "danger",
          onClick: () => {
            if (kind === "conn") local.set(key, { clearedAt: Date.now() })
            else
              local.set(key, {
                clearedSeq: row?.lastSeq ?? 0,
                clearedAt: Date.now(),
              })
            toast("已清空")
          },
        },
      ],
    )
  return (
    <>
      <NavBar t="聊天设置" />
      <div className="scroll set-scroll">
        <button
          type="button"
          className="ci-who press"
          onClick={() =>
            row?.handle
              ? void nav.push({ n: "person", id: row.handle })
              : row?.peerId
                ? void nav.push({ n: "person", p: { userId: row.peerId } })
                : undefined
          }
        >
          <Av name={name} id={row?.avId ?? id} cls="lg" />
          <span>
            <b>{name}</b>
            <small>{row?.handle ? `@${row.handle}` : "查看主页"}</small>
          </span>
          <Ico n="chev" c="chev" />
        </button>
        <div className="glist set">
          <NRow
            icon="wallpaper"
            t="设置聊天背景"
            val={bgLabel(L.bg)}
            onClick={() => void chooseBackground(me.id, key)}
          />
        </div>
        <div className="glist set">
          <TRow
            t="置顶聊天"
            on={pinned}
            onChange={(v) => {
              const t = v ? "已置顶" : "已取消置顶"
              if (kind === "dm") void dmSet({ pinned: v }, t)
              else {
                local.set(key, { pinned: v })
                toast(t)
              }
            }}
          />
          <TRow
            t="消息免打扰"
            sub="收到消息时不提醒，在列表里显示铃铛"
            on={muted}
            onChange={(v) =>
              kind === "dm"
                ? void dmSet({ mute_mode: v ? "SILENT" : "NONE" })
                : local.set(key, { muted: v })
            }
          />
        </div>
        <div className="glist set">
          <button
            type="button"
            className="row center press danger"
            onClick={clear}
          >
            <span className="tx" style={{ flex: "none" }}>
              <b>清空聊天记录</b>
            </span>
          </button>
        </div>
      </div>
    </>
  )
}
