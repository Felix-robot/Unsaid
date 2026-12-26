import re
import unicodedata
import uuid

from sqlmodel import Session, col, select

from app.agent.people_finder import rule_understanding
from app.community.models import Community, CommunityMembership
from app.community.policy import can_read_history
from app.content.profiles import PublicProfileTag
from app.content.service import hidden_author_ids
from app.messaging.models import CommunityMessage
from app.messaging.said import findable_members
from app.messaging.schemas import GroupTirosCandidate, GroupTirosResult
from app.messaging.service import MessagingError, _active_room
from app.messaging.tiro_reply import tiro_ask
from app.persona.service import matching_profile_text

MENTION = re.compile(r"@tiros?(?![a-z0-9_])", re.IGNORECASE)
STOP = re.compile(r"帮我|有没有|推荐|擅长|需要|一位|一个|找|会|做|的|人|谁|能")


def _terms(content: str) -> tuple[str, list[str]]:
    query = MENTION.sub("", content).strip()
    cleaned = unicodedata.normalize("NFKC", query).casefold()
    cleaned = STOP.sub(" ", cleaned)
    tokens = [
        token
        for token in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9+#.]{2,}", cleaned)
        if token not in {"find", "looking", "for", "someone"}
    ]
    understood = rule_understanding(query)
    for syn in understood.get("terms") or []:
        norm_syn = unicodedata.normalize("NFKC", str(syn)).casefold().strip()
        if len(norm_syn) >= 2 and norm_syn not in tokens:
            tokens.append(norm_syn)
    out = ([cleaned.strip()] if len(cleaned.strip()) >= 2 else []) + tokens
    return query, list(dict.fromkeys(out))


def search_group_tiros(
    session: Session, *, room_id: uuid.UUID, message_id: uuid.UUID, viewer_id: uuid.UUID,
) -> GroupTirosResult:
    room, membership = _active_room(session, room_id=room_id, user_id=viewer_id)
    community = session.get(Community, room.community_id)
    message = session.get(CommunityMessage, message_id)
    if (community is None or not community.allow_tiros or message is None
        or message.room_id != room_id or message.deleted_at is not None
        or message.moderation_status != "VISIBLE" or not MENTION.search(message.content)
        or not can_read_history(community, membership, message.created_at)):
        raise MessagingError("GROUP_TIROS_NOT_FOUND", "Tiro lookup not available", 404)
    query, tokens = _terms(message.content)
    mode = tiro_ask(message.content) or "reply"
    if not tokens or mode != "people":
        # @Tiro 总结 asks for a room summary (app.messaging.summary); anything
        # without a find-people trigger gets Tiro's reply (app.messaging.tiro_reply).
        return GroupTirosResult(message_id=message_id, query=query, candidates=[],
                                total=0, mode=mode)
    hidden = hidden_author_ids(session, viewer_id)
    if message.sender_id in hidden:
        raise MessagingError("GROUP_TIROS_NOT_FOUND", "Tiro lookup not available", 404)
    members = findable_members(session, community=community, membership=membership,
                               viewer_id=viewer_id, hidden=hidden)
    if not members:
        return GroupTirosResult(message_id=message_id, query=query, candidates=[],
                                total=0, mode=mode)
    page_ids = [m.user_id for m in members if m.page is not None]
    tags_by_user: dict[uuid.UUID, list[PublicProfileTag]] = {}
    for tag in session.exec(
        select(PublicProfileTag).where(col(PublicProfileTag.user_id).in_(page_ids))
    ).all() if page_ids else []:
        tags_by_user.setdefault(tag.user_id, []).append(tag)

    words = tokens[1:] if len(tokens) > 1 else tokens
    scored: list[tuple[int, GroupTirosCandidate]] = []
    for member in members:
        profile = member.page
        matched: list[str] = []
        score = 0
        if profile is not None:
            for tag in tags_by_user.get(member.user_id, []):
                normalized = unicodedata.normalize("NFKC", tag.normalized_tag).casefold()
                if len(normalized) >= 2 and any(
                    normalized in token or token in normalized for token in tokens
                ):
                    matched.append(tag.text)
                    score += 3
            _, extra_text = matching_profile_text(session, member.user_id)
            haystack = unicodedata.normalize(
                "NFKC",
                f"{profile.headline or ''} {profile.bio or ''} {extra_text}",
            ).casefold()
            for token in words:
                if len(token) >= 2 and token in haystack:
                    score += 2
                    if token not in {m.casefold() for m in matched} and len(matched) < 5:
                        matched.append(token)
        said: str | None = None
        for clause in member.said:
            folded = unicodedata.normalize("NFKC", clause).casefold()
            hits = [t for t in words if len(t) >= 2 and t in folded]
            if not hits:
                continue
            score += 2
            said = said or clause
            for token in hits:
                if token not in {m.casefold() for m in matched} and len(matched) < 5:
                    matched.append(token)
        if score <= 0:
            continue
        scored.append((
            score,
            GroupTirosCandidate(
                user_id=member.user_id,
                handle=profile.handle if profile else None,
                display_name=member.name,
                matched_tags=matched[:5],
                avatar_media_id=profile.avatar_media_id if profile else None,
                headline=(profile.headline or None) if profile else None,
                institution=(profile.institution or None) if profile else None,
                said=said,
            ),
        ))
    ranked = [
        cand
        for _, cand in sorted(
            scored,
            key=lambda pair: (-pair[0], -len(pair[1].matched_tags), pair[1].handle or "~",
                              str(pair[1].user_id)),
        )
    ]
    return GroupTirosResult(message_id=message_id, query=query,
                            candidates=ranked[:20], total=len(ranked), mode=mode)


