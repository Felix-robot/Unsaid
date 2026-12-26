"""Speech to text: one short recording in, its words out. Nothing is stored: not the sound, not the words."""

import logging
import time

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)
# what phones record: webm (Android, desktop), mp4 (Apple)
KINDS = {
    "audio/webm": "webm", "audio/mp4": "m4a", "audio/x-m4a": "m4a", "audio/aac": "aac",
    "audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/wav": "wav",
}  # fmt: skip
LIMIT = 8.0  # seconds, both tries together; typing is quicker than waiting longer
FIRST = 3.0  # usually back in 0.3 s; a stuck call is asked once more


class VoiceError(Exception):
    pass


def on() -> bool:
    return bool(settings.VOICE_MODEL and settings.SILICONFLOW_API_KEY)


def words(sound: bytes, kind: str, transport: httpx.BaseTransport | None = None) -> str:
    """What was said; empty when nothing was."""

    key = settings.SILICONFLOW_API_KEY
    if key is None:
        raise VoiceError("off")
    end = time.monotonic() + LIMIT
    with httpx.Client(transport=transport) as client:
        for wait in (FIRST, LIMIT):
            try:
                got = client.post(
                    f"{settings.SEARCH_API_BASE_URL.rstrip('/')}/audio/transcriptions",
                    headers={"Authorization": f"Bearer {key.get_secret_value()}"},
                    data={"model": settings.VOICE_MODEL},
                    files={"file": (f"say.{KINDS[kind]}", sound, kind)},
                    timeout=max(0.5, min(wait, end - time.monotonic())),
                )
                got.raise_for_status()
                return " ".join(str(got.json().get("text") or "").split())[:400]
            except httpx.HTTPStatusError as exc:
                logger.warning("voice: the service said %s", exc.response.status_code)
                if exc.response.status_code < 500:  # no balance, bad key: same again
                    break
            except httpx.HTTPError as exc:
                logger.warning("voice: %s", type(exc).__name__)
            except ValueError, AttributeError:
                logger.warning("voice: not an answer")
    raise VoiceError("no words")
