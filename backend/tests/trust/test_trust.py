"""自述 / 有认证 / 他人认可 (app.trust)."""

import uuid
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.models import User
from tests.messaging.test_messaging import messaging_fixture


def _profile(
    client: TestClient, headers: dict[str, str], name: str, tags: list[str]
) -> str:
    handle = "t" + uuid.uuid4().hex[:12]
    made = client.put(
        "/api/v1/profiles/me/public",
        headers=headers,
        json={
            "handle": handle,
            "display_name": name,
            "visibility": "PUBLIC",
            "search_visible": True,
            "recommend_visible": True,
        },
    )
    assert made.status_code == 200, made.text
    for tag in tags:
        assert (
            client.post(
                "/api/v1/profiles/me/tags", headers=headers, json={"text": tag}
            ).status_code
            == 201
        )
    return made.json()["user_id"]


def _age(db: Session, user_id: str, days: int) -> None:
    db.expire_all()
    user = db.get(User, uuid.UUID(user_id))
    assert user is not None
    user.created_at = user.created_at - timedelta(days=days)
    db.add(user)
    db.commit()


def _trust(client: TestClient, headers: dict[str, str], user_id: str) -> dict:
    got = client.get(f"/api/v1/trust/users/{user_id}", headers=headers)
    assert got.status_code == 200, got.text
    return got.json()


def test_endorsements_need_a_tie_count_only_real_accounts_and_half_when_mutual(
    client: TestClient,
    db: Session,
) -> None:
    owner, member, outsider, _, _ = messaging_fixture(client, db)
    owner_id = _profile(client, owner, "设计同学", ["UI 设计", "插画"])
    member_id = _profile(client, member, "后端同学", ["Go"])
    _profile(client, outsider, "路人", [])

    # a stranger can see the page but cannot endorse
    seen = _trust(client, outsider, owner_id)
    assert seen["can_endorse"] is False
    assert [t["level"] for t in seen["tags"]] == ["self", "self"]
    denied = client.post(
        f"/api/v1/trust/users/{owner_id}/endorsements",
        headers=outsider,
        json={"tag": "UI 设计"},
    )
    assert denied.status_code == 403
    assert (
        client.post(
            f"/api/v1/trust/users/{owner_id}/endorsements",
            headers=owner,
            json={"tag": "UI 设计"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/trust/users/{owner_id}/endorsements",
            headers=member,
            json={"tag": "不存在"},
        ).status_code
        == 404
    )

    # a group-mate endorses; a brand-new account is shown but adds no weight
    ok = client.post(
        f"/api/v1/trust/users/{owner_id}/endorsements",
        headers=member,
        json={"tag": "ui 设计", "note": "一起做过两个小程序"},
    )
    assert ok.status_code == 201, ok.text
    view = _trust(client, member, owner_id)
    ui = view["tags"][0]
    assert ui["endorse_count"] == 1 and ui["endorsed_by_me"] is True
    assert ui["endorsers"][0]["note"] == "一起做过两个小程序"
    assert ui["level"] == "self"

    from app.trust.service import tag_trust

    _age(db, member_id, 10)
    db.expire_all()
    assert tag_trust(db, uuid.UUID(owner_id))["ui 设计"].weight == 1.0
    assert _trust(client, member, owner_id)["tags"][0]["level"] == "endorsed"
    # endorsing each other: half each way
    _age(db, owner_id, 10)
    assert (
        client.post(
            f"/api/v1/trust/users/{member_id}/endorsements",
            headers=owner,
            json={"tag": "Go"},
        ).status_code
        == 201
    )
    db.expire_all()
    assert tag_trust(db, uuid.UUID(owner_id))["ui 设计"].weight == 0.5
    assert _trust(client, member, owner_id)["tags"][0]["level"] == "self"

    # the owner hides it: not shown to others, not counted, still listed for the owner
    mine = _trust(client, owner, owner_id)["tags"][0]["endorsers"]
    assert (
        client.put(
            f"/api/v1/trust/me/endorsements/{mine[0]['id']}",
            headers=owner,
            json={"hidden": True},
        ).status_code
        == 204
    )
    assert _trust(client, member, owner_id)["tags"][0]["endorse_count"] == 0
    assert _trust(client, owner, owner_id)["tags"][0]["endorsers"][0]["hidden"] is True
    # withdraw
    assert (
        client.delete(
            f"/api/v1/trust/users/{owner_id}/endorsements",
            headers=member,
            params={"tag": "UI 设计"},
        ).status_code
        == 204
    )
    assert _trust(client, owner, owner_id)["tags"][0]["endorsers"] == []


def test_work_link_marks_a_tag_and_daily_endorse_cap(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner, member, _, _, _ = messaging_fixture(client, db)
    owner_id = _profile(client, owner, "全栈", ["小程序开发"])
    _profile(client, member, "队友", [])
    assert (
        client.put(
            "/api/v1/trust/me/work",
            headers=owner,
            json={"tag": "小程序开发", "url": "javascript:alert(1)"},
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/v1/trust/me/work",
            headers=owner,
            json={"tag": "小程序开发", "url": "https://github.com/x/y"},
        ).status_code
        == 204
    )
    tag = _trust(client, member, owner_id)["tags"][0]
    assert tag["level"] == "work" and tag["work_url"] == "https://github.com/x/y"
    assert (
        client.delete(
            "/api/v1/trust/me/work", headers=owner, params={"tag": "小程序开发"}
        ).status_code
        == 204
    )
    assert _trust(client, member, owner_id)["tags"][0]["level"] == "self"

    from app.trust import service

    monkeypatch.setattr(service, "ENDORSE_PER_DAY", 0)
    assert (
        client.post(
            f"/api/v1/trust/users/{owner_id}/endorsements",
            headers=member,
            json={"tag": "小程序开发"},
        ).status_code
        == 429
    )


def test_school_mail_verification(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.routes import trust as routes

    owner, member, _, _, _ = messaging_fixture(client, db)
    owner_id = _profile(client, owner, "学生", [])
    sent: list[str] = []
    monkeypatch.setattr(routes, "_emails_enabled", lambda: True)
    monkeypatch.setattr(
        routes, "mail_code", lambda _to, code, _purpose: sent.append(code) or True
    )
    assert (
        client.post(
            "/api/v1/trust/me/school/code", headers=owner, json={"email": "a@gmail.com"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/trust/me/school/code",
            headers=owner,
            json={"email": "a@hust.edu.cn"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/v1/trust/me/school/verify",
            headers=owner,
            json={
                "email": "a@hust.edu.cn",
                "code": "000000" if sent[-1] != "000000" else "111111",
            },
        ).status_code
        == 400
    )
    ok = client.post(
        "/api/v1/trust/me/school/verify",
        headers=owner,
        json={"email": "a@hust.edu.cn", "code": sent[-1]},
    )
    assert ok.status_code == 200 and ok.json()["domain"] == "hust.edu.cn"
    assert _trust(client, member, owner_id)["school_domain"] == "hust.edu.cn"
    from app.models import EmailCode

    assert (
        db.exec(select(EmailCode).where(EmailCode.purpose == "school")).first()
        is not None
    )
