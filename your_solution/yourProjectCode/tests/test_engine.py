from copy import deepcopy

import pytest

from trip_quest.contracts import ItineraryProposal, LogisticsProposal
from trip_quest.data_access import (
    filter_activities,
    filter_hotels,
    filter_transport,
    get_activity,
    get_hotel,
    get_transport,
    load_scenario,
    load_world,
    weekday_code,
)
from trip_quest.engine import (
    assess_destination_eligibility,
    assess_feasibility,
    validate_logistics,
    validate_plan,
)
from tests.engine_fixtures import ALL_TRAVELERS, s1_itinerary, s1_logistics


def _codes(report) -> set[str]:
    return {item.code for item in report.violations if item.blocking}


def test_data_access_indexes_and_filters_supplied_records():
    world = load_world()
    assert get_transport(world, "T-ETH-F1")["price_pp"] == 280
    assert get_hotel(world, "H-ATH-2")["quiet"] is False
    assert get_activity(world, "A-ETH-06")["days"] == ["sun", "mon", "tue", "wed", "thu", "fri"]
    assert get_activity(world, "A-ATH-77") is None
    assert {item["id"] for item in filter_transport(world, city="ETH", direction="return")} >= {
        "T-ETH-R1",
        "T-ETH-R2",
        "T-ETH-B2",
    }
    assert all(hotel["city"] == "LON" for hotel in filter_hotels(world, city="LON"))
    assert all(item["category"] == "nightlife" for item in filter_activities(world, category="nightlife"))
    assert weekday_code("2027-03-13") == "sat"


def test_s2_and_s3_passport_eligibility_is_destination_specific():
    for scenario_id, end_date in (("s2", "2027-03-15"), ("s3", "2027-03-25")):
        eligibility = {
            item.destination: item
            for item in assess_destination_eligibility(load_scenario(scenario_id))
        }
        assert eligibility["ETH"].eligible is True
        assert eligibility["LON"].eligible is True
        assert eligibility["ATH"].eligible is False
        assert any("yael passport" in reason for reason in eligibility["ATH"].reasons)
        assert end_date in eligibility["ATH"].reasons[0]


def test_s4_abroad_only_blocks_eilat_but_london_stays_eligible():
    eligibility = {
        item.destination: item
        for item in assess_destination_eligibility(load_scenario("s4"))
    }
    assert eligibility["ETH"].eligible is False
    assert any("abroad_only" in reason for reason in eligibility["ETH"].reasons)
    assert eligibility["ATH"].eligible is False
    assert eligibility["LON"].eligible is True


def test_valid_s1_plan_passes_and_computes_round_trip_costs():
    scenario = load_scenario("s1")
    logistics = s1_logistics()
    itinerary = s1_itinerary()
    logistics_report = validate_logistics(scenario, logistics)
    plan_report = validate_plan(scenario, logistics, itinerary)

    assert logistics_report.passed is True
    assert plan_report.passed is True
    assert plan_report.computed_budget is not None
    assert plan_report.computed_budget.by_category.transport == 5 * (280 + 280)
    assert plan_report.computed_budget.by_category.lodging == (900 + 900 + 600) * 4
    assert plan_report.computed_budget.total == sum(
        plan_report.computed_budget.by_category.model_dump().values()
    )
    assert sum(plan_report.computed_budget.per_traveler.values()) == plan_report.computed_budget.total
    assert plan_report.arrival_ready_time == "08:55"
    assert plan_report.latest_leave_time == "16:00"


def test_unknown_ids_and_missing_return_ticket_fail_logistics():
    scenario = load_scenario("s1")
    payload = s1_logistics().model_dump()
    payload["transport"] = [
        {
            "transport_id": "T-ETH-F1",
            "date": "2027-03-07",
            "traveler_ids": ALL_TRAVELERS,
        },
        {
            "transport_id": "T-ETH-R9",
            "date": "2027-03-11",
            "traveler_ids": ALL_TRAVELERS,
        },
    ]
    report = validate_logistics(scenario, LogisticsProposal.model_validate(payload))
    assert report.passed is False
    assert "TRANSPORT_UNKNOWN" in _codes(report)
    assert "TRANSPORT_TICKET_COUNT" in _codes(report)
    assert report.computed_budget is None


