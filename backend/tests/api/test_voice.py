"""说话代替打字。"""

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.voice import service as voice

URL = "/api/v1/voice"
SOUND = b"x" * 2000


@pytest.fixture
def on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "VOICE_MODEL", "some/asr")
    monkeypatch.setattr(settings, "SILICONFLOW_API_KEY", SecretStr("k"))


def test_off_unless_a_model_is_named(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    h = {**normal_user_token_headers, "Content-Type": "audio/webm"}
    assert client.get(URL, headers=h).json() == {"on": False}
    assert client.post(URL, headers=h, content=SOUND).status_code == 404
    assert client.post(URL, content=SOUND).status_code == 401


@pytest.mark.usefixtures("on")
def test_words_come_back_and_bad_recordings_do_not_cost(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[Any] = []
    monkeypatch.setattr(voice, "words", lambda s, k: asked.append((s, k)) or "帮我问问他")  # fmt: skip
    h = normal_user_token_headers

    def post(kind: str, sound: bytes = SOUND) -> httpx.Response:
        return client.post(URL, headers={**h, "Content-Type": kind}, content=sound)

    assert client.get(URL, headers=h).json() == {"on": True}
    assert post("audio/webm;codecs=opus").json() == {"text": "帮我问问他"}
    assert post("audio/mp4").status_code == 200
    assert post("text/plain").status_code == 415
    assert post("audio/mp4", b"x").status_code == 422
    assert asked == [(SOUND, "audio/webm"), (SOUND, "audio/mp4")]


@pytest.mark.usefixtures("on")
def test_one_more_try_when_stuck_but_not_without_balance() -> None:
    calls: list[int] = []

    def answer(codes: list[int]) -> httpx.MockTransport:
        def reply(_: httpx.Request) -> httpx.Response:
            code = codes[len(calls)]
            calls.append(code)
            if code == 0:
                raise httpx.ReadTimeout("stuck")
            return httpx.Response(code, json={"text": " 帮我 "})

        calls.clear()
        return httpx.MockTransport(reply)

    assert voice.words(SOUND, "audio/webm", answer([0, 200])) == "帮我"
    assert len(calls) == 2
    with pytest.raises(voice.VoiceError):
        voice.words(SOUND, "audio/webm", answer([402, 200]))
    assert calls == [402]


@pytest.mark.usefixtures("on")
def test_a_failure_says_to_type(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail(_s: bytes, _k: str) -> str:
        raise voice.VoiceError("no words")

    monkeypatch.setattr(voice, "words", fail)
    got = client.post(
        URL,
        headers={**normal_user_token_headers, "Content-Type": "audio/mp4"},
        content=SOUND,
    )
    assert got.status_code == 503
    assert "打字" in got.json()["detail"]
