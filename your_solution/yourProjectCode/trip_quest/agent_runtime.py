"""Shared runtime helpers for independently executable specialist agents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from trip_quest.gemini_client import (
    GeminiError,
    SupportsGenerateJson,
    generation_schema,
)

CODE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CODE_DIR.parents[1]
STAGE3_DIR = REPO_ROOT / "your_solution" / "stage3-agents"
PROMPT_START = "<!-- BEGIN_AGENT_PROMPT -->"
PROMPT_END = "<!-- END_AGENT_PROMPT -->"
AGENT_DIRS = {
    "logistics": "logistics-agent",
    "itinerary": "itinerary-agent",
    "advocate": "traveler-advocate-agent",
}
ModelT = TypeVar("ModelT", bound=BaseModel)


class AgentRunError(RuntimeError):
    """Controlled specialist failure for the future orchestrator."""

    def __init__(self, agent: str, message: str, *, raw_response: str | None = None) -> None:
        super().__init__(message)
        self.agent = agent
        self.raw_response = raw_response


def agent_dir(agent: str) -> Path:
    if agent not in AGENT_DIRS:
        raise AgentRunError(agent, f"Unknown agent: {agent}")
    return STAGE3_DIR / AGENT_DIRS[agent]


def load_agent_prompt(agent: str) -> str:
    path = agent_dir(agent) / "agent.md"
    text = path.read_text(encoding="utf-8")
    start = text.find(PROMPT_START)
    end = text.find(PROMPT_END)
    if start < 0 or end < 0 or end <= start:
        raise AgentRunError(agent, f"Prompt markers were not found in {path}")
    prompt = text[start + len(PROMPT_START) : end].strip()
    if not prompt:
        raise AgentRunError(agent, f"Agent prompt is empty in {path}")
    return prompt


def assemble_agent_prompt(agent: str, context: dict[str, Any]) -> str:
    return (
        load_agent_prompt(agent)
        + "\n\n=== FILTERED CONTEXT JSON ===\n"
        + json.dumps(context, ensure_ascii=False, indent=2)
        + "\n"
    )


def parse_model_output(agent: str, model: type[ModelT], payload: dict[str, Any]) -> ModelT:
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        raise AgentRunError(agent, f"Model output failed {model.__name__} validation: {exc}") from exc


def generate_structured(
    agent: str,
    client: SupportsGenerateJson,
    prompt: str,
    model: type[ModelT],
) -> ModelT:
    try:
        payload = client.generate_json(prompt, generation_schema(model))
    except GeminiError as exc:
        raise AgentRunError(
            agent,
            str(exc),
            raw_response=getattr(client, "last_raw_text", None),
        ) from exc
    try:
        return parse_model_output(agent, model, payload)
    except AgentRunError as exc:
        raw = getattr(client, "last_raw_text", None)
        if raw and not exc.raw_response:
            raise AgentRunError(agent, str(exc), raw_response=raw) from exc
        raise


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise AgentRunError("runtime", f"Input file must contain a JSON object: {path}")
    return payload
