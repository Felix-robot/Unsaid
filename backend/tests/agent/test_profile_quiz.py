import uuid
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agent.models import AgentMessage, Profile
from app.content.profiles import PublicProfile
from app.persona.service import cards_of
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

API = "/api/v1/agent"


def _quizzes(client: TestClient, headers: dict[str, str], sid: str) -> list[dict]:
    rows = client.get(f"{API}/sessions/{sid}/messages", headers=headers).json()
    return [m for m in rows if m["content_json"].get("type") == "profile_quiz"]


def test_card_then_tiro_asks_tap_questions_once_and_saves_answers(
    client: TestClient, db: Session
) -> None:
    headers = authentication_token_from_email(
        client=client, email=random_email(), db=db
    )
    sid = client.post(f"{API}/sessions", headers=headers, json={}).json()["id"]
    # no card yet: nothing to follow up on
    assert client.post(
        f"{API}/profile-quiz:ensure", headers=headers, json={"session_id": sid}
    ).json() == {"posted": False}

    run = client.post(
        f"{API}/sessions/{sid}/runs",
        headers=headers,
        json={
            "message": {
                "client_message_id": str(uuid.uuid4()),
                "content": "【生成我的名片】我是华科计算机大二，做小程序",
            }
        },
    )
    assert run.status_code == 202, run.text
    proposal = client.get(f"{API}/memory-proposals", headers=headers).json()[0]
    assert proposal["proposal_type"] == "PROFILE_PATCH"
    ok = client.post(
        f"{API}/memory-proposals/{proposal['id']}:approve", headers=headers
    )
    assert ok.status_code == 200, ok.text

    # approving the card makes Tiro post the follow-up in the same chat
    quizzes = _quizzes(client, headers, sid)
    assert len(quizzes) == 1
    quiz = quizzes[0]
    asked = [q["id"] for q in quiz["content_json"]["questions"]]
    assert asked == ["school", "status", "help", "skills", "interest", "location"]
    assert all(
        q["kind"] in {"one", "many", "fill"} for q in quiz["content_json"]["questions"]
    )
    # an unanswered quiz is not posted twice
    assert client.post(
        f"{API}/profile-quiz:ensure", headers=headers, json={"session_id": sid}
    ).json() == {"posted": False}

    url = f"{API}/profile-quiz/{quiz['id']}:answer"
    missing = client.post(
        url,
        headers=headers,
        json={
            "answers": {
                "status": {"pick": ["已有项目"]},
            }
        },
    )
    assert missing.status_code == 422
    assert "还有一题没选" in missing.json()["detail"]

    answers = {
        "school": {"text": "华科 计算机 大二"},
        "status": {"pick": ["已有项目"]},
        "help": {"pick": ["找合伙人", "找用户", "不存在的选项"]},
        "skills": {"pick": ["前端", "设计"], "text": "微信小程序"},
        "interest": {"pick": ["教育"]},
        "location": {"pick": ["武汉"]},
    }
    done = client.post(url, headers=headers, json={"answers": answers})
    assert done.status_code == 200, done.text
    assert done.json()["content_json"]["answered"] is True
    assert (
        client.post(url, headers=headers, json={"answers": answers}).status_code == 422
    )

    db.expire_all()
    me = client.get("/api/v1/users/me", headers=headers).json()
    owner = uuid.UUID(me["id"])
    profile = db.exec(select(Profile).where(Profile.owner_id == owner)).one()
    cards = cards_of(profile)
    assert cards.doing.status == "已有项目"
    assert cards.help_wanted.options == ["找合伙人", "找用户"]
    assert {"前端", "设计", "微信小程序"} <= set(profile.skills)
    assert {"前端", "设计", "微信小程序"} <= set(profile.tags)
    assert profile.location == "武汉"
    public = db.exec(select(PublicProfile).where(PublicProfile.user_id == owner)).one()
    assert public.visibility == "PUBLIC"
    assert public.institution == "华科 计算机 大二"
    assert "教育" in profile.tags

    # the next round waits a day, then asks only what was never asked
    assert client.post(
        f"{API}/profile-quiz:ensure", headers=headers, json={"session_id": sid}
    ).json() == {"posted": False}
    row = db.get(AgentMessage, uuid.UUID(quiz["id"]))
    assert row is not None
    row.created_at = row.created_at - timedelta(days=2)
    db.add(row)
    db.commit()
    assert client.post(
        f"{API}/profile-quiz:ensure", headers=headers, json={"session_id": sid}
    ).json() == {"posted": True}
    later = [q for q in _quizzes(client, headers, sid) if q["id"] != quiz["id"]]
    assert len(later) == 1
    again = [q["id"] for q in later[0]["content_json"]["questions"]]
    assert again and not set(again) & set(asked)
    second = client.post(
        f"{API}/profile-quiz/{later[0]['id']}:answer",
        headers=headers,
        json={
            "answers": {
                "progress": {"pick": ["开发中"]},
                "role": {"pick": [], "text": "全栈"},
                "offer": {"pick": ["技术开发"]},
                "past": {"text": "挑战杯省一"},
            }
        },
    )
    assert second.status_code == 200, second.text
    assert again == ["progress", "project", "role", "offer", "past"]
    db.expire_all()
    profile = db.exec(select(Profile).where(Profile.owner_id == owner)).one()
    cards = cards_of(profile)
    assert cards.doing.progress == "开发中" and cards.doing.role == "全栈"
    assert [i.text for i in cards.can_offer.projects] == ["挑战杯省一"]
    row = db.get(AgentMessage, uuid.UUID(later[0]["id"]))
    assert row is not None
    db.refresh(row)
    row.created_at = row.created_at - timedelta(days=2)
    db.add(row)
    db.commit()
    # every question has been asked once: nothing more, even for a fill-in left blank
    assert client.post(
        f"{API}/profile-quiz:ensure", headers=headers, json={"session_id": sid}
    ).json() == {"posted": False}

    # another user cannot answer it
    other = authentication_token_from_email(client=client, email=random_email(), db=db)
    assert client.post(url, headers=other, json={"answers": answers}).status_code == 404
    assert db.get(AgentMessage, uuid.UUID(quiz["id"])) is not None


