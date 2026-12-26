"""人才库 (talent registry) for a community's organisers (HUSTAB pilot, 12-14).

Group owners and moderators see every active member as one row: what the member
put on their card (school, headline, city, skills, tags, stage, project, what
they look for, what they can offer, past projects). Only members who share it
are filled in: the account allows being recommended, the page is public and the
card boards are public. Everyone else is listed by name as 「未公开」, and a
member with no card yet as 「未登记」, so organisers know whom to remind.
The same rows export as CSV (Excel and Feishu Bitable both import it).
"""

from __future__ import annotations

import csv
import io
import uuid
from dataclasses import dataclass, field

from sqlmodel import Session, col, select

from app.agent.models import Profile
from app.community import org as O
from app.community.models import CommunityMembership
from app.content.profiles import PublicProfile
from app.content.service import names_for
from app.models import User
from app.persona.service import cards_of

REGISTERED, PRIVATE, MISSING = "已登记", "未公开", "未登记"


@dataclass
class Row:
    user_id: uuid.UUID
    name: str
    handle: str | None
    state: str
    school: str = ""
    headline: str = ""
    city: str = ""
    skills: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    stage: str = ""
    project: str = ""
    progress: str = ""
    role: str = ""
    doing: str = ""
    wants: list[str] = field(default_factory=list)
    looking_for: str = ""
    offers: str = ""
    past: list[str] = field(default_factory=list)


def registry(
    session: Session, community_id: uuid.UUID, viewer_id: uuid.UUID
) -> list[Row]:
    _, membership = O.member_of(session, community_id, viewer_id)
    O.need_admin(membership)
    members = session.exec(
        select(CommunityMembership)
        .where(
            CommunityMembership.community_id == community_id,
            CommunityMembership.status == "ACTIVE",
        )
        .order_by(col(CommunityMembership.joined_at))
    ).all()
    ids = [m.user_id for m in members]
    if not ids:
        return []
    users = {
        u.id: u for u in session.exec(select(User).where(col(User.id).in_(ids))).all()
    }
    pages = {
        p.user_id: p
        for p in session.exec(
            select(PublicProfile).where(col(PublicProfile.user_id).in_(ids))
        ).all()
    }
    profiles = {
        p.owner_id: p
        for p in session.exec(
            select(Profile).where(col(Profile.owner_id).in_(ids))
        ).all()
    }
    names = names_for(session, viewer_id, ids)
    rows: list[Row] = []
    for uid in ids:
        user = users.get(uid)
        if user is None or not user.is_active:
            continue
        page = pages.get(uid)
        prof = profiles.get(uid)
        name = names.get(uid, ("群成员", None))[0]
        handle = page.handle if page else None
        has_card = bool(
            prof and ((prof.headline or "").strip() or (prof.bio or "").strip())
        )
        shared = (
            user.tiros_recommendable
            and page is not None
            and page.visibility == "PUBLIC"
            and prof is not None
            and prof.cards_visibility == "PUBLIC"
        )
        if not has_card:
            rows.append(Row(uid, name, handle, MISSING))
            continue
        if not shared or prof is None or page is None:
            rows.append(Row(uid, name, handle, PRIVATE))
            continue
        cards = cards_of(prof)
        offer = cards.can_offer
        rows.append(
            Row(
                uid,
                name,
                handle,
                REGISTERED,
                school=page.institution or "",
                headline=page.headline or prof.headline or "",
                city=prof.location or "",
                skills=list(prof.skills or []),
                tags=list(prof.tags or []),
                stage=cards.doing.status or "",
                project=cards.doing.project or "",
                progress=cards.doing.progress or "",
                role=cards.doing.role or "",
                doing=cards.doing.summary or "",
                wants=list(cards.help_wanted.options),
                looking_for=cards.help_wanted.note or "",
                offers=offer.summary or "",
                past=[i.text for i in [*offer.projects, *offer.competitions]],
            )
        )
    order = {REGISTERED: 0, PRIVATE: 1, MISSING: 2}
    rows.sort(key=lambda r: order[r.state])
    return rows


HEADER = [
    "名字",
    "Tiros 号",
    "登记情况",
    "学校/单位",
    "一句话介绍",
    "城市",
    "技能",
    "标签",
    "阶段",
    "项目",
    "进度",
    "角色",
    "在做",
    "想要的帮助",
    "在找",
    "能提供",
    "做过的项目/比赛",
]


def registry_csv(rows: list[Row]) -> str:
    buf = io.StringIO()
    buf.write("﻿")  # Excel 打开不乱码
    w = csv.writer(buf)
    w.writerow(HEADER)
    for r in rows:
        w.writerow(
            [
                r.name,
                r.handle or "",
                r.state,
                r.school,
                r.headline,
                r.city,
                "、".join(r.skills),
                "、".join(r.tags),
                r.stage,
                r.project,
                r.progress,
                r.role,
                r.doing,
                "、".join(r.wants),
                r.looking_for,
                r.offers,
                "；".join(r.past),
            ]
        )
    return buf.getvalue()
