"""Contract between the Hebrew templates in Python and their English versions in the frontend.

The frontend (`frontend/src/i18n/templates.ts`) translates a recorded Hebrew sentence only when it matches
a known template. The sample file below is produced by the real Python template functions, so a change to a
Hebrew template that the frontend does not know about fails here (run with `UPDATE_FRONTEND_FIXTURE=1` to
regenerate the file, then update `templates.ts` and run the frontend tests).
"""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

from test_budget_transparency import WORLD, _lodging, _synthetic
from test_orchestrator_quality import S2, _plan
from trip_quest.orchestrator.quality import exclusion_review
from trip_quest.data_access import load_scenario
from trip_quest.engine import validate_plan
from trip_quest.feasibility import screen_scenario
from trip_quest.orchestrator import hebrew
from trip_quest.contracts import Violation

FIXTURE = Path(__file__).resolve().parents[1] / "frontend" / "src" / "i18n" / "template_samples.json"


def _entry_samples(label: str, entry: dict[str, str]) -> list[dict[str, str]]:
    return [{"label": f"{label}.{field}", "hebrew": entry[field]} for field in ("issue", "decision", "reason")]


def _violation(code: str, traveler: str) -> Violation:
    return Violation(code=code, message="m", blocking=False, constraint="c", evidence="e", traveler_ids=[traveler])


def _isolation_samples() -> list[dict[str, str]]:
    from test_candidate_evaluation import (
        YAEL_ALONE,
        _capped_at_current_cost,
        _empty_itinerary,
        _s2_logistics,
        _historical_run5_london,
    )
    from trip_quest.engine import validate_logistics
    from trip_quest.orchestrator.evaluation import accommodation_review

    samples: list[dict[str, str]] = []
    s2 = load_scenario("s2")
    logistics, itinerary = _s2_logistics(YAEL_ALONE), _empty_itinerary()
    report = validate_plan(s2, logistics, itinerary, world=WORLD)
    (avoidable,) = accommodation_review(WORLD, s2, logistics, itinerary, report)["alone_in_hotel"]
    samples += _entry_samples("ALONE_AVOIDABLE", hebrew.isolation_tradeoff(avoidable, s2, report))

    rooms = {"H-ETH-1": [("single", ["noa"])], "H-ETH-2": [("double", ["dana", "yael"])], "H-ETH-3": [("double", ["itai", "ran"])]}
    logistics = _s2_logistics(rooms)
    tight = _capped_at_current_cost(s2, logistics, keep_uncapped="noa")
    report = validate_logistics(tight, logistics, world=WORLD)
    wish = next(e for e in accommodation_review(WORLD, tight, logistics, None, report)["alone_in_hotel"] if e["traveler_id"] == "noa")
    samples += _entry_samples("ALONE_WISH", hebrew.isolation_tradeoff(wish, tight, report))

    necessary = {**wish, "classification": "necessary", "best_alternative": None}
    samples += _entry_samples("ALONE_NECESSARY", hebrew.isolation_tradeoff(necessary, tight, report))

    s4, london, london_itinerary, london_report, relax = _historical_run5_london()
    (costlier,) = accommodation_review(WORLD, s4, london, london_itinerary, london_report, relax)["alone_in_hotel"]
    samples += _entry_samples("ALONE_COSTLIER", hebrew.isolation_tradeoff(costlier, s4, london_report))
    overrun = copy.deepcopy(costlier)
    overrun["best_alternative"].update(total_ils=london_report.computed_budget.total, personal_overrun_ils={"ran": 440, "yael": 60})
    samples += _entry_samples("ALONE_OVERRUN", hebrew.isolation_tradeoff(overrun, s4, london_report))
    return samples