def test_hotel_steps_and_room_capacity_are_checked():
    scenario = load_scenario("s1")
    payload = s1_logistics().model_dump()
    payload["lodging"][0]["hotel_id"] = "H-ETH-3"
    payload["lodging"][0]["rooms"] = [
        {"room_type": "double", "traveler_ids": ["noa", "dana", "yael"]},
        {"room_type": "single", "traveler_ids": ["itai"]},
        {"room_type": "single", "traveler_ids": ["ran"]},
    ]
    report = validate_logistics(scenario, LogisticsProposal.model_validate(payload))
    assert report.passed is False
    assert "HOTEL_STEPS" in _codes(report)
    assert "ROOM_CAPACITY" in _codes(report)


def test_london_requires_eta_documents():
    scenario = load_scenario("s1")
    payload = s1_logistics().model_dump()
    payload["destination"] = "LON"
    payload["transport"] = [
        {
            "transport_id": "T-LON-F1",
            "date": "2027-03-07",
            "traveler_ids": ALL_TRAVELERS,
        },
        {
            "transport_id": "T-LON-R2",
            "date": "2027-03-11",
            "traveler_ids": ALL_TRAVELERS,
        },
    ]
    payload["lodging"][0]["hotel_id"] = "H-LON-1"
    payload["documents"] = []
    report = validate_logistics(scenario, LogisticsProposal.model_validate(payload))
    assert "DOCUMENT_MISSING" in _codes(report)


def test_friday_hours_override_and_duration_boundary():
    scenario = load_scenario("s2")
    logistics_payload = s1_logistics().model_dump()
    logistics_payload["transport"][0]["date"] = "2027-03-11"
    logistics_payload["transport"][1]["date"] = "2027-03-15"
    logistics_payload["lodging"][0]["check_in"] = "2027-03-11"
    logistics_payload["lodging"][0]["check_out"] = "2027-03-15"
    logistics = LogisticsProposal.model_validate(logistics_payload)

    itinerary_payload = s1_itinerary().model_dump()
    for day, date in zip(
        itinerary_payload["days"],
        ["2027-03-11", "2027-03-12", "2027-03-13", "2027-03-14", "2027-03-15"],
    ):
        day["date"] = date
    itinerary_payload["days"][1]["items"] = [
        {
            "activity_id": "A-ETH-06",
            "start": "14:00",
            "end": "15:30",
            "traveler_ids": ALL_TRAVELERS,
        }
    ]
    itinerary_payload["days"][2]["items"] = []
    hours_report = validate_plan(
        scenario, logistics, ItineraryProposal.model_validate(itinerary_payload)
    )
    assert "ACTIVITY_HOURS" in _codes(hours_report)

    itinerary_payload["days"][1]["items"] = [
        {
            "activity_id": "A-ETH-06",
            "start": "12:30",
            "end": "13:30",
            "traveler_ids": ALL_TRAVELERS,
        }
    ]
    duration_report = validate_plan(
        scenario, logistics, ItineraryProposal.model_validate(itinerary_payload)
    )
    assert "ACTIVITY_DURATION" in _codes(duration_report)


def test_arrival_boundary_overlap_and_vegetarian_rules():
    scenario = load_scenario("s1")
    logistics = s1_logistics()

    payload = s1_itinerary().model_dump()
    payload["days"][0]["items"][0]["start"] = "08:55"
    payload["days"][0]["items"][0]["end"] = "11:55"
    assert validate_plan(
        scenario, logistics, ItineraryProposal.model_validate(payload)
    ).passed is True

    payload["days"][0]["items"][0]["start"] = "08:50"
    payload["days"][0]["items"][0]["end"] = "11:50"
    early = validate_plan(scenario, logistics, ItineraryProposal.model_validate(payload))
    assert "ARRIVAL_WINDOW" in _codes(early)

    payload = s1_itinerary().model_dump()
    payload["days"][1]["items"].append(
        {
            "activity_id": "A-ETH-08",
            "start": "13:00",
            "end": "15:00",
            "traveler_ids": ["noa"],
        }
    )
    overlap = validate_plan(scenario, logistics, ItineraryProposal.model_validate(payload))
    assert "ACTIVITY_OVERLAP" in _codes(overlap)

    payload = s1_itinerary().model_dump()
    payload["days"][1]["items"][0] = {
        "activity_id": "A-ETH-05",
        "start": "12:30",
        "end": "14:00",
        "traveler_ids": ALL_TRAVELERS,
    }
    diet = validate_plan(scenario, logistics, ItineraryProposal.model_validate(payload))
    assert "DIETARY_VEGETARIAN" in _codes(diet)


