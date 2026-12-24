"""Regression tests for round compliance, participation quality, logistics
strategy, and field-associated tradeoffs (offline, real data and engine)."""

from __future__ import annotations

import copy
from types import SimpleNamespace

from orchestrator_mocks import ScriptedClient, decision, greedy_itinerary, review
from test_orchestrator import (
    PRICEY_S2_LOGISTICS,
    S2_DATES,
    WORLD,
    assert_official,
    drop_traveler_on_second_day,
    happy_script,
    inject,
    witness,
)
from trip_quest.contracts import ItineraryProposal, LogisticsProposal, Violation
from trip_quest.data_access import load_scenario
from trip_quest.engine import validate_logistics, validate_plan
from trip_quest.feasibility import reference_packages
from trip_quest.orchestrator import hebrew
from trip_quest.orchestrator.quality import exclusion_review, quality_summary, schedulable_options
from trip_quest.orchestrator.routing import allowed_actions
from trip_quest.orchestrator.runner import run_workflow
from trip_quest.orchestrator.state import Track, VerifiedCandidate

S2 = load_scenario("s2")
EVERYONE = ["noa", "dana", "itai", "ran", "yael"]


def _violation(code: str, traveler: str | None = None) -> Violation:
    return Violation(
        code=code, message="m", blocking=True, constraint="c", evidence="e",
        traveler_ids=[traveler] if traveler else [],
    )


def _failed_track(round_number: int, codes: list[str], *, best: bool = False, history: int = 1) -> Track:
    track = Track(key="main", relax=(), traveler_ids=tuple(EVERYONE), destinations=("ETH",), round=round_number)
    track.itinerary = ItineraryProposal.model_validate({"destination": "ETH", "days": [{"date": S2_DATES[0], "items": []}]})
    track.plan_report = SimpleNamespace(passed=False, violations=[_violation(code, "ran") for code in codes])
    signature = tuple((code, ("ran",), (), ()) for code in codes)
    track.blocking_signatures = [signature] * history
    track.itinerary_fingerprints = [str(index) for index in range(history)]
    if best:
        track.best_verified = SimpleNamespace(round=1)
    return track


# --------------------------------------------------------------------------
# Round compliance and routing
# --------------------------------------------------------------------------


def test_last_round_never_offers_a_correction():
    for best in (False, True):
        track = _failed_track(3, ["PERSONAL_BUDGET"], best=best)
        allowed = allowed_actions(track, max_rounds=3, strip_available=True, cheaper_logistics=True)
        assert allowed == (["revert_to_verified"] if best else ["escalate"])


def test_strip_is_offered_only_while_rounds_remain():
    track = _failed_track(2, ["ACTIVITY_HOURS"])
    assert "strip_flagged_items" in allowed_actions(track, max_rounds=3, strip_available=True)


def test_repeated_budget_failure_reopens_logistics_when_cheaper_package_exists():
    track = _failed_track(2, ["PERSONAL_BUDGET"], history=2)
    reopened = allowed_actions(track, max_rounds=3, strip_available=False, cheaper_logistics=True)
    assert reopened == ["revise_logistics"]
    kept = allowed_actions(track, max_rounds=3, strip_available=False, cheaper_logistics=False)
    assert kept == ["revise_itinerary", "revise_logistics"]


def test_first_budget_failure_keeps_both_owners_available():
    track = _failed_track(1, ["GROUP_BUDGET"])
    allowed = allowed_actions(track, max_rounds=3, strip_available=False, cheaper_logistics=True)
    assert {"revise_itinerary", "revise_logistics"} <= set(allowed)


def test_passing_candidate_can_revert_only_when_earlier_one_ranks_higher():
    track = _failed_track(3, [])
    track.plan_report = SimpleNamespace(passed=True, violations=[])
    track.best_verified = SimpleNamespace(round=1)
    assert allowed_actions(track, max_rounds=3, strip_available=False, best_is_better=True) == [
        "approve", "revert_to_verified",
    ]
    assert allowed_actions(track, max_rounds=3, strip_available=False, best_is_better=False) == ["approve"]


# --------------------------------------------------------------------------
# Logistics strategy
# --------------------------------------------------------------------------


