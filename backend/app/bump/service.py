"""Carrying one matter between two Tiros (碰一下).

A person tells their own Tiro the truth in the usual chat. Tiro lists what
could be passed on and what stays; nothing leaves until the owner confirms the
list. The other person's Tiro brings it up in *their* chat. When both sides
have confirmed something, a program (no model) works out what fits both.

Meeting up, asking someone to join a project (招人) and making up after a
quarrel are the same steps with a different ``mode``.
"""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_
from sqlalchemy import text as sql_text
from sqlmodel import Session, col, select

from app.agent.models import (
    AgentMessage,
    AgentPreference,
    AgentSession,
    MemoryItem,
    utc_now,
)
from app.agent.set_aside import in_use
from app.bump import calendar, daily, inner, match, rules
from app.bump import listen as L
from app.bump.models import AgentBump
from app.community.models import Community, CommunityMembership
from app.compliance import moderation
from app.content.models import Follow
from app.content.service import (
    hidden_author_ids,
    names_for,
    visible_public_profiles,
)
from app.messaging.contacts import ensure_contact
from app.messaging.models import ContactRelation, DirectConversation
from app.messaging.schemas import DirectMessageCreate
from app.messaging.service import MessagingError, send_direct_message
from app.models import User

logger = logging.getLogger(__name__)
CN_TZ = ZoneInfo("Asia/Shanghai")
OPEN = ("INVITED", "SLIP", "STUCK")
TTL = timedelta(days=3)
MAX_PER_DAY = 10
MAX_ROUNDS = 4
DRAFT, CARD, SPLIT = "bump_draft", "bump", "bump_split"
THING = "心事 · "  # title of a talk about one feeling (app/bump/things.py); same in frontend data.ts

# worth asking the listener at all; it can still answer "just chatting", and
# the message then goes on to the normal agent
ACTIONABLE = re.compile(
    r"约|见个?面|见一面|一起|喊|叫上|[想要]叫|问问|问一?下|去问|问.{1,12}(要不要|愿不愿意|有没有空|有空|想不想)|和好|说开|道歉|吃|喝|看展|看电影|玩|打球|散步|聊聊|认识一?下|想认识|拉.{0,12}入伙|邀请"
    # a favour either way: borrow, teach, help, go along, buy, say thanks
    r"|(想|要|帮我|能不能|能否|可不可以|让|请|找|麻烦).{0,14}(借|还|教|学|帮|陪|送|接|替|买|卖|带|给|听|讲|拍|剪|看看|道谢|谢谢|感谢|说一声)"
)
ELSEWHERE = re.compile(
    r"^【|帮我查|查一下|搜一下|上网查|发出去|发布|是谁|怎么样的人|主页"
)
# 「约王可吃饭」 with nobody of that name here. Only what looks like a person's name: a common surname, 小X, 老X or
# Latin letters; 「叫外卖」「问问老师」「约教室」 are for the normal agent.
_SURNAME = "王李张刘陈杨赵黄周吴徐孙胡朱林何郭罗梁宋郑谢韩唐冯于董萧程曹袁邓许傅沈曾彭吕苏卢蒋蔡贾丁魏薛叶阎余潘杜戴夏钟汪田任姜范石姚谭廖邹熊陆郝孔白崔康毛邱秦江史顾侯邵孟龙万段雷钱汤尹黎易武乔贺赖龚文小老阿"
STRANGER = re.compile(
    r"(?:想|要|帮我|替我|去)(?:约|喊|叫上?|问问|邀请)(?!老师|老板|小时|小红书|小程序|文件|文章|高铁|白天|江边|万一)(["
    + _SURNAME
    + r"][\u4e00-\u9fff]{1,2}?|[A-Za-z]{2,12})(?=一起|周|下周|今|明|后天|去|吃|喝|看|打|聊|见|要不要|愿|有没有|来|加入|$)"
)


ANSWER = re.compile(
    r"^(?:可以|行|好|不|没|去|来|愿意|想|改|换|那|周|下周|今|明|后天|晚|早|下午|上午|中午|我|抱歉|最近|有空|OK|ok|嗯|都)"
)


class BumpError(ValueError):
    def __init__(self, code: str, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status_code = code, message, status_code


def now_cn() -> datetime:
    return datetime.now(CN_TZ).replace(tzinfo=None)


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=UTC)


# ---------- who can be asked ----------
def known_ids(session: Session, user_id: uuid.UUID) -> set[uuid.UUID]:
    """People the user follows or is followed by, and members of the groups
    they are in (met face to face: scan the group's code). Blocks excluded."""

    out = _met(session, user_id) | set(
        session.exec(
            select(Follow.followee_id).where(Follow.follower_id == user_id)
        ).all()
    )
    out -= hidden_author_ids(session, user_id) | {user_id}
    if not out:
        return out
    return set(
        session.exec(
            select(User.id).where(col(User.id).in_(out), col(User.is_active).is_(True))
        ).all()
    )


def _met(session: Session, user_id: uuid.UUID) -> set[uuid.UUID]:
    """People who chose this user in some way: they follow them, are contacts,
    or share a group. A one-way follow does not make the follower one."""

    out = set(
        session.exec(
            select(Follow.follower_id).where(Follow.followee_id == user_id)
        ).all()
    )
    for low, high in session.exec(
        select(ContactRelation.user_low_id, ContactRelation.user_high_id).where(
            ContactRelation.status == "ACCEPTED",
            or_(
                ContactRelation.user_low_id == user_id,
                ContactRelation.user_high_id == user_id,
            ),
        )
    ).all():
        out.add(high if low == user_id else low)
    mine = (
        select(CommunityMembership.community_id)
        .join(Community, col(Community.id) == col(CommunityMembership.community_id))
        .where(
            CommunityMembership.user_id == user_id,
            CommunityMembership.status == "ACTIVE",
            Community.status == "ACTIVE",
        )
    )
    out |= set(
        session.exec(
            select(CommunityMembership.user_id).where(
                CommunityMembership.status == "ACTIVE",
                col(CommunityMembership.community_id).in_(mine),
            )
        ).all()
    )
    return out


def _shared(
    session: Session, user_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[str]]:
    """Daily answers these people let 「认识的人」 see, and this user is one."""

    met = _met(session, user_id) - hidden_author_ids(session, user_id)
    return daily.shared(session, [i for i in ids if i in met])


def can_ask(session: Session, user_id: uuid.UUID, peer_id: uuid.UUID) -> bool:
    """Someone known, or someone find_people may show: a public page whose
    owner left recommendations on."""

    if user_id == peer_id:
        return False
    if peer_id in known_ids(session, user_id):
        return True
    peer = session.get(User, peer_id)
    return bool(
        peer
        and peer.is_active
        and visible_public_profiles(session, user_id, [peer_id], recommend=True)
    )


def _called(name: str) -> list[str]:
    """How people write a name: whole, or without the family name."""

    name = name.strip()
    out = [name] if len(name) >= 2 else []
    if re.fullmatch(r"[\u4e00-\u9fff]{3}", name):
        out.append(name[1:])
    return out


