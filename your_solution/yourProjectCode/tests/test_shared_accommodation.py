"""Shared accommodation first (team-building policy).

Real datasets and the real engine; scenario dictionaries are copied and
modified only to create the situations under test. Nothing here depends on a
recorded model answer or on a scenario ID.
"""

from __future__ import annotations

import copy

from orchestrator_mocks import ScriptedClient, decision, greedy_itinerary, review
from test_candidate_evaluation import EVERYONE, S2, _empty_itinerary, _profile, _s2_logistics, _historical_run5_london
from test_orchestrator import PRICEY_S2_LOGISTICS, WORLD, assert_official, happy_script, witness
from trip_quest.contracts import LogisticsProposal
from trip_quest.data_access import load_scenario
from trip_quest.engine import validate_logistics, validate_plan
from trip_quest.feasibility import screen_scenario
from trip_quest.orchestrator import evaluation, hebrew
from trip_quest.orchestrator.runner import run_workflow

ALL_IN_ETH_2 = {"H-ETH-2": [("double", ["noa", "dana"]), ("double", ["itai", "ran"]), ("single", ["yael"])]}
SPLIT_NOA_DANA_QUIET = {
    "H-ETH-1": [("double", ["noa", "dana"])],
    "H-ETH-3": [("double", ["itai", "ran"]), ("single", ["yael"])],
}
DANA_ALONE = {"H-ETH-1": [("single", ["dana"])], "H-ETH-3": [("double", ["noa", "itai"]), ("double", ["ran", "yael"])]}


def _scenario(dana_steps: int | None = None, group_budget: int | None = None, ran_cap: int | None = None) -> dict:
    scenario = copy.deepcopy(S2)
    for traveler in scenario["travelers"]:
        if traveler["id"] == "dana" and dana_steps is not None:
            traveler["max_steps"] = dana_steps
        if traveler["id"] == "ran" and ran_cap is not None:
            traveler["personal_budget_ils"] = ran_cap
    if group_budget is not None:
        scenario["group_budget_ils"] = group_budget
    return scenario


def _hotel(review_: dict, hotel_id: str) -> dict:
    return next(h for h in review_["hotels"] if h["hotel_id"] == hotel_id)


def _blocking_codes(entry: dict) -> set[str]:
    return {item["code"] for item in entry["blocked_by"]}


def test_shared_hotel_scan_is_engine_verified_and_explains_blocked_hotels():
    split = _s2_logistics(SPLIT_NOA_DANA_QUIET)
    shared = evaluation.shared_hotel_review(WORLD, S2, split)
    assert shared["available"]
    for entry in shared["hotels"]:
        if entry["feasible"]:
            rebuilt = LogisticsProposal.model_validate(split.model_dump() | {"lodging": entry["lodging"]})
            report = validate_logistics(S2, rebuilt, world=WORLD)
            assert report.passed and report.computed_budget.total == entry["logistics_total_ils"]
            assert evaluation.max_hotels_per_night(S2, rebuilt) == 1
            assert entry["delta_vs_current_logistics_ils"] == entry["logistics_total_ils"] - shared["current_logistics_total_ils"]
        else:
            assert entry["blocked_by"]


def test_valid_shared_hotel_is_preferred_over_a_cheaper_split():
    shared_logistics = _s2_logistics(ALL_IN_ETH_2)
    split_logistics = _s2_logistics(SPLIT_NOA_DANA_QUIET)
    itinerary = _empty_itinerary()
    profiles = {}
    for label, logistics in (("shared", shared_logistics), ("split", split_logistics)):
        report = validate_plan(S2, logistics, itinerary, world=WORLD)
        assert report.passed
        profiles[label] = evaluation.candidate_profile(WORLD, S2, logistics, itinerary, report)
    assert profiles["split"]["total_cost_ils"] < profiles["shared"]["total_cost_ils"]
    assert profiles["split"]["criteria"]["avoidable_hotel_split"] == 1
    assert profiles["shared"]["criteria"]["avoidable_hotel_split"] == 0
    assert evaluation.compare(profiles["split"], profiles["shared"])["verdict"] == "worse"
    assert evaluation.compare(profiles["shared"], profiles["split"])["verdict"] == "better"
    assert evaluation.priority_key(profiles["shared"]) < evaluation.priority_key(profiles["split"])


