import json

import pytest
from pydantic import ValidationError

from trip_quest.contracts import (
    ComputedBudget,
    ItineraryProposal,
    LogisticsProposal,
    Recommendation,
    RevisionRequest,
    TravelerReview,
    ValidationReport,
    Violation,
)


def logistics_payload() -> dict:
    return {
        "destination": "ETH",
        "traveler_ids": ["noa", "dana", "itai", "ran", "yael"],
        "transport": [
            {
                "transport_id": "T-ETH-F1",
                "date": "2027-03-11",
                "traveler_ids": ["noa", "dana", "itai", "ran", "yael"],
            },
            {
                "transport_id": "T-ETH-R1",
                "date": "2027-03-15",
                "traveler_ids": ["noa", "dana", "itai", "ran", "yael"],
            },
        ],
        "lodging": [
            {
                "hotel_id": "H-ETH-1",
                "check_in": "2027-03-11",
                "check_out": "2027-03-15",
                "rooms": [
                    {"room_type": "double", "traveler_ids": ["noa", "dana"]},
                    {"room_type": "double", "traveler_ids": ["itai", "ran"]},
                    {"room_type": "single", "traveler_ids": ["yael"]},
                ],
            }
        ],
        "documents": [],
        "rejected_alternatives": [
            {
                "destination": "ATH",
                "reason": "Yael passport does not meet the Athens validity rule.",
                "transport_ids": ["T-ATH-F1", "T-ATH-R1"],
                "hotel_id": "H-ATH-2",
            }
        ],
        "open_risks": ["Return-day activities must end before the Eilat leave window."],
    }


def itinerary_payload() -> dict:
    return {
        "destination": "ETH",
        "days": [
            {
                "date": "2027-03-11",
                "items": [
                    {
                        "activity_id": "A-ETH-01",
                        "start": "14:00",
                        "end": "17:00",
                        "traveler_ids": ["noa", "dana", "itai", "ran", "yael"],
                    }
                ],
            },
            {
                "date": "2027-03-12",
                "items": [
                    {
                        "activity_id": "A-ETH-06",
                        "start": "12:30",
                        "end": "14:00",
                        "traveler_ids": ["noa", "dana", "itai", "ran", "yael"],
                    }
                ],
            },
            {"date": "2027-03-13", "items": []},
            {
                "date": "2027-03-14",
                "items": [
                    {
                        "activity_id": "A-ETH-07",
                        "start": "20:30",
                        "end": "23:30",
                        "traveler_ids": ["itai", "ran", "yael"],
                    }
                ],
            },
            {"date": "2027-03-15", "items": []},
        ],
        "participation_notes": [
            "Noa and Dana skip nightlife so the quiet preference can be kept."
        ],
    }


def review_payload() -> dict:
    return {
        "findings": [
            {
                "traveler_id": "dana",
                "kind": "participation",
                "summary": "Dana can join the selected Eilat activities.",
                "evidence": "A-ETH-01 has 8 steps and dana.max_steps is 10.",
                "activity_ids": ["A-ETH-01"],
            }
        ],
        "recommendations": [
            {
                "traveler_id": "noa",
                "kind": "preference",
                "issue": "Noa asked for nature.",
                "suggestion": "Keep A-ETH-01 in the plan.",
                "evidence": "A-ETH-01 category is nature.",
                "binding": False,
            }
        ],
        "tradeoffs": [
            {
                "traveler_id": "itai",
                "issue": "Itai asked for nightlife.",
                "decision": "Nightlife is kept on 2027-03-14.",
                "reason": "A-ETH-07 is open that evening and fits the remaining budget.",
            }
        ],
        "veto": None,
    }


def blocking_violation_payload() -> dict:
    return {
        "code": "ACTIVITY_CLOSED_DAY",
        "message": "A-ETH-06 is closed on Saturday.",
        "blocking": True,
        "constraint": "opening_days",
        "evidence": "A-ETH-06.days is sun-fri and 2027-03-13 is Saturday.",
        "traveler_ids": ["noa", "dana", "itai", "ran", "yael"],
        "item_ids": ["A-ETH-06"],
    }