def named_people(
    session: Session, user_id: uuid.UUID, text: str
) -> list[dict[str, Any]]:
    ids = known_ids(session, user_id)
    names = names_for(session, user_id, ids)
    hits = [
        (uid, name, page)
        for uid, (name, page) in names.items()
        if any(c in text for c in _called(name))
    ]
    # 「林夏天」 beats 「林夏」 when the longer one is what was written
    hits = [
        h
        for h in hits
        if not any(h[1] != o[1] and h[1] in o[1] and o[1] in text for o in hits)
    ]
    said = _shared(session, user_id, [h[0] for h in hits[:6]])
    return [_person(uid, name, page, said.get(uid)) for uid, name, page in hits[:6]]


def _person(
    uid: uuid.UUID, name: str, page: Any, said: list[str] | None = None
) -> dict[str, Any]:
    """Only what the page already shows to everyone: a natural reason to meet
    comes from here, never from something Tiro asked on someone's behalf."""

    pub = []
    if page:
        pub = [
            t
            for t in ((page.headline or "").strip(), (page.bio or "").strip()[:80])
            if t
        ]
    return {
        "id": str(uid),
        "name": name,
        "pub": list(dict.fromkeys([*(said or []), *pub])),
    }


def _one(session: Session, viewer: uuid.UUID, uid: uuid.UUID) -> dict[str, Any]:
    name, page = names_for(session, viewer, [uid])[uid]
    return _person(uid, name, page, _shared(session, viewer, [uid]).get(uid))


# ---------- the Tiro chat ----------
def tiro_session(
    session: Session, owner_id: uuid.UUID, session_id: uuid.UUID | None = None
) -> AgentSession:
    if session_id:
        chat = session.get(AgentSession, session_id)
        if chat and chat.owner_id == owner_id and chat.status == "ACTIVE":
            return chat
    chat = session.exec(
        select(AgentSession)
        .where(
            AgentSession.owner_id == owner_id,
            AgentSession.status == "ACTIVE",
            # what arrives belongs in the main talk, not in one about a feeling
            func.coalesce(AgentSession.title, "").not_like(f"{THING}%"),
        )
        .order_by(col(AgentSession.last_active_at).desc())
    ).first()
    if chat is None:
        chat = AgentSession(owner_id=owner_id)
        session.add(chat)
        session.flush()
    return chat


def _say(
    session: Session,
    owner_id: uuid.UUID,
    text: str,
    card: dict[str, Any],
    session_id: uuid.UUID | None = None,
) -> AgentMessage:
    chat = tiro_session(session, owner_id, session_id)
    session.flush()
    session.refresh(chat, with_for_update=True)
    chat.last_message_seq += 1
    chat.last_active_at = utc_now()
    message = AgentMessage(
        session_id=chat.id, run_id=None, seq=chat.last_message_seq,
        role="assistant", content=text, content_json=card,
    )  # fmt: skip
    session.add(chat)
    session.add(message)
    session.flush()
    return message


def _patch(session: Session, message: AgentMessage, **values: Any) -> None:
    message.content_json = {**(message.content_json or {}), **values}
    session.add(message)


# ---------- one turn in the chat ----------
def _expired(bump: AgentBump) -> bool:
    return bump.status in OPEN and _aware(bump.updated_at) < utc_now() - TTL


def _mine(bump: AgentBump, user_id: uuid.UUID) -> bool:
    return user_id in (bump.sender_id, bump.recipient_id)


def _waiting(session: Session, user_id: uuid.UUID) -> AgentBump | None:
    rows = session.exec(
        select(AgentBump)
        .where(AgentBump.recipient_id == user_id, AgentBump.status == "INVITED")
        .order_by(col(AgentBump.created_at).desc())
    ).all()
    hidden = hidden_author_ids(session, user_id)
    return next(
        (r for r in rows if not _expired(r) and r.sender_id not in hidden), None
    )


def _said_no(session: Session, user_id: uuid.UUID, peer: uuid.UUID) -> bool:
    """The last thing I asked this person came back as a no."""

    last = session.exec(
        select(AgentBump.status)
        .where(AgentBump.sender_id == user_id, AgentBump.recipient_id == peer)
        .order_by(col(AgentBump.created_at).desc())
    ).first()
    return last == "DECLINED"


def _peer(bump: AgentBump, user_id: uuid.UUID) -> uuid.UUID:
    return bump.recipient_id if bump.sender_id == user_id else bump.sender_id


SOMEONE = "有人"
# the one who says no may leave the door open; nobody else says it for them
LATER = "换个时间可以"


def veiled(bump: AgentBump, user_id: uuid.UUID) -> bool:
    """This person was asked without a name and has not said the matter suits
    them. Stays so after a no: they never learn who it was."""

    return bool(bump.ask) and not bump.known and bump.recipient_id == user_id


def seen_result(bump: AgentBump, user_id: uuid.UUID, peer: str) -> dict[str, Any]:
    """The slip in this person's words: 「你」 is them, the other one by name."""

    a, b = ("你", peer) if bump.sender_id == user_id else (peer, "你")
    if bump.result and told_only(bump):
        line = f"{peer}知道了。" if a == "你" else asked(bump, peer)
        return {**bump.result, "line": line, "sub": "", "title": line.rstrip("。")}
    return rules.seen(bump.result or {}, a, b)


def told_only(bump: AgentBump) -> bool:
    """「帮我跟妈妈说一声……」: a message to hand over, with nothing to agree to."""

    return any(i.get("tell") for i in bump.sender_items)


def asked(bump: AgentBump, who: str) -> str:
    """The matter as the recipient's Tiro puts it when it has no better way: from the list, not from the words."""

    today = now_cn().date()
    act = next((i["act"] for i in bump.sender_items if i["kind"] == "act"), "见一面")
    if told_only(bump):
        return f"{who}让我跟你说一声：{act.removeprefix(who)}。"
    act = rules.seen(rules.deed(act, rules.ONE, rules.TWO), who, "你")
    when = "、".join(
        rules.win_words(w, today) for w in calendar.wins_of(bump.sender_items)
    )
    if act.startswith("你"):
        line = f"{who}想请{act}" + (f"，{when}" if when else "")
    elif act.startswith(who):
        line = f"{who}想{when}{act.removeprefix(who)}"
    elif act.startswith("回"):
        line = f"{who}想{when}{act}"
    else:
        line = f"{who}想{when}和你一起{act}"
    return f"{line}，你看可以吗？"


def line_for(bump: AgentBump, user_id: uuid.UUID, peer: str) -> str:
    """bump.line may be the sender's own words: only they get to read those."""

    own = any(i.get("open") for i in bump.sender_items)
    if veiled(bump, user_id):
        return asked(bump, SOMEONE) if own else bump.ask
    return asked(bump, peer) if own and bump.recipient_id == user_id else bump.line