def test_group_and_personal_budgets_are_checked_separately():
    scenario = load_scenario("s2")
    payload = s1_logistics().model_dump()
    payload["transport"][0]["date"] = "2027-03-11"
    payload["transport"][1]["date"] = "2027-03-15"
    payload["lodging"][0]["check_in"] = "2027-03-11"
    payload["lodging"][0]["check_out"] = "2027-03-15"
    logistics = LogisticsProposal.model_validate(payload)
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
                        "traveler_ids": ALL_TRAVELERS,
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
                        "traveler_ids": ALL_TRAVELERS,
                    },
                    {
                        "activity_id": "A-ETH-04",
                        "start": "17:00",
                        "end": "19:00",
                        "traveler_ids": ALL_TRAVELERS,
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
                        "traveler_ids": ALL_TRAVELERS,
                    },
                    {
                        "activity_id": "A-ETH-07",
                        "start": "20:30",
                        "end": "23:30",
                        "traveler_ids": ALL_TRAVELERS,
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
                        "traveler_ids": ALL_TRAVELERS,
                    },
                    {
                        "activity_id": "A-ETH-06",
                        "start": "18:00",
                        "end": "19:30",
                        "traveler_ids": ALL_TRAVELERS,
                    },
                ],
            },
            {"date": "2027-03-15", "items": []},
        ],
    }
    report = validate_plan(
        scenario, logistics, ItineraryProposal.model_validate(itinerary_payload)
    )
    assert report.passed is False
    assert "PERSONAL_BUDGET" in _codes(report)
    assert report.computed_budget is not None
    assert report.computed_budget.per_traveler["ran"] > 3200
    assert report.computed_budget.per_traveler["ran"] != report.computed_budget.total // 5


def test_unmet_wishes_are_non_blocking():
    scenario = load_scenario("s1")
    logistics = s1_logistics()
    payload = s1_itinerary().model_dump()
    payload["days"][1]["items"] = [payload["days"][1]["items"][0]]
    report = validate_plan(
        scenario, logistics, ItineraryProposal.model_validate(payload)
    )
    wish_codes = {item.code for item in report.violations if not item.blocking}
    assert "WISH_NIGHTLIFE_UNMET" in wish_codes
    assert report.passed is True


def test_wish_observations_follow_the_scenario_wishes_not_fixed_traveler_ids():
    """Wishes must be read from every traveler, not only from `noa` and `itai`."""

    scenario = load_scenario("s1")
    for traveler in scenario["travelers"]:
        traveler["wishes"] = []
    travelers = {item["id"]: item for item in scenario["travelers"]}
    travelers["dana"]["wishes"] = ["חיי לילה"]
    travelers["yael"]["wishes"] = ["טבע", "שקט"]
    logistics = s1_logistics()
    payload = s1_itinerary().model_dump()
    for day in payload["days"]:
        day["items"] = []
    report = validate_plan(
        scenario, logistics, ItineraryProposal.model_validate(payload)
    )
    unmet = {
        (item.code, tuple(item.traveler_ids))
        for item in report.violations
        if not item.blocking and item.code.startswith("WISH_")
    }
    assert ("WISH_NIGHTLIFE_UNMET", ("dana",)) in unmet
    assert ("WISH_NATURE_UNMET", ("yael",)) in unmet
    # Nobody wished for these, so the former fixed-ID behaviour must not reappear.
    assert not any(traveler == ("noa",) for _, traveler in unmet)
    assert not any(traveler == ("itai",) for _, traveler in unmet)


def test_failed_candidate_does_not_prove_infeasibility():
    scenario = load_scenario("s2")
    report = assess_feasibility(scenario)
    assert report.feasibility_assessment is not None
    assert report.feasibility_assessment.outcome == "insufficient_evidence"
    assert report.passed is False
    assert "FEASIBILITY_INCOMPLETE" in _codes(report)


def _s2_eth_logistics() -> LogisticsProposal:
    payload = s1_logistics().model_dump()
    payload["transport"][0]["date"] = "2027-03-11"
    payload["transport"][1]["date"] = "2027-03-15"
    payload["lodging"][0]["check_in"] = "2027-03-11"
    payload["lodging"][0]["check_out"] = "2027-03-15"
    return LogisticsProposal.model_validate(payload)


