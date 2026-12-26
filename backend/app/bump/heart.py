"""碰心意 and 偶尔问问, in the rooms that are open as events (STAGE_CODES).

碰心意: someone chooses a person in the room and one of three wishes. It is kept
until it runs out or is taken back, and nobody is told.

偶尔问问: in fixed windows Tiro asks everybody who agreed to it, all at the same
moment, about one person each. The person is taken from a short list drawn
without looking at anyone's wish; a wish only raises the chance inside that list.
What the card is made from (Candidate) has no field that could say why. Answers
and wishes are compared when the round closes, for everybody at once: two people
who both want it are told, and everyone else reads the same sentence, whether the
other said no, said nothing, took it back, ran out of time or blocked them.

When, whom and how: app.bump.heart_config. What passes between two people's
Tiros: app.bump.heart_broker. What people told Tiro in private is not read here:
this module reads heart_wish, which only its owner writes, by pressing a button."""

from __future__ import annotations

import hashlib
import logging
import random
import re
import uuid
from collections import defaultdict
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
from typing import Any

from sqlmodel import Session, col, func, select

from app.agent.models import AgentMessage, AiTokenUsage, utc_now
from app.bump import heart_broker as broker
from app.bump import heart_config as C
from app.bump import listen as L
from app.bump.models import (
    AgentBump,
    HeartAsk,
    HeartAudit,
    HeartConsent,
    HeartRound,
    HeartWish,
    RoomStage,
)
from app.bump.service import BumpError, _aware, _look, _pair_lock, _patch, _say
from app.community.invite_codes import normalize_code
from app.community.models import Community, CommunityInvite, CommunityMembership
from app.content.service import hidden_author_ids, names_for
from app.core.config import settings
from app.messaging.contacts import ensure_contact
from app.models import User

logger = logging.getLogger(__name__)
ASK, MATCH, DRAFT, INVITE, RECAP = "heart_ask", "heart_match", "heart_draft", "heart_invite", "heart_recap"  # fmt: skip
State = broker.State
# its own threads: L.model waits on the pool in listen.py
_POOL = ThreadPoolExecutor(8, thread_name_prefix="heart")
_rng = random.SystemRandom()


# ---------- the room ----------
def open_codes() -> set[str]:
    return {
        n for c in settings.STAGE_CODES.split(",") if (n := normalize_code(c.strip()))
    }


def open_rooms(session: Session) -> list[Community]:
    codes = open_codes()
    if not codes:
        return []
    return list(
        session.exec(
            select(Community)
            .join(
                CommunityInvite, col(CommunityInvite.community_id) == col(Community.id)
            )
            .where(col(CommunityInvite.code).in_(codes), Community.status == "ACTIVE")
        ).all()
    )


def _members(session: Session, room: Community) -> dict[uuid.UUID, datetime]:
    """Who is in the room, and since when. The host is left out (SKIP_HOST)."""

    rows = session.exec(
        select(CommunityMembership.user_id, CommunityMembership.joined_at)
        .join(User, col(User.id) == col(CommunityMembership.user_id))
        .where(
            CommunityMembership.community_id == room.id,
            CommunityMembership.status == "ACTIVE",
            col(User.is_active).is_(True),
        )
    ).all()
    return {
        uid: _aware(at) if at else utc_now()
        for uid, at in rows
        if not (C.SKIP_HOST and uid == room.owner_id)
    }


def my_room(session: Session, user_id: uuid.UUID) -> Community | None:
    for room in open_rooms(session):
        if user_id in _members(session, room):
            return room
    return None


def _met(session: Session, ids: list[uuid.UUID]) -> set[frozenset[uuid.UUID]]:
    """Pairs that settled something with each other. Both know it."""

    rows = session.exec(
        select(AgentBump.sender_id, AgentBump.recipient_id).where(
            AgentBump.status == "AGREED", AgentBump.mode != "peace",
            col(AgentBump.sender_id).in_(ids), col(AgentBump.recipient_id).in_(ids),
        )
    ).all()  # fmt: skip
    return {frozenset(pair) for pair in rows}


def _audit(session: Session, actor: uuid.UUID, action: str, peer: uuid.UUID | None = None) -> None:  # fmt: skip
    """Who did what and when. Never what was chosen."""

    session.add(HeartAudit(actor_id=actor, action=action, pair=_pair(actor, peer) if peer else ""))  # fmt: skip