def _deal_line(bump: AgentBump, user_id: uuid.UUID, peer: str) -> str:
    return seen_result(bump, user_id, peer).get("line") or line_for(bump, user_id, peer)


def _memory_texts(session: Session, user_id: uuid.UUID) -> list[dict[str, str]]:
    preference = session.get(AgentPreference, user_id)
    if preference is not None and not preference.use_memory:
        return []
    now = utc_now()
    rows = session.exec(
        select(MemoryItem)
        .where(
            MemoryItem.owner_id == user_id,
            MemoryItem.confirmation_status == "CONFIRMED",
            col(MemoryItem.revoked_at).is_(None),
            in_use(),
        )
        .order_by(col(MemoryItem.created_at).desc())
        .limit(12)
    ).all()
    out = []
    for row in rows:
        if row.valid_until and _aware(row.valid_until) <= now:
            continue
        text = str(row.content.get("text") or row.content.get("summary") or "").strip()
        if text:
            out.append({"id": str(row.id), "kind": row.memory_type, "text": text[:80]})
    return out


_NTH = re.compile(r"第([一二三四五1-5])(?:个|位)|(他|她|TA|ta|这个人|这位)")


def _on_card(
    session: Session, user_id: uuid.UUID, card: dict[str, Any], text: str
) -> list[dict[str, Any]]:
    """Who on the last search card the user means."""

    if not re.search(r"问|约|找|请|叫|拉|邀|联系|去说", text):
        return []
    rows = card.get("candidates") or []
    got = _NTH.search(text)
    hit = [p for p in rows if any(c in text for c in _called(str(p.get("name") or "")))]
    if not hit and got:
        n = (
            "一二三四五".find(got.group(1))
            if got.group(1) and not got.group(1).isdigit()
            else int(got.group(1) or 1) - 1
        )
        if got.group(1) or len(rows) == 1:
            hit = rows[n : n + 1]
    ids = [uuid.UUID(p["user_id"]) for p in hit[:1]]
    return [_one(session, user_id, i) for i in ids if can_ask(session, user_id, i)]


def _plain_draft(person: dict[str, Any], need: str) -> tuple[str, dict[str, Any]]:
    """The need as typed, when the listener could not take it apart."""

    today = now_cn().date()
    mode = "team" if L.is_team(need) else "meet"
    take = [rules.clean({"kind": "want"}, today)]
    if "认识" in need[:12]:
        take.append(rules.clean({"kind": "act", "act": "认识一下"}, today))
    elif mode == "team":
        take += rules.team_need(need, today)
    if len(take) == 1:
        try:
            take.append(
                rules.clean({"kind": "detail", "text": need.strip()[:24]}, today)
            )
        except ValueError, KeyError:
            pass
    return f"这样跟{person['name']}的 Tiro 说行吗？", {
        "type": DRAFT, "status": "draft", "who": person["id"], "name": person["name"],
        "mode": mode, "take": take, "keep": [], "bump_id": None,
    }  # fmt: skip


def _user_says(
    session: Session, chat_id: uuid.UUID, before_seq: int
) -> list[AgentMessage]:
    return list(
        session.exec(
            select(AgentMessage)
            .where(AgentMessage.session_id == chat_id, AgentMessage.seq < before_seq)
            .order_by(col(AgentMessage.seq).desc())
            .limit(8)
        ).all()
    )[::-1]


def _inner(
    session: Session, user_id: uuid.UUID, text: str, before: list[AgentMessage]
) -> tuple[str, dict[str, Any]] | None:
    """One turn of talking it over with one's own Tiro."""

    kinds = (inner.TYPE, SPLIT)
    talk: list[AgentMessage] = []
    # this talk only: back to the last reply that was about something else
    for m in reversed(before):
        if m.role == "assistant" and (m.content_json or {}).get("type") not in kinds:
            break
        talk.insert(0, m)
    me = names_for(session, user_id, [user_id])[user_id][0]
    out = inner.talk(
        text,
        [{"r": "me" if m.role == "user" else "bot", "t": m.content[:200]} for m in talk],
        me,
        sum(m.role == "assistant" for m in talk),
    )  # fmt: skip
    L.bill(session, user_id)
    if out is None:
        return None
    if not out["card"]:
        return out["say"], {"type": inner.TYPE}
    said = "\n".join([m.content for m in talk if m.role == "user"] + [text])
    people = named_people(session, user_id, said)
    return out["say"], {
        "type": SPLIT, **out["card"], "ask": inner.to_ask(out["card"]["want"]),
        "who": people[0]["id"] if len(people) == 1 else None,
        "name": people[0]["name"] if len(people) == 1 else None,
    }  # fmt: skip


