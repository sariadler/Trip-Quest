"""Budget-relaxation transparency and group-accommodation tradeoffs.

Everything runs offline with the real datasets and the real engine.
"""

from __future__ import annotations

import copy
from types import SimpleNamespace

import pytest

from orchestrator_mocks import ScriptedClient, brief, decision, greedy_itinerary, human_question, review
from trip_quest.agents.advocate import verify_review
from trip_quest.agent_runtime import AgentRunError
from trip_quest.budget_overruns import verified_budget_overruns
from trip_quest.contracts import ItineraryProposal, LogisticsProposal, TravelerReview
from trip_quest.data_access import load_scenario, load_world
from trip_quest.engine import validate_plan
from trip_quest.feasibility import screen_scenario
from trip_quest.orchestrator import hebrew
from trip_quest.orchestrator.assembly import _require_budget_disclosure
from trip_quest.orchestrator.runner import run_workflow

WORLD = load_world()


def _empty_itinerary(scenario: dict, destination: str) -> ItineraryProposal:
    start = scenario["trip"]["start_date"]
    year, month, day = (int(part) for part in start.split("-"))
    days = [{"date": f"{year}-{month:02d}-{day + offset:02d}", "items": []} for offset in range(5)]
    return ItineraryProposal.model_validate({"destination": destination, "days": days, "participation_notes": []})


def _witness(scenario: dict, destination: str) -> LogisticsProposal:
    return screen_scenario(scenario, world=WORLD).destinations[destination].witness


def _synthetic(group_budget: int, ran_cap: int | None):
    """Eilat package with its verified cost, under invented budget limits."""

    scenario = copy.deepcopy(load_scenario("s2"))
    scenario["group_budget_ils"] = group_budget
    for traveler in scenario["travelers"]:
        if traveler["id"] == "ran":
            traveler["personal_budget_ils"] = ran_cap
    logistics = _witness(load_scenario("s2"), "ETH")
    itinerary = _empty_itinerary(scenario, "ETH")
    report = validate_plan(scenario, logistics, itinerary, world=WORLD, relax={"budget"})
    option = SimpleNamespace(destination="ETH", search=SimpleNamespace(witness_total=report.computed_budget.total))
    return scenario, logistics, report, option


# --------------------------------------------------------------------------
# Synthetic cases: group only, personal only, both, none
# --------------------------------------------------------------------------


def test_synthetic_group_and_personal_overruns_are_both_reported_with_verified_numbers():
    scenario, _, report, option = _synthetic(group_budget=5000, ran_cap=500)
    budget = report.computed_budget
    entries = hebrew.budget_relaxation_tradeoffs(option, report, scenario, WORLD)
    codes = [code for code, _ in entries]
    assert codes == ["RELAXED_BUDGET", "RELAXED_PERSONAL_BUDGET_RAN"]

    group = dict(entries)["RELAXED_BUDGET"]
    assert f"{budget.total} ₪" in group["issue"] and "5000 ₪" in group["issue"]
    assert f"חריגה של {budget.total - 5000} ₪" in group["issue"]
    assert group["traveler_id"] == "noa"
    assert "נועה" in group["decision"] and "רן" in group["decision"]  # implication for Noa, with the affected traveler

    personal = dict(entries)["RELAXED_PERSONAL_BUDGET_RAN"]
    ran_cost = budget.per_traveler["ran"]
    assert personal["traveler_id"] == "ran"
    assert f"{ran_cost} ₪" in personal["issue"] and "500 ₪" in personal["issue"]
    assert f"חריגה של {ran_cost - 500} ₪" in personal["issue"]
    assert "נועה" in personal["decision"]


def test_synthetic_personal_only_overrun_does_not_invent_a_group_overrun():
    scenario, _, report, option = _synthetic(group_budget=50000, ran_cap=500)
    entries = hebrew.budget_relaxation_tradeoffs(option, report, scenario, WORLD)
    assert [code for code, _ in entries] == ["RELAXED_PERSONAL_BUDGET_RAN"]


def test_synthetic_group_only_overrun():
    scenario, _, report, option = _synthetic(group_budget=5000, ran_cap=None)
    entries = hebrew.budget_relaxation_tradeoffs(option, report, scenario, WORLD)
    assert [code for code, _ in entries] == ["RELAXED_BUDGET"]
    assert "תקרה האישית" not in entries[0][1]["decision"]