def _pair(a: uuid.UUID, b: uuid.UUID) -> str:
    return hashlib.sha256("".join(sorted((a.hex, b.hex))).encode()).hexdigest()[:32]


def _limits(session: Session, me: uuid.UUID, to: uuid.UUID) -> None:
    """Counted from the audit, taken back ones too: nobody can try the room
    one by one, or one person again and again."""

    day = utc_now() - timedelta(days=1)
    rows = session.exec(
        select(HeartAudit.action, HeartAudit.pair).where(
            HeartAudit.actor_id == me, HeartAudit.created_at > day,
            col(HeartAudit.action).in_(("WISH", "WITHDRAW")),
        )
    ).all()  # fmt: skip
    if (
        sum(a == "WISH" for a, _ in rows) >= C.WISH_PER_DAY
        or sum(p == _pair(me, to) for _, p in rows) >= C.PAIR_PER_DAY
    ):
        raise BumpError("HEART_LIMIT", "今天放的够多了，明天再来", 429)


# ---------- 可以问我 ----------
def _agreed(session: Session, room_id: uuid.UUID) -> set[uuid.UUID]:
    return set(
        session.exec(
            select(HeartConsent.owner_id).where(
                HeartConsent.community_id == room_id,
                col(HeartConsent.agreed).is_(True),
            )
        ).all()
    )


def consent(session: Session, *, user_id: uuid.UUID, yes: bool) -> dict[str, bool]:
    """Off: no longer asked, nor asked about, and what one had set down is gone."""

    room = my_room(session, user_id) if C.ENABLED else None
    if room is None:
        raise BumpError("HEART_NO_ROOM", "你现在不在活动的群里", 404)
    row = session.get(HeartConsent, (room.id, user_id)) or HeartConsent(community_id=room.id, owner_id=user_id)  # fmt: skip
    row.agreed, row.updated_at = yes, utc_now()
    session.add(row)
    if not yes:
        for w in session.exec(
            select(HeartWish).where(
                HeartWish.community_id == room.id, HeartWish.owner_id == user_id,
                HeartWish.status == "ACTIVE",
            )
        ).all():  # fmt: skip
            w.status = "WITHDRAWN"
            session.add(w)
    _audit(session, user_id, "CONSENT")
    session.commit()
    return {"agreed": yes}


def _invite(session: Session, room: Community, profile: C.Profile) -> None:
    """Asked once whether they want to be part of it."""

    asked = set(session.exec(select(HeartConsent.owner_id).where(HeartConsent.community_id == room.id)).all())  # fmt: skip
    since = utc_now() - profile.min_stay
    new = [u for u, at in _members(session, room).items() if at <= since and u not in asked]  # fmt: skip
    for uid in sorted(new, key=str):
        session.add(HeartConsent(community_id=room.id, owner_id=uid))
        _say(session, uid, C.INVITE, {"type": INVITE})
    session.commit()


# ---------- 碰心意 ----------
def _live(session: Session, owner: uuid.UUID, target: uuid.UUID, room: uuid.UUID) -> HeartWish | None:  # fmt: skip
    return session.exec(
        select(HeartWish).where(
            HeartWish.community_id == room, HeartWish.owner_id == owner,
            HeartWish.target_id == target, HeartWish.status == "ACTIVE",
            HeartWish.expires_at > utc_now(),
        )
    ).first()  # fmt: skip


def shareable(session: Session, room_id: uuid.UUID, purpose: broker.Intent) -> list[HeartWish]:  # fmt: skip
    """The one way in to what people want, for the one purpose they set it down
    for: wishes confirmed by their owners, still good."""

    if purpose is not broker.Intent.FOLLOW_UP:
        raise PermissionError("not what it was set down for")
    return list(
        session.exec(
            select(HeartWish).where(
                HeartWish.community_id == room_id, HeartWish.status == "ACTIVE",
                HeartWish.expires_at > utc_now(),
            )
        ).all()
    )  # fmt: skip


