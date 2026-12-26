/* 主页: someone else's page — cover, avatar, name, bio, school (self-declared), featured tags, 「Tiro 眼中的 ta」 and what
   they need or offer. My own link opens 我的资料. Routes: {n:"person", id: handle} or {n:"person", p:{userId}}. */
import { useQuery, useQueryClient } from "@tanstack/react-query"
import { type ReactNode, type UIEvent, useState } from "react"
import {
  MarketplaceService,
  PersonaService,
  type ProfileCards,
  PublicProfilesService,
} from "@/client"
import { MEDIA_PX, useMediaUrl } from "../../api/base"
import { qk, useFollowSummary, useMe } from "../../api/me"
import { Ico } from "../../core/icons"
import { Av, Blank, Circle, Hdr, Loading } from "../../core/kit"
import {
  closeLayer,
  openAlert,
  openMenu,
  openSheet,
  toast,
} from "../../core/layers"
import { type Route, useNav } from "../../core/nav"
import { colorFor } from "../../core/util"
import { openShare } from "../msgs/share"
import { askThrough } from "../tiros/bump"
import { EditMeScreen } from "./EditMe"
import { FollowBtn } from "./Follows"
import "./people.css"
import {
  BOARDS,
  type BoardId,
  boardSummary,
  cardsEmpty,
  errText,
  INSIGHT_GROUPS,
  OFFER_LISTS,
  openMutualDm,
  pk,
  profileLink,
  refreshRelations,
  rememberHandle,
  useBlocks,
  useContactPeople,
  useHandleFor,
} from "./people"
import { TrustTags, trustKey, useTrust, verifySchool } from "./trust"

/* once the cover has scrolled away the bar turns solid and shows the name (V9) */
function onProfScroll(e: UIEvent<HTMLDivElement>) {
  const sc = e.currentTarget
  sc.closest(".prof")?.classList.toggle("scrolled", sc.scrollTop > 96)
}

function Shell({
  name,
  onMore,
  children,
}: {
  name: string
  onMore?: (el: HTMLButtonElement) => void
  children: ReactNode
}) {
  const nav = useNav()
  return (
    <>
      <div className="scroll prof-scroll" onScroll={onProfScroll}>
        {children}
      </div>
      <Hdr
        cls="clear prof-hd"
        l={
          <Circle
            icon="back"
            label="返回"
            cls="float"
            onClick={() => void nav.pop()}
          />
        }
        c={
          <div className="title-pill prof-title" aria-hidden="true">
            <b>{name}</b>
          </div>
        }
        r={
          onMore ? (
            <Circle
              icon="more"
              label="更多"
              cls="float"
              menu
              onClick={onMore}
            />
          ) : undefined
        }
      />
    </>
  )
}