def hear(
    session: Session,
    *,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    seq: int,
    text: str,
    force_peer: uuid.UUID | None = None,
    sky: bool = False,
) -> tuple[str, dict[str, Any]] | None:
    """The reply and card when this message is about another person; None when
    it is for the normal agent."""

    text = text.strip()
    if not text or len(text) > 400 or (ELSEWHERE.search(text) and not force_peer):
        return None
    before = _user_says(session, session_id, seq)
    # the tap questions may have come in between
    last = next(
        (
            m
            for m in reversed(before)
            if m.role == "assistant"
            and (m.content_json or {}).get("type") not in ("profile_quiz", daily.TYPE)
        ),
        None,
    )
    cj = dict((last.content_json if last else None) or {})
    draft_msg = (
        last if cj.get("type") == DRAFT and cj.get("status") == "draft" else None
    )
    bump = None
    if draft_msg is not None and cj.get("bump_id"):
        bump = session.get(AgentBump, uuid.UUID(cj["bump_id"]))
    elif cj.get("type") == CARD:
        bump = session.get(AgentBump, uuid.UUID(cj["bump_id"]))
    if bump is not None and (
        not _mine(bump, user_id)
        or bump.status not in OPEN
        or _expired(bump)
        or (bump.status == "INVITED" and bump.sender_id == user_id)
    ):
        bump = None
        draft_msg = None if cj.get("bump_id") else draft_msg
    if force_peer:
        people, bump, draft_msg = [_one(session, user_id, force_peer)], None, None
    else:
        people = named_people(session, user_id, text)
    if not force_peer:
        from app.bump import heart

        if got := heart.heard(session, user_id, people, text):
            return got
    need, picked = "", False
    if not people and cj.get("type") == "people_search":
        # 「帮我问问第一个」 right after a search: the need is the search itself
        people = _on_card(session, user_id, cj, text)
        picked, need = bool(people), str(cj.get("query") or "")
    if bump is None:
        # an invitation further up in the chat, answered by name
        for person in people:
            bump = open_between(session, user_id, uuid.UUID(person["id"]))
            if bump is not None and veiled(bump, user_id):
                bump = None  # must not give away who asked
            if (
                bump is not None
                and bump.status == "INVITED"
                and bump.sender_id == user_id
            ):
                bump = None
            if bump is not None:
                break
    if (
        bump is None
        and draft_msg is None
        and not people
        # in the middle of talking something over: 「就是不想去了」 is about that
        and cj.get("type") not in (inner.TYPE, SPLIT)
        and (ANSWER.search(text) or not before and not inner.MIND.search(text))
    ):
        # the invitation is in another conversation, or some messages up
        bump = _waiting(session, user_id)
    if (
        draft_msg is not None
        and people
        and cj.get("who") not in {p["id"] for p in people}
    ):
        draft_msg = None  # talking about someone else now
    if bump is not None:
        peer_id = _peer(bump, user_id)
        if people and veiled(bump, user_id):
            bump = None  # names someone: not an answer to a question without a name
        elif people and str(peer_id) not in {p["id"] for p in people}:
            bump = None
    draft = (
        {"who": cj["who"], "mode": cj["mode"], "take": cj["take"], "keep": cj["keep"]}
        if draft_msg is not None
        else None
    )
    musing = bool(L.GUESS.search(text) and (people or re.search("他|她|TA|ta", text)))
    if not (draft or bump or force_peer):
        on = cj.get("type") in (inner.TYPE, SPLIT)
        if on and inner.REST.search(text):
            return inner.RESTED, {}
        # app.bump.sky lights lamps instead of talking it over
        if not sky and not inner.GO.search(text) and (
            on or inner.MIND.search(text) and not musing
        ):  # fmt: skip
            got = _inner(session, user_id, text, before)
            if got is not None:
                return got
        if not people:
            got = STRANGER.search(text)
            if got and not L.TEAMY.search(got.group(1)):
                return (
                    f"我这儿还没有「{got.group(1)}」。你们互相关注，或者进同一个群，我就能去找 TA 的 Tiro 了。",
                    {"type": "bump_who"},
                )
            if not musing:
                return None
        elif not (
            picked
            or ACTIONABLE.search(text)
            or musing
            or L.TEAMY.search(text)
            or L.WHY_NO.search(text)
            and any(_said_no(session, user_id, uuid.UUID(p["id"])) for p in people[:3])
        ):
            return None
    if (
        bump is None
        and draft is None
        and L.WHY_NO.search(text)
        and any(_said_no(session, user_id, uuid.UUID(p["id"])) for p in people[:3])
    ):
        return L.NO_WHY, {}
    deal = None
    if bump is not None:
        peer = _one(session, user_id, _peer(bump, user_id))
        if veiled(bump, user_id):
            peer = {"id": peer["id"], "name": "对方", "pub": []}
            people = [peer]
        people = people or [peer]
        deal = {
            "other": peer["id"], "name": peer["name"],
            "mode": bump.mode,
            "line": line_for(bump, user_id, "") if veiled(bump, user_id) else _deal_line(bump, user_id, peer["name"]),
        }  # fmt: skip
    elif draft and not people:
        people = [_one(session, user_id, uuid.UUID(str(draft["who"])))]
    me = names_for(session, user_id, [user_id])[user_id][0]
    clock = now_cn()
    heard = L.listen(
        f"{text}（我要找的是：{need[:200]}）" if need else text,
        {
            "me": me, "people": people, "deal": deal, "draft": draft,
            "memory": [] if sky else _memory_texts(session, user_id), "clock": f"{clock:%H:%M}",
            "turns": [
                {"r": "me" if m.role == "user" else "bot", "t": m.content[:160]}
                for m in before[-6:]
            ],
        },
        clock.date(),
    )  # fmt: skip
    L.bill(session, user_id)
    say, do = str(heard["say"]), heard["do"]
    if heard.get("split") and do == "chat":
        who = heard.get("who") if len(people) == 1 else None
        return say, {
            "type": SPLIT,
            **heard["split"],
            "ask": "找个时间聊聊",
            "who": who or (people[0]["id"] if len(people) == 1 else None),
        }
    if do == "decline" and bump is not None:
        return say, {"type": CARD, "bump_id": str(bump.id), "ask_no": True}
    if do == "ask" and len(people) > 1:
        return say, {"type": "bump_who", "options": [{"id": p["id"], "name": p["name"]} for p in people], "text": text}  # fmt: skip
    if picked and (do != "draft" or not heard.get("take")):
        return _plain_draft(people[0], need)
    if do != "draft" or not heard.get("take"):
        return (say, {}) if (draft or force_peer) and do != "chat" else None
    who = str(heard["who"])
    if draft_msg is not None:
        session.refresh(draft_msg, with_for_update=True)
        if (draft_msg.content_json or {}).get("status") != "draft":
            return "刚才那份已经处理了，这句没赶上。要改的话，等 TA 回话时跟我说。", {}
        _patch(session, draft_msg, status="replaced")
    if had := calendar.clash(
        session, user_id, calendar.wins_of(heard["take"]), clock.date()
    ):
        say = f"{say}\n你{had}，别撞了。"
    if bump is not None and veiled(bump, user_id):
        who = ""  # the client sees this card; send_draft reads the peer from the bump
    return say, {
        "type": DRAFT, "status": "draft", "who": who,
        "name": next((p["name"] for p in people if p["id"] == str(heard["who"])), ""),
        "mode": heard["mode"], "take": heard["take"], "keep": heard["keep"],
        "bump_id": str(bump.id) if bump is not None else None,
        "known": bool(who) and uuid.UUID(who) in known_ids(session, user_id),
    }  # fmt: skip


# ---------- moving a bump ----------
def open_between(session: Session, a: uuid.UUID, b: uuid.UUID) -> AgentBump | None:
    rows = session.exec(
        select(AgentBump)
        .where(
            col(AgentBump.status).in_(OPEN),
            or_(
                (col(AgentBump.sender_id) == a) & (col(AgentBump.recipient_id) == b),
                (col(AgentBump.sender_id) == b) & (col(AgentBump.recipient_id) == a),
            ),
        )
        .order_by(col(AgentBump.created_at).desc())
    ).all()
    return next((r for r in rows if not _expired(r)), None)


def _locked(session: Session, bump_id: uuid.UUID, user_id: uuid.UUID) -> AgentBump:
    statement = select(AgentBump).where(AgentBump.id == bump_id)
    if session.get_bind().dialect.name != "sqlite":
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    bump = session.exec(statement).first()
    if bump is None or not _mine(bump, user_id):
        raise BumpError("BUMP_NOT_FOUND", "没有找到这件事", 404)
    if _expired(bump):
        bump.status = "EXPIRED"
        session.add(bump)
        session.commit()
    if _peer(bump, user_id) in hidden_author_ids(session, user_id):
        raise BumpError("BUMP_NOT_FOUND", "没有找到这件事", 404)
    return bump


def _pair_lock(session: Session, a: uuid.UUID, b: uuid.UUID) -> None:
    """Two people can press 「带去问」 to each other in the same second."""

    if session.get_bind().dialect.name == "postgresql":
        key = (a.int ^ b.int) & 0x7FFF_FFFF_FFFF_FFFF
        session.connection().execute(
            sql_text("SELECT pg_advisory_xact_lock(:k)"), {"k": key}
        )