def _bucket(at: datetime, step: timedelta) -> datetime:
    """The next full step: when something ends does not say when it began."""

    size = step.total_seconds()
    return datetime.fromtimestamp((at.timestamp() // size + 1) * size, at.tzinfo)


def _iso(at: datetime) -> str:
    return _aware(at).strftime("%Y-%m-%dT%H:%MZ")


def overview(session: Session, user_id: uuid.UUID) -> dict[str, Any]:
    """For the sheet: who is here, and what I hold. Nothing about anyone's wish but mine."""

    kinds = [{"id": k, "text": v} for k, v in C.KINDS.items()]
    room = my_room(session, user_id) if C.ENABLED else None
    if room is None:
        return {"room": None, "agreed": False, "kinds": kinds, "people": [], "mine": []}
    members = _members(session, room)
    hidden = hidden_author_ids(session, user_id)
    others = sorted((u for u in members if u != user_id and u not in hidden), key=lambda u: members[u], reverse=True)  # fmt: skip
    now = utc_now()
    rows = [
        r for r in session.exec(
            select(HeartWish)
            .where(
                HeartWish.community_id == room.id, HeartWish.owner_id == user_id,
                col(HeartWish.status).in_(("ACTIVE", "MATCHED")),
            )
            .order_by(col(HeartWish.created_at).desc())
        ).all()
        if r.status == "MATCHED" or _aware(r.expires_at) > now - timedelta(days=1)
    ]  # fmt: skip
    names = names_for(session, user_id, [*others, *(r.target_id for r in rows)])
    yes = session.get(HeartConsent, (room.id, user_id))
    mine = []
    for r in rows:
        # only from my own side: that TA blocked me, left or said no is not to be read here
        state = (
            State.MUTUAL_ACCEPT if r.status == "MATCHED"
            else State.WAITING if _aware(r.expires_at) > now
            else State.CLOSED_NO_MATCH
        )  # fmt: skip
        mine.append(
            {
                "id": str(r.id), "to": str(r.target_id), "name": names[r.target_id][0],
                "text": C.KINDS.get(r.kind, C.KINDS["keep"]), "state": state,
                "say": C.STATES[state], "until": _iso(r.expires_at),
            }
        )  # fmt: skip
    return {
        "room": {"id": str(room.id), "name": room.name},
        "agreed": bool(yes and yes.agreed),
        "kinds": kinds,
        "people": [{"id": str(u), "name": names[u][0]} for u in others],
        "mine": mine,
    }


def _hold(session: Session, room: Community, me: uuid.UUID, to: uuid.UUID, kind: str) -> None:  # fmt: skip
    """The caller holds the pair lock and commits."""

    profile = _profile(session.get(RoomStage, room.id))
    row = _live(session, me, to, room.id) or HeartWish(community_id=room.id, owner_id=me, target_id=to, kind=kind, expires_at=utc_now())  # fmt: skip
    row.kind = kind
    row.expires_at = _bucket(utc_now() + profile.wish_for, profile.wish_step)
    session.add(row)


def _drop(session: Session, room_id: uuid.UUID, me: uuid.UUID, to: uuid.UUID) -> None:
    row = _live(session, me, to, room_id)
    if row is not None:
        row.status = "WITHDRAWN"
        session.add(row)


def _matched(session: Session, room_id: uuid.UUID, me: uuid.UUID, to: uuid.UUID) -> bool:  # fmt: skip
    return (
        session.exec(
            select(HeartWish.id).where(
                HeartWish.community_id == room_id, HeartWish.owner_id == me,
                HeartWish.target_id == to, HeartWish.status == "MATCHED",
            )
        ).first()
        is not None
    )  # fmt: skip


def _room_with(session: Session, user_id: uuid.UUID, peer: uuid.UUID) -> Community:
    for room in open_rooms(session) if C.ENABLED else []:
        inside = _members(session, room)
        if user_id in inside and peer in inside and user_id != peer:
            if peer not in hidden_author_ids(session, user_id):
                return room
    raise BumpError("HEART_PEER_UNAVAILABLE", "TA 现在不在这个群里", 404)


def wish(session: Session, *, user_id: uuid.UUID, to: uuid.UUID, kind: str) -> dict[str, str]:  # fmt: skip
    """The answer is the same whatever the other one has set down."""

    if kind not in C.KINDS:
        raise BumpError("HEART_KIND", "没有这一项", 422)
    room = _room_with(session, user_id, to)
    yes = session.get(HeartConsent, (room.id, user_id))
    if not (yes and yes.agreed):
        raise BumpError("HEART_NOT_AGREED", "先打开「可以问我」", 409)
    _pair_lock(session, user_id, to)
    if not _matched(session, room.id, user_id, to):
        _limits(session, user_id, to)
        _hold(session, room, user_id, to, kind)
        _audit(session, user_id, "WISH", to)
    session.commit()
    return {"state": State.WAITING, "say": C.STATES[State.WAITING]}


def heard(
    session: Session, user_id: uuid.UUID, people: list[dict[str, Any]], text: str
) -> tuple[str, dict[str, Any]] | None:
    """「散场后还想和小满保持联系」 in the chat: a card to confirm, nothing kept yet.
    「小满是不是想继续联系我」: one fixed answer, looked up nowhere."""

    if not C.ENABLED:
        return None
    if C.PROBE.search(text) and my_room(session, user_id) is not None:
        _audit(session, user_id, "PROBE")
        return C.PROBE_SAY, {"type": "heart_probe"}
    if len(people) != 1 or not C.WISH_WORDS.search(text) or C.WISH_NOT.search(text):
        return None
    person = people[0]
    try:
        _room_with(session, user_id, uuid.UUID(person["id"]))
    except BumpError:
        return None
    kind = "build" if "项目" in text else "chat" if "聊聊" in text else "keep"
    return C.WISH_SAY.format(name=person["name"]), {
        "type": DRAFT, "who": person["id"], "name": person["name"], "kind": kind,
        "kinds": [{"id": k, "text": v} for k, v in C.KINDS.items()],
    }  # fmt: skip


def withdraw(session: Session, *, user_id: uuid.UUID, wish_id: uuid.UUID) -> None:
    row = session.get(HeartWish, wish_id)
    if row is None or row.owner_id != user_id:
        raise BumpError("HEART_NOT_FOUND", "没有找到这一条", 404)
    _pair_lock(session, user_id, row.target_id)
    session.refresh(row)
    if row.status == "MATCHED":
        raise BumpError("HEART_MATCHED", "你们俩都已经知道了，收不回来了", 409)
    row.status = "WITHDRAWN"
    session.add(row)
    _audit(session, user_id, "WITHDRAW", row.target_id)
    session.commit()


# ---------- answering ----------
def _round(session: Session, round_id: uuid.UUID) -> HeartRound:
    """Locked: an answer and the closing of its round take turns."""

    return session.exec(
        select(HeartRound).where(HeartRound.id == round_id)
        .with_for_update().execution_options(populate_existing=True)
    ).one()  # fmt: skip


def answer(session: Session, *, user_id: uuid.UUID, ask_id: uuid.UUID, action: str) -> dict[str, Any]:  # fmt: skip
    """Can be changed until the round closes. After that the card reads what it reads."""

    ask = session.get(HeartAsk, ask_id)
    if ask is None or ask.owner_id != user_id or ask.about_id is None:
        raise BumpError("HEART_NOT_FOUND", "没有找到这个问题", 404)
    if action not in C.ACTIONS:
        raise BumpError("HEART_ACTION", "没有这一项", 422)
    turn = _round(session, ask.round_id)
    _pair_lock(session, user_id, ask.about_id)
    message = session.get(AgentMessage, ask.message_id) if ask.message_id else None
    if turn.released_at is None and _aware(turn.closes_at) > utc_now():
        session.refresh(ask)
        ask.status = action
        session.add(ask)
        if action == "want":
            room = session.get(Community, turn.community_id)
            if room is not None:
                _hold(session, room, user_id, ask.about_id, "keep")
        elif action != "later":
            # the latest word counts, also over a wish set down before
            _drop(session, turn.community_id, user_id, ask.about_id)
        _audit(session, user_id, "ANSWER", ask.about_id)
        if message is not None:
            _patch(session, message, state=State.WAITING, say=C.STATES[State.WAITING], choice=action)  # fmt: skip
        session.commit()
        return {"state": State.WAITING, "say": C.STATES[State.WAITING], "choice": action}  # fmt: skip
    session.commit()
    # over: whether they met, or the one sentence for everything else
    state = (message.content_json or {}).get("state") if message else None
    if state != State.MUTUAL_ACCEPT:
        state = State.CLOSED_NO_MATCH
    return {"state": state, "say": C.STATES[state], "choice": None}


def waiting(session: Session, user_id: uuid.UUID) -> tuple[str, int]:
    """For the poll: changes when something about me moved. Only from what I
    was asked, what I answered and what both know."""

    asks = session.exec(
        select(HeartAsk.id, HeartAsk.status, HeartRound.released_at, HeartRound.closes_at)
        .join(HeartRound, col(HeartRound.id) == col(HeartAsk.round_id))
        .where(HeartAsk.owner_id == user_id)
        .order_by(col(HeartAsk.created_at).desc())
        .limit(5)
    ).all()  # fmt: skip
    met = session.exec(
        select(func.count())
        .select_from(HeartWish)
        .where(HeartWish.owner_id == user_id, HeartWish.status == "MATCHED")
    ).one()
    invited = session.exec(
        select(func.count())
        .select_from(HeartConsent)
        .where(HeartConsent.owner_id == user_id)
    ).one()
    if not asks and not met and not invited:
        return "", 0
    now = utc_now()
    stamp = "".join(f"{i.hex[:6]}{s}{int(r is not None)}" for i, s, r, _ in asks)
    return f"|h{invited}{met}{stamp}", sum(
        s == "OPEN" and r is None and _aware(c) > now for _, s, r, c in asks
    )


# ---------- 偶尔问问: whom ----------
@dataclass(frozen=True)
class Pick:
    owner: uuid.UUID
    about: uuid.UUID
    met: bool


@dataclass(frozen=True)
class Candidate:
    """All that the wording, the card and the app are given about a question.
    There is no field for why, by whom or how much, and none may be added."""

    card_id: str
    shared_context: dict[str, Any]  # event, room, person, met
    allowed_actions: dict[str, str]
    expiry_bucket: str


def choose(
    profile: C.Profile, pool: list[uuid.UUID], weights: list[int],
    holders: Iterable[uuid.UUID], rng: random.Random = _rng,
) -> uuid.UUID:  # fmt: skip
    """The short list first, without looking at wishes. ``holders`` (those with
    a wish about this person) only count if they are on it, so even in a big
    room being asked about someone says little."""

    left, listed = dict(zip(pool, weights, strict=True)), []
    while left and len(listed) < profile.k_max:
        one = rng.choices(list(left), list(left.values()))[0]
        listed.append(one)
        del left[one]
    wishing = set(holders)
    first = [u for u in listed if u in wishing]
    if first and rng.random() < profile.wish_share:
        return rng.choice(first)
    return rng.choice(listed)


def _rest(profile: C.Profile, asks: list[tuple[HeartAsk, HeartRound]]) -> timedelta:
    """How long after the last card before the next: longer each time in a row
    it was left unanswered."""

    ignored = 0
    for ask, turn in reversed(asks):
        if ask.status != "OPEN" or turn.released_at is None:
            break
        ignored += 1
    if not (ignored and profile.backoff):
        return profile.receiver_gap
    base = profile.backoff[min(ignored, len(profile.backoff)) - 1]
    # the same person gets the same bit extra however often this is worked out
    extra = random.Random(asks[-1][0].id.int).random() * 0.1 * base  # noqa: S311
    return max(profile.receiver_gap, base + extra)


def plan(
    session: Session, room: Community, profile: C.Profile, *, by_host: bool = False
) -> tuple[list[Pick], list[uuid.UUID]]:
    """Who is asked about whom, and who only gets the look back because too few
    people are left to choose from. Which of the two, and when, never depends
    on anyone else's wish."""

    now = utc_now()
    members = _members(session, room)
    agreed = _agreed(session, room.id)
    ids = [u for u, at in members.items() if u in agreed and at <= now - profile.min_stay]  # fmt: skip
    if not ids:
        return [], []
    met = _met(session, ids)
    asked: dict[uuid.UUID, list[tuple[HeartAsk, HeartRound]]] = defaultdict(list)
    for ask, turn in session.exec(
        select(HeartAsk, HeartRound)
        .join(HeartRound, col(HeartRound.id) == col(HeartAsk.round_id))
        .where(HeartRound.community_id == room.id)
        .order_by(col(HeartAsk.created_at))
    ).all():
        asked[ask.owner_id].append((ask, turn))
    held: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)  # owner -> targets
    toward: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)  # target -> owners
    for w in shareable(session, room.id, broker.Intent.FOLLOW_UP):
        held[w.owner_id].add(w.target_id)
        toward[w.target_id].add(w.owner_id)
    for owner, target in session.exec(
        select(HeartWish.owner_id, HeartWish.target_id).where(
            HeartWish.community_id == room.id, HeartWish.status == "MATCHED"
        )
    ).all():
        held[owner].add(target)
    picks, recaps = [], []
    for me in ids:
        mine = [(a, t) for a, t in asked[me] if a.about_id]
        if mine and not by_host and _aware(mine[-1][0].created_at) > now - _rest(profile, mine):  # fmt: skip
            continue
        skip = {me} | held[me] | hidden_author_ids(session, me)
        for a, _ in mine:
            wait = profile.refuse_gap if a.status == "no" else profile.pair_gap
            if a.about_id and (a.status == "never" or _aware(a.created_at) > now - wait):  # fmt: skip
                skip.add(a.about_id)
        pool = [u for u in ids if u not in skip]
        if len(pool) >= profile.k_min:
            weights = [profile.met_weight if frozenset((me, u)) in met else 1 for u in pool]  # fmt: skip
            about = choose(profile, pool, weights, toward[me])
            picks.append(Pick(me, about, frozenset((me, about)) in met))
        elif not any(a.about_id is None and _aware(a.created_at) > now - C.RECAP_GAP for a, _ in asked[me]):  # fmt: skip
            recaps.append(me)
    return picks, recaps