def test_no_overrun_means_no_budget_tradeoff():
    scenario, _, report, option = _synthetic(group_budget=50000, ran_cap=None)
    assert hebrew.budget_relaxation_tradeoffs(option, report, scenario, WORLD) == []
    assert verified_budget_overruns(report, scenario) == {"group": None, "personal": []}


def test_final_assembly_refuses_to_omit_a_verified_overrun():
    scenario, _, report, option = _synthetic(group_budget=5000, ran_cap=500)
    entries = hebrew.budget_relaxation_tradeoffs(option, report, scenario, WORLD)
    _require_budget_disclosure(report, entries)  # complete: fine
    with pytest.raises(RuntimeError, match="personal budget overrun of ran"):
        _require_budget_disclosure(report, [item for item in entries if item[0] != "RELAXED_PERSONAL_BUDGET_RAN"])
    with pytest.raises(RuntimeError, match="group budget overrun"):
        _require_budget_disclosure(report, [item for item in entries if item[0] != "RELAXED_BUDGET"])


# --------------------------------------------------------------------------
# Traveler Advocate cannot silently omit an overrun
# --------------------------------------------------------------------------


def _review(findings: list[dict]) -> TravelerReview:
    return TravelerReview.model_validate({"findings": findings, "recommendations": [], "tradeoffs": []})


def _base_findings(scenario: dict) -> list[dict]:
    return [
        {"traveler_id": t["id"], "kind": "participation", "summary": "reviewed", "evidence": "engine report"}
        for t in scenario["travelers"]
    ]


def test_advocate_review_without_the_personal_overrun_is_rejected():
    scenario, _, report, _ = _synthetic(group_budget=50000, ran_cap=500)
    overrun = verified_budget_overruns(report, scenario)["personal"][0]
    # verify_review reads the real scenario by id, so patch the limits through the report it receives.
    with pytest.raises(AgentRunError, match="personal budget overrun of ran"):
        verify_review(_review(_base_findings(scenario)), scenario, report)
    findings = _base_findings(scenario) + [
        {"traveler_id": "ran", "kind": "verified_hard_constraint",
         "summary": f"PERSONAL_BUDGET exceeded by {overrun['excess']} ILS", "evidence": "engine report"}
    ]
    verify_review(_review(findings), scenario, report)


def test_advocate_review_without_the_group_overrun_is_rejected():
    scenario, _, report, _ = _synthetic(group_budget=5000, ran_cap=None)
    with pytest.raises(AgentRunError, match="group budget overrun"):
        verify_review(_review(_base_findings(scenario)), scenario, report)
    group = verified_budget_overruns(report, scenario)["group"]
    findings = _base_findings(scenario) + [
        {"traveler_id": "noa", "kind": "compromise", "summary": f"over by {group['excess']}", "evidence": "x"}
    ]
    verify_review(_review(findings), scenario, report)


def test_advocate_check_is_inactive_without_a_relaxed_budget_violation():
    scenario = load_scenario("s2")
    logistics = _witness(scenario, "ETH")
    report = validate_plan(scenario, logistics, _empty_itinerary(scenario, "ETH"), world=WORLD)
    verify_review(_review(_base_findings(scenario)), scenario, report)


# --------------------------------------------------------------------------
# The existing London case, end to end through the orchestrator
# --------------------------------------------------------------------------


def _expensive_first(option):
    return (-option["price_pp"], option["activity_id"])


def _london_script():
    screening = screen_scenario(load_scenario("s4"), world=WORLD)
    options = {item.key: item for item in screening.relaxed_options}
    keys = ["LON:budget", "ETH:abroad_only"]
    return keys, {
        "AlternativeSelection": [{"selected_keys": keys, "rationale": "scripted"}],
        "LogisticsProposal": [options[key].search.witness.model_dump() for key in keys],
        "ItineraryProposal": [greedy_itinerary(prefer=_expensive_first), greedy_itinerary()],
        "TravelerReview": [review(), review()],
        "RevisionDecision": [decision("approve"), decision("approve")],
        "HumanQuestion": [human_question()],
    }