def report_payload(*, passed: bool = True, violations: list | None = None) -> dict:
    return {
        "scope": "full_plan",
        "passed": passed,
        "violations": violations or [],
        "computed_budget": {
            "total": 17155,
            "by_category": {
                "transport": 2800,
                "lodging": 9600,
                "activities": 4755,
                "documents": 0,
                "local_transport": 0,
            },
            "per_traveler": {
                "noa": 3431,
                "dana": 3431,
                "itai": 3431,
                "ran": 3431,
                "yael": 3431,
            },
        },
        "destination_eligibility": [
            {"destination": "ETH", "eligible": True, "reasons": []},
            {
                "destination": "ATH",
                "eligible": False,
                "reasons": ["Yael passport is not valid for Athens on these dates."],
            },
        ],
        "arrival_ready_time": "08:55",
        "latest_leave_time": "09:00",
        "remaining_group_budget_ils": 345,
        "remaining_personal_budget_ils": {"ran": 0},
        "feasibility_assessment": {
            "outcome": "verified_feasible",
            "destination_eligibility": [
                {"destination": "ETH", "eligible": True, "reasons": []}
            ],
            "summary": "The current ETH candidate passed the hard-constraint checks.",
        },
    }


def revision_payload() -> dict:
    return {
        "target": "itinerary",
        "requested_by": "orchestrator",
        "reason": "Replace the Saturday meal with an activity that is open that day.",
        "affected_fields": ["days"],
        "violation_codes": ["ACTIVITY_CLOSED_DAY"],
        "round": 2,
        "preserve_fields": ["destination", "transport", "lodging"],
    }


def test_valid_agent_outputs_are_accepted():
    logistics = LogisticsProposal.model_validate(logistics_payload())
    itinerary = ItineraryProposal.model_validate(itinerary_payload())
    review = TravelerReview.model_validate(review_payload())
    report = ValidationReport.model_validate(report_payload())
    revision = RevisionRequest.model_validate(revision_payload())

    assert logistics.destination == "ETH"
    assert logistics.transport[0].transport_id == "T-ETH-F1"
    assert itinerary.days[1].items[0].activity_id == "A-ETH-06"
    assert review.recommendations[0].binding is False
    assert report.computed_budget is not None
    assert report.computed_budget.total == 17155
    assert revision.target == "itinerary"


def test_missing_required_fields_are_rejected():
    payload = logistics_payload()
    del payload["lodging"]
    with pytest.raises(ValidationError, match="lodging"):
        LogisticsProposal.model_validate(payload)


def test_invalid_field_types_are_rejected():
    payload = itinerary_payload()
    payload["days"][0]["items"][0]["traveler_ids"] = "dana"
    with pytest.raises(ValidationError):
        ItineraryProposal.model_validate(payload)

    report = report_payload()
    report["computed_budget"]["total"] = "17155"
    with pytest.raises(ValidationError):
        ValidationReport.model_validate(report)


def test_unexpected_fields_are_rejected():
    payload = logistics_payload()
    payload["budget_total"] = 17800
    with pytest.raises(ValidationError, match="budget_total"):
        LogisticsProposal.model_validate(payload)

    itinerary = itinerary_payload()
    itinerary["hotel_id"] = "H-ETH-1"
    with pytest.raises(ValidationError, match="hotel_id"):
        ItineraryProposal.model_validate(itinerary)


def test_invalid_structural_values_are_rejected():
    payload = logistics_payload()
    payload["destination"] = "PAR"
    with pytest.raises(ValidationError):
        LogisticsProposal.model_validate(payload)

    itinerary = itinerary_payload()
    itinerary["days"][0]["items"][0]["start"] = "25:00"
    with pytest.raises(ValidationError):
        ItineraryProposal.model_validate(itinerary)

    itinerary = itinerary_payload()
    itinerary["days"][0]["items"][0]["end"] = "13:00"
    with pytest.raises(ValidationError, match="end must be after start"):
        ItineraryProposal.model_validate(itinerary)

    logistics = logistics_payload()
    logistics["lodging"][0]["check_out"] = "2027-03-11"
    with pytest.raises(ValidationError, match="check_out must be after check_in"):
        LogisticsProposal.model_validate(logistics)

    logistics = logistics_payload()
    logistics["transport"][0]["date"] = "2027-02-31"
    with pytest.raises(ValidationError, match="real calendar day"):
        LogisticsProposal.model_validate(logistics)


