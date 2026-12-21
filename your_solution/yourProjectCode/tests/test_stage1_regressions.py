from trip_quest.contracts import ItineraryProposal
from trip_quest.data_access import load_scenario
from trip_quest.engine import assess_destination_eligibility, validate_plan
from tests.engine_fixtures import (
    load_baseline_alternative,
    proposals_from_baseline,
    s1_itinerary,
    s1_logistics,
)


def _blocking_codes(report) -> set[str]:
    return {item.code for item in report.violations if item.blocking}


def test_baseline_s2_alt1_saturday_closure_is_detected():
    alternative = load_baseline_alternative("s2", 0)
    logistics, itinerary = proposals_from_baseline(alternative)
    report = validate_plan(
        load_scenario("s2"),
        logistics,
        itinerary,
        relax=set(alternative.get("relaxes", [])),
    )
    saturday_items = [
        item
        for day in alternative["days"]
        if day["date"] == "2027-03-13"
        for item in day["items"]
        if item["activity_id"] == "A-ETH-06"
    ]
    assert saturday_items
    assert report.passed is False
    assert "ACTIVITY_CLOSED_DAY" in _blocking_codes(report)


def test_baseline_s2_alt2_dana_steps_are_detected():
    alternative = load_baseline_alternative("s2", 1)
    logistics, itinerary = proposals_from_baseline(alternative)
    report = validate_plan(
        load_scenario("s2"),
        logistics,
        itinerary,
        relax=set(alternative.get("relaxes", [])),
    )
    dana_on_tour = any(
        item["activity_id"] == "A-ATH-03" and "dana" in item["traveler_ids"]
        for day in alternative["days"]
        for item in day["items"]
    )
    assert dana_on_tour
    assert "ACTIVITY_STEPS" in _blocking_codes(report)


def test_baseline_return_day_cutoffs_are_detected():
    cases = (("s2", 0), ("s2", 1), ("s3", 0), ("s3", 1))
    for scenario_id, index in cases:
        alternative = load_baseline_alternative(scenario_id, index)
        logistics, itinerary = proposals_from_baseline(alternative)
        report = validate_plan(
            load_scenario(scenario_id),
            logistics,
            itinerary,
            relax=set(alternative.get("relaxes", [])),
        )
        assert report.passed is False
        assert {"ACTIVITY_HOURS", "DEPARTURE_WINDOW"} & _blocking_codes(report)


def test_engine_counts_both_transport_directions_unlike_baseline_totals():
    alternative = load_baseline_alternative("s2", 0)
    logistics, itinerary = proposals_from_baseline(alternative)
    report = validate_plan(
        load_scenario("s2"),
        logistics,
        itinerary,
        relax=set(alternative.get("relaxes", [])),
    )
    assert alternative["budget"]["by_category"]["transport"] == 1400
    assert report.computed_budget is not None
    assert report.computed_budget.by_category.transport == 2800
    assert report.computed_budget.total == 17155


def test_baseline_passport_reasoning_is_rejected_by_eligibility():
    for scenario_id in ("s2", "s3"):
        eligibility = {
            item.destination: item
            for item in assess_destination_eligibility(load_scenario(scenario_id))
        }
        assert eligibility["ETH"].eligible is True
        assert eligibility["LON"].eligible is True
        assert eligibility["ATH"].eligible is False


def test_baseline_lodging_miscalculation_is_replaced_by_room_night_cost():
    alternative = load_baseline_alternative("s2", 1)
    logistics, itinerary = proposals_from_baseline(alternative)
    report = validate_plan(
        load_scenario("s2"),
        logistics,
        itinerary,
        relax=set(alternative.get("relaxes", [])),
    )
    assert alternative["budget"]["by_category"]["lodging"] == 6720
    assert report.computed_budget is not None
    assert report.computed_budget.by_category.lodging == 4480
    assert report.computed_budget.by_category.local_transport == 500


def test_s2_personal_budget_is_independent_of_group_total():
    logistics = s1_logistics()
    payload = logistics.model_dump()
    payload["transport"][0]["date"] = "2027-03-11"
    payload["transport"][1] = {
        "transport_id": "T-ETH-R1",
        "date": "2027-03-15",
        "traveler_ids": payload["traveler_ids"],
    }
    payload["lodging"][0]["check_in"] = "2027-03-11"
    payload["lodging"][0]["check_out"] = "2027-03-15"
    itinerary_payload = {
        "destination": "ETH",
        "days": [
            {
                "date": "2027-03-11",
                "items": [
                    {
                        "activity_id": "A-ETH-02",
                        "start": "09:00",
                        "end": "14:00",
                        "traveler_ids": payload["traveler_ids"],
                    }
                ],
            },
            {
                "date": "2027-03-12",
                "items": [
                    {
                        "activity_id": "A-ETH-06",
                        "start": "12:00",
                        "end": "13:30",
                        "traveler_ids": payload["traveler_ids"],
                    },
                    {
                        "activity_id": "A-ETH-04",
                        "start": "17:00",
                        "end": "19:00",
                        "traveler_ids": payload["traveler_ids"],
                    },
                ],
            },
            {
                "date": "2027-03-13",
                "items": [
                    {
                        "activity_id": "A-ETH-01",
                        "start": "09:00",
                        "end": "12:00",
                        "traveler_ids": payload["traveler_ids"],
                    },
                    {
                        "activity_id": "A-ETH-07",
                        "start": "20:30",
                        "end": "23:30",
                        "traveler_ids": payload["traveler_ids"],
                    },
                ],
            },
            {
                "date": "2027-03-14",
                "items": [
                    {
                        "activity_id": "A-ETH-08",
                        "start": "10:00",
                        "end": "12:00",
                        "traveler_ids": payload["traveler_ids"],
                    },
                    {
                        "activity_id": "A-ETH-06",
                        "start": "18:00",
                        "end": "19:30",
                        "traveler_ids": payload["traveler_ids"],
                    },
                ],
            },
            {"date": "2027-03-15", "items": []},
        ],
    }
    from trip_quest.contracts import LogisticsProposal

    report = validate_plan(
        load_scenario("s2"),
        LogisticsProposal.model_validate(payload),
        ItineraryProposal.model_validate(itinerary_payload),
    )
    assert report.computed_budget is not None
    assert report.computed_budget.total <= 17500
    assert report.computed_budget.per_traveler["ran"] > 3200
    assert "PERSONAL_BUDGET" in _blocking_codes(report)
    assert "GROUP_BUDGET" not in _blocking_codes(report)
