from types import SimpleNamespace

import pytest
from google.genai import errors as genai_errors

from trip_quest.gemini_client import (
    GeminiAPIError,
    GeminiAuthError,
    GeminiClient,
    backoff_delay_seconds,
    is_retryable_gemini_error,
)


class FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text
        self.usage_metadata = SimpleNamespace(
            prompt_token_count=11,
            candidates_token_count=7,
            total_token_count=18,
        )


def _client(generate_content, sleeps: list[float]) -> GeminiClient:
    return GeminiClient(
        api_key="test-key",
        model="test-model",
        generate_content=generate_content,
        sleeper=sleeps.append,
        rng=lambda: 0.0,
    )


def test_retryable_status_codes_and_permanent_failures():
    assert is_retryable_gemini_error(genai_errors.ServerError(503, {"error": {"status": "UNAVAILABLE"}}))
    assert is_retryable_gemini_error(genai_errors.ServerError(500, {"error": {"message": "internal"}}))
    assert is_retryable_gemini_error(
        genai_errors.ClientError(429, {"error": {"message": "Rate limit exceeded, retry later"}})
    )
    assert not is_retryable_gemini_error(
        genai_errors.ClientError(401, {"error": {"status": "UNAUTHENTICATED"}})
    )
    assert not is_retryable_gemini_error(
        genai_errors.ClientError(400, {"error": {"status": "INVALID_ARGUMENT"}})
    )
    assert not is_retryable_gemini_error(
        genai_errors.ClientError(
            429,
            {"error": {"message": "You exceeded your current quota, please check your plan and billing details."}},
        )
    )


def test_retry_after_header_is_preferred_over_backoff():
    error = genai_errors.ServerError(
        503,
        {"error": {"status": "UNAVAILABLE"}},
        SimpleNamespace(headers={"Retry-After": "3"}),
    )
    from trip_quest.gemini_client import retry_after_seconds

    assert retry_after_seconds(error) == 3.0
    assert backoff_delay_seconds(1, retry_after=3.0, rng=lambda: 0.0) == 3.0
    assert backoff_delay_seconds(1, rng=lambda: 0.0) == 1.0
    assert backoff_delay_seconds(2, rng=lambda: 0.5) == 2.5


def test_rate_limit_delay_in_the_error_body_is_honoured_up_to_a_bound():
    from trip_quest.gemini_client import MAX_RETRY_AFTER_SECONDS, retry_after_seconds

    body = {"error": {"code": 429, "message": "Quota exceeded for metric ... See https://ai.google.dev/rate-limits.\nPlease retry in 33.812141124s.",
                      "status": "RESOURCE_EXHAUSTED",
                      "details": [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "33s"}]}}
    error = genai_errors.ClientError(429, body)
    assert is_retryable_gemini_error(error)
    assert retry_after_seconds(error) in (33.0, 33.812141124)
    assert backoff_delay_seconds(1, retry_after=33.0) == 33.0
    assert backoff_delay_seconds(1, retry_after=600.0) == MAX_RETRY_AFTER_SECONDS
    assert retry_after_seconds(genai_errors.ServerError(503, {"error": {"status": "UNAVAILABLE"}})) is None


def test_transient_503_is_retried_then_succeeds():
    sleeps: list[float] = []
    calls = {"count": 0}

    def generate_content(**_kwargs):
        calls["count"] += 1
        if calls["count"] < 3:
            raise genai_errors.ServerError(503, {"error": {"status": "UNAVAILABLE"}})
        return FakeResponse('{"ok": true}')

    client = _client(generate_content, sleeps)
    payload = client.generate_json("prompt", {"type": "object"})
    assert payload == {"ok": True}
    assert calls["count"] == 3
    assert len(sleeps) == 2
    assert client.last_metadata["infrastructure_retries"] == 2
    assert client.last_metadata["logical_generation"] == 1
    assert client.last_raw_text == '{"ok": true}'
    assert client.last_metadata["usage"]["total_token_count"] == 18


def test_auth_failure_is_not_retried():
    sleeps: list[float] = []
    calls = {"count": 0}

    def generate_content(**_kwargs):
        calls["count"] += 1
        raise genai_errors.ClientError(401, {"error": {"status": "UNAUTHENTICATED"}})

    client = _client(generate_content, sleeps)
    with pytest.raises(GeminiAuthError, match="authentication failed"):
        client.generate_json("prompt", {"type": "object"})
    assert calls["count"] == 1
    assert sleeps == []
    assert client.last_metadata["infrastructure_retries"] == 0


def test_exhausted_quota_is_not_retried():
    sleeps: list[float] = []
    calls = {"count": 0}

    def generate_content(**_kwargs):
        calls["count"] += 1
        raise genai_errors.ClientError(
            429,
            {"error": {"message": "You exceeded your current quota, please check your plan and billing details."}},
        )

    client = _client(generate_content, sleeps)
    with pytest.raises(GeminiAPIError, match="quota"):
        client.generate_json("prompt", {"type": "object"})
    assert calls["count"] == 1
    assert sleeps == []


def test_retries_stop_after_four_attempts():
    sleeps: list[float] = []
    calls = {"count": 0}

    def generate_content(**_kwargs):
        calls["count"] += 1
        raise genai_errors.ServerError(503, {"error": {"status": "UNAVAILABLE"}})

    client = _client(generate_content, sleeps)
    with pytest.raises(GeminiAPIError, match="503"):
        client.generate_json("prompt", {"type": "object"})
    assert calls["count"] == 4
    assert len(sleeps) == 3
    assert client.last_metadata["attempts"] == 4
    assert client.last_metadata["infrastructure_retries"] == 3
