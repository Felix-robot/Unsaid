import uuid

from fastapi.testclient import TestClient
from sqlmodel import Session

from tests.messaging.test_messaging import messaging_fixture

API = "/api/v1"


def _card(client: TestClient, headers: dict[str, str]) -> None:
    sid = client.post(f"{API}/agent/sessions", headers=headers, json={}).json()["id"]
    run = client.post(f"{API}/agent/sessions/{sid}/runs", headers=headers, json={
        "message": {"client_message_id": str(uuid.uuid4()),
                    "content": "【生成我的名片】华科大二，做小程序，找设计队友"}})
    assert run.status_code == 202, run.text
    pid = client.get(f"{API}/agent/memory-proposals", headers=headers).json()[0]["id"]
    assert client.post(f"{API}/agent/memory-proposals/{pid}:approve",
                       headers=headers).status_code == 200
    rows = client.get(f"{API}/agent/sessions/{sid}/messages", headers=headers).json()
    quiz = next(m for m in rows if m["content_json"].get("type") == "profile_quiz")
    done = client.post(f"{API}/agent/profile-quiz/{quiz['id']}:answer", headers=headers,
                       json={"answers": {
                           "school": {"text": "华科 软件 大二"},
                           "status": {"pick": ["组建团队"]},
                           "help": {"pick": ["招募成员"]},
                           "skills": {"pick": ["前端"]},
                           "interest": {"pick": ["教育"]},
                           "location": {"pick": ["武汉"]},
                       }})
    assert done.status_code == 200, done.text


def test_registry_lists_what_members_share_for_admins_only(
    client: TestClient, db: Session
) -> None:
    owner, member, outsider, cid, _ = messaging_fixture(client, db)
    url = f"{API}/communities/{cid}/registry"
    got = client.get(url, headers=owner).json()
    assert got["total"] == 2 and got["missing"] == 2

    _card(client, member)
    got = client.get(url, headers=owner).json()
    assert got["registered"] == 1
    row = got["rows"][0]
    assert row["state"] == "已登记"
    assert row["school"] == "华科 软件 大二"
    assert row["city"] == "武汉" and "前端" in row["skills"]
    assert row["stage"] == "组建团队" and row["wants"] == ["招募成员"]

    assert client.get(url, headers=member).status_code == 403
    assert client.get(url, headers=outsider).status_code == 404

    csv = client.get(f"{url}.csv", headers=owner)
    assert csv.status_code == 200
    assert csv.text.lstrip("﻿").startswith("名字,Tiros 号,登记情况,学校/单位")
    assert "华科 软件 大二" in csv.text

    # turning recommendations off hides the details from the registry too
    assert client.put(f"{API}/privacy/me", headers={**member, "If-Match": "1"}, json={
        "tiros_recommendable": False, "invitation_scope": "ANYONE",
    }).status_code == 200
    got = client.get(url, headers=owner).json()
    row = next(r for r in got["rows"] if r["state"] != "未登记")
    assert row["state"] == "未公开" and row["school"] == "" and row["skills"] == []
    assert "华科 软件 大二" not in client.get(f"{url}.csv", headers=owner).text
