"""Offline comparison of the Stage 1 single agent with the submitted multi-agent outputs.

Reads only recorded files (the Stage 1 raw responses, the submitted plans and the
evidence of the runs that produced them) and re-checks every plan with the same
validation engine and feasibility screening the orchestrator uses. No model is
called. A measurement that was not recorded is reported as ``None``, never as 0.

Run: ``python -m trip_quest.stage_comparison``
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from trip_quest.contracts import ItineraryProposal, LogisticsProposal
from trip_quest.data_access import World, load_scenario, load_world
from trip_quest.engine import validate_plan
from trip_quest.feasibility import screen_scenario
from trip_quest.orchestrator.runner import provider_usage

SOLUTION_ROOT = Path(__file__).resolve().parents[2]
STAGE1_EVIDENCE = SOLUTION_ROOT / "stage1-single-agent" / "baseline_evidence"
OUTPUTS = SOLUTION_ROOT / "outputs"
STAGE4_EVIDENCE = SOLUTION_ROOT / "stage4-travel-agent" / "evidence"

ACCESSIBILITY_CODES = frozenset({"ACTIVITY_STEPS", "HOTEL_STEPS"})
TIME_CODES = frozenset(
    {"ACTIVITY_CLOSED_DAY", "ACTIVITY_HOURS", "ACTIVITY_DURATION", "ACTIVITY_OVERLAP",
     "ARRIVAL_WINDOW", "DEPARTURE_WINDOW"}
)


def _proposals(body: dict[str, Any]) -> tuple[LogisticsProposal, ItineraryProposal]:
    logistics = LogisticsProposal.model_validate(
        {key: body.get(key, []) for key in ("transport", "lodging", "documents")}
        | {"destination": body["destination"], "traveler_ids": body["traveler_ids"]}
    )
    itinerary = ItineraryProposal.model_validate({"destination": body["destination"], "days": body["days"]})
    return logistics, itinerary


def evaluate_body(world: World, scenario: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    """Engine verdict for one plan or alternative, under the relaxations it declares."""

    relax = body.get("relaxes", [])
    logistics, itinerary = _proposals(body)
    report = validate_plan(scenario, logistics, itinerary, world=world, relax=relax)
    blocking = [
        item.code
        for item in report.violations
        if item.blocking and item.constraint != "product_policy"
    ]
    computed = report.computed_budget.total if report.computed_budget else None
    declared = body.get("budget", {}).get("total")
    return {
        "destination": body["destination"],
        "relaxes": list(relax),
        "travelers": len(body["traveler_ids"]),
        "passes_engine": not blocking,
        "blocking_violations": len(blocking),
        "product_policy_violations": sorted(
            {item.code for item in report.violations if item.constraint == "product_policy"}
        ),
        "blocking_by_code": dict(sorted(Counter(blocking).items())),
        "accessibility_violations": sum(code in ACCESSIBILITY_CODES for code in blocking),
        "time_violations": sum(code in TIME_CODES for code in blocking),
        "declared_total_ils": declared,
        "computed_total_ils": computed,
        "budget_error_ils": None if declared is None or computed is None else declared - computed,
        "unmet_wishes": sorted(item.code for item in report.violations if item.code.startswith("WISH_")),
        "tradeoff_entries": len(body.get("tradeoffs", [])),
    }


def _bodies(plan: dict[str, Any]) -> list[dict[str, Any]]:
    return plan["alternatives"] if plan["status"] == "infeasible" else [plan]


def _recorded_run(scenario_id: str) -> Path | None:
    submitted = (OUTPUTS / f"trip_plan_{scenario_id}.json").read_bytes()
    for candidate in sorted(STAGE4_EVIDENCE.glob(f"run*/{scenario_id}/trip_plan_{scenario_id}.json")):
        if candidate.read_bytes() == submitted:
            return candidate.parent
    return None


def stage1_summary(world: World, scenario_id: str) -> dict[str, Any]:
    folder = STAGE1_EVIDENCE / scenario_id
    plan = json.loads((folder / "raw_response.txt").read_text(encoding="utf-8"))
    metadata = json.loads((folder / "run_metadata.json").read_text(encoding="utf-8"))
    return {
        "system": "stage1_single_agent",
        "declared_status": plan["status"],
        "plans": [evaluate_body(world, load_scenario(scenario_id), body) for body in _bodies(plan)],
        "generations": metadata.get("generation_requests"),
        "attempts": None,
        "tokens": None,
        "model_seconds": None,
    }


def final_summary(world: World, scenario_id: str) -> dict[str, Any]:
    plan = json.loads((OUTPUTS / f"trip_plan_{scenario_id}.json").read_text(encoding="utf-8"))
    run = _recorded_run(scenario_id)
    usage = provider_usage(json.loads((run / "gemini_calls.json").read_text(encoding="utf-8"))) if run else None
    return {
        "system": "multi_agent_submitted",
        "recorded_run": run.parent.name if run else None,
        "declared_status": plan["status"],
        "plans": [evaluate_body(world, load_scenario(scenario_id), body) for body in _bodies(plan)],
        "generations": usage["logical_generations"] if usage else None,
        "attempts": usage["attempts"] if usage else None,
        "tokens": usage["tokens"]["total_token_count"] if usage else None,
        "model_seconds": round(usage["elapsed_ms"] / 1000, 1) if usage else None,
    }


def compare(scenario_ids: tuple[str, ...] = ("s2", "s3"), final_only: tuple[str, ...] = ("s4",)) -> dict[str, Any]:
    world = load_world()
    result: dict[str, Any] = {}
    for scenario_id in scenario_ids + final_only:
        verdict = screen_scenario(load_scenario(scenario_id), world=world).verdict
        entry: dict[str, Any] = {"screening_verdict": verdict}
        if scenario_id in scenario_ids:
            entry["stage1"] = stage1_summary(world, scenario_id)
        entry["final"] = final_summary(world, scenario_id)
        for system in ("stage1", "final"):
            if system in entry:
                entry[system]["classification_correct"] = entry[system]["declared_status"] == verdict
        result[scenario_id] = entry
    return result


def main() -> int:
    print(json.dumps(compare(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
