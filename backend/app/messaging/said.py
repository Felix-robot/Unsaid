"""What members said about themselves in a group, for finding people there (12-14).

At the 12-13 hackathon booth 15 of 23 real members never made a public page: they
introduced themselves in the group chat (「我会前端，在找队友」) and Tiro could not
find them, so nobody could reach them. Now a member's own messages in a group
count as their self-introduction for the other members of that group:

- only messages the viewer can read anyway (readable_messages: visible, not
  deleted, history allowed, no blocked senders);
- only clauses that describe the speaker: asks (@Tiro …, 找/求/有没有/谁会/缺/招 …)
  are dropped, so 「@Tiro 找会前端的人」 never makes the asker a 前端 match;
- only members who allow being recommended (User.tiros_recommendable) and who
  have no page or a page that is public, searchable and recommendable: a member
  who made their page private or turned search/recommend off stays out.
"""

import re
import uuid
from dataclasses import dataclass, field

from sqlmodel import Session, col, select

from app.community.brief import readable_messages, sender_names
from app.community.models import Community, CommunityMembership
from app.content.profiles import PublicProfile
from app.messaging.share import message_display_text
from app.models import User

SCAN = 400  # newest readable messages looked at
PER_MEMBER = 6  # clauses kept per member
CLAUSE_CHARS = 80

_MENTION = re.compile(r"@\S+")
_SPLIT = re.compile(r"[，。！？!?；;\n,]+")
# a clause that asks for someone instead of describing the speaker
_ASKING = re.compile(r"找|求|有没有|有无|谁会|谁能|谁懂|谁有|缺|招|需要|想要一?[个位名]|推荐")


@dataclass
class Member:
    user_id: uuid.UUID
    name: str
    page: PublicProfile | None  # only a public, searchable, recommendable page
    said: list[str] = field(default_factory=list)

    @property
    def said_text(self) -> str:
        return " ".join(self.said)


def _clauses(text: str) -> list[str]:
    out: list[str] = []
    for raw in _SPLIT.split(_MENTION.sub(" ", text)):
        clause = " ".join(raw.split())
        if len(clause) < 2 or _ASKING.search(clause):
            continue
        out.append(clause[:CLAUSE_CHARS])
    return out


def findable_members(
    session: Session,
    *,
    community: Community,
    membership: CommunityMembership,
    viewer_id: uuid.UUID,
    hidden: set[uuid.UUID],
) -> list[Member]:
    """Members of ``community`` the viewer may be shown as people to contact:
    with a public page, or with something they said about themselves here."""
    rows = session.exec(
        select(User, PublicProfile)
        .join(CommunityMembership, col(CommunityMembership.user_id) == col(User.id))
        .outerjoin(PublicProfile, col(PublicProfile.user_id) == col(User.id))
        .where(
            CommunityMembership.community_id == community.id,
            CommunityMembership.status == "ACTIVE",
            col(User.is_active).is_(True),
            col(User.tiros_recommendable).is_(True),
            User.id != viewer_id,
        )
    ).all()
    members: dict[uuid.UUID, Member] = {}
    for user, page in rows:
        if user.id in hidden:
            continue
        if page is not None and not (
            page.visibility == "PUBLIC" and page.search_visible and page.recommend_visible
        ):
            continue
        members[user.id] = Member(user_id=user.id, name="", page=page)
    if not members:
        return []
    for row in readable_messages(
        session, community=community, membership=membership, viewer_id=viewer_id, limit=SCAN
    ):
        member = members.get(row.sender_id)
        if member is None:
            continue
        text = message_display_text(row.content, row.content_json, links=False)
        for clause in _clauses(text):
            if clause not in member.said:
                member.said.append(clause)
    names = sender_names(session, community.id, set(members))
    out: list[Member] = []
    for member in members.values():
        member.said = member.said[-PER_MEMBER:]
        if member.page is None and not member.said:
            continue
        member.name = (member.page.display_name if member.page else None) or names.get(
            member.user_id, ""
        ) or "群成员"
        out.append(member)
    return out
