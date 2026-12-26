"""Three levels of trust for what a profile says (12-13, after Solus's 信用分):

* 自述 (self): the owner wrote it, or confirmed it from the AI card. Every tag starts here.
* 有认证 (verified): backed by something outside the owner's own words. A work link on a
  tag (「有作品」: repo, portfolio, live product), and a mailbox at a school domain
  (学校邮箱认证) for the school line.
* 他人认可 (endorsed): people who know the owner — a shared group, a contact or a mutual
  follow — vouch for one tag, optionally with one line.

No single number is shown: each tag carries its level and how many people back it.

Making it not worth faking (Solus: 「让攻击者无利可图」):
* only people with a real tie to the owner can endorse, at most ENDORSE_PER_DAY a day;
* an endorser counts only when their own account is at least ENDORSER_MIN_AGE old and has
  a public page (fresh throwaway accounts are shown but add nothing);
* two people endorsing each other count half each way (互刷);
* the counted weight of one tag stops at COUNT_CAP;
* the owner can hide an endorsement; hidden ones don't count.

Find-people ranking uses ``trust_weights`` as a small boost on top of tag matching.
"""

import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlmodel import Session, col, func, select

from app.agent.models import utc_now
from app.community.models import CommunityMembership
from app.content.profiles import PublicProfile, PublicProfileTag
from app.content.service import contact_ids, hidden_author_ids
from app.models import User
from app.trust.models import SchoolVerification, TagEndorsement, TagEvidence

ENDORSE_PER_DAY = 10
ENDORSER_MIN_AGE = timedelta(days=3)
COUNT_CAP = 5.0
SCHOOL_DOMAIN = re.compile(r"(?:^|\.)(?:edu(?:\.[a-z]{2})?|ac\.[a-z]{2})$")
URL = re.compile(r"^https?://[^\s/$.?#].[^\s]*$", re.IGNORECASE)


def is_school_domain(domain: str) -> bool:
    return bool(SCHOOL_DOMAIN.search(domain.strip().lower()))


def valid_work_url(url: str) -> bool:
    return bool(URL.match(url.strip())) and len(url.strip()) <= 300


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


def tied(session: Session, a: uuid.UUID, b: uuid.UUID) -> bool:
    """A shared active group, a contact or a mutual follow."""
    if a == b:
        return False
    if b in contact_ids(session, a):
        return True
    mine = select(CommunityMembership.community_id).where(
        CommunityMembership.user_id == a, CommunityMembership.status == "ACTIVE"
    )
    return (
        session.exec(
            select(func.count())
            .select_from(CommunityMembership)
            .where(
                CommunityMembership.user_id == b,
                CommunityMembership.status == "ACTIVE",
                col(CommunityMembership.community_id).in_(mine),
            )
        ).one()
        > 0
    )


def endorsed_today(session: Session, endorser_id: uuid.UUID) -> int:
    since = utc_now() - timedelta(days=1)
    return session.exec(
        select(func.count())
        .select_from(TagEndorsement)
        .where(
            TagEndorsement.endorser_id == endorser_id,
            col(TagEndorsement.created_at) >= since,
        )
    ).one()


def _counting_endorsers(session: Session, ids: set[uuid.UUID]) -> set[uuid.UUID]:
    """Endorsers whose word adds weight: account old enough and a public page."""
    if not ids:
        return set()
    cutoff = utc_now() - ENDORSER_MIN_AGE
    old = {
        u.id
        for u in session.exec(select(User).where(col(User.id).in_(ids))).all()
        if u.created_at is not None and _aware(u.created_at) <= cutoff and u.is_active
    }
    public = set(
        session.exec(
            select(PublicProfile.user_id).where(
                col(PublicProfile.user_id).in_(old),
                PublicProfile.visibility == "PUBLIC",
            )
        ).all()
    )
    return old & public


@dataclass
class TagTrust:
    level: str = "self"  # self | endorsed | work
    weight: float = 0.0
    endorsements: list[TagEndorsement] = field(default_factory=list)
    work_url: str | None = None


def tag_trust(session: Session, owner_id: uuid.UUID) -> dict[str, TagTrust]:
    """normalized tag → its trust (visible endorsements only, newest first)."""
    rows = session.exec(
        select(TagEndorsement)
        .where(
            TagEndorsement.owner_id == owner_id, col(TagEndorsement.hidden_at).is_(None)
        )
        .order_by(col(TagEndorsement.created_at).desc())
    ).all()
    counting = _counting_endorsers(session, {r.endorser_id for r in rows})
    reciprocal = set(
        session.exec(
            select(TagEndorsement.owner_id).where(
                TagEndorsement.endorser_id == owner_id,
                col(TagEndorsement.owner_id).in_({r.endorser_id for r in rows}),
                col(TagEndorsement.hidden_at).is_(None),
            )
        ).all()
    )
    out: dict[str, TagTrust] = {}
    for row in rows:
        t = out.setdefault(row.normalized_tag, TagTrust())
        t.endorsements.append(row)
        if row.endorser_id in counting:
            t.weight += 0.5 if row.endorser_id in reciprocal else 1.0
    for ev in session.exec(
        select(TagEvidence).where(TagEvidence.user_id == owner_id)
    ).all():
        out.setdefault(ev.normalized_tag, TagTrust()).work_url = ev.url
    for t in out.values():
        t.weight = min(COUNT_CAP, t.weight)
        t.level = "work" if t.work_url else "endorsed" if t.weight >= 1 else "self"
    return out


def trust_weights(
    session: Session, user_ids: list[uuid.UUID]
) -> dict[uuid.UUID, dict[str, float]]:
    """For ranking: per user, per normalized tag, 0..COUNT_CAP+2 (a work link adds 2)."""
    return {
        uid: {
            tag: t.weight + (2.0 if t.work_url else 0.0)
            for tag, t in tag_trust(session, uid).items()
        }
        for uid in user_ids
    }


def school_domain(session: Session, user_id: uuid.UUID) -> str | None:
    row = session.get(SchoolVerification, user_id)
    return row.domain if row else None


def normalize_tag(text: str) -> str:
    """The same key public_profile_tag uses."""
    return " ".join(text.split()).casefold()


def owner_tag(
    session: Session, owner_id: uuid.UUID, text: str
) -> PublicProfileTag | None:
    norm = normalize_tag(text)
    return session.exec(
        select(PublicProfileTag).where(
            PublicProfileTag.user_id == owner_id,
            PublicProfileTag.normalized_tag == norm,
        )
    ).first()


def visible_endorsers(
    session: Session, viewer_id: uuid.UUID, rows: list[TagEndorsement]
) -> list[TagEndorsement]:
    hidden = hidden_author_ids(session, viewer_id)
    return [r for r in rows if r.endorser_id not in hidden]