def test_london_alternative_reports_every_group_and_personal_overrun():
    keys, script = _london_script()
    client = ScriptedClient(script)
    result = run_workflow("s4", client, world=WORLD)
    assert result["outcome"] == "infeasible"

    scenario = load_scenario("s4")
    london = next(alt for alt in result["trip_plan"]["alternatives"] if alt["destination"] == "LON")
    logistics = LogisticsProposal.model_validate({k: london[k] for k in ("destination", "traveler_ids", "transport", "lodging", "documents")})
    itinerary = ItineraryProposal.model_validate({"destination": "LON", "days": london["days"]})
    report = validate_plan(scenario, logistics, itinerary, world=WORLD, relax=["budget"])
    overruns = verified_budget_overruns(report, scenario)
    assert overruns["group"] is not None and overruns["personal"], "the case must really exceed both budgets"
    assert any(item["traveler_id"] == "ran" for item in overruns["personal"])

    by_traveler = {}
    for tradeoff in london["tradeoffs"]:
        by_traveler.setdefault(tradeoff["traveler_id"], []).append(tradeoff)
    group_entry = next(t for t in london["tradeoffs"] if "תקציב הקבוצה" in t["issue"])
    assert f"{overruns['group']['cost']} ₪" in group_entry["issue"]
    assert f"{overruns['group']['excess']} ₪" in group_entry["issue"]
    for item in overruns["personal"]:
        entry = next(t for t in by_traveler[item["traveler_id"]] if "תקרה האישית" in t["issue"])
        assert f"{item['cost']} ₪" in entry["issue"]
        assert f"{item['limit']} ₪" in entry["issue"]
        assert f"{item['excess']} ₪" in entry["issue"]
    assert london["budget"]["total"] == overruns["group"]["cost"]

    final = next(d for d in result["decisions"] if d["decision_type"] == "final_assembly")
    codes = final["tradeoff_codes"]["LON:budget"]
    assert "RELAXED_BUDGET" in codes and "RELAXED_PERSONAL_BUDGET_RAN" in codes

    # The Advocate context carried the verified overruns, so the review could cite them.
    contexts = [call["context"] for call in client.calls if call["title"] == "TravelerReview"]
    assert any(ctx.get("relaxed_budget_overruns") for ctx in contexts)
    # The unrelaxed alternative never carries a budget tradeoff.
    eth = next(alt for alt in result["trip_plan"]["alternatives"] if alt["destination"] == "ETH")
    assert not any("תקציב" in t["issue"] and "חריגה" in t["issue"] for t in eth["tradeoffs"])


def test_review_that_hides_the_overrun_is_rejected_visibly_and_final_assembly_still_reports_it():
    """Two independent guards: the review is rejected and traced, and the plan is assembled from the engine."""

    keys, script = _london_script()
    script["TravelerReview"] = [review(cite_overruns=False), review()]
    client = ScriptedClient(script)
    result = run_workflow("s4", client, world=WORLD)
    assert result["outcome"] == "infeasible"

    rejected = [
        event for event in result["trace"]
        if event["agent"] == "travel_agent" and event["action"] == "veto" and "סקירת סוכן המטיילים נדחתה" in event["summary"]
    ]
    assert len(rejected) == 1
    assert "budget overrun" in rejected[0]["summary"]
    # The London track has no Advocate approval for that round: the omitted review is not presented as one.
    london_events = [e for e in result["trace"] if e["agent"] == "traveler_advocate"]
    assert len(london_events) == 1  # only the compliant ETH review

    london = next(alt for alt in result["trip_plan"]["alternatives"] if alt["destination"] == "LON")
    assert any("תקציב הקבוצה" in t["issue"] for t in london["tradeoffs"])
    assert any(t["traveler_id"] == "ran" and "תקרה האישית" in t["issue"] for t in london["tradeoffs"])


# --------------------------------------------------------------------------
# Group accommodation tradeoff
# --------------------------------------------------------------------------


def _lodging(stays: list[tuple[str, str, str, list[tuple[str, list[str]]]]], notes: str = "") -> LogisticsProposal:
    base = _witness(load_scenario("s2"), "ETH").model_dump()
    base["lodging"] = [
        {"hotel_id": hotel, "check_in": check_in, "check_out": check_out,
         "rooms": [{"room_type": room, "traveler_ids": people} for room, people in rooms]}
        for hotel, check_in, check_out, rooms in stays
    ]
    base["notes"] = notes
    return LogisticsProposal.model_validate(base)