def _still(bump: AgentBump) -> None:
    if bump.status not in OPEN:
        raise BumpError("BUMP_CLOSED", "这件事已经结束了", 409)


def _short(session: Session, viewer: uuid.UUID, uid: uuid.UUID) -> str:
    return names_for(session, viewer, [uid])[uid][0]


def _invite(
    session: Session, user_id: uuid.UUID, peer_id: uuid.UUID,
    mode: str, items: list[dict[str, Any]], word: str, line: str, ask: str = "",
) -> AgentBump:  # fmt: skip
    if not can_ask(session, user_id, peer_id):
        raise BumpError("BUMP_PEER_UNAVAILABLE", "现在联系不上 TA", 404)
    stopped = session.exec(
        select(AgentBump.id).where(
            AgentBump.sender_id == user_id, AgentBump.recipient_id == peer_id,
            col(AgentBump.stopped).is_(True),
        )
    ).first()  # fmt: skip
    if stopped:
        raise BumpError("BUMP_STOPPED", "TA 最近先不接邀约。等 TA 来找你吧", 403)
    noes = session.exec(
        select(func.count())
        .select_from(AgentBump)
        .where(
            AgentBump.sender_id == user_id,
            AgentBump.recipient_id == peer_id,
            AgentBump.status == "DECLINED",
            AgentBump.reply_word != LATER,
            col(AgentBump.updated_at) > utc_now() - timedelta(days=30),
        )
    ).one()
    if noes >= 2:
        # said plainly, so nobody keeps hoping or keeps being asked
        raise BumpError(
            "BUMP_REST", "最近问过两次都没成，先放一放。TA 想约的话会来找你", 403
        )
    today = session.exec(
        select(func.count())
        .select_from(AgentBump)
        .where(
            AgentBump.sender_id == user_id,
            col(AgentBump.created_at) > utc_now() - timedelta(days=1),
        )
    ).one()
    if today >= MAX_PER_DAY:
        raise BumpError("BUMP_LIMIT", "今天已经问了不少人，明天再来", 429)
    bump = AgentBump(
        sender_id=user_id, recipient_id=peer_id, mode=mode,
        line=line[:200], word=word[:60], sender_items=items, ask=ask[:200],
    )  # fmt: skip
    session.add(bump)
    session.flush()
    name = _short(session, peer_id, user_id)
    _say(
        session,
        peer_id,
        "有人托我来问你一件事。" if ask else f"{name}的 Tiro 来找我了。",
        {"type": CARD, "bump_id": str(bump.id)},
    )
    return bump


def _settle(bump: AgentBump) -> None:
    result = match.bump(bump.mode, bump.sender_items, bump.recipient_items, now_cn())
    bump.result = {k: v for k, v in result.items() if k != "must"}
    bump.status = "SLIP" if result["ok"] else "STUCK"
    bump.sender_nod = bump.recipient_nod = False
    bump.rounds += 1


def send_draft(
    session: Session, *, user_id: uuid.UUID, message_id: uuid.UUID,
    drop: list[int], carry: list[int], blind: bool = False, auto: bool = False,
    words: str = "",
) -> AgentBump:  # fmt: skip
    """The owner confirmed the list: this is the only way anything leaves
    their chat. What is sent is read from the stored draft, or is words: the
    whole text as its owner last saw it (app.bump.sky)."""

    message = session.get(AgentMessage, message_id)
    chat = session.get(AgentSession, message.session_id) if message else None
    cj = dict((message.content_json if message else None) or {})
    if (
        message is None
        or chat is None
        or chat.owner_id != user_id
        or cj.get("type") != DRAFT
    ):
        raise BumpError("BUMP_DRAFT_NOT_FOUND", "没有找到这份草稿", 404)
    if cj.get("status") != "draft":
        raise BumpError("BUMP_DRAFT_DONE", "这份已经处理过了", 409)
    today = now_cn().date()
    items: list[dict[str, Any]] = []
    for i, raw in enumerate(cj["take"]):
        if i in drop:
            continue
        try:
            items.append(rules.clean(raw, today))
        except ValueError, KeyError, TypeError:
            continue
    word = "，".join(k["text"] for i, k in enumerate(cj["keep"]) if i in carry)[:60]
    if not items:
        raise BumpError("BUMP_EMPTY", "至少留一条能带过去的", 422)
    answered = session.get(AgentBump, uuid.UUID(cj["bump_id"])) if cj.get("bump_id") else None  # fmt: skip
    if answered is not None and not _mine(answered, user_id):
        raise BumpError("BUMP_NOT_FOUND", "没有找到这件事", 404)
    peer_id = _peer(answered, user_id) if answered else uuid.UUID(cj["who"])
    # wording and checking take seconds: both before any lock is taken
    line = ask = ""
    if not cj.get("bump_id"):
        if not can_ask(session, user_id, peer_id):
            raise BumpError("BUMP_PEER_UNAVAILABLE", "现在联系不上 TA", 404)
        name = _short(session, peer_id, user_id)
        line = words or L.invite(name, cj["mode"], items, today)
        if len(line) > 200:
            raise BumpError("BUMP_LONG", "太长了，200 字以内", 422)
        if words:
            items[0]["open"] = True  # the line is in the sender's own voice
        # making up is about the person: no point in asking without a name
        # nor may a stranger ask without one
        if blind and cj["mode"] != "peace":
            if peer_id in known_ids(session, user_id):
                ask = line.replace(name, SOMEONE)
            elif words:  # never sign what was to go without a name
                raise BumpError("BUMP_STRANGER", "你们还不认识，得写上名字才能问", 409)
        L.bill(session, user_id)
    moderation.check_texts(
        None, [line, word, *(i["text"] for i in items)], kind="dm", user_id=user_id
    )
    _pair_lock(session, user_id, peer_id)
    session.refresh(message, with_for_update=True)
    if (message.content_json or {}).get("status") != "draft":
        raise BumpError("BUMP_DRAFT_DONE", "这份已经处理过了", 409)
    bump = (
        _locked(session, uuid.UUID(cj["bump_id"]), user_id)
        if cj.get("bump_id")
        else None
    )
    if bump is None:
        # both asked each other at the same time: treat mine as the answer
        crossed = open_between(session, user_id, peer_id)
        if (
            crossed is not None
            and crossed.sender_id == peer_id
            and crossed.mode == cj["mode"]
        ):
            bump = _locked(session, crossed.id, user_id)
            bump.known = True  # they asked for each other
        elif crossed is not None and not veiled(crossed, user_id):
            raise BumpError("BUMP_OPEN", "上一件事还没说完，先等 TA 回话", 409)
    if bump is None:
        bump = _invite(session, user_id, peer_id, cj["mode"], items, word, line, ask)
    else:
        _still(bump)
        if bump.rounds >= MAX_ROUNDS:
            raise BumpError("BUMP_ROUNDS", "来回几次了，剩下的你们直接私信说更快", 409)
        mine = bump.sender_id == user_id
        old = bump.sender_items if mine else bump.recipient_items
        merged = L.merge(old, items)
        if mine:
            bump.sender_items = merged
        else:
            bump.recipient_items = merged
            bump.reply_word = word or bump.reply_word
        if veiled(bump, user_id):
            bump.known = True  # the matter suits them; now they see who, and decide
        else:
            _settle(bump)
            if auto and bump.status == "SLIP":
                _by_words(bump, user_id, items)
    if bump.ask and bump.recipient_id == user_id and bump.status == "INVITED":
        shown_only = True  # the sender must not notice this step
    else:
        shown_only = False
        bump.updated_at = utc_now()
    session.add(bump)
    _patch(
        session,
        message,
        status="sent",
        bump_id=str(bump.id),
        dropped=drop,
        carried=carry,
    )
    card = {"type": CARD, "bump_id": str(bump.id)}
    _say(session, user_id, "", card, chat.id)
    if bump.status == "SLIP" and bump.sender_nod and bump.recipient_nod:
        _agree(session, bump, user_id)
    elif bump.status != "INVITED" and not shown_only:
        _say(session, _peer(bump, user_id), "碰过了，你看一眼。", card)
    session.commit()
    session.refresh(bump)
    return bump