def member_cards(
    session: Session, community: Community, membership: CommunityMembership,
    viewer_id: uuid.UUID, limit: int = 40,
) -> list[dict[str, object]]:
    """The same members a people search may show, as short cards for Tiro's group reply:
    display name, headline, institution, up to 5 confirmed public tags, and what they
    said about themselves in this group (app.messaging.said). Nothing else."""
    hidden = hidden_author_ids(session, viewer_id)
    members = findable_members(session, community=community, membership=membership,
                               viewer_id=viewer_id, hidden=hidden)
    members.sort(key=lambda m: (m.page is None, -len(m.said)))
    members = members[:limit]
    if not members:
        return []
    page_ids = [m.user_id for m in members if m.page is not None]
    tags: dict[uuid.UUID, list[str]] = {}
    for tag in session.exec(select(PublicProfileTag).where(
        col(PublicProfileTag.user_id).in_(page_ids)
    )).all() if page_ids else []:
        tags.setdefault(tag.user_id, []).append(tag.text)
    from app.trust.service import normalize_tag, school_domain, tag_trust

    def marked(user_id: uuid.UUID, texts: list[str]) -> list[str]:
        """「UI 设计（3 人认可）」「小程序（有作品）」: Tiro may cite how well a skill is backed."""
        marks = tag_trust(session, user_id)
        out: list[str] = []
        for text in texts:
            mark = marks.get(normalize_tag(text))
            if mark is not None and mark.work_url:
                out.append(f"{text}（有作品）")
            elif mark is not None and mark.level == "endorsed":
                out.append(f"{text}（{len(mark.endorsements)} 人认可）")
            else:
                out.append(text)
        return out

    cards: list[dict[str, object]] = []
    for m in members:
        p = m.page
        card: dict[str, object] = {
            "name": m.name,
            "headline": ((p.headline or "") if p else "")[:60],
            "school": ((p.institution or "") if p else "")[:30],
            "school_mail_verified": (school_domain(session, m.user_id) or "") if p else "",
            "tags": marked(m.user_id, tags.get(m.user_id, [])[:5]) if p else [],
            "said_in_group": "；".join(m.said)[:160],
        }
        cards.append({k: v for k, v in card.items() if v})
    return cards
