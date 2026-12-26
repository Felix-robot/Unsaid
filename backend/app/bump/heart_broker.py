"""What one person's Tiro may tell another's about 继续联系: six fields, each from a fixed list. No text, no reason,
no name, no feeling. This module imports no database, no model and nothing about people, so whatever calls it can only
hand over what is listed here; the outcome is worked out from these messages alone and is never put into a prompt."""

import uuid
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from enum import StrEnum
from typing import Any

VERSION = "heart/1"


class Intent(StrEnum):
    FOLLOW_UP = "FOLLOW_UP"


class Response(StrEnum):
    ACCEPT = "ACCEPT"
    # a no, nothing said, not seen, too late, taken back, blocked: the other side gets one and the same code
    NONE = "NONE"


class State(StrEnum):
    IDLE = "IDLE"
    WAITING = "WAITING"
    MUTUAL_ACCEPT = "MUTUAL_ACCEPT"
    CLOSED_NO_MATCH = "CLOSED_NO_MATCH"


class Refused(ValueError):
    pass


@dataclass(frozen=True)
class Message:
    protocol_version: str
    negotiation_id: str
    window_id: str
    intent_class: Intent
    response_code: Response
    expires_at_bucket: str


FIELDS = tuple(f.name for f in fields(Message))


def message(negotiation: uuid.UUID, window: uuid.UUID, accept: bool, until: datetime) -> dict[str, str]:  # fmt: skip
    return asdict(
        Message(
            VERSION, str(negotiation), str(window), Intent.FOLLOW_UP,
            Response.ACCEPT if accept else Response.NONE, until.strftime("%Y-%m-%dT%H:%MZ"),
        )
    )  # fmt: skip


def read(raw: dict[str, Any]) -> Message:
    """Exactly the six fields, each of the listed form. Anything else is refused whole."""

    if set(raw) != set(FIELDS) or not all(isinstance(v, str) for v in raw.values()):
        raise Refused("fields")
    try:
        if raw["protocol_version"] != VERSION:
            raise Refused("version")
        for key in ("negotiation_id", "window_id"):
            if str(uuid.UUID(raw[key])) != raw[key]:
                raise Refused(key)
        datetime.strptime(raw["expires_at_bucket"], "%Y-%m-%dT%H:%MZ")
        return Message(
            VERSION, raw["negotiation_id"], raw["window_id"], Intent(raw["intent_class"]),
            Response(raw["response_code"]), raw["expires_at_bucket"],
        )  # fmt: skip
    except ValueError as exc:
        raise Refused(str(exc)) from None


def settle(a: dict[str, Any], b: dict[str, Any]) -> State:
    x, y = read(a), read(b)
    if (x.negotiation_id, x.window_id) != (y.negotiation_id, y.window_id):
        raise Refused("not the same negotiation")
    if x.response_code is Response.ACCEPT and y.response_code is Response.ACCEPT:
        return State.MUTUAL_ACCEPT
    return State.CLOSED_NO_MATCH