def _london_s1_proposals() -> tuple[LogisticsProposal, ItineraryProposal]:
    logistics = LogisticsProposal.model_validate(
        {
            "destination": "LON",
            "traveler_ids": ALL_TRAVELERS,
            "transport": [
                {
                    "transport_id": "T-LON-F1",
                    "date": "2027-03-07",
                    "traveler_ids": ALL_TRAVELERS,
                },
                {
                    "transport_id": "T-LON-R2",
                    "date": "2027-03-11",
                    "traveler_ids": ALL_TRAVELERS,
                },
            ],
            "lodging": [
                {
                    "hotel_id": "H-LON-1",
                    "check_in": "2027-03-07",
                    "check_out": "2027-03-11",
                    "rooms": [
                        {"room_type": "double", "traveler_ids": ["noa", "dana"]},
                        {"room_type": "double", "traveler_ids": ["itai", "ran"]},
                        {"room_type": "single", "traveler_ids": ["yael"]},
                    ],
                }
            ],
            "documents": [{"doc_id": "DOC-UK-ETA", "traveler_ids": ALL_TRAVELERS}],
        }
    )
    itinerary = ItineraryProposal.model_validate(
        {
            "destination": "LON",
            "days": [
                {
                    "date": "2027-03-07",
                    "items": [
                        {
                            "activity_id": "A-LON-02",
                            "start": "12:00",
                            "end": "15:00",
                            "traveler_ids": ALL_TRAVELERS,
                        }
                    ],
                },
                {
                    "date": "2027-03-08",
                    "items": [
                        {
                            "activity_id": "A-LON-05",
                            "start": "12:00",
                            "end": "13:30",
                            "traveler_ids": ALL_TRAVELERS,
                        },
                        {
                            "activity_id": "A-LON-07",
                            "start": "19:30",
                            "end": "22:30",
                            "traveler_ids": ["itai", "ran", "yael"],
                        },
                    ],
                },
                {
                    "date": "2027-03-09",
                    "items": [
                        {
                            "activity_id": "A-LON-01",
                            "start": "10:00",
                            "end": "13:00",
                            "traveler_ids": ALL_TRAVELERS,
                        }
                    ],
                },
                {
                    "date": "2027-03-10",
                    "items": [
                        {
                            "activity_id": "A-LON-04",
                            "start": "10:00",
                            "end": "13:00",
                            "traveler_ids": ALL_TRAVELERS,
                        }
                    ],
                },
                {
                    "date": "2027-03-11",
                    "items": [
                        {
                            "activity_id": "A-LON-04",
                            "start": "10:00",
                            "end": "13:00",
                            "traveler_ids": ALL_TRAVELERS,
                        }
                    ],
                },
            ],
        }
    )
    return logistics, itinerary


def test_unknown_relaxation_names_are_rejected():
    scenario = load_scenario("s1")
    with pytest.raises(ValueError, match="Unknown relaxation names: cheap"):
        validate_plan(
            scenario, s1_logistics(), s1_itinerary(), relax={"cheap"}
        )
    with pytest.raises(ValueError, match="Unknown relaxation names: steps"):
        assess_destination_eligibility(scenario, relax={"steps"})
    with pytest.raises(ValueError, match="Unknown relaxation names: visa"):
        validate_logistics(scenario, s1_logistics(), relax={"visa"})
    with pytest.raises(ValueError, match="Unknown relaxation names: quiet"):
        assess_feasibility(scenario, relax={"quiet"})


def test_relaxed_pass_is_not_unrestricted_verified_feasible():
    scenario = deepcopy(load_scenario("s1"))
    scenario["group_budget_ils"] = 1000
    unrestricted = validate_plan(scenario, s1_logistics(), s1_itinerary())
    relaxed = validate_plan(
        scenario, s1_logistics(), s1_itinerary(), relax={"budget"}
    )
    relaxed_feasibility = assess_feasibility(
        scenario,
        logistics=s1_logistics(),
        itinerary=s1_itinerary(),
        relax={"budget"},
    )

    assert unrestricted.passed is False
    assert unrestricted.unrestricted_passed is False
    assert "GROUP_BUDGET" in _codes(unrestricted)
    assert relaxed.passed is True
    assert relaxed.unrestricted_passed is False
    assert relaxed.applied_relaxations == ["budget"]
    assert any(
        item.code == "GROUP_BUDGET" and item.blocking is False
        for item in relaxed.violations
    )
    assert relaxed.remaining_group_budget_ils is not None
    assert relaxed.remaining_group_budget_ils < 0
    assert relaxed_feasibility.feasibility_assessment is not None
    assert (
        relaxed_feasibility.feasibility_assessment.outcome
        == "verified_under_relaxations"
    )
    assert relaxed_feasibility.unrestricted_passed is False


