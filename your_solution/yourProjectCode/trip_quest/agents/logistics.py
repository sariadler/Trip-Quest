"""Logistics specialist: propose a grounded destination package."""

from __future__ import annotations

from typing import Any

from trip_quest.agent_context import build_logistics_context
from trip_quest.agent_runtime import AgentRunError, assemble_agent_prompt, generate_structured
from trip_quest.contracts import LogisticsProposal
from trip_quest.data_access import load_scenario
from trip_quest.engine import normalize_relaxations, validate_logistics
from trip_quest.gemini_client import SupportsGenerateJson

AGENT = "logistics"


def run_logistics(
    payload: dict[str, Any],
    client: SupportsGenerateJson,
) -> dict[str, Any]:
    context = build_logistics_context(payload)
    prompt = assemble_agent_prompt(AGENT, context)
    proposal = generate_structured(AGENT, client, prompt, LogisticsProposal)
    _reject_invented_budget_fields(proposal)
    scenario = load_scenario(payload["scenario_id"])
    report = validate_logistics(
        scenario,
        proposal,
        relax=set(normalize_relaxations(payload.get("relax"))),
    )
    result = {
        "ok": report.passed,
        "agent": AGENT,
        "proposal": proposal.model_dump(),
        "validation_report": report.model_dump(),
        "error": None
        if report.passed
        else "Logistics proposal failed deterministic validation.",
    }
    if not report.passed:
        result["ok"] = False
    return result


def _reject_invented_budget_fields(proposal: LogisticsProposal) -> None:
    dumped = proposal.model_dump()
    forbidden = {"budget", "total", "price", "cost"}
    extra = forbidden.intersection(dumped)
    if extra:
        raise AgentRunError(AGENT, f"Logistics proposal included forbidden fields: {sorted(extra)}")
