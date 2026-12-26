import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel

from app.agent.models import utc_now


class AgentBump(SQLModel, table=True):
    """One matter two Tiros carry between two people. Only what its owner
    agreed to pass on is stored here; the owner's own words and what they kept
    back stay in their private Tiro chat."""

    __tablename__ = "agent_bump"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    sender_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    recipient_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    mode: str = Field(max_length=16)  # meet | team | peace
    # INVITED -> SLIP (both can accept it) or STUCK (nothing fits yet) -> AGREED;
    # DECLINED / CANCELLED / EXPIRED end it
    status: str = Field(default="INVITED", max_length=16, index=True)
    line: str = Field(default="", max_length=200)  # what the recipient is told
    # the same line without the sender's name. Set: the recipient first answers
    # whether the matter suits them, and learns who asks only after that (known)
    ask: str = Field(default="", max_length=200)
    known: bool = False
    word: str = Field(
        default="", max_length=60
    )  # a sentence the sender chose to pass on
    reply_word: str = Field(default="", max_length=60)
    sender_items: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    recipient_items: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False)
    )
    result: dict[str, Any] | None = Field(default=None, sa_column=Column(JSON))
    sender_nod: bool = False
    recipient_nod: bool = False
    # the recipient asked not to be asked by this person again
    stopped: bool = Field(default=False, index=True)
    rounds: int = 0
    # the day after: 「还想再约吗」, told to the other side only when both said yes
    asked_again: bool = False
    sender_again: bool | None = None
    recipient_again: bool | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class CalendarItem(SQLModel, table=True):
    """A line someone put in their own 日历. What was settled with another
    person is not copied here: it is read from AgentBump (app.bump.calendar)."""

    __tablename__ = "calendar_item"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    title: str = Field(max_length=60)
    date: str = Field(max_length=10)  # 2026-12-30, China time
    s: int | None = None  # minutes after midnight; none = the whole day
    created_at: datetime = Field(default_factory=utc_now)


class HeartWish(SQLModel, table=True):
    """「还想和 TA 继续联系」, confirmed by its owner (app.bump.heart). The one
    table the follow-up path may read about what someone wants: what they told
    Tiro (memory_item, agent_message) is elsewhere and stays there."""

    __tablename__ = "heart_wish"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    community_id: uuid.UUID = Field(foreign_key="community.id", index=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    target_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    kind: str = Field(max_length=16)
    status: str = Field(default="ACTIVE", max_length=16)  # ACTIVE WITHDRAWN MATCHED
    created_at: datetime = Field(default_factory=utc_now)
    expires_at: datetime


class HeartRound(SQLModel, table=True):
    """One round of 偶尔问问: everybody is asked at opened_at, and everything
    is told or closed at closes_at."""

    __tablename__ = "heart_round"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    community_id: uuid.UUID = Field(foreign_key="community.id", index=True)
    opened_at: datetime
    closes_at: datetime
    released_at: datetime | None = None


class HeartAsk(SQLModel, table=True):
    """One card of a round. Why these two were picked is not recorded, here or
    anywhere else. No about: only a look back at the day, nothing to answer."""

    __tablename__ = "heart_ask"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    round_id: uuid.UUID = Field(foreign_key="heart_round.id", index=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    about_id: uuid.UUID | None = Field(default=None, foreign_key="user.id", index=True)
    status: str = Field(default="OPEN", max_length=16)  # OPEN RECAP + heart_config.ACTIONS
    message_id: uuid.UUID | None = None
    created_at: datetime = Field(default_factory=utc_now)


class HeartConsent(SQLModel, table=True):
    """「可以问我」: without a yes nobody is asked, or asked about. None: invited
    to say, nothing said yet."""

    __tablename__ = "heart_consent"

    community_id: uuid.UUID = Field(foreign_key="community.id", primary_key=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", primary_key=True)
    agreed: bool | None = None
    updated_at: datetime = Field(default_factory=utc_now)


class HeartAudit(SQLModel, table=True):
    """Who did what, when, to which pair (a hash). Also what the daily limits
    are counted from."""

    __tablename__ = "heart_audit"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    actor_id: uuid.UUID = Field(index=True)
    action: str = Field(max_length=16)  # WISH WITHDRAW ANSWER PROBE CONSENT
    pair: str = Field(default="", max_length=32, index=True)
    created_at: datetime = Field(default_factory=utc_now)


class MemoryExclusion(SQLModel, table=True):
    """「这次先不用」: a memory left out for a while. The memory itself stays."""

    __tablename__ = "memory_exclusions"

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    memory_id: uuid.UUID = Field(foreign_key="memory_item.id", index=True)
    session_id: uuid.UUID | None = None  # none = every conversation
    purpose_scope: str = Field(default="CHAT", max_length=16)
    expires_at: datetime


class RoomStage(SQLModel, table=True):
    """What the big screen of a room shows, and when the next round opens."""

    __tablename__ = "room_stage"

    community_id: uuid.UUID = Field(foreign_key="community.id", primary_key=True)
    phase: str = Field(default="booth", max_length=16)  # booth | show
    next_at: datetime | None = None
