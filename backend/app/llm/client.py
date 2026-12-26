from typing import Any

from openai import OpenAI

from app.core.config import settings


def openai_client(
    *, api_key: str | None = None, base_url: str | None = None
) -> OpenAI:
    """Build the one configured OpenAI-compatible transport.

    Retries stay disabled here because the agent state machine owns retry and
    failure semantics. This avoids hidden duplicate model calls.
    """
    resolved_key = api_key or settings.LLM_API_KEY
    if not resolved_key:
        raise RuntimeError("LLM_API_KEY is required when LLM_PROVIDER=openai")
    return OpenAI(
        api_key=resolved_key,
        base_url=base_url or settings.LLM_BASE_URL,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=settings.LLM_MAX_RETRIES,
    )


def provider_extra_body(*, think: bool | None = False) -> dict[str, Any] | None:
    """Thinking switch for one call. ``think=False`` (the default, for short tasks with
    a max_tokens cap): DeepSeek counts its hidden thinking inside max_tokens, so a
    60-320 token cap could be spent before the first visible word and the answer came
    back empty. ``think=None`` keeps the provider's default (agent runs, no cap)."""
    if "deepseek" in (settings.LLM_BASE_URL or ""):
        if think is None and settings.LLM_ENABLE_THINKING is None:
            return None
        on = settings.LLM_ENABLE_THINKING if think is None else think
        return {"thinking": {"type": "enabled" if on else "disabled"}}
    if settings.LLM_ENABLE_THINKING is None:
        return None
    return {"enable_thinking": settings.LLM_ENABLE_THINKING}
