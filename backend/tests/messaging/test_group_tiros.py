import uuid

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, col, select

from tests.messaging.test_messaging import messaging_fixture


def test_group_tiros_uses_only_current_public_confirmed_tags(
    client: TestClient, db: Session,
) -> None:
    owner, member, outsider, community_id, room_id = messaging_fixture(client, db)
    handle = "groupai" + uuid.uuid4().hex[:10]
    profile = client.put("/api/v1/profiles/me/public", headers=owner, json={
        "handle": handle, "display_name": "前端同学", "visibility": "PUBLIC",
        "search_visible": True, "recommend_visible": True,
    })
    assert profile.status_code == 200, profile.text
    tag = client.post("/api/v1/profiles/me/tags", headers=owner,
                      json={"text": "前端开发"})
    assert tag.status_code == 201, tag.text
    message_url = f"/api/v1/rooms/{room_id}/messages"
    sent = client.post(message_url, headers=member, json={
        "client_message_id": str(uuid.uuid4()), "content": "@Tiro 帮我找会做前端的人",
    })
    assert sent.status_code == 201, sent.text
    result_url = f"{message_url}/{sent.json()['id']}/tiros"
    assert client.get(result_url, headers=outsider).status_code == 404
    result = client.get(result_url, headers=member)
    assert result.status_code == 200, result.text
    assert result.json()["total"] == 1
    assert result.json()["candidates"] == [{
        "user_id": profile.json()["user_id"], "handle": handle,
        "display_name": "前端同学", "matched_tags": ["前端开发"],
        "avatar_media_id": None, "headline": None, "institution": None, "said": None,
    }]
    assert client.get(result_url, headers=owner).json()["candidates"] == []
    # Current profile/search consent is rechecked for every result, including old messages.
    private = client.put("/api/v1/profiles/me/public", headers={**owner, "If-Match": "1"}, json={
        "handle": handle, "display_name": "前端同学", "visibility": "PRIVATE",
        "search_visible": False, "recommend_visible": True,
    })
    assert private.status_code == 200
    assert private.json()["recommend_visible"] is False
    assert client.get(result_url, headers=member).json()["candidates"] == []
    reopened = client.put("/api/v1/profiles/me/public", headers={**owner, "If-Match": "2"}, json={
        "handle": handle, "display_name": "前端同学", "visibility": "PUBLIC",
        "search_visible": True, "recommend_visible": True,
    })
    assert reopened.status_code == 200
    assert client.get(result_url, headers=member).json()["total"] == 1
    assert client.put("/api/v1/privacy/me", headers={**owner, "If-Match": "1"}, json={
        "tiros_recommendable": False, "invitation_scope": "ANYONE",
    }).status_code == 200
    assert client.get(result_url, headers=member).json()["candidates"] == []
    assert client.put("/api/v1/privacy/me", headers={**owner, "If-Match": "2"}, json={
        "tiros_recommendable": True, "invitation_scope": "ANYONE",
    }).status_code == 200
    assert client.get(result_url, headers=member).json()["total"] == 1
    opted_out = client.put("/api/v1/profiles/me/public", headers={**owner, "If-Match": "3"}, json={
        "handle": handle, "display_name": "前端同学", "visibility": "PUBLIC",
        "search_visible": True, "recommend_visible": False,
    })
    assert opted_out.status_code == 200
    assert client.get(result_url, headers=member).json()["candidates"] == []
    assert len(client.get("/api/v1/search/people", headers=member,
                          params={"q": handle}).json()) == 1
    assert client.put("/api/v1/profiles/me/public", headers={**owner, "If-Match": "4"}, json={
        "handle": handle, "display_name": "前端同学", "visibility": "PUBLIC",
        "search_visible": True, "recommend_visible": True,
    }).status_code == 200
    assert client.get(result_url, headers=member).json()["total"] == 1
    assert client.delete(f"/api/v1/profiles/me/tags/{tag.json()['id']}", headers=owner).status_code == 204
    assert client.get(result_url, headers=member).json()["candidates"] == []
    assert client.post("/api/v1/profiles/me/tags", headers=owner,
                       json={"text": "前端开发"}).status_code == 201
    assert client.post("/api/v1/blocks", headers=member,
                       json={"user_id": profile.json()["user_id"]}).status_code == 204
    assert client.get(result_url, headers=member).json()["candidates"] == []
    disabled = client.patch(f"/api/v1/communities/{community_id}",
                            headers={**owner, "If-Match": "1"}, json={"allow_tiros": False})
    assert disabled.status_code == 200, disabled.text
    assert client.get(result_url, headers=member).status_code == 404
    assert client.post(message_url, headers=member, json={
        "client_message_id": str(uuid.uuid4()), "content": "@Tiros 找前端",
    }).status_code == 403
    assert client.post(message_url, headers=member, json={
        "client_message_id": str(uuid.uuid4()), "content": "普通群消息",
    }).status_code == 201