def _shared_samples() -> list[dict[str, str]]:
    from test_candidate_evaluation import _s2_logistics, _historical_run5_london
    from test_shared_accommodation import ALL_IN_ETH_2, SPLIT_NOA_DANA_QUIET, _scenario
    from trip_quest.orchestrator.evaluation import shared_hotel_review

    samples: list[dict[str, str]] = []
    s2 = load_scenario("s2")
    split = _s2_logistics(SPLIT_NOA_DANA_QUIET)
    samples += _entry_samples("SHARED_AVAILABLE", hebrew.shared_accommodation_tradeoff(shared_hotel_review(WORLD, s2, split), s2, WORLD, "ETH"))
    tight = _scenario(dana_steps=3, group_budget=10000, ran_cap=1900)
    blocked = shared_hotel_review(WORLD, tight, split)
    samples += _entry_samples("SHARED_UNAVAILABLE", hebrew.shared_accommodation_tradeoff(blocked, tight, WORLD, "ETH"))
    synthetic = copy.deepcopy(blocked)
    synthetic["hotels"] = [
        {"hotel_id": "H-ETH-1", "blocked_by": [{"code": "BUDGET_AND_CAPS"}]},
        {"hotel_id": "H-ETH-2", "blocked_by": [{"code": "ENGINE", "violations": ["LODGING_NIGHT_COVERAGE"]}]},
        {"hotel_id": "H-ETH-3", "blocked_by": [{"code": "NO_ROOM_ARRANGEMENT"}]},
    ]
    samples += _entry_samples("SHARED_OTHER_BLOCKERS", hebrew.shared_accommodation_tradeoff(synthetic, tight, WORLD, "ETH"))

    together = _s2_logistics(ALL_IN_ETH_2)
    review = shared_hotel_review(WORLD, s2, together)
    wish = hebrew.wish_tradeoff(_violation("WISH_QUIET_UNMET", "noa"), s2, WORLD, together, {}, shared_review=review)
    samples += _entry_samples("QUIET_SHARED_COSTLIER", wish)
    free = copy.deepcopy(review)
    next(h for h in free["hotels"] if h["hotel_id"] == "H-ETH-1")["delta_vs_current_logistics_ils"] = 0
    wish = hebrew.wish_tradeoff(_violation("WISH_QUIET_UNMET", "noa"), s2, WORLD, together, {}, shared_review=free)
    samples += _entry_samples("QUIET_SHARED_FREE", wish)

    s4, london, *_rest, relax = _historical_run5_london()
    data = london.model_dump()
    cheapest = shared_hotel_review(WORLD, s4, london, relax)
    data["lodging"] = next(h for h in cheapest["hotels"] if h["hotel_id"] == cheapest["cheapest_hotel_id"])["lodging"]
    shared_london = type(london).model_validate(data)
    review = shared_hotel_review(WORLD, s4, shared_london, relax)
    wish = hebrew.wish_tradeoff(_violation("WISH_QUIET_UNMET", "noa"), s4, WORLD, shared_london, {}, shared_review=review)
    samples += _entry_samples("QUIET_SHARED_BLOCKED", wish)
    return samples


