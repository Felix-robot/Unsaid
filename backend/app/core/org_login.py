"""Sign-in with an organization's own SSO (OAuth 2.0 authorization code, confidential client).

Tiros calls the organization's endpoints and keeps what it learns (who the person is, whether they are a
member) on the linked identity; the organization never calls Tiros. The browser only carries the code:
the exchange and the client secret stay on the server. The redirect URI is always FRONTEND_HOST/oauth/<key>,
never taken from the request.
"""

import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from typing import Any
from urllib.parse import urlencode

import httpx
import jwt

from app.core.config import settings
from app.core.security import ALGORITHM
from app.models import get_datetime_utc

logger = logging.getLogger(__name__)

TICKET_MINUTES = 20
_KEY = re.compile(r"^[a-z0-9]{2,16}$")


class OrgLoginError(Exception):
    pass


@dataclass(frozen=True)
class OrgProvider:
    key: str
    name: str
    authorize_url: str
    token_url: str
    userinfo_url: str
    client_id: str
    client_secret: str
    scope: str = "openid profile email"
    subject_claim: str = "sub"
    name_claim: str = "name"
    email_claim: str = "email"
    # their email can be trusted to find an existing Tiros account (they verified it)
    trust_email: bool = False
    # a claim whose value says the person is a member, e.g. role in ["member", "committee"]
    member_claim: str = ""
    member_values: tuple[str, ...] = field(default_factory=tuple)

    def redirect_uri(self) -> str:
        return f"{settings.FRONTEND_HOST.rstrip('/')}/oauth/{self.key}"


@lru_cache(maxsize=4)
def _parse(raw: str) -> dict[str, OrgProvider]:
    out: dict[str, OrgProvider] = {}
    if not raw.strip():
        return out
    try:
        items = json.loads(raw)
    except ValueError:
        logger.error("ORG_LOGINS is not valid JSON; organization sign-in is off")
        return out
    for item in items if isinstance(items, list) else []:
        try:
            values = item.pop("member_values", []) or []
            p = OrgProvider(**item, member_values=tuple(str(v) for v in values))
        except TypeError:
            logger.error("ORG_LOGINS entry has unknown or missing fields; skipped")
            continue
        if not _KEY.match(p.key) or not p.client_id or not p.client_secret:
            logger.error("ORG_LOGINS entry %r is incomplete; skipped", p.key)
            continue
        out[p.key] = p
    return out


def providers() -> dict[str, OrgProvider]:
    return _parse(settings.ORG_LOGINS)


def provider(key: str) -> OrgProvider | None:
    return providers().get(key)


def authorize_url(p: OrgProvider, state: str) -> str:
    q = {
        "response_type": "code",
        "client_id": p.client_id,
        "redirect_uri": p.redirect_uri(),
        "scope": p.scope,
        "state": state,
    }
    sep = "&" if "?" in p.authorize_url else "?"
    return f"{p.authorize_url}{sep}{urlencode(q)}"


def _claim(claims: dict[str, Any], path: str) -> Any:
    """a claim by name; dots go into nested objects (data.user.id)"""
    cur: Any = claims
    for part in path.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(part)
    return cur


@dataclass(frozen=True)
class OrgPerson:
    subject: str
    name: str
    email: str | None
    email_trusted: bool
    member: bool
    claims: dict[str, Any]


def person(p: OrgProvider, claims: dict[str, Any]) -> OrgPerson:
    subject = _claim(claims, p.subject_claim)
    if subject is None or str(subject).strip() == "":
        raise OrgLoginError("userinfo has no subject")
    email = _claim(claims, p.email_claim)
    email = str(email).strip().lower() if email else None
    if email and "@" not in email:
        email = None
    name = str(_claim(claims, p.name_claim) or "").strip()[:40]
    return OrgPerson(
        subject=str(subject)[:255],
        name=name,
        email=email,
        email_trusted=bool(email) and p.trust_email,
        member=is_member(p, claims),
        claims=claims,
    )


def is_member(p: OrgProvider, claims: dict[str, Any]) -> bool:
    if not p.member_claim:
        return False
    value = _claim(claims, p.member_claim)
    values = value if isinstance(value, list) else [value]
    return any(str(v) in p.member_values for v in values if v is not None)


def fetch_claims(p: OrgProvider, code: str) -> dict[str, Any]:
    """code -> access token -> userinfo (their claims, as they send them)"""
    try:
        with httpx.Client(timeout=10) as http:
            tok = http.post(
                p.token_url,
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": p.redirect_uri(),
                    "client_id": p.client_id,
                    "client_secret": p.client_secret,
                },
                headers={"Accept": "application/json"},
            )
            if tok.status_code >= 400:
                raise OrgLoginError(f"token endpoint answered {tok.status_code}")
            access = (tok.json() or {}).get("access_token")
            if not access:
                raise OrgLoginError("token endpoint sent no access_token")
            info = http.get(
                p.userinfo_url,
                headers={
                    "Authorization": f"Bearer {access}",
                    "Accept": "application/json",
                },
            )
            if info.status_code >= 400:
                raise OrgLoginError(f"userinfo endpoint answered {info.status_code}")
            claims = info.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise OrgLoginError(f"{type(exc).__name__}") from exc
    if not isinstance(claims, dict):
        raise OrgLoginError("userinfo is not an object")
    return claims


def make_ticket(p: OrgProvider, claims: dict[str, Any]) -> str:
    """the consent step can't reuse the code (single use): it sends this back instead"""
    now = get_datetime_utc()
    return jwt.encode(
        {
            "aud": f"org-login:{p.key}",
            "jti": uuid.uuid4().hex,
            "iat": now,
            "exp": now + timedelta(minutes=TICKET_MINUTES),
            "claims": claims,
        },
        settings.SECRET_KEY,
        algorithm=ALGORITHM,
    )


def read_ticket(p: OrgProvider, ticket: str) -> dict[str, Any]:
    try:
        data = jwt.decode(
            ticket,
            settings.SECRET_KEY,
            algorithms=[ALGORITHM],
            audience=f"org-login:{p.key}",
        )
    except jwt.PyJWTError as exc:
        raise OrgLoginError("ticket expired or invalid") from exc
    claims = data.get("claims")
    if not isinstance(claims, dict):
        raise OrgLoginError("ticket has no claims")
    return claims