def cancel_draft(
    session: Session, *, user_id: uuid.UUID, message_id: uuid.UUID
) -> None:
    message = session.get(AgentMessage, message_id)
    chat = session.get(AgentSession, message.session_id) if message else None
    if (
        message is None
        or chat is None
        or chat.owner_id != user_id
        or (message.content_json or {}).get("type") != DRAFT
    ):
        raise BumpError("BUMP_DRAFT_NOT_FOUND", "没有找到这份草稿", 404)
    session.refresh(message, with_for_update=True)
    if (message.content_json or {}).get("status") == "draft":
        _patch(session, message, status="cancelled")
    session.commit()


def start_draft(
    session: Session, *, user_id: uuid.UUID, peer_id: uuid.UUID, text: str,
    session_id: uuid.UUID | None,
) -> AgentMessage:  # fmt: skip
    """「让 Tiro 去问」 on a person found by a search: the need the user typed
    becomes the draft."""

    if not can_ask(session, user_id, peer_id):
        raise BumpError("BUMP_PEER_UNAVAILABLE", "现在联系不上 TA", 404)
    chat = tiro_session(session, user_id, session_id)
    name = _short(session, user_id, peer_id)
    got = hear(
        session, user_id=user_id, session_id=chat.id, seq=chat.last_message_seq + 1,
        text=f"想问{name}：{text.strip()[:300]}", force_peer=peer_id,
    )  # fmt: skip
    say, card = got or ("", {})
    if card.get("type") != DRAFT:
        say, card = _plain_draft({"id": str(peer_id), "name": name}, text)
    message = _say(session, user_id, say, card, chat.id)
    session.commit()
    session.refresh(message)
    return message


def _named_time(items: list[dict[str, Any]], result: dict[str, Any]) -> bool:
    """The one who asked for this has already said yes to the outcome: they named the time, or there is none."""

    return match.has_time(items) or not result.get("date")


# what the other side may add without changing what was asked for
_SMALL = {"yes", "want", "time", "block", "until", "last", "peace"}


def _by_words(bump: AgentBump, user_id: uuid.UUID, said: list[dict[str, Any]]) -> None:
    """Who has agreed to this outcome in their own words. Anything new still needs a nod from the other side."""

    mine = bump.sender_id == user_id
    result = bump.result or {}
    own = bump.sender_items if mine else bump.recipient_items
    me = bump.mode != "peace" and _named_time(own, result)
    small = {i["kind"] for i in said} <= _SMALL
    peer = (
        not mine
        and small
        and bump.mode != "peace"
        and _named_time(bump.sender_items, result)
    )
    bump.sender_nod, bump.recipient_nod = (me, peer) if mine else (peer, me)


def accept(
    session: Session, *, user_id: uuid.UUID, bump_id: uuid.UUID, plan: str = ""
) -> AgentBump:
    """The recipient's yes. plan: the outcome they were shown (app.bump.sky). When it is still the outcome, this was
    their nod, and the asker's too if they had named the time."""

    bump = _locked(session, bump_id, user_id)
    if bump.recipient_id != user_id or bump.status != "INVITED":
        raise BumpError("BUMP_CLOSED", "这件事已经往下走了", 409)
    if veiled(bump, user_id):
        # yes to the matter only. Who asks is shown next; the sender is not told
        bump.known = True
        session.add(bump)
        session.commit()
        session.refresh(bump)
        return bump
    kind = "peace" if bump.mode == "peace" else "yes"
    yes = [rules.clean({"kind": kind}, now_cn().date())]
    bump.recipient_items = L.merge(yes, bump.recipient_items)
    _settle(bump)
    bump.updated_at = utc_now()
    session.add(bump)
    name = _short(session, user_id, bump.sender_id)
    if bump.status == "SLIP" and told_only(bump):  # 「知道了」 is all there is to say
        bump.recipient_nod = bump.sender_nod = True
    elif plan and bump.status == "SLIP" and plan == _deal_line(bump, user_id, name):
        bump.recipient_nod = True
        bump.sender_nod = bump.mode != "peace" and _named_time(
            bump.sender_items, bump.result or {}
        )
    if bump.sender_nod and bump.recipient_nod:
        _agree(session, bump, user_id)
    else:
        _say(
            session,
            bump.sender_id,
            "有回话了。",
            {"type": CARD, "bump_id": str(bump.id)},
        )
    session.commit()
    session.refresh(bump)
    return bump


def decline(
    session: Session, *, user_id: uuid.UUID, bump_id: uuid.UUID, stop: bool, word: str
) -> AgentBump:
    """Either side ends it. The other person learns only that it is off, plus
    the sentence this person chose to add; reasons told to Tiro stay there."""

    word = " ".join(word.split())[:60]
    if word:
        moderation.check_texts(None, [word], kind="dm", user_id=user_id)
    bump = _locked(session, bump_id, user_id)
    _still(bump)
    quiet = bump.sender_id == user_id and bump.status == "INVITED"
    bump.status = "CANCELLED" if bump.sender_id == user_id else "DECLINED"
    if bump.recipient_id == user_id:
        bump.reply_word = word
        bump.stopped = stop
    bump.updated_at = utc_now()
    session.add(bump)
    if not quiet:
        _say(session, _peer(bump, user_id), "", {"type": CARD, "bump_id": str(bump.id)})
    session.commit()
    session.refresh(bump)
    return bump


