"""One-shot JSON tasks on the configured model (brief drafts, room summaries).

With LLM_PROVIDER=fake the caller's deterministic ``fake`` answers instead and
the token count is an estimate, so budgets and tests behave the same.
"""

import json
from collections.abc import Callable
from typing import Any, cast

from app.core.config import settings

# tokens the hidden thinking may take on top of the answer (measured: 50-750)
THINK_ROOM = 2400


def run_json_task(
    system: str,
    payload: dict[str, Any],
    fake: Callable[[dict[str, Any]], dict[str, Any]],
    *,
    timeout: float | None = None,
    max_tokens: int | None = None,
    temperature: float | None = None,
    think: bool = False,
) -> tuple[dict[str, Any], int]:
    """The model's JSON object and the tokens it used.

    ``timeout`` / ``max_tokens`` tighten this one call (short, latency-bound
    tasks such as people-search query understanding). ``think``: DeepSeek reasons
    first; that is counted in ``max_tokens`` too, so leave room (THINK_ROOM).
    """
    text = json.dumps(payload, ensure_ascii=False)
    if settings.LLM_PROVIDER != "openai":
        return fake(payload), max(1, len(text) // 2)
    from app.llm.client import openai_client, provider_extra_body

    limits: dict[str, Any] = {}
    if timeout is not None:
        limits["timeout"] = timeout
    if max_tokens is not None:
        limits["max_tokens"] = max_tokens
    if temperature is not None:
        limits["temperature"] = temperature
    response = openai_client().chat.completions.create(
        model=settings.LLM_FAST_MODEL or settings.LLM_MODEL,
        messages=cast(
            Any,
            [
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ],
        ),
        response_format=cast(Any, {"type": "json_object"}),
        extra_body=provider_extra_body(think=think),
        **limits,
    )
    usage = getattr(response, "usage", None)
    tokens = (
        (getattr(usage, "prompt_tokens", 0) or 0)
        + (getattr(usage, "completion_tokens", 0) or 0)
        if usage is not None
        else 0
    )
    try:
        result = json.loads(response.choices[0].message.content or "{}")
    except json.JSONDecodeError:
        result = {}
    return (result if isinstance(result, dict) else {}), tokens


def run_text_task(
    system: str,
    payload: dict[str, Any],
    fake: Callable[[dict[str, Any]], str],
    *,
    timeout: float | None = None,
    max_tokens: int | None = None,
    temperature: float | None = None,
    think: bool = False,
) -> tuple[str, int]:
    """The model's plain-text answer and the tokens it used. For one short reply:
    DeepSeek's JSON mode now and then answers with only whitespace, plain text doesn't."""
    text = json.dumps(payload, ensure_ascii=False)
    if settings.LLM_PROVIDER != "openai":
        return fake(payload), max(1, len(text) // 2)
    from app.llm.client import openai_client, provider_extra_body

    limits: dict[str, Any] = {}
    if timeout is not None:
        limits["timeout"] = timeout
    if max_tokens is not None:
        limits["max_tokens"] = max_tokens
    if temperature is not None:
        limits["temperature"] = temperature
    response = openai_client().chat.completions.create(
        model=settings.LLM_FAST_MODEL or settings.LLM_MODEL,
        messages=cast(
            Any,
            [
                {"role": "system", "content": system},
                {"role": "user", "content": text},
            ],
        ),
        extra_body=provider_extra_body(think=think),
        **limits,
    )
    usage = getattr(response, "usage", None)
    tokens = (
        (getattr(usage, "prompt_tokens", 0) or 0)
        + (getattr(usage, "completion_tokens", 0) or 0)
        if usage is not None
        else 0
    )
    return (response.choices[0].message.content or "").strip(), tokens


def text_list(value: object, *, limit: int = 10, length: int = 200) -> list[str]:
    """Model output cleaned to a short list of non-empty strings."""
    if not isinstance(value, list):
        return []
    items = [" ".join(str(item).split())[:length] for item in value]
    return [item for item in items if item][:limit]
