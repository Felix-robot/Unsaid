"""Once, inside the api container: the host's account and the room. Prints the code; put it in .env as STAGE_CODES
and run `docker compose up -d` again."""

import json
import secrets
import urllib.parse
import urllib.request
import uuid

from sqlmodel import Session

from app import crud
from app.core.db import engine
from app.models import UserCreate

BASE, MAIL, PASSWORD = "http://127.0.0.1:8000/api/v1", "host@example.com", secrets.token_urlsafe(9)


def call(path: str, body: bytes | None = None, token: str = "", kind: str = "application/json") -> dict:
    head = {"Content-Type": kind, "Idempotency-Key": uuid.uuid4().hex}
    if token:
        head["Authorization"] = f"Bearer {token}"
    return json.load(urllib.request.urlopen(urllib.request.Request(BASE + path, body, head)))


with Session(engine) as session:
    crud.create_user(session=session, user_create=UserCreate(email=MAIL, password=PASSWORD, full_name="主持人"))
form = urllib.parse.urlencode({"username": MAIL, "password": PASSWORD}).encode()
token = call("/login/access-token", form, kind="application/x-www-form-urlencoded")["access_token"]
room = call("/communities", json.dumps({"name": "Tiros"}).encode(), token)["id"]
print("STAGE_CODES=" + call(f"/communities/{room}/invite-code", token=token)["code"])
print("主持人", MAIL, PASSWORD)
