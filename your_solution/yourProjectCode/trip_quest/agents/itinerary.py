"""Itinerary specialist: build a five-day plan on locked logistics."""

from __future__ import annotations

from typing import Any

from trip_quest.agent_context import build_itinerary_context
from trip_quest.agent_runtime import AgentRunError, assemble_agent_prompt, generate_structured
from trip_quest.contracts import ItineraryProposal, LogisticsProposal
from trip_quest.data_access import load_scenario
from trip_quest.engine import normalize_relaxations, validate_plan
from trip_quest.gemini_client import SupportsGenerateJson

AGENT = "itinerary"


def run_itinerary(
    payload: dict[str, Any],
    client: SupportsGenerateJson,
) -> dict[str, Any]:
    logistics = LogisticsProposal.model_validate(payload["logistics"])
    context = build_itinerary_context(payload)
    prompt = assemble_agent_prompt(AGENT, context)
    proposal = generate_structured(AGENT, client, prompt, ItineraryProposal)
    _assert_locked_logistics(logistics, proposal)
    _assert_not_empty(proposal)
    _assert_preserved_days(payload, proposal)
    scenario = load_scenario(payload["scenario_id"])
    report = validate_plan(
        scenario,
        logistics,
        proposal,
        relax=set(normalize_relaxations(payload.get("relax"))),
    )
    return {
        "ok": report.passed,
        "agent": AGENT,
        "proposal": proposal.model_dump(),
        "validation_report": report.model_dump(),
        "error": None
        if report.passed
        else "Itinerary proposal failed deterministic validation.",
    }


def _assert_locked_logistics(
    logistics: LogisticsProposal,
    proposal: ItineraryProposal,
) -> None:
    if proposal.destination != logistics.destination:
        raise AgentRunError(
            AGENT,
            "Itinerary destination must match the locked logistics destination.",
        )


def _assert_not_empty(proposal: ItineraryProposal) -> None:
    if not any(day.items for day in proposal.days):
        raise AgentRunError(AGENT, "Itinerary proposal has no activities.")


def _assert_preserved_days(payload: dict[str, Any], proposal: ItineraryProposal) -> None:
    previous = payload.get("previous_itinerary")
    preserve_dates = set(payload.get("preserve_dates") or [])
    if not previous or not preserve_dates:
        return
    previous_days = {
        day["date"]: day["items"] for day in previous.get("days", [])
    }
    current_days = {day.date: [item.model_dump() for item in day.items] for day in proposal.days}
    for iso_date in preserve_dates:
        if previous_days.get(iso_date) != current_days.get(iso_date):
            raise AgentRunError(
                AGENT,
                f"Revision changed preserved itinerary date {iso_date}.",
            )