def test_reference_packages_are_verified_and_include_quiet_wish_variant():
    packages = reference_packages(S2, "ETH", traveler_ids=EVERYONE, world=WORLD)
    labels = [item["label"] for item in packages]
    assert labels[0] == "cheapest_valid_package"
    assert any("quiet" in label for label in labels)
    for item in packages:
        logistics = LogisticsProposal.model_validate(item["package"])
        report = validate_logistics(S2, logistics, world=WORLD)
        assert report.passed and report.computed_budget.total == item["logistics_total_ils"]
        assert item["left_for_activities_group_ils"] == S2["group_budget_ils"] - item["logistics_total_ils"]
        assert item["left_for_activities_personal_ils"]["ran"] == 3200 - item["logistics_per_traveler_ils"]["ran"]
    quiet = next(item for item in packages if "quiet" in item["label"])
    noa_hotels = {
        stay["hotel_id"] for stay in quiet["package"]["lodging"]
        for room in stay["rooms"] if "noa" in room["traveler_ids"]
    }
    assert all(WORLD.hotels[hotel]["quiet"] for hotel in noa_hotels)


def test_logistics_context_shows_reference_packages_and_lodging_shares():
    client = ScriptedClient(happy_script())
    run_workflow("s2", client, world=WORLD)
    context = [c for c in client.calls if c["title"] == "LogisticsProposal"][0]["context"]
    assert context["verified_reference_packages"]["ETH"]
    table = {row["hotel_id"]: row for row in context["lodging_cost_per_traveler_full_stay_ils"]["ETH"]}
    hotel = WORLD.hotels["H-ETH-1"]["room_price_per_night"]
    assert table["H-ETH-1"]["single_room_one_traveler"] == hotel["single"] * 4
    assert table["H-ETH-1"]["double_room_each_of_two"] == hotel["double"] * 4 / 2
    assert "reference_packages" not in str(context["verified_package_bounds"])


def test_logistics_revision_for_budget_carries_cost_comparison():
    client = ScriptedClient(happy_script(
        LogisticsProposal=[PRICEY_S2_LOGISTICS, witness("s2", "ETH")],
        ItineraryProposal=[greedy_itinerary(per_day=4), greedy_itinerary(per_day=4)],
        TravelerReview=[review(), review(), review()],
        RevisionDecision=[
            decision("revise_logistics", logistics_fields=["lodging"]),
            decision("revise_itinerary", itinerary_dates=S2_DATES),
            decision("approve"),
        ],
    ))
    result = run_workflow("s2", client, world=WORLD)
    second = [c for c in client.calls if c["title"] == "LogisticsProposal"][1]["context"]
    cost = [item for item in second["revision_feedback"] if item["code"] == "LOGISTICS_COST_SHARE"]
    assert cost and cost[0]["current_logistics_total_ils"] > cost[0]["cheapest_valid_logistics_total_ils"]
    # Cheaper lodging that loses Noa's quiet hotel and spends none of the saving is dominated:
    # it may be revised or replaced, not approved.
    decided = [d for d in result["decisions"] if d["decision_type"] == "revision_decision"]
    assert decided[1]["signals"]["comparison_with_verified_candidate"]["verdict"] == "worse"
    assert "approve" not in decided[1]["allowed"]
    assert result["outcome"] == "feasible"
    assert_official(result)


# --------------------------------------------------------------------------
# Participation quality
# --------------------------------------------------------------------------


def _plan(items_by_date: dict[str, list[dict]]):
    logistics = LogisticsProposal.model_validate(witness("s2", "ETH"))
    itinerary = ItineraryProposal.model_validate(
        {"destination": "ETH", "days": [{"date": date, "items": items_by_date.get(date, [])} for date in S2_DATES]}
    )
    report = validate_plan(S2, logistics, itinerary, world=WORLD)
    assert report.passed, [v.code for v in report.violations if v.blocking]
    return logistics, itinerary, report


def test_exclusion_reasons_come_from_data_fields():
    others = ["noa", "itai", "ran", "yael"]
    logistics, itinerary, report = _plan({
        "2027-03-12": [{"activity_id": "A-ETH-03", "start": "09:00", "end": "11:00", "traveler_ids": others}],
        "2027-03-14": [{"activity_id": "A-ETH-04", "start": "17:00", "end": "19:00", "traveler_ids": ["noa", "dana", "itai", "yael"]}],
    })
    review_ = exclusion_review(WORLD, S2, logistics, itinerary, report)
    dana = review_["missed_shared_items"]["dana"]
    assert dana == [{"date": "2027-03-12", "activity_id": "A-ETH-03", "category": "culture", "price_pp": 95,
                     "joined_by": 4, "reason": "steps", "steps": 40, "max_steps": 10}]
    assert review_["missed_shared_items"]["ran"][0]["reason"] == "avoidable"

    facts = {"activities": 1, "full_days_without_activity": ["2027-03-14"]}
    text = hebrew.participation_tradeoff("dana", facts, dana, [], S2, review_["shared_items"])
    assert "A-ETH-03 (40 מדרגות)" in text["reason"] and "10 מדרגות" in text["reason"]


