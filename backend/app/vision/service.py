"""Image understanding with the chat model (DeepSeek ``deepseek-flash`` reads images).

Each group image is described once, in one short Chinese sentence, and cached in ``MediaCaption``;
group summaries and @Tiro replies then read the sentence instead of 「[图片]」. A failed or
unreadable image is cached as "" so it is not retried and never blocks a summary or a reply.
"""

import base64
import io
import logging
import uuid
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, cast

from sqlmodel import Session, col, select

from app.content.media import MediaObject, MessageAttachment, media_file_path
from app.core.config import settings
from app.vision.models import MediaCaption

logger = logging.getLogger(__name__)

MAX_SIDE = (
    1024  # DeepSeek caps an image at 1024 tokens; larger photos only cost upload time
)
NEW_PER_CALL = 6  # at most this many fresh descriptions per summary / reply

PROMPT = (
    "用中文描述这张图片，给聊天里的 AI 助手当上下文用。先用一句话说是什么（截图、海报、照片、表格、代码等）和主要内容，一般不超过 60 个字。"
    "如果是表格、日程、通知、海报这类信息图，把要紧的信息写全：每一项的时间、地点、事项、金额、联系人等，可以写到 180 个字。"
    "不猜测人物身份，不写手机号、证件号等个人信息。只输出描述本身。"
)


def _jpeg_data_url(media_id: uuid.UUID) -> str | None:
    from PIL import Image, ImageOps

    path = media_file_path(media_id)
    if not path.is_file():
        return None
    try:
        with Image.open(path) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            buf = io.BytesIO()
            image.save(buf, "JPEG", quality=85)
    except Exception:  # noqa: BLE001  an unreadable file is just skipped
        return None
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _describe(media_id: uuid.UUID, timeout: float = 20.0) -> tuple[str, int, bool]:
    """(description, tokens, final): not final when the model call failed and may be retried."""
    if settings.LLM_PROVIDER != "openai":
        return "一张图片（测试环境不识图）", 1, True
    url = _jpeg_data_url(media_id)
    if url is None:
        return "", 0, True
    from app.llm.client import openai_client, provider_extra_body

    spent = 0
    # deepseek-flash now and then answers with an empty message: one more try, then leave it uncached
    for temperature in (None, 0.7):
        try:
            response = openai_client().chat.completions.create(
                model=settings.LLM_VISION_MODEL
                or settings.LLM_FAST_MODEL
                or settings.LLM_MODEL,
                messages=cast(
                    Any,
                    [
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": PROMPT},
                                {"type": "image_url", "image_url": {"url": url}},
                            ],
                        }
                    ],
                ),
                max_tokens=320,
                timeout=timeout,
                # deepseek-flash thinks by default and max_tokens counts the thinking: 160 tokens went
                # to reasoning and the answer came back empty. A one-line description needs none.
                extra_body=provider_extra_body(),
                **({"temperature": temperature} if temperature is not None else {}),
            )
        except Exception as error:  # noqa: BLE001  the reply / summary goes on without it
            logger.warning("image caption failed for %s: %s", media_id, str(error)[:200])
            return "", spent, False
        usage = getattr(response, "usage", None)
        if usage:
            spent += (getattr(usage, "prompt_tokens", 0) or 0) + (
                getattr(usage, "completion_tokens", 0) or 0
            )
        text = " ".join((response.choices[0].message.content or "").split())
        if text:
            return text[:190], spent, True
    logger.warning("image caption empty twice for %s", media_id)
    return "", spent, False


def _store(rows: list[tuple[uuid.UUID, str, int]]) -> None:
    """Own session: the caller's pending work is not committed here, and a row another request
    wrote first is simply kept."""
    from sqlalchemy.exc import IntegrityError

    from app.core.db import engine

    for media_id, text, tokens in rows:
        with Session(engine) as own:
            own.add(MediaCaption(media_id=media_id, text=text, tokens=tokens))
            try:
                own.commit()
            except IntegrityError:
                own.rollback()


def captions(
    session: Session,
    media_ids: Iterable[uuid.UUID],
    *,
    new: int = NEW_PER_CALL,
    timeout: float = 20.0,
) -> tuple[dict[uuid.UUID, str], int]:
    """media id -> description ("" when it couldn't be read), plus the tokens spent now."""
    ids = list(dict.fromkeys(media_ids))
    if not ids:
        return {}, 0
    known = {
        c.media_id: c.text
        for c in session.exec(
            select(MediaCaption).where(col(MediaCaption.media_id).in_(ids))
        ).all()
    }
    fresh = [i for i in ids if i not in known][-new:] if new > 0 else []
    spent = 0
    if fresh:
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(lambda m: _describe(m, timeout), fresh))
        for media_id, (text, tokens, _final) in zip(fresh, results, strict=True):
            known[media_id] = text
            spent += tokens
        _store(
            [
                (media_id, text, tokens)
                for media_id, (text, tokens, final) in zip(fresh, results, strict=True)
                if final
            ]
        )  # a model error is retried next time; an unreadable file is not
    return known, spent


def message_images(
    session: Session,
    message_ids: Iterable[uuid.UUID],
    *,
    new: int = NEW_PER_CALL,
    timeout: float = 20.0,
) -> tuple[dict[uuid.UUID, list[str]], int]:
    """community message id -> descriptions of its images (in order), plus tokens spent now."""
    ids = list(message_ids)
    if not ids:
        return {}, 0
    rows = session.exec(
        select(MessageAttachment.community_message_id, MessageAttachment.media_id)
        .join(MediaObject, col(MediaObject.id) == col(MessageAttachment.media_id))
        .where(
            col(MessageAttachment.community_message_id).in_(ids),
            col(MediaObject.mime_type).startswith("image/"),
            col(MediaObject.status) != "DELETED",
        )
        .order_by(col(MessageAttachment.position))
    ).all()
    found, spent = captions(
        session, [media_id for _, media_id in rows], new=new, timeout=timeout
    )
    out: dict[uuid.UUID, list[str]] = {}
    for message_id, media_id in rows:
        if message_id is not None:
            out.setdefault(message_id, []).append(found.get(media_id) or "")
    return out, spent


def with_images(text: str, notes: list[str] | None) -> str:
    """「[图片：…]」 in place of the placeholder text an image message carries."""
    if not notes:
        return text
    shown = "".join(f"[图片：{n}]" if n else "[图片]" for n in notes)
    placeholder = text.strip() in ("[图片]", "[视频]", "") or text.startswith("附件：")
    return shown if placeholder else f"{text} {shown}"


def own_unbound_images(session: Session, user_id: uuid.UUID, media_ids: list[uuid.UUID]) -> bool:
    """All are the user's own uploaded images that no post or message uses (private-chat images to Tiro)."""
    ids = list(dict.fromkeys(media_ids))
    rows = session.exec(select(MediaObject).where(col(MediaObject.id).in_(ids))).all()
    if len(rows) != len(ids) or any(
        m.owner_id != user_id or m.status != "READY" or m.purpose != "MESSAGE_ATTACHMENT"
        or not m.mime_type.startswith("image/")
        for m in rows
    ):
        return False
    return session.exec(
        select(MessageAttachment.id).where(col(MessageAttachment.media_id).in_(ids))
    ).first() is None
