"""Group images are described once and read by summaries and @Tiro (app.vision)."""

import uuid
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agent.models import utc_now
from app.content.media import MediaObject, MessageAttachment
from app.messaging.models import CommunityMessage
from app.vision import service
from app.vision.models import MediaCaption
from tests.messaging.test_messaging import messaging_fixture

API = "/api/v1"


def _say(client: TestClient, headers: dict[str, str], room_id: str, text: str) -> Any:
    return client.post(
        f"{API}/rooms/{room_id}/messages",
        headers=headers,
        json={"client_message_id": str(uuid.uuid4()), "content": text},
    )


def _attach_image(db: Session, message_id: str, owner_id: uuid.UUID) -> uuid.UUID:
    media = MediaObject(
        owner_id=owner_id,
        purpose="MESSAGE_ATTACHMENT",
        filename="a.jpg",
        mime_type="image/jpeg",
        size_bytes=10,
        sha256="0" * 64,
        upload_token_hash="0" * 64,
        expires_at=utc_now() + timedelta(days=1),
        status="BOUND",
    )
    db.add(media)
    db.flush()
    db.add(
        MessageAttachment(
            media_id=media.id, community_message_id=uuid.UUID(message_id), position=0
        )
    )
    db.commit()
    return media.id


def test_with_images_replaces_the_placeholder() -> None:
    assert service.with_images("[图片]", ["一张课程表截图"]) == "[图片：一张课程表截图]"
    assert service.with_images("附件：IMG_1.jpg", [""]) == "[图片]"
    assert service.with_images("看这个", ["海报"]) == "看这个 [图片：海报]"
    assert service.with_images("你好", None) == "你好"


def test_images_are_described_once_and_reach_the_summary(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, member, _, _community_id, room_id = messaging_fixture(client, db)
    _say(client, member, room_id, "下周的安排在图里")
    pic = _say(client, member, room_id, "[图片]").json()
    sender = db.get(CommunityMessage, uuid.UUID(pic["id"]))
    assert sender is not None
    media_id = _attach_image(db, pic["id"], sender.sender_id)

    calls: list[uuid.UUID] = []

    def describe(media: uuid.UUID, _timeout: float = 20.0) -> tuple[str, int, bool]:
        calls.append(media)
        return "日程表截图：周三 19:00 路演彩排", 300, True

    monkeypatch.setattr(service, "_describe", describe)
    seen: list[dict[str, Any]] = []
    import app.messaging.summary as summary

    def fake_json(
        _prompt: str, payload: dict[str, Any], _fake: Any, **_kw: Any
    ) -> tuple[dict[str, Any], int]:
        seen.append(payload)
        return {
            "points": ["周三 19:00 路演彩排"],
            "decisions": [],
            "todos": [],
            "open_questions": [],
        }, 10

    monkeypatch.setattr(summary, "run_json_task", fake_json)
    asked = _say(client, owner, room_id, "@Tiro 总结一下")
    assert asked.headers["X-Tiros-Summary"] == "queued"
    texts = [m["text"] for m in seen[0]["messages"]]
    assert "[图片：日程表截图：周三 19:00 路演彩排]" in texts
    db.expire_all()
    cached = db.get(MediaCaption, media_id)
    assert cached is not None and cached.tokens == 300

    # cached: a second lookup does not call the model again
    again, spent = service.message_images(db, [uuid.UUID(pic["id"])])
    assert (
        again[uuid.UUID(pic["id"])] == ["日程表截图：周三 19:00 路演彩排"]
        and spent == 0
    )
    assert calls == [media_id]


def test_a_failed_description_is_retried_later(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    media_id = uuid.uuid4()
    monkeypatch.setattr(service, "_describe", lambda _m, _t=20.0: ("", 0, False))
    found, _ = service.captions(db, [media_id])
    assert found == {media_id: ""}
    assert (
        db.exec(select(MediaCaption).where(MediaCaption.media_id == media_id)).first()
        is None
    )


def _media(db: Session, owner_id: uuid.UUID, *, mime: str = "image/jpeg", status: str = "READY") -> uuid.UUID:
    media = MediaObject(owner_id=owner_id, purpose="MESSAGE_ATTACHMENT", filename="p.jpg", mime_type=mime,
                        size_bytes=10, sha256="0" * 64, upload_token_hash="0" * 64,
                        expires_at=utc_now() + timedelta(days=1), status=status)
    db.add(media)
    db.commit()
    return media.id


def test_private_chat_images_reach_tiro_and_stay_the_senders(
    client: TestClient, db: Session, normal_user_token_headers: dict[str, str],
    superuser_token_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.agent.models import AgentMessage
    from app.models import User
    from tests.agent.test_agent_api import create_session

    me = client.get(f"{API}/users/me", headers=normal_user_token_headers).json()
    other = client.get(f"{API}/users/me", headers=superuser_token_headers).json()
    assert db.get(User, uuid.UUID(me["id"])) is not None
    mine = _media(db, uuid.UUID(me["id"]))
    theirs = _media(db, uuid.UUID(other["id"]))
    monkeypatch.setattr(service, "_describe", lambda _m, _t=20.0: ("活动海报：周六 14:00 黑客松开幕", 200, True))
    sid = create_session(client, normal_user_token_headers)

    def run(content: str, media: list[uuid.UUID]) -> Any:
        cmid = str(uuid.uuid4())
        return client.post(f"{API}/agent/sessions/{sid}/runs",
                           headers={**normal_user_token_headers, "Idempotency-Key": cmid},
                           json={"message": {"client_message_id": cmid, "content": content,
                                             "media_ids": [str(m) for m in media]}})

    # someone else's image, or one that isn't uploaded, is refused
    assert run("看看", [theirs]).status_code == 422
    assert run("看看", [_media(db, uuid.UUID(me["id"]), status="RESERVED")]).status_code == 422
    ok = run("帮我看看这张海报", [mine])
    assert ok.status_code == 202, ok.text
    db.expire_all()
    msg = db.exec(select(AgentMessage).where(AgentMessage.run_id == uuid.UUID(ok.json()["id"]),
                                             AgentMessage.role == "user")).one()
    assert msg.content_json["images"] == [str(mine)] and msg.content_json["text"] == "帮我看看这张海报"
    assert msg.content == "帮我看看这张海报 [图片：活动海报：周六 14:00 黑客松开幕]"
    # the image stays unbound: only the sender can open it
    assert client.get(f"{API}/media/{mine}", headers=superuser_token_headers).status_code == 404


def test_an_empty_model_answer_is_retried_then_left_uncached(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    import app.llm.client as llm_client
    from app.core.config import settings

    answers = iter(["  ", "课程表截图：周一 8:00 高数"])
    calls: list[dict[str, Any]] = []

    def create(**kw: Any) -> Any:
        calls.append(kw)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=next(answers, "")))],
            usage=SimpleNamespace(prompt_tokens=300, completion_tokens=10),
        )

    fake = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    monkeypatch.setattr(settings, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(llm_client, "openai_client", lambda: fake)
    monkeypatch.setattr(service, "_jpeg_data_url", lambda _m: "data:image/jpeg;base64,AA==")
    assert service._describe(uuid.uuid4()) == ("课程表截图：周一 8:00 高数", 620, True)
    assert len(calls) == 2
    answers = iter(["", ""])
    assert service._describe(uuid.uuid4()) == ("", 620, False)