def test_personal_budget_reason_uses_that_travelers_cost_and_cap():
    logistics, itinerary, report = _plan({})
    miss = {"date": "2027-03-12", "activity_id": "A-ETH-02", "reason": "personal_budget",
            "personal_cost_ils": report.computed_budget.per_traveler["ran"], "personal_budget_ils": 3200}
    text = hebrew.participation_tradeoff("ran", {"activities": 0, "full_days_without_activity": []}, [miss], [], S2, 1)
    assert f"{report.computed_budget.per_traveler['ran']} ₪ מתוך תקרה של 3200 ₪" in text["reason"]
    assert "רן" in text["reason"] and "A-ETH-02" in text["reason"]


def test_quality_key_prefers_fewer_gaps_then_more_participation():
    full = {date: [{"activity_id": "A-ETH-01", "start": "09:00", "end": "12:00", "traveler_ids": EVERYONE}]
            for date in S2_DATES[1:-1]}
    full["2027-03-13"] = [{"activity_id": "A-ETH-07", "start": "20:30", "end": "23:30", "traveler_ids": EVERYONE}]
    gap = copy.deepcopy(full)
    gap["2027-03-13"][0]["traveler_ids"] = ["noa", "dana", "itai", "yael"]
    good = quality_summary(WORLD, S2, *_plan(full))
    worse = quality_summary(WORLD, S2, *_plan(gap))
    assert good["key"] < worse["key"]
    assert worse["traveler_days_without_activity"] == 1


def test_meal_repetition_is_not_reported_as_a_tradeoff():
    meals = {date: [{"activity_id": "A-ETH-06", "start": "18:00", "end": "19:30", "traveler_ids": EVERYONE}]
             for date in ("2027-03-11", "2027-03-12", "2027-03-14")}
    meals["2027-03-12"][0].update(start="13:00", end="14:30")
    meals["2027-03-13"] = [{"activity_id": "A-ETH-07", "start": "20:30", "end": "23:30", "traveler_ids": EVERYONE}]
    client = ScriptedClient(happy_script(ItineraryProposal=[lambda ctx: {"destination": "ETH", "days": [
        {"date": date, "items": meals.get(date, [])} for date in S2_DATES], "participation_notes": []}]))
    result = run_workflow("s2", client, world=WORLD)
    assert result["outcome"] == "feasible"
    assert not any("A-ETH-06" in t["issue"] or "פעמים" in t["issue"] for t in result["trip_plan"]["tradeoffs"])
    assert_official(result)


def test_worse_later_candidate_lets_orchestrator_revert_to_better_one():
    client = ScriptedClient(happy_script(
        ItineraryProposal=[greedy_itinerary(), inject(greedy_itinerary(), drop_traveler_on_second_day("ran"))],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_itinerary", itinerary_dates=S2_DATES), decision("revert_to_verified")],
    ))
    result = run_workflow("s2", client, world=WORLD)
    second = [d for d in result["decisions"] if d["decision_type"] == "revision_decision"][1]
    assert "revert_to_verified" in second["allowed"] and second["signals"]["best_verified_ranks_higher"]
    first_itinerary = [c for c in client.calls if c["title"] == "ItineraryProposal"][0]
    expected = greedy_itinerary()(first_itinerary["context"])["days"]
    assert result["trip_plan"]["days"] == expected
    assert result["outcome"] == "feasible"
    assert_official(result)


