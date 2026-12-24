"""Candidate evaluation, accommodation cohesion, and personal-budget protection.

Synthetic cases use the real datasets and the real engine with modified
scenario dictionaries or lodging; the historical case is the s4 London
alternative of the recorded run5 (the submitted s4 until run18 replaced it). Nothing here depends on a recorded model answer.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from orchestrator_mocks import ScriptedClient, decision, greedy_itinerary, review
from test_orchestrator import (
    S2_DATES,
    WORLD,
    assert_official,
    drop_traveler_on_second_day,
    happy_script,
    inject,
    witness,
)
from trip_quest.contracts import ItineraryProposal, LogisticsProposal
from trip_quest.data_access import load_scenario
from trip_quest.engine import validate_logistics, validate_plan
from trip_quest.orchestrator import evaluation, hebrew
from trip_quest.orchestrator.routing import allowed_actions
from trip_quest.orchestrator.runner import run_workflow
from trip_quest.orchestrator.state import Track

S2 = load_scenario("s2")
EVERYONE = ["noa", "dana", "itai", "ran", "yael"]
RUN5_S4 = Path(__file__).resolve().parents[2] / "stage4-travel-agent" / "evidence" / "run5" / "s4"


def _s2_logistics(rooms_by_hotel: dict[str, list[tuple[str, list[str]]]]) -> LogisticsProposal:
    data = witness("s2", "ETH")
    data["lodging"] = [
        {
            "hotel_id": hotel_id,
            "check_in": S2_DATES[0],
            "check_out": S2_DATES[-1],
            "rooms": [{"room_type": room_type, "traveler_ids": who} for room_type, who in rooms],
        }
        for hotel_id, rooms in rooms_by_hotel.items()
    ]
    return LogisticsProposal.model_validate(data)


YAEL_ALONE = {
    "H-ETH-2": [("double", ["noa", "dana"]), ("double", ["itai", "ran"])],
    "H-ETH-1": [("single", ["yael"])],
}


def _empty_itinerary() -> ItineraryProposal:
    return ItineraryProposal.model_validate({"destination": "ETH", "days": [{"date": d, "items": []} for d in S2_DATES]})


def _capped_at_current_cost(scenario: dict, logistics: LogisticsProposal, keep_uncapped: str) -> dict:
    """A scenario copy where every traveler except one can pay nothing more than now."""

    report = validate_logistics(scenario, logistics, world=WORLD)
    tight = copy.deepcopy(scenario)
    tight["group_budget_ils"] = report.computed_budget.total
    for traveler in tight["travelers"]:
        if traveler["id"] != keep_uncapped:
            traveler["personal_budget_ils"] = report.computed_budget.per_traveler[traveler["id"]]
    return tight


def _profile(criteria: dict, total: int = 10000) -> dict:
    base = {name: 0 for name, _ in evaluation.CRITERIA}
    base.update(criteria)
    return {"criteria": base, "total_cost_ils": total, "distinct_activities": 0, "shared_items": 0}


# --------------------------------------------------------------------------
# Dominance and priorities
# --------------------------------------------------------------------------


def test_compare_separates_dominance_from_tradeoffs():
    good = _profile({"min_activities_per_traveler": 6, "total_participations": 30})
    fewer = _profile({"min_activities_per_traveler": 6, "total_participations": 28}, total=9000)
    assert evaluation.compare(fewer, good)["verdict"] == "worse"
    assert evaluation.compare(good, fewer)["verdict"] == "better"
    assert evaluation.compare(good, copy.deepcopy(good))["verdict"] == "equal"

    quiet = _profile({"min_activities_per_traveler": 5, "total_participations": 25})
    busy = _profile({"min_activities_per_traveler": 6, "total_participations": 30, "unmet_wishes": 1})
    result = evaluation.compare(busy, quiet)
    assert result["verdict"] == "tradeoff"
    assert result["better_on"] == ["min_activities_per_traveler", "total_participations"]
    assert result["worse_on"] == ["unmet_wishes"]


def test_cost_within_budget_never_makes_a_worse_plan_win():
    served = _profile({"total_participations": 30}, total=17000)
    cheaper = _profile({"total_participations": 29}, total=12000)
    assert evaluation.compare(cheaper, served)["verdict"] == "worse"
    assert evaluation.priority_key(served) < evaluation.priority_key(cheaper)
    same = _profile({"total_participations": 30}, total=12000)
    assert evaluation.priority_key(same) < evaluation.priority_key(served)


def test_personal_overrun_ranks_before_participation_volume():
    protected = _profile({"personal_overrun_ils": 0, "total_participations": 28})
    burdened = _profile({"personal_overrun_ils": 440, "total_participations": 35})
    assert evaluation.compare(burdened, protected)["verdict"] == "tradeoff"
    assert evaluation.priority_key(protected) < evaluation.priority_key(burdened)


def test_dominated_candidate_cannot_be_approved_and_last_round_only_reverts():
    track = Track(key="main", relax=(), traveler_ids=tuple(EVERYONE), destinations=("ETH",), round=2)
    track.itinerary = _empty_itinerary()
    track.plan_report = validate_plan(S2, _s2_logistics(YAEL_ALONE), track.itinerary, world=WORLD)
    track.best_verified = object()
    assert allowed_actions(track, max_rounds=3, strip_available=False, best_dominates=True) == [
        "revise_itinerary", "revise_logistics", "revert_to_verified",
    ]
    track.round = 3
    assert allowed_actions(track, max_rounds=3, strip_available=False, best_dominates=True) == ["revert_to_verified"]


def test_criterion_labels_match_the_frontend_messages():
    import re

    messages = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "i18n" / "messages.he.ts").read_text(encoding="utf-8")
    frontend = dict(re.findall(r'"x\.crit\.(\w+)": "([^"]+)"', messages))
    assert frontend == evaluation.CRITERION_HE
    note = hebrew.comparison_note(
        {"verdict": "tradeoff", "better_on": ["total_participations"], "worse_on": ["unmet_wishes", "group_overrun_ils"]}, 2
    )
    assert note == "בהשוואה למועמד מסבב 2: טוב יותר במדדים: סך ההשתתפויות; פחות טוב במדדים: רצונות שלא נענו, חריגה מתקציב הקבוצה"


# --------------------------------------------------------------------------
# Accommodation cohesion
# --------------------------------------------------------------------------


def test_avoidable_isolation_has_a_cheaper_engine_verified_alternative():
    logistics = _s2_logistics(YAEL_ALONE)
    itinerary = _empty_itinerary()
    report = validate_plan(S2, logistics, itinerary, world=WORLD)
    assert report.passed
    review_ = evaluation.accommodation_review(WORLD, S2, logistics, itinerary, report)
    (alone,) = review_["alone_in_hotel"]
    assert alone["traveler_id"] == "yael" and alone["classification"] == "avoidable"
    assert review_["avoidably_isolated"] == ["yael"]
    alternative = alone["best_alternative"]
    assert alternative["alone_travelers"] == [] and alternative["total_ils"] <= report.computed_budget.total
    rebuilt = logistics.model_copy(update={"lodging": LogisticsProposal.model_validate(
        logistics.model_dump() | {"lodging": alternative["lodging"]}).lodging})
    checked = validate_plan(S2, rebuilt, itinerary, world=WORLD)
    assert checked.passed and checked.computed_budget.total == alternative["total_ils"]
    profile = evaluation.candidate_profile(WORLD, S2, logistics, itinerary, report)
    assert profile["criteria"]["avoidably_isolated_travelers"] == 1


def test_single_room_in_the_groups_hotel_is_not_isolation():
    logistics = _s2_logistics({"H-ETH-2": [("double", ["noa", "dana"]), ("double", ["itai", "ran"]), ("single", ["yael"])]})
    report = validate_logistics(S2, logistics, world=WORLD)
    assert evaluation.alone_in_hotel(S2, logistics) == {}
    assert evaluation.accommodation_review(WORLD, S2, logistics, None, report)["alone_in_hotel"] == []


def test_necessary_split_when_no_valid_arrangement_keeps_the_traveler_company():
    rooms = {"H-ETH-1": [("single", ["dana"])], "H-ETH-3": [("double", ["noa", "itai"]), ("double", ["ran", "yael"])]}
    scenario = copy.deepcopy(S2)
    next(t for t in scenario["travelers"] if t["id"] == "dana")["max_steps"] = 0
    logistics = _s2_logistics(rooms)
    scenario = _capped_at_current_cost(scenario, logistics, keep_uncapped="dana")
    report = validate_logistics(scenario, logistics, world=WORLD)
    assert report.passed
    (alone,) = evaluation.accommodation_review(WORLD, scenario, logistics, None, report)["alone_in_hotel"]
    assert alone["traveler_id"] == "dana"
    assert alone["classification"] == "necessary" and alone["best_alternative"] is None
    text = hebrew.isolation_tradeoff(alone, scenario, report)
    assert text["traveler_id"] == "dana" and "אין סידור לינה" in text["reason"]


def test_quiet_wish_isolation_is_explained_as_a_wish_tradeoff_and_still_counts_under_the_cohesion_policy():
    rooms = {
        "H-ETH-1": [("single", ["noa"])],
        "H-ETH-2": [("double", ["dana", "yael"])],
        "H-ETH-3": [("double", ["itai", "ran"])],
    }
    logistics = _s2_logistics(rooms)
    scenario = _capped_at_current_cost(S2, logistics, keep_uncapped="noa")
    report = validate_logistics(scenario, logistics, world=WORLD)
    assert report.passed
    review_ = evaluation.accommodation_review(WORLD, scenario, logistics, None, report)
    noa = next(item for item in review_["alone_in_hotel"] if item["traveler_id"] == "noa")
    assert noa["classification"] == "wish_tradeoff"
    assert noa["best_alternative"]["quiet_wish_hotel_lost_for"] == ["noa"]
    assert "noa" in review_["avoidably_isolated"]


def test_cohesive_lodging_options_are_verified_and_nobody_is_alone():
    data = witness("s2", "ETH")
    transport = {
        "outbound": WORLD.transport[data["transport"][0]["transport_id"]],
        "return": WORLD.transport[data["transport"][1]["transport_id"]],
    }
    options = evaluation.lodging_options(WORLD, S2, "ETH", EVERYONE, (), transport, [])
    assert options and options[0]["label"] == "cheapest_package_with_nobody_alone_in_a_hotel"
    for option in options:
        logistics = LogisticsProposal.model_validate(data | {"lodging": option["package"]["lodging"]})
        report = validate_logistics(S2, logistics, world=WORLD)
        assert report.passed and report.computed_budget.total == option["logistics_total_ils"]
        assert evaluation.alone_in_hotel(S2, logistics) == {}


def test_logistics_revision_receives_cohesion_feedback_and_plan_discloses_isolation():
    fixed = _s2_logistics({"H-ETH-2": [("double", ["noa", "dana"]), ("double", ["itai", "ran"]), ("single", ["yael"])]})
    client = ScriptedClient(happy_script(
        LogisticsProposal=[_s2_logistics(YAEL_ALONE).model_dump(), fixed.model_dump()],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_logistics", logistics_fields=["lodging"]), decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)
    first_decision = [c for c in client.calls if c["title"] == "RevisionDecision"][0]["context"]
    assert first_decision["accommodation_review"]["avoidably_isolated"] == ["yael"]
    advocate = [c for c in client.calls if c["title"] == "TravelerReview"][0]["context"]
    assert advocate["fairness_facts"]["accommodation"]["avoidably_isolated"] == ["yael"]
    second = [c for c in client.calls if c["title"] == "LogisticsProposal"][1]["context"]
    cohesion = [item for item in second["revision_feedback"] if item["code"] == "ACCOMMODATION_COHESION"]
    assert cohesion and cohesion[0]["binding"] is False and cohesion[0]["traveler_ids"] == ["yael"]
    assert result["outcome"] == "feasible"
    assert not any("לבד" in t["issue"] for t in result["trip_plan"]["tradeoffs"])
    assert_official(result)

    kept = ScriptedClient(happy_script(LogisticsProposal=[_s2_logistics(YAEL_ALONE).model_dump()]))
    approved = run_workflow("s2", kept, world=WORLD)
    alone = [t for t in approved["trip_plan"]["tradeoffs"] if t["traveler_id"] == "yael" and "לבד" in t["issue"]]
    assert alone and "לא יותר מהתוכנית" in alone[0]["reason"]
    final = [d for d in approved["decisions"] if d["decision_type"] == "final_assembly"][0]
    assert "ACCOMMODATION_ALONE_YAEL" in final["tradeoff_codes"]["main"]
    assert_official(approved)


# --------------------------------------------------------------------------
# Personal versus group budget under a budget relaxation (historical s4 London)
# --------------------------------------------------------------------------


def _historical_run5_london():
    plan = json.loads((RUN5_S4 / "trip_plan_s4.json").read_text(encoding="utf-8"))
    alt = next(a for a in plan["alternatives"] if a["destination"] == "LON")
    scenario = load_scenario("s4")
    logistics = LogisticsProposal.model_validate({k: alt[k] for k in ("destination", "traveler_ids", "transport", "lodging", "documents")})
    itinerary = ItineraryProposal.model_validate({"destination": "LON", "days": alt["days"]})
    report = validate_plan(scenario, logistics, itinerary, world=WORLD, relax=alt["relaxes"])
    return scenario, logistics, itinerary, report, tuple(alt["relaxes"])


def test_personal_and_group_overruns_are_tracked_separately():
    scenario, logistics, itinerary, report, relax = _historical_run5_london()
    assert report.passed and relax == ("budget",)
    profile = evaluation.candidate_profile(WORLD, scenario, logistics, itinerary, report, relax)
    assert profile["criteria"]["personal_overrun_ils"] == 440
    assert profile["personal_overrun_by_traveler_ils"] == {"ran": 440}
    assert profile["criteria"]["group_overrun_ils"] == report.computed_budget.total - scenario["group_budget_ils"]


def test_personal_overrun_relief_offers_swaps_not_exclusion():
    scenario, logistics, itinerary, report, relax = _historical_run5_london()
    (ran,) = evaluation.personal_overrun_relief(WORLD, scenario, logistics, itinerary, report, relax)
    assert ran["traveler_id"] == "ran" and ran["excess_ils"] == 440
    assert ran["cost_ils"] == report.computed_budget.per_traveler["ran"]
    for item in ran["paid_participations"]:
        assert all(option["price_pp"] < item["price_pp"] for option in item["cheaper_same_day"])


def test_historical_london_isolation_is_costlier_with_verified_delta():
    scenario, logistics, itinerary, report, relax = _historical_run5_london()
    review_ = evaluation.accommodation_review(WORLD, scenario, logistics, itinerary, report, relax)
    (noa,) = review_["alone_in_hotel"]
    assert noa["traveler_id"] == "noa" and noa["classification"] == "costlier"
    alternative = noa["best_alternative"]
    assert alternative["quiet_wish_hotel_lost_for"] == []
    text = hebrew.isolation_tradeoff(noa, scenario, report)
    assert f"{alternative['total_ils']} ₪" in text["reason"]
    assert f"{alternative['total_ils'] - report.computed_budget.total} ₪ יותר" in text["reason"]


def test_relaxed_itinerary_context_keeps_personal_caps_visible():
    from trip_quest.orchestrator.contexts import itinerary_context

    scenario, logistics, *_ = _historical_run5_london()
    track = Track(key="LON:budget", relax=("budget",), traveler_ids=tuple(EVERYONE), destinations=("LON",))
    track.logistics = logistics
    context = itinerary_context(scenario, WORLD, track, {})
    soft = context["spend_limits"]["personal_caps_still_matter"]
    assert "ran" in soft["remaining_personal_budget_ils"]
    assert context["spend_limits"]["rule"].startswith("Budget is relaxed")


# --------------------------------------------------------------------------
# Regression protection inside the workflow
# --------------------------------------------------------------------------


def test_repeated_worse_revision_ends_with_the_earlier_verified_candidate():
    worse = inject(greedy_itinerary(), drop_traveler_on_second_day("ran"))
    client = ScriptedClient(happy_script(
        ItineraryProposal=[greedy_itinerary(), worse, worse],
        TravelerReview=[review(), review(), review()],
        RevisionDecision=[
            decision("revise_itinerary", itinerary_dates=S2_DATES),
            decision("revise_itinerary", itinerary_dates=S2_DATES),
        ],
    ))
    result = run_workflow("s2", client, world=WORLD)
    decided = [d for d in result["decisions"] if d["decision_type"] == "revision_decision"]
    assert "approve" not in decided[1]["allowed"]
    assert decided[2]["allowed"] == ["revert_to_verified"] and decided[2]["decided_by"] == "python_rule"
    assert max(d["round"] for d in decided) <= 3
    first = [c for c in client.calls if c["title"] == "ItineraryProposal"][0]["context"]
    assert result["trip_plan"]["days"] == greedy_itinerary()(first)["days"]
    approve = [e for e in result["trace"] if e["agent"] == "travel_agent" and e["action"] == "approve"][-1]
    assert approve["summary"].startswith("חוזר למועמד שאומת בסבב 1") and "בהשוואה למועמד מסבב 3" in approve["summary"]
    assert_official(result)


def test_participation_is_preserved_when_a_revision_drops_a_traveler():
    logistics = LogisticsProposal.model_validate(witness("s2", "ETH"))
    full = {d: [{"activity_id": "A-ETH-01", "start": "09:00", "end": "12:00", "traveler_ids": EVERYONE}] for d in S2_DATES[1:-1]}
    full[S2_DATES[2]] = [{"activity_id": "A-ETH-07", "start": "20:30", "end": "23:30", "traveler_ids": EVERYONE}]
    cut = copy.deepcopy(full)
    cut[S2_DATES[2]][0]["traveler_ids"] = ["noa", "dana", "itai", "yael"]
    profiles = []
    for days in (full, cut):
        itinerary = ItineraryProposal.model_validate({"destination": "ETH", "days": [{"date": d, "items": days.get(d, [])} for d in S2_DATES]})
        report = validate_plan(S2, logistics, itinerary, world=WORLD)
        profiles.append(evaluation.candidate_profile(WORLD, S2, logistics, itinerary, report))
    result = evaluation.compare(profiles[1], profiles[0])
    assert result["verdict"] == "worse" and "traveler_days_without_activity" in result["worse_on"]


def test_preference_tradeoff_is_left_to_the_orchestrator():
    from test_orchestrator import PRICEY_S2_LOGISTICS

    client = ScriptedClient(happy_script(
        LogisticsProposal=[PRICEY_S2_LOGISTICS, witness("s2", "ETH")],
        ItineraryProposal=[greedy_itinerary(per_day=4), greedy_itinerary(per_day=4)],
        TravelerReview=[review(), review(), review()],
        RevisionDecision=[
            decision("revise_logistics", logistics_fields=["lodging"]),
            decision("revise_itinerary", itinerary_dates=S2_DATES),
            decision("revert_to_verified"),
        ],
    ))
    result = run_workflow("s2", client, world=WORLD)
    last = [d for d in result["decisions"] if d["decision_type"] == "revision_decision"][-1]
    comparison = last["signals"]["comparison_with_verified_candidate"]
    assert comparison["verdict"] == "tradeoff" and "unmet_wishes" in comparison["worse_on"]
    assert set(last["allowed"]) == {"approve", "revert_to_verified"} and last["decided_by"] == "gemini"
    assert result["trip_plan"]["lodging"] == PRICEY_S2_LOGISTICS["lodging"]
    assert_official(result)