def _first_words(bump: AgentBump, user_id: uuid.UUID) -> str:
    # said by the one who nodded last, to the other
    a, b = ("我", "你") if bump.sender_id == user_id else ("你", "我")
    line = rules.seen((bump.result or {}).get("line") or bump.line, a, b)
    if bump.mode == "peace":  # sent by one of the two, so 「我们」
        return line.replace("你们", "我们").replace("？", "。")
    return f"说好了：{line}"


def _open_chat(session: Session, bump: AgentBump, user_id: uuid.UUID) -> None:
    """The slip is the first line of their private chat (said on the button's
    card), so nobody lands on an empty page. A failure here undoes nothing."""

    relation = ensure_contact(
        session, requester_id=bump.sender_id, recipient_id=bump.recipient_id
    )
    chat_id = _conversation(session, relation.id)
    if chat_id is None:
        chat = DirectConversation(contact_id=relation.id)
        session.add(chat)
        session.flush()
        chat_id = chat.id
    try:
        send_direct_message(
            session,
            conversation_id=chat_id,
            actor_id=user_id,
            data=DirectMessageCreate(
                client_message_id=uuid.uuid5(bump.id, "slip"),
                content=_first_words(bump, user_id),
            ),
        )
    except MessagingError:
        logger.warning("slip was not posted to the direct chat")


def _agree(session: Session, bump: AgentBump, user_id: uuid.UUID) -> None:
    bump.status = "AGREED"
    session.flush()
    _open_chat(session, bump, user_id)
    card = {"type": CARD, "bump_id": str(bump.id)}
    said = "话带到了。" if told_only(bump) else "定了。"
    _say(session, _peer(bump, user_id), said, card)


def nod(session: Session, *, user_id: uuid.UUID, bump_id: uuid.UUID) -> AgentBump:
    bump = _locked(session, bump_id, user_id)
    if bump.status == "AGREED":
        return bump
    if bump.status != "SLIP":
        raise BumpError("BUMP_CLOSED", "这件事已经往下走了", 409)
    if bump.sender_id == user_id:
        bump.sender_nod = True
    else:
        bump.recipient_nod = True
    if bump.sender_nod and bump.recipient_nod:
        _agree(session, bump, user_id)
    bump.updated_at = utc_now()
    session.add(bump)
    session.commit()
    session.refresh(bump)
    return bump


# ---------- reading ----------
def _conversation(session: Session, relation_id: uuid.UUID) -> uuid.UUID | None:
    return session.exec(
        select(DirectConversation.id).where(
            DirectConversation.contact_id == relation_id
        )
    ).first()


def _look(session: Session, uid: uuid.UUID) -> dict[str, Any]:
    preference = session.get(AgentPreference, uid)
    return dict((preference.agent_look if preference else None) or {})


def _offer(bump: AgentBump, user_id: uuid.UUID) -> list[dict[str, Any]] | None:
    """No time fits, but the other side named one: my list with their time in
    it, if that settles things. Their time was theirs to send, so I may see it."""

    if bump.status != "STUCK" or bump.mode == "peace" or bump.rounds >= MAX_ROUNDS:
        return None
    mine, theirs = bump.sender_items, bump.recipient_items
    if bump.recipient_id == user_id:
        mine, theirs = theirs, mine
    times = [i for i in theirs if i["kind"] == "time"]
    if not times:
        return None
    items = [i for i in mine if i["kind"] != "time"] + times
    pair = (items, theirs) if bump.sender_id == user_id else (theirs, items)
    return items if match.bump(bump.mode, *pair, now_cn())["ok"] else None


def take_offer(
    session: Session, *, user_id: uuid.UUID, bump_id: uuid.UUID
) -> AgentBump:
    """「那就周日下午」: one tap instead of another round of messages."""

    bump = _locked(session, bump_id, user_id)
    items = None if _expired(bump) else _offer(bump, user_id)
    if items is None:
        raise BumpError("BUMP_CLOSED", "这件事已经往下走了", 409)
    if bump.sender_id == user_id:
        bump.sender_items = items
    else:
        bump.recipient_items = items
    _settle(bump)
    bump.updated_at = utc_now()
    session.add(bump)
    card = {"type": CARD, "bump_id": str(bump.id)}
    _say(session, _peer(bump, user_id), "时间对上了，你看一眼。", card)
    session.commit()
    session.refresh(bump)
    return bump


def needs(bump: AgentBump, user_id: uuid.UUID) -> bool:
    """Waiting for this person."""

    if bump.status == "STUCK":
        return _offer(bump, user_id) is not None

    if bump.status == "INVITED":
        return bump.recipient_id == user_id
    if bump.status == "SLIP":
        return not (
            bump.sender_nod if bump.sender_id == user_id else bump.recipient_nod
        )
    return False


def _shown(items: list[dict[str, Any]]) -> list[str]:
    """「想约」 alone says nothing next to 「想看展、周六下午」."""

    rest = [i["text"] for i in items if i["kind"] not in ("want", "yes")]
    return rest or [i["text"] for i in items]


def view(session: Session, bump: AgentBump, user_id: uuid.UUID) -> dict[str, Any]:
    """What one side may see: their own items, the line and the result. The
    other side's list is never returned."""

    mine = bump.sender_id == user_id
    peer_id = _peer(bump, user_id)
    name, page = names_for(session, user_id, [peer_id])[peer_id]
    hide = veiled(bump, user_id)
    if hide:
        name, page = SOMEONE, None
    status = "EXPIRED" if _expired(bump) else bump.status
    contact = None
    if status == "AGREED":
        low, high = sorted((bump.sender_id, bump.recipient_id), key=lambda v: v.int)
        relation = session.exec(
            select(ContactRelation).where(
                ContactRelation.user_low_id == low, ContactRelation.user_high_id == high
            )
        ).first()
        if relation:
            contact = {
                "contact_id": str(relation.id),
                "conversation_id": str(_conversation(session, relation.id) or ""),
            }
    # a word added to a no may be read; the asker's own words are never shown to the one asked
    theirs = bump.reply_word if mine and not hide else ""
    offer = _offer(bump, user_id) if status == "STUCK" else None
    # what I already have at that time; from my own calendar, for me only
    wins: list[dict[str, Any]] = []
    if status == "INVITED" and not mine:
        wins = calendar.wins_of(bump.sender_items)
    elif status == "SLIP" and (r := bump.result or {}).get("date"):
        if taken := rules.span(r):
            wins = [{"date": r["date"], "s": taken[0], "e": taken[1]}]
    elif offer:
        wins = calendar.wins_of(offer)
    busy = calendar.clash(session, user_id, wins, now_cn().date(), bump.id)
    return {
        "id": str(bump.id), "mode": bump.mode, "status": status, "mine": mine,
        "line": line_for(bump, user_id, name), "veiled": hide, "tell": told_only(bump),
        "blind": bool(bump.ask) and mine, "revealed": bool(bump.ask) and bump.known and not mine,
        "about": next((i["act"] for i in bump.sender_items if i["kind"] == "act"), "") if mine else "",
        "word": theirs, "result": seen_result(bump, user_id, name) or None,
        "items": _shown(bump.sender_items if mine else bump.recipient_items),
        "nod": {"me": bump.sender_nod if mine else bump.recipient_nod, "peer": bump.recipient_nod if mine else bump.sender_nod},
        "peer": {
            "user_id": "" if hide else str(peer_id), "name": name, "handle": page.handle if page else None,
            "avatar_media_id": str(page.avatar_media_id) if page and page.avatar_media_id else None,
            "look": {} if hide else _look(session, peer_id),
        },
        "offer": "、".join(i["text"].removesuffix("可以") for i in offer or [] if i["kind"] == "time") or None,
        "busy": busy or None,
        "offered": status == "STUCK" and offer is None and _offer(bump, peer_id) is not None,
        "again": bump.sender_again if mine else bump.recipient_again,
        "stopped": bump.stopped, "chat": contact, "needs_me": status in OPEN and needs(bump, user_id),
        "updated_at": bump.updated_at.isoformat(),
    }  # fmt: skip