def test_itinerary_revision_includes_non_binding_participation_feedback():
    client = ScriptedClient(happy_script(
        ItineraryProposal=[inject(greedy_itinerary(), drop_traveler_on_second_day("ran")), greedy_itinerary()],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_itinerary", itinerary_dates=[S2_DATES[1]]), decision("approve")],
    ))
    run_workflow("s2", client, world=WORLD)
    feedback = [c for c in client.calls if c["title"] == "ItineraryProposal"][1]["context"]["revision_feedback"]
    gap = [item for item in feedback if item["code"] == "DAY_WITHOUT_ACTIVITY"]
    assert gap and gap[0]["traveler_ids"] == ["ran"] and gap[0]["binding"] is False and gap[0]["options"]
    context = [c for c in client.calls if c["title"] == "ItineraryProposal"][0]["context"]
    assert "personal_spend_guide_per_trip_day_ils" in context["participation_guidance"]


# --------------------------------------------------------------------------
# Revision feedback quality
# --------------------------------------------------------------------------


def _overlap_case():
    from trip_quest.orchestrator.contexts import revision_feedback

    logistics = LogisticsProposal.model_validate(witness("s2", "ETH"))
    options = schedulable_options(WORLD, S2, logistics)
    day = "2027-03-12"
    itinerary = ItineraryProposal.model_validate(
        {
            "destination": "ETH",
            "days": [
                {
                    "date": day,
                    "items": [
                        {"activity_id": "A-ETH-02", "start": "08:00", "end": "13:00", "traveler_ids": EVERYONE},
                        {"activity_id": "A-ETH-08", "start": "11:00", "end": "13:00", "traveler_ids": EVERYONE},
                    ],
                }
            ],
        }
    )
    report = SimpleNamespace(
        passed=False,
        computed_budget=None,
        violations=[
            Violation(
                code="ACTIVITY_OVERLAP", message="overlap", blocking=True, constraint="c",
                evidence=f"{traveler} overlaps A-ETH-02 and A-ETH-08 on {day}.",
                traveler_ids=[traveler], item_ids=["A-ETH-02", "A-ETH-08"],
            )
            for traveler in EVERYONE
        ],
    )
    return revision_feedback(S2, report, itinerary, options, WORLD), options, day


def test_schedule_feedback_is_one_entry_per_problem_with_all_travelers():
    feedback, _, day = _overlap_case()
    assert len(feedback) == 1
    assert feedback[0]["traveler_ids"] == sorted(EVERYONE)
    assert feedback[0]["dates"] == [day]


def test_overlap_feedback_lists_only_starts_that_really_avoid_the_other_item():
    feedback, options, day = _overlap_case()
    by_item = {entry["activity_id"]: entry for entry in feedback[0]["conflict_free_starts"]}
    option = {item["activity_id"]: item for item in options[day]}
    for activity_id, entry in by_item.items():
        duration = option[activity_id]["duration_min"]
        other = "A-ETH-08" if activity_id == "A-ETH-02" else "A-ETH-02"
        other_start, other_end = {"A-ETH-02": (480, 780), "A-ETH-08": (660, 780)}[other]
        for clock in entry["free_starts"]:
            hours, minutes = map(int, clock.split(":"))
            start = hours * 60 + minutes
            assert start + duration <= other_start or other_end <= start
            assert option[activity_id]["earliest_start"] <= clock <= option[activity_id]["latest_start"]
        if not entry["free_starts"]:
            assert entry["note"]


def test_unscheduled_wish_reason_ties_price_and_remaining_budget_to_the_right_activity():
    allowed = ["A-ETH-07", "A-ETH-10"]
    cheapest = min(allowed, key=lambda item: WORLD.activities[item]["price_pp"])
    price = WORLD.activities[cheapest]["price_pp"]
    total = S2["group_budget_ils"] - (price - 1)
    report = SimpleNamespace(computed_budget=SimpleNamespace(total=total, per_traveler={t: 100 for t in EVERYONE}))
    text = hebrew._unscheduled_wish_reason(WORLD, S2, "itai", allowed, report, (), "איתי")
    assert f"{cheapest} (הזולה מביניהן) עולה {price} ₪" in text
    assert f"רק {price - 1} ₪" in text
    assert "שלושת הסבבים" not in text
    relaxed = hebrew._unscheduled_wish_reason(WORLD, S2, "itai", allowed, report, ("budget",), "איתי")
    assert "₪" not in relaxed
    roomy = SimpleNamespace(computed_budget=SimpleNamespace(total=1000, per_traveler={t: 100 for t in EVERYONE}))
    assert "בחירת תכנון" in hebrew._unscheduled_wish_reason(WORLD, S2, "itai", allowed, roomy, (), "איתי")