function Head({
  self,
  colorId,
  cover,
  avatar,
  name,
  handle,
  headline,
  bio,
  org,
  orgs,
  tags,
  acts,
  children,
  uid,
}: {
  /** whose trust marks to show next to the tags and the school (app.trust) */
  uid?: string | null
  /** organizations that say this person is a member (signed in with their account) */
  orgs?: string[] | null
  self?: boolean
  colorId: string
  cover: string | null
  avatar: string | null
  name: string
  handle: string | null
  headline?: string | null
  bio?: string | null
  org?: string | null
  tags: string[]
  acts: ReactNode
  children?: ReactNode
}) {
  const trust = useTrust(uid)
  const qc = useQueryClient()
  return (
    <>
      <div
        className={`cover ${cover ? "has-img" : ""} ${self ? "c-self" : `c-${colorFor(colorId)}`}`}
      >
        {cover ? <img src={cover} alt="" /> : null}
      </div>
      <div className="ph-body">
        <div className="ph-row">
          <div className="ph-av">
            <Av name={name} id={colorId} src={avatar} cls="xl" self={self} />
          </div>
          <div className="ph-acts">{acts}</div>
        </div>
        <h1 className="ph-name">{name}</h1>
        {handle ? <p className="ph-handle">@{handle}</p> : null}
        {headline ? <p className="ph-headline">{headline}</p> : null}
        {bio ? <p className="ph-bio">{bio}</p> : null}
        {org ? (
          <p className="ph-org">
            <Ico n="org" />
            <span>{org}</span>
            {trust.data?.school_domain ? (
              <span className="pp-ver">学校邮箱已认证</span>
            ) : self ? (
              <button
                type="button"
                className="pp-unv link"
                onClick={() =>
                  void verifySchool(
                    () =>
                      void qc.invalidateQueries({ queryKey: trustKey(uid) }),
                  )
                }
              >
                自填 · 去认证
              </button>
            ) : (
              <span className="pp-unv">自填 · 未认证</span>
            )}
          </p>
        ) : null}
        {orgs?.length ? (
          <p className="ph-member">
            {orgs.map((o) => (
              <span key={o} className="pp-ver">
                {o} 会员
              </span>
            ))}
          </p>
        ) : null}
        {uid ? (
          <TrustTags uid={uid} tags={tags} self={self} />
        ) : tags.length ? (
          <div className="ph-tags">
            {tags.map((t) => (
              <span key={t} className="ptag">
                {t}
              </span>
            ))}
          </div>
        ) : null}
        {children}
      </div>
    </>
  )
}

interface InsightLine {
  id: string
  category: string
  text: string
  pending?: boolean
}
/* 「Tiro 眼中的 ta」: AI-generated lines, two groups */
function InsightsCard({
  own,
  items,
  pending,
  hint,
  onOpen,
}: {
  own: boolean
  items: InsightLine[]
  pending?: number
  hint?: string | null
  onOpen?: () => void
}) {
  const inner = (
    <>
      <span className="sec-h">
        <span className="pp-h">{own ? "Tiro 眼中的你" : "Tiro 眼中的 ta"}</span>
        {own && pending ? (
          <span className="pp-pend">
            <i />有 {pending} 条待确认
          </span>
        ) : own ? (
          <span className="ed">
            <Ico n="chev" />
          </span>
        ) : null}
      </span>
      {INSIGHT_GROUPS.map(([cat, title]) => {
        const xs = items.filter((i) => i.category === cat)
        return xs.length ? (
          <span className="pp-ins" key={cat}>
            <small>{title}</small>
            <span className="ph-tags">
              {xs.map((i) => (
                <span
                  key={i.id}
                  className={`ptag ${i.pending ? "pp-pending" : ""}`}
                >
                  {i.text}
                </span>
              ))}
            </span>
          </span>
        ) : null
      })}
      {!items.length && hint ? <span className="pp-hint">{hint}</span> : null}
    </>
  )
  return own ? (
    <button type="button" className="card press pp-card" onClick={onOpen}>
      {inner}
    </button>
  ) : (
    <div className="card pp-card">{inner}</div>
  )
}

function Boards({
  cards,
  own,
  onOpen,
}: {
  cards: ProfileCards | null | undefined
  own: boolean
  onOpen: (b: BoardId) => void
}) {
  const empty = cardsEmpty(cards)
  if (empty && !own) return <p className="pp-empty">ta 还没有留下什么</p>
  return (
    <div className="card pp-boards">
      {BOARDS.map(([b, t]) => {
        const s = boardSummary(cards, b)
        return (
          <button
            key={b}
            type="button"
            className="press pp-board"
            onClick={() => onOpen(b)}
          >
            <span className="pp-board-main">
              <b>{t}</b>
              <small className={s ? "" : "dim"}>
                {s || (own ? (empty ? "还没有填写" : "去填写") : "未填写")}
              </small>
            </span>
            <Ico n="chev" c="pp-chev" />
          </button>
        )
      })}
    </div>
  )
}

