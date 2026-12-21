"""Offline Gemini doubles for specialist-agent tests."""

from __future__ import annotations

from typing import Any

from trip_quest.gemini_client import GeminiResponseError


class MockGeminiClient:
    def __init__(self, payload: dict[str, Any] | Exception) -> None:
        self.payload = payload
        self.calls: list[dict[str, Any]] = []

    def generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"prompt": prompt, "schema": schema})
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class EmptyGeminiClient:
    def generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        raise GeminiResponseError("Gemini returned an empty response.")
