import uuid
from datetime import datetime

from sqlalchemy import Index, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.agent.models import utc_now


class TagEndorsement(SQLModel, table=True):
    """Someone who knows the owner vouches for one of the owner's public tags (他人认可)."""

    __tablename__ = "tag_endorsement"
    __table_args__ = (
        UniqueConstraint("owner_id", "normalized_tag", "endorser_id"),
        Index("ix_tag_endorsement_endorser_created", "endorser_id", "created_at"),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    normalized_tag: str = Field(max_length=40)
    endorser_id: uuid.UUID = Field(foreign_key="user.id")
    note: str = Field(default="", max_length=60)
    created_at: datetime = Field(default_factory=utc_now)
    # the owner may hide one from their page; it then stops counting too
    hidden_at: datetime | None = Field(default=None)


class TagEvidence(SQLModel, table=True):
    """A link to work that backs one tag (作品、仓库、上线的产品): the 「有作品」 mark."""

    __tablename__ = "tag_evidence"
    __table_args__ = (UniqueConstraint("user_id", "normalized_tag"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    user_id: uuid.UUID = Field(foreign_key="user.id", index=True)
    normalized_tag: str = Field(max_length=40)
    url: str = Field(max_length=300)
    created_at: datetime = Field(default_factory=utc_now)


class SchoolVerification(SQLModel, table=True):
    """The owner proved a mailbox at a school domain (学校邮箱认证). Only the domain is kept."""

    __tablename__ = "school_verification"

    user_id: uuid.UUID = Field(foreign_key="user.id", primary_key=True)
    domain: str = Field(max_length=120)
    verified_at: datetime = Field(default_factory=utc_now)