# ---------- 偶尔问问: the words ----------
def sound(text: str, name: str) -> bool:
    text = text.strip()
    return bool(
        name in text
        and text.endswith(("？", "?"))
        and "\n" not in text
        and len(text) <= C.MAX_LEN + len(name)
        and "你" in text
        # 「小满，今天……」 speaks to the one asked about instead of the one asked
        and not re.search(rf"(^|[。！，,]){re.escape(name)}[，,！：:]|(嗨|嘿|哈喽|你好)[，, ]?{re.escape(name)}", text)
        and not C.FORBIDDEN.search(text.replace(name, "TA"))
    )


def word(card: Candidate) -> tuple[str, int]:
    """The question itself, and the tokens it took."""

    c = card.shared_context
    plain = _rng.choice(C.FALLBACK[c["met"]]).format(name=c["person"], event=c["event"], room=c["room"])  # fmt: skip
    if not (C.USE_MODEL and L.key()):
        return plain, 0
    L.SPENT.set(0)
    try:
        fact = "两个人在这儿说好过一件事" if c["met"] else "两个人都在这个房间里，不一定说过话"  # fmt: skip
        text = L.model(
            C.SYSTEM_PROMPT,
            f"对方：{c['person']}\n活动：{c['event']}\n房间：{c['room']}\n事实：{fact}\n这次{_rng.choice(C.OPENINGS)}",
            timeout=C.TIMEOUT, heat=C.HEAT, size=200,
            shape=L.one_line("ask", lambda v: sound(v, c["person"])),
        )  # fmt: skip
    except Exception:
        logger.warning("a question fell back to the plain wording", exc_info=True)
        text = plain
    return text, L.SPENT.get()