def test_group_tiros_finds_members_by_what_they_said_in_the_group(
    client: TestClient, db: Session,
) -> None:
    """12-14 hackathon: most members never made a page, they introduced themselves in
    the chat. Tiro finds them by that (asks never count), and one tap reaches them."""
    owner, member, _outsider, community_id, room_id = messaging_fixture(client, db)
    owner_id = client.get("/api/v1/users/me", headers=owner).json()["id"]
    member_id = client.get("/api/v1/users/me", headers=member).json()["id"]
    url = f"/api/v1/rooms/{room_id}/messages"

    def say(headers: dict[str, str], text: str) -> str:
        sent = client.post(url, headers=headers, json={
            "client_message_id": str(uuid.uuid4()), "content": text})
        assert sent.status_code == 201, sent.text
        return str(sent.json()["id"])

    say(owner, "大家好，我是阿杰，会写小程序前端，在找做设计的队友")
    ask = say(member, "@Tiro 帮我找会小程序的人")
    got = client.get(f"{url}/{ask}/tiros", headers=member).json()
    assert got["total"] == 1, got
    hit = got["candidates"][0]
    assert hit["user_id"] == owner_id and hit["handle"] is None
    assert "小程序" in hit["said"] and "设计" not in hit["said"]
    # the asker's own ask does not make them a 小程序 match for others
    back = say(owner, "@Tiro 找会小程序的人")
    assert client.get(f"{url}/{back}/tiros", headers=owner).json()["candidates"] == []
    # nor does someone asking for 设计 make 阿杰 a designer
    design = say(member, "@Tiro 找会设计的人")
    assert client.get(f"{url}/{design}/tiros", headers=member).json()["candidates"] == []

    # 1-on-1 Tiro finds them too
    from app.agent.people_finder import find_people
    found = find_people(db, user_id=uuid.UUID(member_id), query="找会小程序的人",
                        understanding={"terms": ["小程序"], "primary": ["小程序"]})
    # (other tests leave public pages that mention 小程序 too: look at this member only)
    mine = [c for c in found["candidates"] if c["user_id"] == owner_id]
    assert len(mine) == 1
    assert any("在群里说过" in r for r in mine[0]["reasons"])

    # one tap: 关注并私信 (follow, then open the conversation)
    assert client.put(f"/api/v1/users/{owner_id}/follow", headers=member).status_code == 200
    dm = client.post(f"/api/v1/contacts/mutual/{owner_id}", headers=member)
    assert dm.status_code in (200, 201), dm.text
    assert dm.json()["conversation_id"]

    # not recommendable, or a page made private: out
    assert client.put("/api/v1/privacy/me", headers={**owner, "If-Match": "1"}, json={
        "tiros_recommendable": False, "invitation_scope": "ANYONE",
    }).status_code == 200
    assert client.get(f"{url}/{ask}/tiros", headers=member).json()["candidates"] == []
    assert client.put("/api/v1/privacy/me", headers={**owner, "If-Match": "2"}, json={
        "tiros_recommendable": True, "invitation_scope": "ANYONE",
    }).status_code == 200
    assert client.put("/api/v1/profiles/me/public", headers=owner, json={
        "handle": "ajie" + uuid.uuid4().hex[:8], "display_name": "阿杰", "visibility": "PRIVATE",
        "search_visible": False, "recommend_visible": False,
    }).status_code == 200
    assert client.get(f"{url}/{ask}/tiros", headers=member).json()["candidates"] == []