def test_cohesion_outranks_volume_and_wishes_but_not_activities_for_everyone():
    together = _profile({"min_activities_per_traveler": 5, "total_participations": 25, "unmet_wishes": 1})
    split = _profile({"avoidable_hotel_split": 1, "max_hotels_per_night": 2, "min_activities_per_traveler": 7,
                      "total_participations": 35}, total=9000)
    result = evaluation.compare(split, together)
    assert result["verdict"] == "worse" and result["decided_by"] == "shared_accommodation"
    assert evaluation.compare(together, split)["verdict"] == "better"
    note = hebrew.comparison_note(evaluation.compare(together, split), 2)
    assert note.endswith("לינה משותפת של כל הקבוצה קודמת למדדים האלה")

    empty_day = _profile({"traveler_days_without_activity": 1, "min_activities_per_traveler": 5})
    served_split = _profile({"avoidable_hotel_split": 1, "min_activities_per_traveler": 7})
    assert evaluation.compare(served_split, empty_day)["verdict"] == "tradeoff"
    capped = _profile({"personal_overrun_ils": 300})
    assert evaluation.compare(_profile({"avoidable_hotel_split": 1}), capped)["verdict"] == "tradeoff"


def test_cheaper_split_cannot_replace_a_verified_shared_candidate_in_the_workflow():
    shared = _s2_logistics(ALL_IN_ETH_2).model_dump()
    client = ScriptedClient(happy_script(
        LogisticsProposal=[shared, _s2_logistics(SPLIT_NOA_DANA_QUIET).model_dump()],
        ItineraryProposal=[greedy_itinerary(per_day=2), greedy_itinerary(per_day=2)],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_logistics", logistics_fields=["lodging"]), decision("revert_to_verified")],
    ))
    result = run_workflow("s2", client, world=WORLD)
    decided = [d for d in result["decisions"] if d["decision_type"] == "revision_decision"]
    second = decided[1]
    comparison = second["signals"]["comparison_with_verified_candidate"]
    assert second["signals"]["group_split_although_verified_shared_hotel_exists"] is True
    assert comparison["verdict"] == "worse" and "avoidable_hotel_split" in comparison["worse_on"]
    assert "approve" not in second["allowed"]
    assert result["trip_plan"]["lodging"] == shared["lodging"]
    assert not any(t["issue"].startswith("הקבוצה לא ישנה באותו מלון") for t in result["trip_plan"]["tradeoffs"])
    assert_official(result)


