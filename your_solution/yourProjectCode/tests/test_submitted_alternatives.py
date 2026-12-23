"""Independent factual checks of the submitted infeasible plan (scenario s4).

The plan files are read as submitted and re-validated here by the deterministic engine, separately from the
orchestrator run that produced them: every alternative must pass every hard constraint except its declared
relaxations, each declared relaxation must be needed, and every verified group or personal budget overrun
must be stated in the alternative's tradeoffs. Like ``test_submitted_outputs.py`` it can read a candidate
folder instead (``TRIPQUEST_OUTPUTS_DIR``) before that candidate is promoted.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from trip_quest.budget_overruns import verified_budget_overruns
from trip_quest.contracts import ItineraryProposal, LogisticsProposal
from trip_quest.data_access import load_scenario, load_world
from trip_quest.engine import validate_plan
from trip_quest.feasibility import screen_scenario
from trip_quest.orchestrator import hebrew

REPO_ROOT = Path(__file__).resolve().parents[3]
OUTPUTS = Path(os.environ.get("TRIPQUEST_OUTPUTS_DIR") or REPO_ROOT / "your_solution" / "outputs").resolve()
SID = "s4"
WORLD = load_world()
SCENARIO = load_scenario(SID)
PLAN = json.loads((OUTPUTS / f"trip_plan_{SID}.json").read_text(encoding="utf-8"))
ALTERNATIVES = PLAN["alternatives"]
EVIDENCE = REPO_ROOT / "your_solution" / "stage4-travel-agent" / "evidence"


def _proposals(alternative: dict) -> tuple[LogisticsProposal, ItineraryProposal]:
    logistics = LogisticsProposal.model_validate(
        {
            "destination": alternative["destination"],
            "traveler_ids": alternative["traveler_ids"],
            "transport": alternative["transport"],
            "lodging": alternative["lodging"],
            "documents": alternative["documents"],
        }
    )
    itinerary = ItineraryProposal.model_validate({"destination": alternative["destination"], "days": alternative["days"]})
    return logistics, itinerary


def _blocking(alternative: dict, relax: set[str]) -> list[str]:
    logistics, itinerary = _proposals(alternative)
    report = validate_plan(SCENARIO, logistics, itinerary, world=WORLD, relax=relax)
    return sorted({violation.code for violation in report.violations if violation.blocking})


def test_the_plan_is_infeasible_with_at_least_two_alternatives():
    assert PLAN["status"] == "infeasible"
    assert len(ALTERNATIVES) >= 2


def test_infeasibility_is_proven_by_the_exhaustive_screening_and_the_recorded_constraints_match_it():
    screening = screen_scenario(SCENARIO, world=WORLD)
    assert not any(result.exists for result in screening.destinations.values()), "some destination is actually feasible"
    recomputed = set(hebrew.violated_constraints(screening, SCENARIO, WORLD))
    assert recomputed
    assert set(PLAN["violated_constraints"]) <= recomputed, "a recorded constraint is not backed by the screening"
    # Every destination that blocks is explained in the recorded constraints.
    explained = {destination for destination in screening.destinations if any(destination in line for line in PLAN["violated_constraints"])}
    assert explained == set(screening.destinations)


@pytest.mark.parametrize("index", range(len(ALTERNATIVES)))
def test_alternative_passes_every_hard_constraint_except_its_declared_relaxations(index: int):
    alternative = ALTERNATIVES[index]
    assert _blocking(alternative, set(alternative["relaxes"])) == []


@pytest.mark.parametrize("index", range(len(ALTERNATIVES)))
def test_every_declared_relaxation_is_needed_and_nothing_else_is_relaxed(index: int):
    alternative = ALTERNATIVES[index]
    relaxes = set(alternative["relaxes"])
    for relaxation in relaxes:
        assert _blocking(alternative, relaxes - {relaxation}), f"{relaxation} is declared but not needed"
    assert _blocking(alternative, set()), "an alternative with no failing constraint is not a relaxation"
    if "everyone_travels" not in relaxes:
        assert set(alternative["traveler_ids"]) == {traveler["id"] for traveler in SCENARIO["travelers"]}


def _overrun_problems(alternative: dict, report) -> set[str]:
    """What the alternative's tradeoffs fail to say about the verified overruns (empty when everything is stated)."""

    problems: set[str] = set()
    overruns = verified_budget_overruns(report, SCENARIO)
    text = " | ".join(" ".join((item["issue"], item["decision"], item["reason"])) for item in alternative["tradeoffs"])
    group = overruns["group"]
    if group:
        if f"{group['cost']} ₪" not in text or f"{group['limit']} ₪" not in text:
            problems.add("group:cost or limit not stated")
        if f"חריגה של {group['excess']} ₪" not in text:
            problems.add("group:excess not stated")
    for row in overruns["personal"]:
        stated = any(
            item["traveler_id"] == row["traveler_id"]
            and f"{row['cost']} ₪" in item["issue"]
            and f"{row['limit']} ₪" in item["issue"]
            and f"חריגה של {row['excess']} ₪" in item["issue"]
            for item in alternative["tradeoffs"]
        )
        if not stated:
            problems.add(f"personal:{row['traveler_id']} not stated")
    if "budget" not in alternative["relaxes"] and (group or overruns["personal"]):
        problems.add("overrun without a declared budget relaxation")
    return problems


@pytest.mark.parametrize("index", range(len(ALTERNATIVES)))
def test_alternative_budget_matches_the_engine_and_every_overrun_is_stated(index: int):
    alternative = ALTERNATIVES[index]
    logistics, itinerary = _proposals(alternative)
    report = validate_plan(SCENARIO, logistics, itinerary, world=WORLD, relax=set(alternative["relaxes"]))
    budget = report.computed_budget
    assert alternative["budget"]["total"] == budget.total
    assert alternative["budget"]["by_category"] == budget.by_category.model_dump()

    assert _overrun_problems(alternative, report) == set(), "verified budget overrun not stated"


def test_the_disclosure_check_still_detects_the_historical_run5_london_gap():
    """run5 (submitted s4 until run18) left Ran's 440 ₪ overrun and the group excess unstated."""

    run5 = json.loads((EVIDENCE / "run5" / SID / f"trip_plan_{SID}.json").read_text(encoding="utf-8"))
    london = next(item for item in run5["alternatives"] if item["destination"] == "LON")
    logistics, itinerary = _proposals(london)
    report = validate_plan(SCENARIO, logistics, itinerary, world=WORLD, relax=set(london["relaxes"]))
    overruns = verified_budget_overruns(report, SCENARIO)
    assert {row["traveler_id"]: row["excess"] for row in overruns["personal"]} == {"ran": 440}
    assert _overrun_problems(london, report) == {"group:excess not stated", "personal:ran not stated"}