def test_relaxing_passport_does_not_disable_hotel_steps():
    scenario = load_scenario("s1")
    payload = s1_logistics().model_dump()
    payload["destination"] = "ATH"
    payload["transport"] = [
        {
            "transport_id": "T-ATH-F1",
            "date": "2027-03-07",
            "traveler_ids": ALL_TRAVELERS,
        },
        {
            "transport_id": "T-ATH-R2",
            "date": "2027-03-11",
            "traveler_ids": ALL_TRAVELERS,
        },
    ]
    payload["lodging"][0]["hotel_id"] = "H-ATH-1"
    report = validate_logistics(
        scenario, LogisticsProposal.model_validate(payload), relax={"passport"}
    )
    assert report.passed is False
    assert "HOTEL_STEPS" in _codes(report)
    assert any(
        item.code == "PASSPORT_INVALID" and item.blocking is False
        for item in report.violations
    )


def test_everyone_travels_relaxation_is_explicit():
    scenario = load_scenario("s1")
    payload = s1_logistics().model_dump()
    remaining = ["noa", "dana", "itai", "ran"]
    payload["traveler_ids"] = remaining
    for ticket in payload["transport"]:
        ticket["traveler_ids"] = remaining
    payload["lodging"][0]["rooms"] = [
        {"room_type": "double", "traveler_ids": ["noa", "dana"]},
        {"room_type": "double", "traveler_ids": ["itai", "ran"]},
    ]
    itinerary = s1_itinerary().model_dump()
    for day in itinerary["days"]:
        kept = []
        for item in day["items"]:
            item["traveler_ids"] = [
                traveler_id
                for traveler_id in item["traveler_ids"]
                if traveler_id != "yael"
            ]
            if item["traveler_ids"]:
                kept.append(item)
        day["items"] = kept
    logistics = LogisticsProposal.model_validate(payload)
    plan = ItineraryProposal.model_validate(itinerary)

    blocked = validate_plan(scenario, logistics, plan)
    relaxed = validate_plan(
        scenario, logistics, plan, relax={"everyone_travels"}
    )
    assert blocked.passed is False
    assert "EVERYONE_TRAVELS" in _codes(blocked)
    assert relaxed.passed is True
    assert relaxed.unrestricted_passed is False
    assert relaxed.applied_relaxations == ["everyone_travels"]
    assert any(
        item.code == "EVERYONE_TRAVELS" and item.blocking is False
        for item in relaxed.violations
    )


def test_duplicate_document_assignments_are_charged_once():
    scenario = load_scenario("s1")
    logistics, itinerary = _london_s1_proposals()
    payload = logistics.model_dump()
    payload["documents"] = [
        {"doc_id": "DOC-UK-ETA", "traveler_ids": ALL_TRAVELERS},
        {"doc_id": "DOC-UK-ETA", "traveler_ids": ALL_TRAVELERS},
    ]
    report = validate_plan(
        scenario, LogisticsProposal.model_validate(payload), itinerary
    )
    assert report.computed_budget is not None
    assert report.computed_budget.by_category.documents == 375


def test_london_itinerary_requires_eta_and_can_pass():
    scenario = load_scenario("s1")
    logistics, itinerary = _london_s1_proposals()
    missing = logistics.model_dump()
    missing["documents"] = []
    missing_report = validate_plan(
        scenario, LogisticsProposal.model_validate(missing), itinerary
    )
    passing = validate_plan(scenario, logistics, itinerary)

    assert "DOCUMENT_MISSING" in _codes(missing_report)
    assert passing.passed is True
    assert passing.unrestricted_passed is True
    assert passing.computed_budget is not None
    assert passing.computed_budget.by_category.documents == 375
    assert passing.computed_budget.by_category.local_transport == 70 * 5 * 5