def get_view(
    session: Session, user_id: uuid.UUID, bump_id: uuid.UUID
) -> dict[str, Any]:
    bump = session.get(AgentBump, bump_id)
    if (
        bump is None
        or not _mine(bump, user_id)
        or _peer(bump, user_id) in hidden_author_ids(session, user_id)
    ):
        raise BumpError("BUMP_NOT_FOUND", "没有找到这件事", 404)
    return view(session, bump, user_id)


def active(session: Session, user_id: uuid.UUID) -> dict[str, Any]:
    """Polled by the app: a stamp that changes when anything moved, and how
    many matters wait for this person (the badge on the Tiro tab)."""

    rows = session.exec(
        select(AgentBump).where(
            or_(col(AgentBump.sender_id) == user_id, col(AgentBump.recipient_id) == user_id),
            col(AgentBump.updated_at) > utc_now() - TTL,
        )
        .order_by(col(AgentBump.updated_at).desc())
        .limit(20)
    ).all()  # fmt: skip
    hidden = hidden_author_ids(session, user_id) if rows else set()
    rows = [r for r in rows if _peer(r, user_id) not in hidden]
    from app.bump import heart  # it builds on this module

    mark, asked = heart.waiting(session, user_id)
    return {
        "stamp": "|".join(
            f"{r.id.hex[:8]}{r.status}{r.rounds}{int(r.sender_nod)}{int(r.recipient_nod)}"
            f"{int(r.asked_again)}{int(bool(r.sender_again and r.recipient_again))}"
            for r in rows
        )
        + mark,
        # someone may answer any second: the app asks more often
        "hot": any(
            r.status in ("INVITED", "SLIP")
            and _aware(r.updated_at) > utc_now() - timedelta(minutes=10)
            for r in rows
        ),
        "open": [str(r.id) for r in rows if r.status in OPEN and not _expired(r)],
        "waiting": sum(needs(r, user_id) for r in rows) + asked,
    }


def post_daily(
    session: Session, owner_id: uuid.UUID, session_id: uuid.UUID | None
) -> bool:
    """A small question when the chat is quiet: never on top of a matter with
    someone, a search, or another set of questions."""

    chat = tiro_session(session, owner_id, session_id)
    if not chat.last_message_seq:
        return False  # the first words in this chat are the owner's
    latest = session.exec(
        select(AgentMessage)
        .where(AgentMessage.session_id == chat.id)
        .order_by(col(AgentMessage.seq).desc())
        .limit(4)
    ).all()
    if latest and _aware(latest[0].created_at) > utc_now() - timedelta(minutes=30):
        return False  # they are talking: 「想约谁？」 must not be followed by another question
    busy = ("bump", "people_search", "profile_quiz")
    if any(str((m.content_json or {}).get("type")).startswith(busy) for m in latest):
        return False
    card = daily.next_question(session, owner_id)
    if card is None:
        return False
    _say(session, owner_id, card["title"], card, chat.id)
    session.commit()
    return True


def ask_again(session: Session) -> int:
    """Daily: one question to each side the day after they met, then silence."""

    today = now_cn().date().isoformat()
    rows = session.exec(
        select(AgentBump).where(
            AgentBump.status == "AGREED",
            col(AgentBump.asked_again).is_(False),
            AgentBump.mode == "meet",
        )
    ).all()
    count = 0
    for bump in rows:
        day = str((bump.result or {}).get("date") or "")
        if not day or day >= today:
            continue
        bump.asked_again = True
        bump.updated_at = utc_now()
        session.add(bump)
        if bump.recipient_id in hidden_author_ids(session, bump.sender_id):
            continue
        for uid in sorted((bump.sender_id, bump.recipient_id), key=str):
            name = _short(session, uid, _peer(bump, uid))
            _say(session, uid, f"和{name}见过了吧。还想再约吗？", {"type": "bump_again", "bump_id": str(bump.id)})  # fmt: skip
        count += 1
        session.commit()
    session.commit()
    return count


def again(
    session: Session, *, user_id: uuid.UUID, bump_id: uuid.UUID, want: bool
) -> AgentBump:
    bump = _locked(session, bump_id, user_id)
    if not bump.asked_again:
        raise BumpError("BUMP_CLOSED", "现在还不用回答", 409)
    mine = bump.sender_id == user_id
    if (bump.sender_again if mine else bump.recipient_again) is not None:
        return bump
    if mine:
        bump.sender_again = want
    else:
        bump.recipient_again = want
    session.add(bump)
    if bump.sender_again and bump.recipient_again:
        for uid in sorted((bump.sender_id, bump.recipient_id), key=str):
            name = _short(session, uid, _peer(bump, uid))
            _say(session, uid, f"{name}也想再约。想做什么，跟我说。", {})
    session.commit()
    session.refresh(bump)
    return bump


def open_lines(session: Session, user_id: uuid.UUID) -> list[str]:
    """For the agent's context: what is going on with other people now."""

    rows = session.exec(
        select(AgentBump).where(
            or_(col(AgentBump.sender_id) == user_id, col(AgentBump.recipient_id) == user_id),
            col(AgentBump.status).in_((*OPEN, "AGREED")),
            col(AgentBump.updated_at) > utc_now() - timedelta(days=7),
        ).order_by(col(AgentBump.updated_at).desc()).limit(5)
    ).all()  # fmt: skip
    hidden = hidden_author_ids(session, user_id) if rows else set()
    rows = [r for r in rows if _peer(r, user_id) not in hidden]
    names = names_for(session, user_id, [_peer(r, user_id) for r in rows])
    words = {
        "INVITED": "等回话",
        "SLIP": "等两边点头",
        "STUCK": "还没凑上",
        "AGREED": "已定",
    }
    return [
        f"有人：{r.ask}（等回话）" if veiled(r, user_id) else
        f"和{names[_peer(r, user_id)][0]}：{_deal_line(r, user_id, names[_peer(r, user_id)][0])}（{words[r.status]}）"
        for r in rows if not _expired(r)
    ]  # fmt: skip