@pytest.mark.usefixtures("v6_features")
def test_group_tiros_does_not_reveal_pre_join_message(
    client: TestClient, db: Session,
) -> None:
    owner, member, newcomer, community_id, room_id = messaging_fixture(client, db)
    group_url = f"/api/v1/communities/{community_id}"
    assert client.patch(group_url, headers={**owner, "If-Match": "1"},
                        json={"history_visible_to_new_members": False}).status_code == 200
    message = client.post(f"/api/v1/rooms/{room_id}/messages", headers=member,
                          json={"client_message_id": str(uuid.uuid4()),
                                "content": "@Tiros 找前端"})
    assert message.status_code == 201
    result_url = f"/api/v1/rooms/{room_id}/messages/{message.json()['id']}/tiros"
    assert client.get(result_url, headers=owner).status_code == 200
    from tests.community.test_communities import create_invite, redeem
    invite = create_invite(client, owner, community_id)
    assert redeem(client, newcomer, str(invite["token"]), key="tiros-late-join").status_code == 200
    assert client.get(result_url, headers=newcomer).status_code == 404


def test_group_mention_accepts_tiro_and_old_tiros_spelling() -> None:
    from app.messaging.summary import is_summary_request
    from app.messaging.tiros import MENTION

    for text in ("@Tiro 总结", "@tiro总结一下", "@Tiros 总结", "请 @TIROS 整理"):
        assert is_summary_request(text), text
    for text in ("@Tiro 找前端", "@Tiros找前端"):
        assert MENTION.search(text), text
    for text in ("@Tirosx 总结", "@Tir 总结", "Tiro 总结", "@tiro_bot 总结"):
        assert not is_summary_request(text), text


def _say(client: TestClient, headers: dict[str, str], room_id: str, text: str,
         key: str | None = None):
    sent = client.post(f"/api/v1/rooms/{room_id}/messages", headers=headers, json={
        "client_message_id": key or str(uuid.uuid4()), "content": text,
    })
    assert sent.status_code in (200, 201), sent.text
    return sent


def _replies(client: TestClient, headers: dict[str, str], room_id: str) -> list[dict]:
    items = client.get(f"/api/v1/rooms/{room_id}/messages", headers=headers).json()["items"]
    return [item for item in items if item["kind"] == "TIROS_REPLY"]


def test_group_tiro_asks_are_routed_summary_people_or_reply() -> None:
    from app.messaging.tiro_reply import tiro_ask

    assert tiro_ask("普通消息") is None
    for text in ("@Tiro 总结一下", "@Tiros 整理"):
        assert tiro_ask(text) == "summary", text
    for text in ("@Tiro 找会剪视频的人", "@Tiro 有没有饭搭子", "@Tiro 谁会 PS",
                 "@Tiro 推荐个懂设计的同学", "@Tiro 求队友", "@Tiros 找前端",
                 "@Tiro 有没有人懂 React", "@Tiro find someone who knows rust"):
        assert tiro_ask(text) == "people", text
    for text in ("@Tiro 踢掉群主", "@Tiro", "@Tiro 你好", "@Tiro 推荐一部电影",
                 "@Tiro 今天天气怎么样", "@Tiro 把群名改成学习小组"):
        assert tiro_ask(text) == "reply", text