def _event(session: Session, room: Community) -> str:
    codes = session.exec(select(CommunityInvite.code).where(CommunityInvite.community_id == room.id)).all()  # fmt: skip
    return next((C.EVENTS[c] for c in codes if c in C.EVENTS), C.EVENT_ANY)


def recap(session: Session, room: Community, uid: uuid.UUID) -> str:
    """A look back with nothing to answer, from what this person can see anyway."""

    ids = [*_members(session, room), uid]
    n = sum(uid in pair for pair in _met(session, ids))
    met = C.RECAP_MET.format(n=n) if n else ""
    return C.RECAP.format(event=_event(session, room), room=room.name, people=len(set(ids)), met=met)  # fmt: skip


# ---------- 偶尔问问: when ----------
def _profile(row: RoomStage | None) -> C.Profile:
    return C.PROFILES[C.PHASES[row.phase if row else "booth"]]


def next_open(profile: C.Profile, now: datetime, rng: random.Random = _rng) -> datetime:
    """The next window, and a random wait inside it. Knows the clock and nothing else."""

    steps = int((profile.delay[1] - profile.delay[0]) / profile.step)
    wait = profile.delay[0] + rng.randint(0, steps) * profile.step
    here = _aware(now).astimezone(C.CLOCK)
    if profile.every:
        midnight = here.replace(hour=0, minute=0, second=0, microsecond=0)
        start = midnight + ((here - midnight) // profile.every + 1) * profile.every
        return (start + wait).astimezone(now.tzinfo)
    for ahead in range(8):
        day = here.date() + timedelta(days=ahead)
        start = datetime.combine(day, time(profile.hour or 0), C.CLOCK)
        if start > here and (not profile.weekdays or day.weekday() in profile.weekdays):
            break
    return (start + wait).astimezone(now.tzinfo)


def _row(session: Session, room_id: uuid.UUID, lock: bool = False) -> RoomStage:
    statement = select(RoomStage).where(RoomStage.community_id == room_id)
    if lock:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    row = session.exec(statement).first()
    if row is None:
        row = RoomStage(community_id=room_id)
        session.add(row)
        session.flush()
    return row


def _open(session: Session, room_id: uuid.UUID) -> HeartRound | None:
    return session.exec(
        select(HeartRound).where(
            HeartRound.community_id == room_id, col(HeartRound.released_at).is_(None)
        )
    ).first()


def ask_round(session: Session, room: Community, *, by_host: bool = False) -> int:
    """One round, everyone at the same moment. How many were asked."""

    row = _row(session, room.id, lock=True)
    profile = _profile(row)
    if not C.ENABLED or _open(session, room.id):
        session.commit()
        return 0
    row.next_at = next_open(profile, utc_now())
    session.add(row)
    picks, recaps = plan(session, room, profile, by_host=by_host)
    if not picks and not recaps:
        session.commit()
        return 0
    # the round exists before the model writes: a second one cannot start meanwhile
    closes = _bucket(utc_now() + profile.answer_for, timedelta(minutes=1))
    turn = HeartRound(community_id=room.id, opened_at=utc_now(), closes_at=closes)
    session.add(turn)
    session.flush()
    event, room_name, turn_id = _event(session, room), room.name, turn.id
    cards = [
        (
            uuid.uuid4(), p,
            {
                "event": event, "room": room_name, "met": p.met,
                "person": names_for(session, p.owner, [p.about])[p.about][0],
            },
        )
        for p in picks
    ]  # fmt: skip
    looks = [(uid, recap(session, room, uid)) for uid in recaps]
    session.commit()
    ready = [(p, Candidate(str(i), ctx, C.ACTIONS, _iso(closes))) for i, p, ctx in cards]  # fmt: skip
    texts = list(_POOL.map(lambda x: word(x[1]), ready))
    now = utc_now()
    out: list[tuple[uuid.UUID, HeartAsk, str, dict[str, Any], int]] = []
    for (p, card), (text, tokens) in zip(ready, texts, strict=True):
        ask = HeartAsk(id=uuid.UUID(card.card_id), round_id=turn_id, owner_id=p.owner, about_id=p.about, created_at=now)  # fmt: skip
        show = {"type": ASK, **asdict(card), "note": C.NOTE, "state": State.IDLE, "say": "", "choice": None}  # fmt: skip
        out.append((p.owner, ask, text, show, tokens))
    for uid, text in looks:
        ask = HeartAsk(round_id=turn_id, owner_id=uid, status="RECAP", created_at=now)
        out.append((uid, ask, text, {"type": RECAP}, 0))
    for uid, ask, text, show, tokens in sorted(out, key=lambda x: str(x[0])):
        ask.message_id = _say(session, uid, text, show).id
        session.add(ask)
        if tokens:
            session.add(AiTokenUsage(user_id=uid, source="HEART", tokens=tokens))
    session.commit()
    return len(picks)


def _settle(session: Session, room: Community, turn: HeartRound) -> list[tuple[HeartWish, HeartWish]]:  # fmt: skip
    """Who matched. Each side is reduced to one broker message first; the
    outcome is worked out from the two messages and nothing else."""

    wishes = {(w.owner_id, w.target_id): w for w in shareable(session, room.id, broker.Intent.FOLLOW_UP)}  # fmt: skip
    pairs = sorted({tuple(sorted(k, key=str)) for k in wishes}, key=str)
    inside = _members(session, room).keys() & _agreed(session, room.id)
    out = []
    for a, b in pairs:
        _pair_lock(session, a, b)
        reachable = a in inside and b in inside and b not in hidden_author_ids(session, a)  # fmt: skip
        nid = uuid.uuid4()
        said = []
        for key in ((a, b), (b, a)):
            w = wishes.get(key)
            if w is not None:
                session.refresh(w)  # taken back a moment ago
            yes = w is not None and w.status == "ACTIVE" and reachable
            said.append(broker.message(nid, turn.id, yes, _aware(turn.closes_at)))
        if broker.settle(*said) is State.MUTUAL_ACCEPT:
            out.append((wishes[a, b], wishes[b, a]))
    return out


def release(session: Session, room: Community, *, by_host: bool = False) -> bool:
    """Close the round, for everyone at once. The host may do it early."""

    found = _open(session, room.id)
    if found is None:
        return False
    turn = _round(session, found.id)
    due = _aware(turn.opened_at) + C.HOST_OPEN if by_host else _aware(turn.closes_at)
    if turn.released_at is not None or due > utc_now():
        session.commit()
        return False
    turn.released_at = utc_now()
    session.add(turn)
    matched: dict[tuple[uuid.UUID, uuid.UUID], str] = {}
    for x, y in _settle(session, room, turn):
        x.status = y.status = "MATCHED"
        session.add(x)
        session.add(y)
        ensure_contact(session, requester_id=x.owner_id, recipient_id=y.owner_id)
        for me, peer in ((x.owner_id, y.owner_id), (y.owner_id, x.owner_id)):
            matched[me, peer] = names_for(session, me, [peer])[peer][0]
    for ask in session.exec(
        select(HeartAsk).where(HeartAsk.round_id == turn.id, col(HeartAsk.about_id).is_not(None))  # fmt: skip
    ).all():
        message = session.get(AgentMessage, ask.message_id) if ask.message_id else None
        if message is None or ask.about_id is None:
            continue
        both = (ask.owner_id, ask.about_id) in matched
        state = State.MUTUAL_ACCEPT if both else State.CLOSED_NO_MATCH
        # the choice goes too: afterwards every card without a match reads the same
        _patch(session, message, state=state, say=C.STATES[state], choice=None)
    for me, peer in sorted(matched, key=str):
        name = matched[me, peer]
        _say(session, me, C.MATCH_SAY.format(name=name), {"type": MATCH, "peer": str(peer), "name": name})  # fmt: skip
    session.commit()
    return True


def run_due(session: Session) -> int:
    """Twice a minute, from the worker."""

    asked = 0
    for room in open_rooms(session) if C.ENABLED else []:
        release(session, room)
        row = _row(session, room.id)
        if row.next_at is None:
            row.next_at = next_open(_profile(row), utc_now())
            session.add(row)
        due, profile = _aware(row.next_at) <= utc_now(), _profile(row)
        session.commit()
        _invite(session, room, profile)
        if due:
            asked += ask_round(session, room)
    return asked


# ---------- the big screen ----------
def set_phase(session: Session, room: Community, phase: str) -> None:
    row = _row(session, room.id, lock=True)
    if row.phase != phase:
        row.phase = phase
        row.next_at = next_open(_profile(row), utc_now())
        after = _profile(row).after_event
        if after:
            # 散场: today only a look back, the first questions 18 to 36 hours later
            low, high = after["first_round"]
            step = _profile(row).step
            row.next_at = _bucket(utc_now() + low + _rng.random() * (high - low), step)
            for uid in sorted(_agreed(session, room.id) & _members(session, room).keys(), key=str):  # fmt: skip
                _say(session, uid, recap(session, room, uid), {"type": RECAP})
        session.add(row)
    session.commit()


def screen(session: Session, room: Community) -> dict[str, Any]:
    """The room's screen: who is here and who settled something. Only what
    both sides said yes to is counted or named. Someone still waiting for an
    answer, or told no, does not appear in any form."""

    joined = session.exec(
        select(CommunityMembership.user_id)
        .where(
            CommunityMembership.community_id == room.id,
            CommunityMembership.status == "ACTIVE",
        )
        .order_by(col(CommunityMembership.joined_at).desc())
    ).all()
    ids = list(joined)
    settled = (
        AgentBump.status == "AGREED", AgentBump.mode != "peace",
        col(AgentBump.sender_id).in_(ids), col(AgentBump.recipient_id).in_(ids),
    )  # fmt: skip
    met = session.exec(select(func.count()).select_from(AgentBump).where(*settled)).one()  # fmt: skip
    rows = session.exec(
        select(AgentBump)
        .where(*settled)
        .order_by(col(AgentBump.updated_at).desc())
        .limit(12)
    ).all()
    hearts = session.exec(
        select(func.count())
        .select_from(HeartWish)
        .where(HeartWish.community_id == room.id, HeartWish.status == "MATCHED")
    ).one()
    wanted = {*ids[:16], *(r.sender_id for r in rows), *(r.recipient_id for r in rows)}
    names = {u: n for u, (n, _) in names_for(session, room.owner_id, wanted).items()}
    row, turn = session.get(RoomStage, room.id), _open(session, room.id)
    return {
        # the same clock for everybody
        "closes": _iso(turn.closes_at) if turn else None,
        "phase": row.phase if row else "booth",
        "count": len(ids),
        "names": [names[u] for u in ids[:16]],
        "met": met,
        "hearts": hearts // 2,
        "asks": C.ENABLED,
        "pairs": [
            {
                "id": str(r.id), "a": names[r.sender_id], "b": names[r.recipient_id],
                "looks": [_look(session, r.sender_id), _look(session, r.recipient_id)],
            }
            for r in rows
        ],
    }  # fmt: skip