def test_travelers_keep_independent_arrival_windows():
    scenario = load_scenario("s1")
    payload = s1_logistics().model_dump()
    payload["transport"] = [
        {
            "transport_id": "T-ETH-F1",
            "date": "2027-03-07",
            "traveler_ids": ["noa", "dana", "itai"],
        },
        {
            "transport_id": "T-ETH-F2",
            "date": "2027-03-07",
            "traveler_ids": ["ran", "yael"],
        },
        {
            "transport_id": "T-ETH-R2",
            "date": "2027-03-11",
            "traveler_ids": ALL_TRAVELERS,
        },
    ]
    itinerary = s1_itinerary().model_dump()
    itinerary["days"][0]["items"] = [
        {
            "activity_id": "A-ETH-01",
            "start": "09:00",
            "end": "12:00",
            "traveler_ids": ["noa", "dana", "itai"],
        }
    ]
    report = validate_plan(
        scenario,
        LogisticsProposal.model_validate(payload),
        ItineraryProposal.model_validate(itinerary),
    )
    assert report.traveler_arrival_ready_times is not None
    assert report.traveler_arrival_ready_times["noa"] == "08:55"
    assert report.traveler_arrival_ready_times["yael"] == "18:55"
    assert report.arrival_ready_time == "18:55"
    assert report.passed is True

    itinerary["days"][0]["items"][0]["traveler_ids"] = ALL_TRAVELERS
    late = validate_plan(
        scenario,
        LogisticsProposal.model_validate(payload),
        ItineraryProposal.model_validate(itinerary),
    )
    assert "ARRIVAL_WINDOW" in _codes(late)
    arrival_violations = [
        item for item in late.violations if item.code == "ARRIVAL_WINDOW"
    ]
    assert {item.traveler_ids[0] for item in arrival_violations} == {"ran", "yael"}


def test_budget_violations_are_not_duplicated_on_full_plan():
    scenario = deepcopy(load_scenario("s1"))
    scenario["group_budget_ils"] = 1000
    report = validate_plan(scenario, s1_logistics(), s1_itinerary())
    group_budget = [item for item in report.violations if item.code == "GROUP_BUDGET"]
    assert len(group_budget) == 1
    assert "plan total" in group_budget[0].evidence
    assert "1000" in group_budget[0].evidence


def test_closed_activity_still_reports_independent_violations():
    scenario = load_scenario("s2")
    itinerary = {
        "destination": "ETH",
        "days": [
            {"date": "2027-03-11", "items": []},
            {"date": "2027-03-12", "items": []},
            {
                "date": "2027-03-13",
                "items": [
                    {
                        "activity_id": "A-ETH-03",
                        "start": "09:00",
                        "end": "11:00",
                        "traveler_ids": ["dana"],
                    },
                    {
                        "activity_id": "A-ETH-05",
                        "start": "12:00",
                        "end": "13:30",
                        "traveler_ids": ["itai"],
                    },
                ],
            },
            {"date": "2027-03-14", "items": []},
            {"date": "2027-03-15", "items": []},
        ],
    }
    report = validate_plan(
        scenario, _s2_eth_logistics(), ItineraryProposal.model_validate(itinerary)
    )
    codes = _codes(report)
    assert "ACTIVITY_CLOSED_DAY" in codes
    assert "ACTIVITY_STEPS" in codes
    assert "DIETARY_VEGETARIAN" in codes
    hours = [
        item
        for item in validate_plan(
            load_scenario("s1"),
            s1_logistics(),
            ItineraryProposal.model_validate(
                {
                    **s1_itinerary().model_dump(),
                    "days": [
                        s1_itinerary().model_dump()["days"][0],
                        {
                            "date": "2027-03-08",
                            "items": [
                                {
                                    "activity_id": "A-ETH-06",
                                    "start": "11:00",
                                    "end": "12:30",
                                    "traveler_ids": ALL_TRAVELERS,
                                }
                            ],
                        },
                        *s1_itinerary().model_dump()["days"][2:],
                    ],
                }
            ),
        ).violations
        if item.code == "ACTIVITY_HOURS"
    ]
    assert hours
    assert hours[0].traveler_ids == ALL_TRAVELERS
    assert "2027-03-08" in hours[0].evidence
    assert "12:00-22:00" in hours[0].evidence
    assert "11:00-12:30" in hours[0].evidence


def test_scenario_mutation_does_not_leak_across_loads():
    first = load_scenario("s1")
    first["group_budget_ils"] = 1
    first["travelers"][0]["wishes"].append("changed")
    second = load_scenario("s1")
    assert second["group_budget_ils"] == 38000
    assert second["travelers"][0]["wishes"] == ["שקט", "טבע"]


def test_unrestricted_s1_plan_is_verified_feasible():
    scenario = load_scenario("s1")
    report = assess_feasibility(
        scenario, logistics=s1_logistics(), itinerary=s1_itinerary()
    )
    plan = validate_plan(scenario, s1_logistics(), s1_itinerary())
    assert plan.passed is True
    assert plan.unrestricted_passed is True
    assert plan.applied_relaxations == []
    assert report.feasibility_assessment is not None
    assert report.feasibility_assessment.outcome == "verified_feasible"
    assert report.unrestricted_passed is True

