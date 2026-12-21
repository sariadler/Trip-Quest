"""Structured Gemini decisions made by the Travel Orchestrator.

Each decision is one constrained JSON object. Before every call, Python
narrows the response schema to the values that are legal in the current
state (allowed actions, feasible destinations, candidate keys, trip dates).
After the call, Python checks the same limits again, so routing never depends
on unrestricted model output.

Native function calling was evaluated for choosing revision actions. It
would need a multi-turn tool loop (extra generations and latency) to express
the same single choice that one schema-constrained object already expresses,
and its safety would still rest on Python checks. The orchestrator therefore
uses an allowed-action menu inside a structured response.
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Literal

from pydantic import Field

from trip_quest.agent_runtime import REPO_ROOT
from trip_quest.contracts import (
    ContractModel,
    Destination,
    IsoDate,
    NonEmptyStr,
    TravelerId,
)
from trip_quest.gemini_client import generation_schema

STAGE4_DIR = REPO_ROOT / "your_solution" / "stage4-travel-agent"
PROMPT_START = "<!-- BEGIN_ORCHESTRATOR_PROMPT -->"
PROMPT_END = "<!-- END_ORCHESTRATOR_PROMPT -->"

DecisionType = Literal[
    "planning_brief",
    "revision_decision",
    "alternative_selection",
    "final_narrative",
]
RevisionAction = Literal[
    "approve",
    "revise_itinerary",
    "revise_logistics",
    "strip_flagged_items",
    "revert_to_verified",
    "escalate",
]
LogisticsField = Literal["destination", "transport", "lodging", "documents"]


class PlanningBrief(ContractModel):
    destinations_to_consider: list[Destination] = Field(min_length=1)
    priorities: list[NonEmptyStr] = Field(min_length=1, max_length=6)
    logistics_guidance: NonEmptyStr
    itinerary_guidance: NonEmptyStr
    rationale: NonEmptyStr


class AlternativeSelection(ContractModel):
    selected_keys: list[NonEmptyStr] = Field(min_length=2, max_length=3)
    rationale: NonEmptyStr


class RevisionDecision(ContractModel):
    action: RevisionAction
    itinerary_dates: list[IsoDate] = Field(default_factory=list)
    logistics_fields: list[LogisticsField] = Field(default_factory=list)
    adopted_recommendations: list[int] = Field(default_factory=list)
    instructions: str = ""
    rationale: NonEmptyStr


class NarrativeTradeoff(ContractModel):
    traveler_id: TravelerId
    issue: NonEmptyStr
    decision: NonEmptyStr
    reason: NonEmptyStr
    covers: list[NonEmptyStr] = Field(default_factory=list)


class PlanNarrative(ContractModel):
    plan_key: NonEmptyStr
    tradeoffs: list[NarrativeTradeoff] = Field(default_factory=list)


class FinalNarrative(ContractModel):
    plans: list[PlanNarrative] = Field(min_length=1)
    question_for_human: str | None = None


DECISION_MODELS: dict[str, type[ContractModel]] = {
    "planning_brief": PlanningBrief,
    "revision_decision": RevisionDecision,
    "alternative_selection": AlternativeSelection,
    "final_narrative": FinalNarrative,
}


def load_orchestrator_prompt(path: Path | None = None) -> str:
    path = path or STAGE4_DIR / "travel-agent.md"
    text = path.read_text(encoding="utf-8")
    start = text.find(PROMPT_START)
    end = text.find(PROMPT_END)
    if start < 0 or end <= start:
        raise RuntimeError(f"Orchestrator prompt markers were not found in {path}")
    prompt = text[start + len(PROMPT_START) : end].strip()
    if not prompt:
        raise RuntimeError(f"Orchestrator prompt is empty in {path}")
    return prompt


def _property(schema: dict[str, Any], model: str, field: str) -> dict[str, Any]:
    if schema.get("title") == model or model not in schema.get("$defs", {}):
        return schema["properties"][field]
    return schema["$defs"][model]["properties"][field]


def _set_enum(node: dict[str, Any], values: list[Any]) -> None:
    target = node["items"] if node.get("type") == "array" else node
    if "anyOf" in target:
        target = next(item for item in target["anyOf"] if item.get("type") != "null")
    target["enum"] = list(values)
    target["type"] = "string"


def constrained_schema(
    decision_type: str, limits: dict[tuple[str, str], list[Any]]
) -> dict[str, Any]:
    """Return the Gemini schema with enums narrowed to the legal values."""

    model = DECISION_MODELS[decision_type]
    schema = copy.deepcopy(generation_schema(model))
    for (model_name, field), values in limits.items():
        node = _property(schema, model_name, field)
        if field == "adopted_recommendations":
            node["items"]["minimum"] = 0
            node["items"]["maximum"] = max(len(values) - 1, 0)
            node["maxItems"] = len(values)
            continue
        if values:
            _set_enum(node, values)
    return schema
