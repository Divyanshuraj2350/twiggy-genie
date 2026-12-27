from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from backend.app.core.config import settings

logger = logging.getLogger(__name__)

_TRANSIENT_STATUS_CODES = frozenset({429, 500, 502, 503, 504})


@dataclass
class ProposedFunctionCall:
    name: str
    args: dict[str, Any]
    call_id: str | None = None


@dataclass
class ModelTurnResult:
    """Normalized model turn output preserving complete raw Content parts for function-call replay."""

    model_used: str
    text: str
    function_calls: list[ProposedFunctionCall] = field(default_factory=list)
    raw_content: Any = None
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    latency_ms: float = 0.0
    retries_used: int = 0
    fallback_used: bool = False


class ModelProvider(Protocol):
    async def generate(
        self,
        *,
        model: str,
        contents: list[Any],
        system_instruction: str,
        declarations: list[types.FunctionDeclaration],
        timeout_seconds: float,
    ) -> ModelTurnResult: ...


def is_transient_provider_error(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError, ConnectionError)):
        return True
    if isinstance(exc, genai_errors.APIError):
        code = getattr(exc, "code", None)
        if isinstance(code, int) and code in _TRANSIENT_STATUS_CODES:
            return True
        msg = str(exc).upper()
        if any(k in msg for k in ("UNAVAILABLE", "RESOURCE_EXHAUSTED", "DEADLINE_EXCEEDED", "TIMEOUT")):
            return True
    return False


def _extract_model_turn_result(
    response: Any,
    *,
    model_used: str,
    latency_ms: float,
    retries_used: int,
    fallback_used: bool,
) -> ModelTurnResult:
    candidates = getattr(response, "candidates", None) or []
    raw_content = getattr(candidates[0], "content", None) if candidates else None
    parts = getattr(raw_content, "parts", None) or []

    text_chunks: list[str] = []
    fn_calls: list[ProposedFunctionCall] = []

    for part in parts:
        # Never expose hidden reasoning / thought parts to users.
        if getattr(part, "thought", False):
            continue
        text = getattr(part, "text", None)
        if isinstance(text, str) and text:
            text_chunks.append(text)
        fc = getattr(part, "function_call", None)
        if fc is not None:
            fc_name = getattr(fc, "name", "")
            fc_args = dict(getattr(fc, "args", None) or {})
            fc_id = getattr(fc, "id", None)
            if fc_name:
                fn_calls.append(ProposedFunctionCall(name=fc_name, args=fc_args, call_id=fc_id))

    usage = getattr(response, "usage_metadata", None)
    prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
    output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
    total_tokens = int(getattr(usage, "total_token_count", 0) or 0)

    return ModelTurnResult(
        model_used=model_used,
        text="".join(text_chunks).strip(),
        function_calls=fn_calls,
        raw_content=raw_content,
        prompt_tokens=prompt_tokens,
        output_tokens=output_tokens,
        total_tokens=total_tokens,
        latency_ms=round(latency_ms, 2),
        retries_used=retries_used,
        fallback_used=fallback_used,
    )


class GeminiProvider:
    """Native google-genai (3.12.0) async adapter with bounded transport timeouts and AFC disabled."""

    def __init__(self, api_key: str | None = None) -> None:
        key = api_key or settings.gemini_api_key
        if not key or not key.strip():
            raise RuntimeError("GEMINI_API_KEY is not configured.")
        default_timeout_ms = max(1000, int(settings.gemini_timeout_seconds * 1000))
        self._client = genai.Client(
            api_key=key.strip(),
            http_options=types.HttpOptions(
                timeout=default_timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )

    async def generate(
        self,
        *,
        model: str,
        contents: list[Any],
        system_instruction: str,
        declarations: list[types.FunctionDeclaration],
        timeout_seconds: float,
    ) -> ModelTurnResult:
        timeout_ms = max(1000, int(timeout_seconds * 1000))
        config = types.GenerateContentConfig(
            system_instruction=system_instruction,
            tools=[types.Tool(function_declarations=declarations)] if declarations else None,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.2,
            http_options=types.HttpOptions(
                timeout=timeout_ms,
                retry_options=types.HttpRetryOptions(attempts=1),
            ),
        )
        started = time.perf_counter()
        response = await asyncio.wait_for(
            self._client.aio.models.generate_content(
                model=model,
                contents=contents,
                config=config,
            ),
            timeout=timeout_seconds,
        )
        latency_ms = (time.perf_counter() - started) * 1000.0
        return _extract_model_turn_result(
            response,
            model_used=model,
            latency_ms=latency_ms,
            retries_used=0,
            fallback_used=False,
        )


async def generate_with_retry_and_fallback(
    provider: ModelProvider,
    *,
    primary_model: str,
    fallback_model: str | None,
    allow_fallback: bool,
    contents: list[Any],
    system_instruction: str,
    declarations: list[types.FunctionDeclaration],
    timeout_seconds: float,
    max_retries: int,
) -> ModelTurnResult:
    """Execute a model call with bounded retries and safe pre-function-call fallback.

    Switching models mid-conversation after function-call history exists is disabled
    (``allow_fallback=False``) to avoid invalidating provider-specific signatures.
    """
    candidates = [primary_model]
    if allow_fallback and fallback_model and fallback_model != primary_model:
        candidates.append(fallback_model)

    total_retries = 0
    last_exc: Exception | None = None

    for idx, model_name in enumerate(candidates):
        is_fallback = idx > 0
        for attempt in range(max_retries + 1):
            try:
                res = await provider.generate(
                    model=model_name,
                    contents=contents,
                    system_instruction=system_instruction,
                    declarations=declarations,
                    timeout_seconds=timeout_seconds,
                )
                res.retries_used = total_retries
                res.fallback_used = is_fallback
                res.model_used = model_name
                return res
            except Exception as exc:
                last_exc = exc
                if not is_transient_provider_error(exc):
                    raise
                if attempt < max_retries:
                    total_retries += 1
                    backoff = min(2.0, 0.25 * (2**attempt))
                    logger.warning(
                        "Transient error from model '%s' (attempt %d/%d): %s; retrying in %.2fs.",
                        model_name,
                        attempt + 1,
                        max_retries + 1,
                        type(exc).__name__,
                        backoff,
                    )
                    await asyncio.sleep(backoff)
                else:
                    logger.warning(
                        "Exhausted retries on model '%s' (%s); %s.",
                        model_name,
                        type(exc).__name__,
                        "trying fallback model" if idx + 1 < len(candidates) else "giving up",
                    )

    assert last_exc is not None
    raise last_exc
