"""Small Gemini client for structured specialist-agent generation."""

from __future__ import annotations

import json
import os
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, Callable, Protocol

from dotenv import load_dotenv
from google import genai
from google.genai import errors as genai_errors
from google.genai import types
from pydantic import BaseModel

CODE_DIR = Path(__file__).resolve().parents[1]
# Used when GEMINI_MODEL is empty. Every recorded live run used this model.
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_SCHEMA_KEYS = {
    "$id",
    "$defs",
    "$ref",
    "$anchor",
    "type",
    "format",
    "title",
    "description",
    "enum",
    "items",
    "prefixItems",
    "minItems",
    "maxItems",
    "minimum",
    "maximum",
    "anyOf",
    "oneOf",
    "properties",
    "additionalProperties",
    "required",
    "propertyOrdering",
}
MAX_GENERATION_ATTEMPTS = 4
RETRYABLE_STATUS_CODES = {408, 429, 500, 502, 503, 504, 529}
PERMANENT_STATUS_CODES = {400, 401, 403, 404, 422}
INITIAL_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 20.0
MAX_RETRY_AFTER_SECONDS = 60.0
BACKOFF_JITTER_SECONDS = 1.0
# "High demand" overload responses last longer than a rate-limit window, so
# they wait progressively longer. Three waits at most (MAX_GENERATION_ATTEMPTS
# is unchanged), so one logical generation waits at most about 53 s.
OVERLOAD_STATUS_CODES = {500, 502, 503, 504, 529}
OVERLOAD_BACKOFF_SECONDS = (5.0, 15.0, 30.0)
# A 429 states its wait only in the error body ("retryDelay": "33s" / "Please retry in 33.8s").
RETRY_DELAY_IN_BODY = re.compile(r"retryDelay['\"]?\s*:\s*['\"](\d+(?:\.\d+)?)s|retry in (\d+(?:\.\d+)?)s", re.IGNORECASE)
QUOTA_EXHAUSTED_MARKERS = (
    "exceeded your current quota",
    "quota exceeded",
    "insufficient_quota",
    "billing",
    "check your plan and billing",
)
RATE_LIMIT_MARKERS = (
    "rate limit",
    "rate-limit",
    "too many requests",
    "retry later",
    "try again later",
)


class GeminiError(RuntimeError):
    """Base error for credential, transport, or response failures."""


class GeminiConfigError(GeminiError):
    """Raised when local Gemini credentials or model settings are missing."""


class GeminiAuthError(GeminiError):
    """Raised when Gemini rejects the configured credentials."""


class GeminiAPIError(GeminiError):
    """Raised when the Gemini API returns a transport or server error."""


class GeminiResponseError(GeminiError):
    """Raised when Gemini returns an empty or non-JSON payload."""


class SupportsGenerateJson(Protocol):
    def generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        """Return one parsed JSON object from the model."""


def _redact(message: str, api_key: str) -> str:
    if api_key:
        return message.replace(api_key, "[REDACTED]")
    return message