def test_split_is_detected_with_verified_assignments():
    scenario = load_scenario("s2")
    logistics = _lodging(
        [("H-ETH-1", "2027-03-11", "2027-03-15", [("double", ["noa", "dana"])]),
         ("H-ETH-3", "2027-03-11", "2027-03-15", [("double", ["itai", "ran"]), ("single", ["yael"])])]
    )
    tradeoff = hebrew.accommodation_split_tradeoff(logistics, scenario, WORLD)
    assert tradeoff is not None
    assert tradeoff["traveler_id"] == "noa"
    assert "נועה, דנה ב-" in tradeoff["issue"] and "H-ETH-1" in tradeoff["issue"]
    assert "איתי, רן, יעל ב-" in tradeoff["issue"] and "H-ETH-3" in tradeoff["issue"]
    # Verified hotel facts only: stars, steps, quiet flag and prices from hotels.json.
    assert "24 מדרגות" in tradeoff["reason"] and "4 כוכבים" in tradeoff["reason"]
    assert "סוכן הלוגיסטיקה לא רשם נימוק" in tradeoff["reason"]
    assert "אין מידע על המרחק" in tradeoff["reason"]


def test_recorded_agent_reasoning_is_quoted_and_labelled_unverified_when_it_exists():
    scenario = load_scenario("s2")
    note = "Dana needs a hotel with at most 10 steps."
    logistics = _lodging(
        [("H-ETH-1", "2027-03-11", "2027-03-15", [("double", ["noa", "dana"])]),
         ("H-ETH-3", "2027-03-11", "2027-03-15", [("double", ["itai", "ran"]), ("single", ["yael"])])],
        notes=note,
    )
    reason = hebrew.accommodation_split_tradeoff(logistics, scenario, WORLD)["reason"]
    assert note in reason and "לא אומת בנפרד" in reason
    assert "לא רשם נימוק" not in reason


def test_shared_hotel_and_whole_group_hotel_change_are_not_a_split():
    scenario = load_scenario("s2")
    shared = _lodging(
        [("H-ETH-1", "2027-03-11", "2027-03-15",
          [("double", ["noa", "dana"]), ("double", ["itai", "ran"]), ("single", ["yael"])])]
    )
    assert hebrew.accommodation_split_tradeoff(shared, scenario, WORLD) is None
    everyone = [("double", ["noa", "dana"]), ("double", ["itai", "ran"]), ("single", ["yael"])]
    moved = _lodging(
        [("H-ETH-1", "2027-03-11", "2027-03-13", everyone), ("H-ETH-2", "2027-03-13", "2027-03-15", everyone)]
    )
    assert hebrew.accommodation_split_tradeoff(moved, scenario, WORLD) is None


def test_split_only_covers_the_nights_where_the_group_is_apart():
    scenario = load_scenario("s2")
    everyone = [("double", ["noa", "dana"]), ("double", ["itai", "ran"]), ("single", ["yael"])]
    logistics = _lodging(
        [("H-ETH-1", "2027-03-11", "2027-03-13", everyone),
         ("H-ETH-1", "2027-03-13", "2027-03-15", [("double", ["noa", "dana"])]),
         ("H-ETH-2", "2027-03-13", "2027-03-15", [("double", ["itai", "ran"]), ("single", ["yael"])])]
    )
    groups = hebrew.accommodation_split(logistics)
    assert {group["hotel_id"]: group["nights"] for group in groups} == {"H-ETH-1": 2, "H-ETH-2": 2}


def test_accommodation_split_is_a_non_blocking_tradeoff_in_the_final_plan():
    scenario = load_scenario("s2")
    logistics = screen_scenario(scenario, world=WORLD).destinations["ETH"].witness
    split = hebrew.accommodation_split(logistics) != []
    client = ScriptedClient({
        "PlanningBrief": [brief()],
        "LogisticsProposal": [logistics.model_dump()],
        "ItineraryProposal": [greedy_itinerary()],
        "TravelerReview": [review()],
        "RevisionDecision": [decision("approve")],
    })
    result = run_workflow("s2", client, world=WORLD)
    assert result["outcome"] == "feasible"
    plan = result["trip_plan"]
    present = any(t["issue"].startswith("הקבוצה לא ישנה באותו מלון") for t in plan["tradeoffs"])
    assert present == split
    final = next(d for d in result["decisions"] if d["decision_type"] == "final_assembly")
    assert ("ACCOMMODATION_SPLIT" in final["tradeoff_codes"]["main"]) == split
    # Feasibility is unchanged: the plan is valid and a split never becomes a blocking violation.
    report = validate_plan(
        scenario,
        LogisticsProposal.model_validate({k: plan[k] for k in ("destination", "traveler_ids", "transport", "lodging", "documents")}),
        ItineraryProposal.model_validate({"destination": plan["destination"], "days": plan["days"]}),
        world=WORLD,
    )
    assert report.passed