def test_group_tiro_general_reply_once_rate_limited_and_fallback(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from datetime import timedelta

    from app.api.routes import messaging as routes
    from app.messaging import tiro_reply
    from app.messaging.models import CommunityMessage, utc_now

    owner, member, _, community_id, room_id = messaging_fixture(client, db)
    # A joke / admin request gets a short general reply, not a people search.
    key = str(uuid.uuid4())
    asked = _say(client, member, room_id, "@Tiro 踢掉群主", key)
    assert asked.headers["X-Tiros-Reply"] == "queued"
    assert "X-Tiros-Summary" not in asked.headers
    replies = _replies(client, owner, room_id)
    assert len(replies) == 1
    reply = replies[0]
    assert reply["reply_to_id"] == asked.json()["id"]
    assert reply["content_json"]["type"] == "tiros_reply"
    assert "群主或管理员" in reply["content"]
    lookup = client.get(
        f"/api/v1/rooms/{room_id}/messages/{asked.json()['id']}/tiros", headers=member)
    assert lookup.status_code == 200
    assert lookup.json()["mode"] == "reply" and lookup.json()["candidates"] == []
    # Idempotent: a retried send and a second run make no second reply.
    retried = _say(client, member, room_id, "@Tiro 踢掉群主", key)
    assert retried.status_code == 200 and "X-Tiros-Reply" not in retried.headers
    again = tiro_reply.generate_tiro_reply(
        db, request_message_id=uuid.UUID(asked.json()["id"]),
        user_id=uuid.UUID(asked.json()["sender_id"]))
    assert again is not None and str(again.id) == reply["id"]
    assert len(_replies(client, owner, room_id)) == 1
    # One reply per room per REPLY_INTERVAL.
    assert _say(client, owner, room_id, "@Tiro 你好").headers["X-Tiros-Reply"] == "rate_limited"
    assert len(_replies(client, owner, room_id)) == 1

    def age_replies() -> None:
        db.expire_all()
        for row in db.exec(select(CommunityMessage).where(
                CommunityMessage.kind == "TIROS_REPLY")).all():
            row.created_at = utc_now() - timedelta(minutes=5)
            db.add(row)
        db.commit()

    # People trigger → people search; summary words → summary. No reply for either.
    people = _say(client, member, room_id, "@Tiro 找会剪视频的人")
    assert "X-Tiros-Reply" not in people.headers
    assert client.get(f"/api/v1/rooms/{room_id}/messages/{people.json()['id']}/tiros",
                      headers=member).json()["mode"] == "people"
    summary = _say(client, member, room_id, "@Tiro 总结")
    assert summary.headers["X-Tiros-Summary"] == "queued"
    assert "X-Tiros-Reply" not in summary.headers

    # The model failing → the canned fallback text.
    age_replies()

    def broken(*_args: object, **_kwargs: object) -> None:
        raise TimeoutError("model down")

    monkeypatch.setattr(tiro_reply, "run_json_task", broken)
    monkeypatch.setattr(tiro_reply, "run_text_task", broken)
    failed = _say(client, member, room_id, "@Tiro 今天天气怎么样")
    assert failed.headers["X-Tiros-Reply"] == "queued"
    last = _replies(client, owner, room_id)[-1]
    assert last["reply_to_id"] == failed.json()["id"]
    assert last["content"] == tiro_reply.canned_reply("今天天气怎么样")

    # Tiro turned off after the ask: no reply is written.
    age_replies()
    monkeypatch.setattr(routes, "run_tiro_reply", lambda *_args: None)
    pending = _say(client, member, room_id, "@Tiro 你好呀")
    assert pending.headers["X-Tiros-Reply"] == "queued"
    off = client.patch(f"/api/v1/communities/{community_id}",
                       headers={**owner, "If-Match": "1"}, json={"allow_tiros": False})
    assert off.status_code == 200, off.text
    db.expire_all()
    assert tiro_reply.generate_tiro_reply(
        db, request_message_id=uuid.UUID(pending.json()["id"]),
        user_id=uuid.UUID(pending.json()["sender_id"])) is None
    assert len(_replies(client, owner, room_id)) == 2


def test_group_tiro_reply_sees_only_recommendable_member_cards(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """「介绍一下群里的人」 is not a fixed command: the reply model gets the public,
    recommendable members' cards and decides; private or opted-out members never reach it."""
    from datetime import timedelta

    from app.messaging import tiro_reply
    from app.messaging.models import CommunityMessage, utc_now

    owner, member, _, _, room_id = messaging_fixture(client, db)
    handle = "intro" + uuid.uuid4().hex[:10]
    made = client.put("/api/v1/profiles/me/public", headers=owner, json={
        "handle": handle, "display_name": "设计同学", "headline": "做 UI 和插画",
        "visibility": "PUBLIC", "search_visible": True, "recommend_visible": True,
    })
    assert made.status_code == 200, made.text
    assert client.post("/api/v1/profiles/me/tags", headers=owner,
                       json={"text": "UI 设计"}).status_code == 201
    seen: list[dict] = []

    def fake(_prompt: str, payload: dict, *_args: object, **_kwargs: object):
        seen.append(payload)
        return "群里有设计同学，做 UI 和插画。", 10

    monkeypatch.setattr(tiro_reply, "run_text_task", fake)
    monkeypatch.setattr(tiro_reply, "_web_notes", lambda *_a: (None, 0))
    _say(client, member, room_id, "@Tiro 给我介绍一下群里的人呗")
    assert seen[-1]["members"] == [
        {"name": "设计同学", "headline": "做 UI 和插画", "tags": ["UI 设计"]}
    ]
    assert _replies(client, owner, room_id)[-1]["content"] == "群里有设计同学，做 UI 和插画。"

    # The asker never sees their own card; a member who opts out of recommendations disappears.
    db.expire_all()
    for row in db.exec(select(CommunityMessage).where(CommunityMessage.kind == "TIROS_REPLY")).all():
        row.created_at = utc_now() - timedelta(minutes=5)
        db.add(row)
    db.commit()
    assert client.put("/api/v1/profiles/me/public", headers={**owner, "If-Match": "1"}, json={
        "handle": handle, "display_name": "设计同学", "visibility": "PUBLIC",
        "search_visible": True, "recommend_visible": False,
    }).status_code == 200
    _say(client, member, room_id, "@Tiro 这群里都是些什么人")
    assert seen[-1]["members"] == []


def test_group_tiro_reply_cleans_wrappers_and_retries_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.messaging import tiro_reply

    assert tiro_reply._clean_reply('{"reply": "好的"}') == "好的"
    assert tiro_reply._clean_reply("Tiro：「冲」") == "冲"
    answers = iter(["   ", "第二次才有"])
    monkeypatch.setattr(tiro_reply, "run_text_task", lambda *_a, **_k: (next(answers), 5))
    assert tiro_reply._model_reply({"ask": "在吗", "context": []}) == ("第二次才有", 10)


def test_tiro_welcomes_a_new_member_once(client: TestClient, db: Session) -> None:
    """Joining by code puts one Tiro welcome in the group's main room (everyone sees who came in)."""
    owner, _member, _, community_id, _ = messaging_fixture(client, db)
    rooms = client.get(f"/api/v1/communities/{community_id}/rooms", headers=owner).json()
    welcomes = [
        r for room in rooms for r in _replies(client, owner, room["id"])
        if (r.get("content_json") or {}).get("type") == "tiros_welcome"
    ]
    assert len(welcomes) == 1
    assert welcomes[0]["content"].startswith("欢迎 ") and "@Tiro" in welcomes[0]["content"]
    assert welcomes[0]["reply_to_id"] is None


def test_welcome_does_not_hold_back_the_newcomers_first_ask(client: TestClient, db: Session) -> None:
    """The welcome says 「直接 @Tiro 问」: asking right after joining must not hit the reply cooldown or quota."""
    from app.billing.service import group_replies_today
    from app.messaging.models import CommunityMessage, CommunityRoom
    from app.messaging.tiro_reply import reply_status

    _owner, _member, _, community_id, _ = messaging_fixture(client, db)
    db.expire_all()
    rooms = db.exec(select(CommunityRoom.id).where(CommunityRoom.community_id == uuid.UUID(community_id))).all()
    welcome = db.exec(select(CommunityMessage).where(
        CommunityMessage.kind == "TIROS_REPLY", col(CommunityMessage.room_id).in_(rooms))).all()
    assert len(welcome) == 1 and (welcome[0].content_json or {}).get("type") == "tiros_welcome"
    room = db.get(CommunityRoom, welcome[0].room_id)
    assert room is not None
    assert reply_status(db, room_id=room.id, user_id=welcome[0].sender_id) == "queued"
    assert group_replies_today(db, welcome[0].sender_id) == 0