def build_samples() -> list[dict[str, str]]:
    samples: list[dict[str, str]] = []

    both, _, report, option = _synthetic(group_budget=5000, ran_cap=500)
    for code, entry in hebrew.budget_relaxation_tradeoffs(option, report, both, WORLD):
        samples += _entry_samples(code, entry)
    group_only, _, report, option = _synthetic(group_budget=5000, ran_cap=None)
    samples += _entry_samples("GROUP_ONLY", hebrew.budget_relaxation_tradeoffs(option, report, group_only, WORLD)[0][1])

    stays = [
        ("H-ETH-1", "2027-03-11", "2027-03-15", [("double", ["noa", "dana"])]),
        ("H-ETH-3", "2027-03-11", "2027-03-15", [("double", ["itai", "ran"]), ("single", ["yael"])]),
    ]
    scenario = load_scenario("s2")
    for label, notes in (("SPLIT_NO_NOTE", ""), ("SPLIT_WITH_NOTE", "Dana needs a hotel with at most 10 steps.")):
        samples += _entry_samples(label, hebrew.accommodation_split_tradeoff(_lodging(stays, notes), scenario, WORLD))

    logistics = _lodging(stays)
    options = {"2027-03-12": [{"activity_id": "A-ETH-04", "category": "nature", "allowed_travelers": ["noa"]}]}
    for code, who in (("WISH_QUIET_UNMET", "noa"), ("WISH_NATURE_UNMET", "noa"), ("WISH_NIGHTLIFE_UNMET", "itai")):
        wish = hebrew.wish_tradeoff(_violation(code, who), scenario, WORLD, logistics, options)
        if wish:
            samples += _entry_samples(code, wish)
    for code, who in (("WISH_NATURE_UNMET", "dana"), ("WISH_NIGHTLIFE_UNMET", "itai")):
        wish = hebrew.wish_tradeoff(_violation(code, who), scenario, WORLD, logistics, {})
        if wish:
            samples += _entry_samples(f"{code}_NO_OPTIONS", wish)

    others = ["noa", "itai", "ran", "yael"]
    plan_logistics, itinerary, plan_report = _plan({
        "2027-03-12": [{"activity_id": "A-ETH-03", "start": "09:00", "end": "11:00", "traveler_ids": others}],
        "2027-03-14": [{"activity_id": "A-ETH-04", "start": "17:00", "end": "19:00", "traveler_ids": ["noa", "dana", "itai", "yael"]}],
    })
    review = exclusion_review(WORLD, S2, plan_logistics, itinerary, plan_report)
    facts = {"activities": 1, "full_days_without_activity": ["2027-03-14"]}
    for traveler in ("dana", "ran"):
        misses = review["missed_shared_items"][traveler]
        samples += _entry_samples(f"PARTICIPATION_{traveler}", hebrew.participation_tradeoff(traveler, facts, misses, [], S2, review["shared_items"]))
    clause_cases = [
        {"reason": "diet", "activity_id": "A-ETH-02"},
        {"reason": "arrival", "activity_id": "A-ETH-02", "ready_at": "14:00"},
        {"reason": "departure", "activity_id": "A-ETH-02", "must_leave_at": "13:00"},
        {"reason": "personal_budget", "activity_id": "A-ETH-02", "personal_cost_ils": 4000, "personal_budget_ils": 3200},
        {"reason": "group_budget", "activity_id": "A-ETH-02", "plan_total_ils": 16000, "group_budget_ils": 17000},
    ]
    gaps = [{"date": "2027-03-13", "options": [{"activity_id": "A-ETH-01", "price_pp": 70}]}, {"date": "2027-03-14", "options": []}]
    for case in clause_cases:
        samples += _entry_samples(f"CLAUSE_{case['reason']}", hebrew.participation_tradeoff("ran", {"activities": 0, "full_days_without_activity": []}, [case], gaps, S2, 3))

    samples += _isolation_samples()
    samples += _shared_samples()

    for scenario_id in ("s1", "s2", "s3", "s4"):
        scenario_data = load_scenario(scenario_id)
        screening = screen_scenario(scenario_data, world=WORLD)
        for i, line in enumerate(hebrew.violated_constraints(screening, scenario_data, WORLD)):
            samples.append({"label": f"BLOCKER_{scenario_id}_{i}", "hebrew": line})

    unique: dict[str, dict[str, str]] = {}
    for sample in samples:
        unique.setdefault(sample["hebrew"], sample)
    return list(unique.values())


def test_frontend_template_samples_match_the_python_templates():
    samples = build_samples()
    assert len(samples) > 40
    rendered = json.dumps(samples, ensure_ascii=False, indent=2) + "\n"
    if os.environ.get("UPDATE_FRONTEND_FIXTURE") == "1":
        FIXTURE.write_text(rendered, encoding="utf-8", newline="\n")
    assert FIXTURE.read_text(encoding="utf-8") == rendered, "Hebrew templates changed; regenerate template_samples.json and update templates.ts"