def load_gemini_settings() -> tuple[str, str]:
    load_dotenv(CODE_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip() or DEFAULT_GEMINI_MODEL
    if not api_key:
        raise GeminiConfigError("GEMINI_API_KEY must be set in yourProjectCode/.env")
    return api_key, model


def sanitize_gemini_schema(node: Any) -> Any:
    """Keep only JSON Schema keywords supported by Gemini structured output."""

    if isinstance(node, list):
        return [sanitize_gemini_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        return {"$ref": node["$ref"]}

    cleaned: dict[str, Any] = {}
    for key, value in node.items():
        if key not in GEMINI_SCHEMA_KEYS:
            continue
        if key == "properties":
            cleaned[key] = {
                prop: sanitize_gemini_schema(schema) for prop, schema in value.items()
            }
        elif key == "$defs":
            cleaned[key] = {
                name: sanitize_gemini_schema(schema) for name, schema in value.items()
            }
        elif key in {"items", "additionalProperties", "anyOf", "oneOf", "prefixItems"}:
            cleaned[key] = sanitize_gemini_schema(value)
        else:
            cleaned[key] = value
    return cleaned


def generation_schema(model: type[BaseModel]) -> dict[str, Any]:
    return sanitize_gemini_schema(model.model_json_schema())


def error_status_code(exc: BaseException) -> int | None:
    for attr in ("code", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    return None


def retry_after_seconds(exc: BaseException) -> float | None:
    header = _retry_after_header(exc)
    if header is not None:
        return header
    match = RETRY_DELAY_IN_BODY.search(str(exc))
    return float(match.group(1) or match.group(2)) if match else None


def _retry_after_header(exc: BaseException) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if not headers:
        return None
    raw = None
    if hasattr(headers, "get"):
        raw = headers.get("Retry-After") or headers.get("retry-after")
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    try:
        return max(0.0, float(text))
    except ValueError:
        pass
    try:
        when = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    delay = (when - datetime.now(timezone.utc)).total_seconds()
    return max(0.0, delay)


def is_quota_exhausted(message: str) -> bool:
    lowered = message.lower()
    if any(marker in lowered for marker in RATE_LIMIT_MARKERS):
        return False
    return any(marker in lowered for marker in QUOTA_EXHAUSTED_MARKERS)


def is_retryable_gemini_error(exc: BaseException) -> bool:
    """Return True only for transient transport, overload, or rate-limit failures."""

    status = error_status_code(exc)
    message = str(exc)
    if status in PERMANENT_STATUS_CODES:
        return False
    if "UNAUTHENTICATED" in message or "API key" in message:
        return False
    if "INVALID_ARGUMENT" in message or "unsupported schema" in message.lower():
        return False
    if is_quota_exhausted(message):
        return False
    if status in RETRYABLE_STATUS_CODES:
        return True
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return True
    return False


def backoff_delay_seconds(
    retry_index: int,
    *,
    retry_after: float | None = None,
    rng: Callable[[], float] | None = None,
    status: int | None = None,
) -> float:
    """Return the wait before the next attempt. retry_index starts at 1.

    A provider wait instruction (Retry-After header or retryDelay) wins, bounded
    by MAX_RETRY_AFTER_SECONDS. Overload errors follow OVERLOAD_BACKOFF_SECONDS;
    everything else uses short exponential backoff.
    """

    if retry_after is not None:
        return min(MAX_RETRY_AFTER_SECONDS, retry_after)
    random_fn = rng or random.random
    if status in OVERLOAD_STATUS_CODES:
        step = OVERLOAD_BACKOFF_SECONDS[min(retry_index, len(OVERLOAD_BACKOFF_SECONDS)) - 1]
        return step + random_fn() * BACKOFF_JITTER_SECONDS
    base = min(MAX_BACKOFF_SECONDS, INITIAL_BACKOFF_SECONDS * (2 ** (retry_index - 1)))
    jitter = random_fn() * BACKOFF_JITTER_SECONDS
    return min(MAX_BACKOFF_SECONDS, base + jitter)


def usage_metadata_dict(response: Any) -> dict[str, int] | None:
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None
    payload = {
        "prompt_token_count": getattr(usage, "prompt_token_count", None),
        "candidates_token_count": getattr(usage, "candidates_token_count", None),
        "total_token_count": getattr(usage, "total_token_count", None),
    }
    cleaned = {key: value for key, value in payload.items() if isinstance(value, int)}
    return cleaned or None


class GeminiClient:
    """Explicit, bounded Gemini JSON client. It never invents a fallback object."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        *,
        generate_content: Callable[..., Any] | None = None,
        sleeper: Callable[[float], None] | None = None,
        rng: Callable[[], float] | None = None,
        max_attempts: int = MAX_GENERATION_ATTEMPTS,
    ) -> None:
        if api_key is None or model is None:
            loaded_key, loaded_model = load_gemini_settings()
            api_key = api_key or loaded_key
            model = model or loaded_model
        self._api_key = api_key
        self.model = model
        self._sleeper = sleeper or time.sleep
        self._rng = rng or random.random
        self.max_attempts = max_attempts
        self.last_raw_text: str | None = None
        self.last_metadata: dict[str, Any] = {}
        if generate_content is not None:
            self._generate_content = generate_content
            self._client = None
        else:
            # The SDK does not retry unless retry_options is set. Keep that
            # budget here so one logical generation never exceeds four attempts.
            self._client = genai.Client(
                api_key=api_key,
                http_options=types.HttpOptions(
                    retry_options=types.HttpRetryOptions(attempts=1)
                ),
            )
            self._generate_content = self._client.models.generate_content

    def generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        started = time.perf_counter()
        attempts: list[dict[str, Any]] = []
        last_error: BaseException | None = None
        self.last_raw_text = None

        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self._generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_json_schema=schema,
                        temperature=0.2,
                    ),
                )
            except genai_errors.ClientError as exc:
                last_error = exc
                retryable = is_retryable_gemini_error(exc)
                attempts.append(self._attempt_record(attempt, exc, retryable))
                if self._should_stop(attempt, retryable):
                    self._store_metadata(started, attempts, success=False)
                    self._raise_client_error(exc)
            except genai_errors.APIError as exc:
                last_error = exc
                retryable = is_retryable_gemini_error(exc)
                attempts.append(self._attempt_record(attempt, exc, retryable))
                if self._should_stop(attempt, retryable):
                    self._store_metadata(started, attempts, success=False)
                    raise GeminiAPIError(
                        f"Gemini API request failed: {_redact(str(exc), self._api_key)}"
                    ) from exc
            except (TimeoutError, ConnectionError) as exc:
                last_error = exc
                retryable = True
                attempts.append(self._attempt_record(attempt, exc, retryable))
                if self._should_stop(attempt, retryable):
                    self._store_metadata(started, attempts, success=False)
                    raise GeminiAPIError(
                        f"Gemini API request failed: {_redact(str(exc), self._api_key)}"
                    ) from exc
            else:
                attempts.append({"attempt": attempt, "ok": True, "retryable": False})
                try:
                    payload = self._parse_response(response)
                except GeminiResponseError:
                    self._store_metadata(started, attempts, success=False, usage=usage_metadata_dict(response))
                    raise
                self._store_metadata(
                    started,
                    attempts,
                    success=True,
                    usage=usage_metadata_dict(response),
                )
                return payload

            delay = backoff_delay_seconds(
                attempt,
                retry_after=retry_after_seconds(last_error) if last_error else None,
                rng=self._rng,
                status=error_status_code(last_error) if last_error else None,
            )
            attempts[-1]["sleep_seconds"] = delay
            self._sleeper(delay)

        self._store_metadata(started, attempts, success=False)
        raise GeminiAPIError("Gemini API request failed after bounded retries.")

    def _should_stop(self, attempt: int, retryable: bool) -> bool:
        return (not retryable) or attempt >= self.max_attempts

    def _attempt_record(
        self, attempt: int, exc: BaseException, retryable: bool
    ) -> dict[str, Any]:
        return {
            "attempt": attempt,
            "ok": False,
            "retryable": retryable,
            "status_code": error_status_code(exc),
            "error": _redact(str(exc), self._api_key),
        }

    def _raise_client_error(self, exc: genai_errors.ClientError) -> None:
        message = _redact(str(exc), self._api_key)
        status = error_status_code(exc)
        if status in {401, 403} or "API key" in message or "UNAUTHENTICATED" in message:
            raise GeminiAuthError(f"Gemini authentication failed: {message}") from exc
        raise GeminiAPIError(f"Gemini API request failed: {message}") from exc

    def _parse_response(self, response: Any) -> dict[str, Any]:
        text = getattr(response, "text", None)
        if text is None or not str(text).strip():
            raise GeminiResponseError("Gemini returned an empty response.")
        self.last_raw_text = str(text)
        try:
            payload = json.loads(self.last_raw_text)
        except json.JSONDecodeError as exc:
            raise GeminiResponseError("Gemini returned a non-JSON response.") from exc
        if not isinstance(payload, dict):
            raise GeminiResponseError("Gemini JSON response must be an object.")
        return payload

    def _store_metadata(
        self,
        started: float,
        attempts: list[dict[str, Any]],
        *,
        success: bool,
        usage: dict[str, int] | None = None,
    ) -> None:
        infrastructure_retries = max(0, len(attempts) - 1)
        self.last_metadata = {
            "model": self.model,
            "logical_generation": 1,
            "attempts": len(attempts),
            "infrastructure_retries": infrastructure_retries,
            "success": success,
            "elapsed_ms": int((time.perf_counter() - started) * 1000),
            "usage": usage,
            "attempt_log": attempts,
        }
