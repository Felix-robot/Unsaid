"""「帮我跟妈妈说一声」 is a message to hand over: it is read as one, and nothing is asked back."""

import datetime as dt
from types import SimpleNamespace

import pytest

from app.bump import rules
from app.bump import service as S
from app.bump.sky import NOT_TELL, TELL


@pytest.mark.parametrize(
    ("text", "tell"),
    [
        ("帮我跟妈妈说一声，我想买本新的书还她", True),
        ("告诉妈妈我明天晚点到", True),
        ("帮我转告阿青，快递我拿了", True),
        ("帮我问问阿青能不能借我相机", False),
        ("别告诉她是我", False),
        ("你告诉我该怎么办", False),
        ("想约阿青周末看展", False),
    ],
)
def test_a_message_is_told_from_a_request(text: str, tell: bool) -> None:
    assert (bool(TELL.search(text)) and not NOT_TELL.search(text)) is tell


def test_a_message_reads_as_one() -> None:
    item = rules.clean(
        {"kind": "act", "act": "小满明天晚点到", "still": True, "tell": True},
        dt.date(2026, 12, 27),
    )
    assert item["text"] == "小满明天晚点到"
    bump = SimpleNamespace(sender_items=[item])
    assert S.asked(bump, "小满") == "小满让我跟你说一声：明天晚点到。"  # type: ignore[arg-type]