def test_serialization_and_json_parsing_round_trip():
    original = LogisticsProposal.model_validate(logistics_payload())
    encoded = original.model_dump_json()
    restored = LogisticsProposal.model_validate_json(encoded)
    assert restored == original
    assert json.loads(encoded)["transport"][1]["transport_id"] == "T-ETH-R1"

    review = TravelerReview.model_validate_json(json.dumps(review_payload()))
    assert review.findings[0].traveler_id == "dana"


def test_blocking_violations_are_distinct_from_preference_recommendations():
    blocking = Violation.model_validate(blocking_violation_payload())
    recommendation = Recommendation.model_validate(
        {
            "traveler_id": "noa",
            "kind": "preference",
            "issue": "Noa asked for quiet lodging.",
            "suggestion": "Prefer H-ETH-1 if the rest of the plan still fits.",
            "evidence": "H-ETH-1.quiet is true.",
        }
    )
    failed_report = ValidationReport.model_validate(
        report_payload(passed=False, violations=[blocking_violation_payload()])
    )
    review = TravelerReview.model_validate(review_payload())

    assert blocking.blocking is True
    assert recommendation.binding is False
    assert failed_report.passed is False
    assert review.recommendations[0].kind == "preference"
    assert review.veto is None

    with pytest.raises(ValidationError):
        Recommendation.model_validate(
            {
                "traveler_id": "itai",
                "kind": "preference",
                "issue": "Itai asked for nightlife.",
                "suggestion": "Add A-ETH-07.",
                "evidence": "A-ETH-07 category is nightlife.",
                "binding": True,
            }
        )

    with pytest.raises(ValidationError, match="passed cannot be true"):
        ValidationReport.model_validate(
            report_payload(passed=True, violations=[blocking_violation_payload()])
        )


def test_revision_request_requires_target_reason_and_round_limit():
    request = RevisionRequest.model_validate(revision_payload())
    assert request.target == "itinerary"
    assert request.reason
    assert request.round == 2

    payload = revision_payload()
    payload["round"] = 4
    with pytest.raises(ValidationError):
        RevisionRequest.model_validate(payload)

    payload = revision_payload()
    payload["target"] = "budget_agent"
    with pytest.raises(ValidationError):
        RevisionRequest.model_validate(payload)


def test_only_orchestrator_may_issue_revision_request():
    request = RevisionRequest.model_validate(revision_payload())
    assert request.requested_by == "orchestrator"

    payload = revision_payload()
    payload["requested_by"] = "logistics"
    with pytest.raises(ValidationError):
        RevisionRequest.model_validate(payload)


def test_empty_traveler_review_is_rejected():
    review = TravelerReview.model_validate(review_payload())
    assert len(review.findings) == 1

    with pytest.raises(ValidationError, match="findings"):
        TravelerReview.model_validate({})

    with pytest.raises(ValidationError, match="findings"):
        TravelerReview.model_validate({"findings": []})


def test_computed_budget_total_must_equal_category_sum():
    budget = ComputedBudget.model_validate(report_payload()["computed_budget"])
    assert budget.total == 17155

    payload = report_payload()["computed_budget"]
    payload["total"] = 17800
    with pytest.raises(ValidationError, match="total must equal the sum of all category amounts"):
        ComputedBudget.model_validate(payload)


def test_fractional_personal_cost_is_rejected_not_rounded():
    payload = report_payload()["computed_budget"]
    payload["per_traveler"]["noa"] = 3431.5
    with pytest.raises(ValidationError):
        ComputedBudget.model_validate(payload)


def test_revision_request_rejects_overlapping_affected_and_preserve_fields():
    payload = revision_payload()
    payload["preserve_fields"] = ["destination", "days"]
    with pytest.raises(
        ValidationError,
        match="affected_fields and preserve_fields must not overlap: days",
    ):
        RevisionRequest.model_validate(payload)