def test_split_candidate_sends_verified_shared_hotels_to_logistics():
    client = ScriptedClient(happy_script(
        LogisticsProposal=[witness("s2", "ETH"), _s2_logistics(ALL_IN_ETH_2).model_dump()],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_logistics", logistics_fields=["lodging"]), decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)
    first = [c for c in client.calls if c["title"] == "LogisticsProposal"][0]["context"]
    options = first["verified_shared_hotel_options"]["ETH"]
    assert options["available"] and "ACCOMMODATION POLICY" in " ".join(first["notes"])
    second = [c for c in client.calls if c["title"] == "LogisticsProposal"][1]["context"]
    feedback = [item for item in second["revision_feedback"] if item["code"] == "SHARED_HOTEL_AVAILABLE"]
    assert feedback and feedback[0]["binding"] is False
    assert {h["hotel_id"] for h in feedback[0]["feasible_shared_hotels"]} == {
        h["hotel_id"] for h in options["hotels"] if h["feasible"]
    }
    assert result["outcome"] == "feasible"
    assert evaluation.max_hotels_per_night(S2, LogisticsProposal.model_validate(
        {k: result["trip_plan"][k] for k in ("destination", "traveler_ids", "transport", "lodging", "documents")}
    )) == 1


def test_accessibility_is_never_sacrificed_for_a_shared_hotel():
    review_ = evaluation.shared_hotel_review(WORLD, S2, _s2_logistics(SPLIT_NOA_DANA_QUIET))
    steep = _hotel(review_, "H-ETH-3")
    assert not steep["feasible"] and _blocking_codes(steep) == {"STEPS"}
    assert steep["blocked_by"][0]["max_steps_by_traveler"] == {"dana": 10}
    strict = _scenario(dana_steps=0)
    review_ = evaluation.shared_hotel_review(WORLD, strict, _s2_logistics(SPLIT_NOA_DANA_QUIET))
    assert [h["hotel_id"] for h in review_["hotels"] if h["feasible"]] == ["H-ETH-1"]
    for entry in review_["hotels"]:
        for stay in entry.get("lodging", []):
            assert WORLD.hotels[stay["hotel_id"]]["steps"] <= 0


def test_personal_caps_stay_protected_even_when_the_group_budget_is_relaxed():
    capped = _scenario(ran_cap=1900)
    review_ = evaluation.shared_hotel_review(WORLD, capped, _s2_logistics(SPLIT_NOA_DANA_QUIET))
    quiet = _hotel(review_, "H-ETH-1")
    assert not quiet["feasible"] and {"code": "PERSONAL_CAP", "traveler_id": "ran", "min_logistics_cost_ils": 2040,
                                      "cap_ils": 1900} in quiet["blocked_by"]
    for entry in review_["hotels"]:
        if entry["feasible"]:
            assert entry["logistics_per_traveler_ils"]["ran"] <= 1900

    scenario, london, _, _, relax = _historical_run5_london()
    review_ = evaluation.shared_hotel_review(WORLD, scenario, london, relax)
    assert "PERSONAL_CAP" in _blocking_codes(_hotel(review_, "H-LON-1"))
    assert "STEPS" in _blocking_codes(_hotel(review_, "H-LON-2"))
    assert review_["cheapest_hotel_id"] == "H-LON-3"


def test_necessary_split_stays_valid_and_its_reason_is_disclosed():
    scenario = _scenario(dana_steps=3, group_budget=10000)
    logistics = _s2_logistics(SPLIT_NOA_DANA_QUIET)
    report = validate_plan(scenario, logistics, _empty_itinerary(), world=WORLD)
    assert report.passed and not [v for v in report.violations if v.blocking]
    review_ = evaluation.shared_hotel_review(WORLD, scenario, logistics)
    assert not review_["available"]
    assert _blocking_codes(_hotel(review_, "H-ETH-1")) == {"GROUP_BUDGET"}
    assert _blocking_codes(_hotel(review_, "H-ETH-2")) == {"STEPS"}
    profile = evaluation.candidate_profile(WORLD, scenario, logistics, _empty_itinerary(), report)
    assert profile["criteria"]["avoidable_hotel_split"] == 0 and profile["criteria"]["max_hotels_per_night"] == 2
    text = hebrew.shared_accommodation_tradeoff(review_, scenario, WORLD, "ETH")
    assert text["issue"].startswith("אין ב-") and text["decision"] == "הקבוצה מפוצלת כי לינה משותפת אינה אפשרית"
    assert "H-ETH-2: 4 מדרגות, יותר מהמקסימום של דנה (3)" in text["reason"]
    assert "מעל תקציב הקבוצה של 10000 ₪" in text["reason"]


def test_no_traveler_is_left_alone_when_a_verified_arrangement_avoids_it():
    scenario = _scenario(dana_steps=3, group_budget=10000)
    itinerary = _empty_itinerary()
    profiles = {}
    for label, rooms in (("alone", DANA_ALONE), ("paired", SPLIT_NOA_DANA_QUIET)):
        logistics = _s2_logistics(rooms)
        report = validate_plan(scenario, logistics, itinerary, world=WORLD)
        assert report.passed
        profiles[label] = evaluation.candidate_profile(WORLD, scenario, logistics, itinerary, report)
    assert profiles["alone"]["total_cost_ils"] < profiles["paired"]["total_cost_ils"]
    assert profiles["alone"]["alone_in_hotel"] == [{"traveler_id": "dana", "classification": "costlier"}]
    assert profiles["alone"]["criteria"]["avoidably_isolated_travelers"] == 1
    assert profiles["paired"]["criteria"]["avoidably_isolated_travelers"] == 0
    assert evaluation.compare(profiles["paired"], profiles["alone"])["verdict"] == "better"


def test_shared_accommodation_does_not_change_official_feasibility():
    expected = {"s1": "feasible", "s2": "feasible", "s3": "feasible", "s4": "infeasible"}
    for sid, verdict in expected.items():
        assert screen_scenario(load_scenario(sid), world=WORLD).verdict == verdict
    split = _s2_logistics(SPLIT_NOA_DANA_QUIET)
    assert evaluation.shared_hotel_review(WORLD, S2, split)["available"]
    report = validate_plan(S2, split, _empty_itinerary(), world=WORLD)
    assert report.passed
    assert not any("SHARED" in v.code or "SPLIT" in v.code for v in report.violations)


def test_shared_group_losing_the_quiet_hotel_records_the_wish_tradeoff():
    client = ScriptedClient(happy_script(LogisticsProposal=[_s2_logistics(ALL_IN_ETH_2).model_dump()]))
    result = run_workflow("s2", client, world=WORLD)
    quiet = [t for t in result["trip_plan"]["tradeoffs"] if t["traveler_id"] == "noa" and "שקט" in t["issue"]]
    assert quiet and "הקבוצה לנה יחד ב-H-ETH-2, ולינה משותפת במלון השקט H-ETH-1 הייתה עולה 2000 ₪ יותר בלוגיסטיקה" in quiet[0]["reason"]
    assert_official(result)


def test_pricey_shared_fixture_is_not_flagged_as_a_split():
    logistics = LogisticsProposal.model_validate(PRICEY_S2_LOGISTICS)
    assert evaluation.max_hotels_per_night(S2, logistics) == 1
    assert set(EVERYONE) == set(logistics.traveler_ids)
