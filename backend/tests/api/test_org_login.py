"""「用组织账号登录」 with a fake organization (its token/userinfo calls are stubbed)."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.api.routes import org_login as routes
from app.core.config import settings
from app.core.org_login import OrgLoginError
from app.models import UserIdentity
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ORG = {
    "key": "hustab",
    "name": "HUST AI Builders",
    "authorize_url": "https://sso.example.org/oauth/authorize",
    "token_url": "https://sso.example.org/oauth/token",
    "userinfo_url": "https://sso.example.org/oauth/userinfo",
    "client_id": "tiros",
    "client_secret": "s3cret",
    "member_claim": "role",
    "member_values": ["member", "committee"],
}
CONSENT = {"terms_version": "2026-12-01", "cross_border_consent": True}


@pytest.fixture
def org(monkeypatch: pytest.MonkeyPatch) -> dict[str, dict[str, Any]]:
    """code -> the claims their userinfo would send"""
    monkeypatch.setattr(settings, "ORG_LOGINS", json.dumps([ORG]))
    codes: dict[str, dict[str, Any]] = {}

    def fetch(_p: Any, code: str) -> dict[str, Any]:
        if code not in codes:
            raise OrgLoginError("bad code")
        return codes.pop(code)  # single use, like a real code

    monkeypatch.setattr(routes, "fetch_claims", fetch)
    return codes


def test_off_when_not_configured(client: TestClient) -> None:
    assert client.get("/api/v1/utils/public-config").json()["org_logins"] == []
    r = client.post("/api/v1/login/org/hustab", json={"code": "x"})
    assert r.status_code == 404


def test_first_sign_in_asks_consent_then_creates_a_member(
    client: TestClient, db: Session, org: dict[str, dict[str, Any]]
) -> None:
    cfg = client.get("/api/v1/utils/public-config").json()
    assert cfg["org_logins"] == [{"key": "hustab", "name": "HUST AI Builders"}]
    url = client.get(
        "/api/v1/login/org/hustab/authorize", params={"state": "s" * 20}
    ).json()["url"]
    assert url.startswith(ORG["authorize_url"] + "?")
    assert "client_secret" not in url and "state=" + "s" * 20 in url
    assert "redirect_uri=" in url and "%2Foauth%2Fhustab" in url

    org["c1"] = {
        "sub": "u-42",
        "name": "胡同学",
        "email": "hu@hust.edu.cn",
        "role": "member",
    }
    first = client.post("/api/v1/login/org/hustab", json={"code": "c1"}).json()
    assert first["needs_consent"] is True and first["access_token"] is None
    assert first["name"] == "胡同学" and first["ticket"]

    done = client.post(
        "/api/v1/login/org/hustab", json={"ticket": first["ticket"], **CONSENT}
    ).json()
    assert done["created"] is True and done["access_token"]
    headers = {"Authorization": f"Bearer {done['access_token']}"}
    links = client.get("/api/v1/users/me/orgs", headers=headers).json()
    assert links == [
        {
            "key": "hustab",
            "name": "HUST AI Builders",
            "linked": True,
            "member": True,
            "linked_at": links[0]["linked_at"],
        }
    ]

    # next time: same subject, straight in; their claims are refreshed
    org["c2"] = {"sub": "u-42", "name": "胡同学", "role": "alumni"}
    again = client.post("/api/v1/login/org/hustab", json={"code": "c2"}).json()
    assert again["access_token"] and again["created"] is False
    identity = db.exec(select(UserIdentity).where(UserIdentity.subject == "u-42")).one()
    db.refresh(identity)
    assert identity.member is False

    bad = client.post("/api/v1/login/org/hustab", json={"code": "used"})
    assert bad.status_code == 400 and bad.json()["code"] == "ORG_LOGIN_FAILED"
    forged = client.post(
        "/api/v1/login/org/hustab", json={"ticket": "x" * 40, **CONSENT}
    )
    assert forged.status_code == 400


def test_untrusted_email_never_takes_over_an_account(
    client: TestClient, db: Session, org: dict[str, dict[str, Any]]
) -> None:
    email = random_email()
    authentication_token_from_email(client=client, email=email, db=db)
    org["c3"] = {"sub": "u-77", "name": "冒名", "email": email}
    r = client.post("/api/v1/login/org/hustab", json={"code": "c3", **CONSENT}).json()
    assert r["created"] is True and r["email"] != email
    assert r["email"].endswith("@users.tiros.example.com")
    headers = {"Authorization": f"Bearer {r['access_token']}"}
    # the account only signs in with the organization: unlinking would lock it out
    assert (
        client.delete("/api/v1/users/me/orgs/hustab", headers=headers).status_code
        == 409
    )


def test_bind_shows_membership_on_the_profile(
    client: TestClient, db: Session, org: dict[str, dict[str, Any]]
) -> None:
    headers = authentication_token_from_email(
        client=client, email=random_email(), db=db
    )
    client.put(
        "/api/v1/profiles/me/public",
        headers=headers,
        json={
            "handle": "bindme" + random_email()[:6].replace("@", ""),
            "display_name": "绑定",
        },
    )
    org["c4"] = {"sub": "u-88", "role": ["committee"]}
    links = client.post(
        "/api/v1/users/me/orgs/hustab", headers=headers, json={"code": "c4"}
    ).json()
    assert links[0]["linked"] is True and links[0]["member"] is True
    page = client.get("/api/v1/profiles/me/public", headers=headers).json()
    assert page and page["orgs"] == ["HUST AI Builders"]

    other = authentication_token_from_email(client=client, email=random_email(), db=db)
    org["c5"] = {"sub": "u-88"}
    taken = client.post(
        "/api/v1/users/me/orgs/hustab", headers=other, json={"code": "c5"}
    )
    assert taken.status_code == 409

    gone = client.delete("/api/v1/users/me/orgs/hustab", headers=headers).json()
    assert gone[0]["linked"] is False