def test_page_only_account_still_gets_the_questions(
    client: TestClient, db: Session
) -> None:
    """Older accounts wrote their intro on the page, never through Tiro (12-14:
    only 8 of 109 live users had a Tiro card, and no quiz was ever posted)."""
    email = random_email()
    headers = authentication_token_from_email(client=client, email=email, db=db)
    me = client.get("/api/v1/users/me", headers=headers).json()
    owner = uuid.UUID(me["id"])
    db.add(
        PublicProfile(
            user_id=owner,
            handle=f"p{owner.hex[:10]}",
            display_name="老用户",
            headline="华科机器人大二",
            institution="华中科技大学",
        )
    )
    db.commit()
    assert db.exec(select(Profile).where(Profile.owner_id == owner)).first() is None
    sid = client.post(f"{API}/sessions", headers=headers, json={}).json()["id"]
    assert client.post(
        f"{API}/profile-quiz:ensure", headers=headers, json={"session_id": sid}
    ).json() == {"posted": True}
    quiz = _quizzes(client, headers, sid)[0]
    asked = [q["id"] for q in quiz["content_json"]["questions"]]
    assert "school" not in asked and asked[0] == "status"
    ok = client.post(
        f"{API}/profile-quiz/{quiz['id']}:answer",
        headers=headers,
        json={
            "answers": {
                q["id"]: {
                    "pick": [q["options"][0]] if q["options"] else [],
                    "text": "" if q["options"] else "无",
                }
                for q in quiz["content_json"]["questions"]
            }
        },
    )
    assert ok.status_code == 200, ok.text
    db.expire_all()
    assert db.exec(select(Profile).where(Profile.owner_id == owner)).first() is not None