const safeUrl = (u?: string | null) => (u && /^https?:\/\//i.test(u) ? u : null)

function BoardDetail({
  cards,
  board,
}: {
  cards: ProfileCards | null | undefined
  board: BoardId
}) {
  if (board === "doing") {
    const d = cards?.doing
    const rows: [string, string][] = (
      [
        ["创业状态", d?.status],
        ["当前项目", d?.project],
        ["项目进度", d?.progress],
        ["我的角色", d?.role],
      ] as [string, string | null | undefined][]
    ).filter((r): r is [string, string] => !!r[1])
    if (!d?.summary && !rows.length)
      return <p className="foot pp-sheet">未填写</p>
    return (
      <div className="pp-sheet">
        {d?.summary ? (
          <p className="pp-note pp-note-lead">{d.summary}</p>
        ) : null}
        {rows.length ? (
          <div className="glist pp-gap">
            {rows.map(([k, v]) => (
              <div className="row" key={k}>
                <span className="tx">
                  <b>{k}</b>
                </span>
                <span className="val">{v}</span>
              </div>
            ))}
          </div>
        ) : null}
      </div>
    )
  }
  if (board === "help") {
    const h = cards?.help_wanted
    if (!h?.note && !h?.options?.length)
      return <p className="foot pp-sheet">未填写</p>
    return (
      <div className="pp-sheet">
        {h?.note ? <p className="pp-note pp-note-lead">{h.note}</p> : null}
        {h?.options?.length ? (
          <div className="ph-tags pp-gap-sm">
            {h.options.map((o) => (
              <span key={o} className="ptag">
                {o}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    )
  }
  const summary = cards?.can_offer?.summary
  const lists = OFFER_LISTS.filter(([k]) => cards?.can_offer?.[k]?.length)
  if (!summary && !lists.length) return <p className="foot pp-sheet">未填写</p>
  return (
    <div className="pp-sheet">
      {summary ? <p className="pp-note pp-note-lead">{summary}</p> : null}
      {lists.map(([k, , label]) => (
        <div key={k}>
          <div className="cap">{label}</div>
          <div className="glist">
            {(cards?.can_offer?.[k] ?? []).map((it, i) => {
              const url = safeUrl(it.url)
              return (
                <div className="row" key={`${k}${i}`}>
                  <span className="tx">
                    <b className="pp-wrap">{it.text}</b>
                    {url ? (
                      <small>
                        <a
                          className="link"
                          href={url}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          {url.replace(/^https?:\/\//i, "")}
                        </a>
                      </small>
                    ) : null}
                  </span>
                </div>
              )
            })}
          </div>
        </div>
      ))}
    </div>
  )
}

function openBoard(cards: ProfileCards | null | undefined, board: BoardId) {
  const title = BOARDS.find(([b]) => b === board)?.[1] ?? ""
  openSheet({
    title,
    left: null,
    right: { label: "完成", onClick: () => void closeLayer() },
    children: <BoardDetail cards={cards} board={board} />,
  })
}

/* ---------------- someone else's page ---------------- */
function OtherProfile({
  handle: h0,
  userId: u0,
}: {
  handle: string | null
  userId: string | null
}) {
  const me = useMe()
  const nav = useNav()
  const qc = useQueryClient()
  const resolved = useHandleFor(h0 ? null : u0)
  const handle = h0 ?? resolved.data ?? null
  const prof = useQuery({
    queryKey: pk.profile(handle ?? ""),
    enabled: !!handle,
    retry: false,
    queryFn: async () => {
      const v = (
        await PublicProfilesService.profilesGetPublicProfile({
          path: { handle: String(handle) },
          throwOnError: true,
        })
      ).data
      rememberHandle(v.user_id, v.handle)
      return v
    },
  })
  const blocks = useBlocks()
  const blockedBy = blocks.data?.find(
    (b) =>
      (u0 && b.user_id === u0) ||
      (handle && b.handle === handle) ||
      b.user_id === prof.data?.user_id,
  )
  const userId = prof.data?.user_id ?? u0 ?? blockedBy?.user_id ?? null
  const blocked = !!blockedBy
  const page = useQuery({
    queryKey: pk.page(userId ?? ""),
    enabled: !!userId && !blocked,
    retry: false,
    queryFn: async () =>
      (
        await PersonaService.getPersonPage({
          path: { user_id: String(userId) },
          throwOnError: true,
        })
      ).data,
  })
  const sum = useFollowSummary(blocked ? null : userId, 0)
  /* 12-12: 私信 shows once either of us follows the other; a conversation from before stays in 消息. */
  const contacts = useContactPeople(me.id)
  const contact = contacts.data?.find((c) => c.id === userId)
  const dmId = contact?.conversationId ?? null
  const dmContactId = contact?.contactId ?? null
  const [asking, setAsking] = useState(false)
  const avatar = useMediaUrl(prof.data?.avatar_media_id, MEDIA_PX.avatar)
  const cover = useMediaUrl(prof.data?.cover_media_id, MEDIA_PX.cover)
  const name =
    prof.data?.display_name ||
    page.data?.display_name ||
    page.data?.full_name ||
    blockedBy?.display_name ||
    (handle ? `@${handle}` : "")
  const s = sum.data

  const block = () => {
    if (!userId) return
    openAlert(
      `屏蔽 ${name}？`,
      "屏蔽后，对方看不到你的主页，不能给你发消息或关注你，你们之间的关注会解除。可以随时在 设置 › 隐私 › 屏蔽名单 中解除。",
      [
        { label: "取消" },
        {
          label: "屏蔽",
          style: "danger",
          onClick: async () => {
            try {
              await MarketplaceService.blockUser({
                body: { user_id: userId },
                throwOnError: true,
              })
              await qc.invalidateQueries({ queryKey: pk.blocks })
              // their summary is not readable any more; it is fetched again after 解除屏蔽
              qc.removeQueries({ queryKey: qk.followSummary(userId) })
              refreshRelations(qc, me.id)
              toast("已屏蔽")
            } catch (e) {
              toast(errText(e))
            }
          },
        },
      ],
    )
  }
  const unblock = async () => {
    if (!userId) return
    try {
      await MarketplaceService.unblockUser({
        path: { user_id: userId },
        throwOnError: true,
      })
      await qc.invalidateQueries({ queryKey: pk.blocks })
      refreshRelations(qc, me.id, userId)
      void qc.invalidateQueries({ queryKey: pk.profile(handle ?? "") })
      toast("已解除屏蔽")
    } catch (e) {
      toast(errText(e))
    }
  }
  const share = () =>
    handle &&
    openShare({
      kind: "profile",
      id: handle,
      title: name,
      sub: `@${handle}`,
      link: profileLink(handle),
    })
  const onMore = (el: HTMLButtonElement) =>
    openMenu(
      el,
      blocked
        ? [{ icon: "block", label: "解除屏蔽", onClick: () => void unblock() }]
        : [
            ...(handle
              ? [{ icon: "share" as const, label: "分享", onClick: share }]
              : []),
            ...(handle ? (["sep"] as const) : []),
            { icon: "block", label: "屏蔽", onClick: block, danger: true },
          ],
    )

  const waiting =
    (!!handle && prof.isPending) ||
    (!h0 && resolved.isPending) ||
    blocks.isPending
  if (waiting)
    return (
      <Shell name="">
        <Loading />
      </Shell>
    )
  const gone =
    !blocked &&
    ((handle && prof.isError) || (!handle && (page.isError || !userId)))
  if (gone)
    return (
      <Shell name="">
        <div className="ph-body pp-gone">
          <Blank title="主页不存在">
            可能是对方没有公开主页、已注销，或你们之间有屏蔽。
          </Blank>
        </div>
      </Shell>
    )
  if (!userId)
    return (
      <Shell name="">
        <Loading />
      </Shell>
    )

  const tags = page.data?.featured_tags?.length
    ? page.data.featured_tags
    : (prof.data?.tags ?? []).map((t) => t.text).slice(0, 3)
  /* 12-12: 关注了就能私信（单向也行）: the server makes us contacts and opens the conversation */
  const mutual = !blocked && !!(s?.mutual || s?.i_follow || s?.follows_me)
  const openDm = async () => {
    if (!userId || asking) return
    setAsking(true)
    try {
      const c = await openMutualDm(qc, userId)
      if (!c.conversation_id) throw new Error("私信没打开，请稍后再试")
      void nav.push({
        n: "chat",
        id: String(c.conversation_id),
        p: { kind: "dm", contactId: c.id },
      })
    } catch (e) {
      toast(errText(e))
    } finally {
      setAsking(false)
    }
  }
  const acts = blocked ? (
    <button
      type="button"
      className="btn line sm"
      onClick={() => void unblock()}
    >
      解除屏蔽
    </button>
  ) : (
    <>
      {mutual && dmId ? (
        <button
          type="button"
          className="btn line sm"
          onClick={() =>
            void nav.push({
              n: "chat",
              id: String(dmId),
              p: dmContactId
                ? { kind: "dm", contactId: dmContactId }
                : { kind: "dm" },
            })
          }
        >
          私信
        </button>
      ) : mutual ? (
        <button
          type="button"
          className="btn line sm"
          onClick={() => void openDm()}
        >
          私信
        </button>
      ) : null}
      {mutual && userId ? (
        <button
          type="button"
          className="btn line sm"
          disabled={asking}
          onClick={() => {
            setAsking(true)
            void askThrough(qc, userId, "想约你聊聊", null).then((ok) => {
              setAsking(false)
              if (ok) nav.switchTab("tiros")
            })
          }}
        >
          {asking ? "正在写" : "让 Tiro 去问"}
        </button>
      ) : null}
      <FollowBtn
        userId={userId}
        name={name}
        iFollow={!!s?.i_follow}
        followsMe={!!s?.follows_me}
      />
    </>
  )

  return (
    <Shell name={name} onMore={onMore}>
      <Head
        uid={blocked ? null : userId}
        colorId={userId}
        cover={blocked ? null : cover}
        avatar={blocked ? null : avatar}
        name={name}
        handle={handle ?? blockedBy?.handle ?? null}
        headline={blocked ? null : prof.data?.headline}
        bio={blocked ? null : prof.data?.bio}
        org={blocked ? null : prof.data?.institution}
        orgs={
          blocked ? null : (prof.data as { orgs?: string[] } | undefined)?.orgs
        }
        tags={blocked ? [] : tags}
        acts={acts}
      >
        {!blocked && s?.follows_me ? (
          <p className="ph-fm">{s.i_follow ? "你们互相关注" : "关注了你"}</p>
        ) : null}
        {!blocked && page.data?.insights?.length ? (
          <InsightsCard own={false} items={page.data.insights} />
        ) : null}
        {!blocked && page.data && !page.data.cards_hidden ? (
          <Boards
            cards={page.data.cards}
            own={false}
            onOpen={(b) => openBoard(page.data?.cards, b)}
          />
        ) : null}
      </Head>
      {blocked ? <Blank>你已屏蔽对方</Blank> : null}
    </Shell>
  )
}

export function PersonScreen({ r }: { r: Route }) {
  const me = useMe()
  const handle = r.id ?? null
  const userId = typeof r.p?.userId === "string" ? r.p.userId : null
  if (
    me.ready &&
    ((handle && handle === me.handle) || (userId && userId === me.id))
  )
    return <EditMeScreen />
  return (
    <OtherProfile key={`${handle}|${userId}`} handle={handle} userId={userId} />
  )
}
