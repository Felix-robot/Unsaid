"""Talk instead of typing. The words go back to the person first; nothing is sent from here. See app.voice."""

from typing import Annotated

from fastapi import APIRouter, Body, Header, HTTPException

from app.api.deps import CurrentUser, SessionDep
from app.core.ratelimit import rate_limit
from app.voice import service as voice

router = APIRouter(prefix="/voice", tags=["voice"])


@router.get("")
def ready(current_user: CurrentUser) -> dict[str, bool]:
    """Whether to show the microphone at all."""

    del current_user
    return {"on": voice.on()}


@router.post("")
def hear(
    session: SessionDep,
    current_user: CurrentUser,
    sound: Annotated[bytes, Body(media_type="application/octet-stream")],
    content_type: Annotated[str, Header()] = "",
) -> dict[str, str]:
    """The recording itself is the body, with its own Content-Type."""

    if not voice.on():
        raise HTTPException(404, {"code": "VOICE_OFF", "message": "语音还没开，先打字吧"})  # fmt: skip
    kind = content_type.split(";")[0].strip().lower()
    if kind not in voice.KINDS:
        raise HTTPException(415, {"code": "VOICE_KIND", "message": "这段录音认不出来，先打字吧"})  # fmt: skip
    if len(sound) < 1000:
        raise HTTPException(422, {"code": "VOICE_SHORT", "message": "说得太短了，再说一次"})  # fmt: skip
    rate_limit("voice", current_user.id, "20/60")
    session.close()  # no database connection is held while the service listens
    try:
        text = voice.words(sound, kind)
    except voice.VoiceError:
        raise HTTPException(503, {"code": "VOICE_FAILED", "message": "没听清，再说一次，或者打字"})  # fmt: skip
    if not text:
        raise HTTPException(422, {"code": "VOICE_EMPTY", "message": "没听到声音，再说一次"})  # fmt: skip
    return {"text": text}
