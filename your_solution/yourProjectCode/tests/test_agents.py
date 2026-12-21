import json
from pathlib import Path

import pytest

from trip_quest.agent_context import (
    build_advocate_context,
    build_itinerary_context,
    build_logistics_context,
)
from trip_quest.agent_runtime import AgentRunError, load_agent_prompt
from trip_quest.agents.advocate import run_advocate, verify_review
from trip_quest.agents.itinerary import run_itinerary
from trip_quest.agents.logistics import run_logistics
from trip_quest.contracts import TravelerReview, ValidationReport
from trip_quest.data_access import load_scenario
from trip_quest.gemini_client import GeminiResponseError, generation_schema
from trip_quest.contracts import LogisticsProposal
from tests.agent_mocks import EmptyGeminiClient, MockGeminiClient
from tests.engine_fixtures import ALL_TRAVELERS

STAGE3 = Path(__file__).resolve().parents[2] / "stage3-agents"


def _load_input(agent_dir: str) -> dict:
    path = STAGE3 / agent_dir / "test_input.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _valid_logistics_proposal() -> dict:
    return {
        "destination": "ETH",
        "traveler_ids": ALL_TRAVELERS,
        "transport": [
            {
                "transport_id": "T-ETH-F1",
                "date": "2027-03-11",
                "traveler_ids": ALL_TRAVELERS,
            },
            {
                "transport_id": "T-ETH-R1",
                "date": "2027-03-15",
                "traveler_ids": ALL_TRAVELERS,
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
                "transport_ids": ["T-ATH-F1", "T-ATH-R2"],
                "hotel_id": "H-ATH-2",
            }
        ],
        "open_risks": ["Saturday activities in Eilat must avoid A-ETH-06."],
        "notes": "Quiet accessible hotel leaves room for later activities.",
    }


def _valid_itinerary_proposal() -> dict:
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
                    }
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
                        "traveler_ids": ["itai", "ran", "yael"],
                    },
                ],
            },
            {
                "date": "2027-03-14",
                "items": [
                    {
                        "activity_id": "A-ETH-04",
                        "start": "17:00",
                        "end": "19:00",
                        "traveler_ids": ALL_TRAVELERS,
                    }
                ],
            },
            {"date": "2027-03-15", "items": []},
        ],
        "participation_notes": ["Dana skipped nightlife because it is optional."],
    }


def _complete_review(*, veto: dict | None = None) -> dict:
    findings = [
        {
            "traveler_id": traveler_id,
            "kind": "participation",
            "summary": f"{traveler_id} was reviewed against the candidate plan.",
            "evidence": "The candidate logistics and itinerary were inspected.",
        }
        for traveler_id in ALL_TRAVELERS
    ]
    return {
        "findings": findings,
        "recommendations": [
            {
                "traveler_id": "dana",
                "kind": "participation",
                "suggestion": "Remove Dana from A-ATH-03.",
                "issue": "A-ATH-03 has 14 steps.",
                "evidence": "dana.max_steps is 10 and A-ATH-03.steps is 14.",
                "binding": False,
            }
        ],
        "tradeoffs": [],
        "veto": veto,
    }


def test_generation_schema_drops_unsupported_pydantic_keywords():
    schema = generation_schema(LogisticsProposal)
    encoded = json.dumps(schema)
    assert "pattern" not in encoded
    assert "minLength" not in encoded
    assert schema["type"] == "object"
    assert "destination" in schema["properties"]


def test_runtime_prompts_are_loaded_from_agent_md():
    for agent in ("logistics", "itinerary", "advocate"):
        prompt = load_agent_prompt(agent)
        assert "Trip Quest" in prompt
        assert "JSON" in prompt


def test_logistics_context_is_filtered_and_grounded():
    context = build_logistics_context(_load_input("logistics-agent"))
    encoded = json.dumps(context)
    assert "activities" not in context
    assert "A-ETH-06" not in encoded
    assert context["eligibility"]
    destinations = {item["destination"]: item for item in context["eligibility"]}
    assert destinations["ETH"]["eligible"] is True
    assert destinations["ATH"]["eligible"] is False
    assert destinations["LON"]["eligible"] is True
    assert {hotel["id"] for hotel in context["destinations"]["ETH"]["hotels"]} >= {
        "H-ETH-1",
        "H-ETH-2",
    }
    assert all(
        item["city"] == "ETH" for item in context["destinations"]["ETH"]["transport"]
    )


def test_logistics_agent_parses_valid_output_and_runs_engine():
    client = MockGeminiClient(_valid_logistics_proposal())
    result = run_logistics(_load_input("logistics-agent"), client)
    assert result["ok"] is True
    assert result["proposal"]["destination"] == "ETH"
    assert result["validation_report"]["scope"] == "logistics"
    assert client.calls
    assert "=== FILTERED CONTEXT JSON ===" in client.calls[0]["prompt"]
    assert "A-ETH-01" not in client.calls[0]["prompt"]


def test_logistics_agent_rejects_malformed_output():
    client = MockGeminiClient({"destination": "ETH"})
    with pytest.raises(AgentRunError, match="LogisticsProposal"):
        run_logistics(_load_input("logistics-agent"), client)


def test_itinerary_context_locks_logistics_and_personal_windows():
    context = build_itinerary_context(_load_input("itinerary-agent"))
    assert context["locked_logistics"]["destination"] == "ETH"
    assert context["trip_dates"] == [
        "2027-03-11",
        "2027-03-12",
        "2027-03-13",
        "2027-03-14",
        "2027-03-15",
    ]
    assert context["trip_calendar"][1] == {"date": "2027-03-12", "weekday": "fri"}
    friday_meal = next(
        activity for activity in context["activities"] if activity["id"] == "A-ETH-06"
    )
    assert friday_meal["hours_by_date"]["2027-03-12"]["close"] == "15:00"
    assert friday_meal["hours_by_date"]["2027-03-12"]["latest_start_for_full_duration"] == "13:30"
    nightlife = next(
        activity for activity in context["activities"] if activity["id"] == "A-ETH-07"
    )
    assert nightlife["hours_by_date"]["2027-03-11"]["latest_start_for_full_duration"] == "20:30"
    assert context["planning_limits"]["remaining_group_budget_ils"] == 5100
    assert context["planning_limits"]["remaining_personal_budget_ils"]["ran"] == 840
    assert all(activity["city"] == "ETH" for activity in context["activities"])
    assert context["traveler_arrival_ready_times"]["dana"] == "08:55"
    assert context["traveler_latest_leave_times"]["dana"] == "09:00"
    saturday = next(
        activity for activity in context["activities"] if activity["id"] == "A-ETH-06"
    )
    assert saturday["hours_by_date"]["2027-03-13"]["available"] is False
    assert "A-ETH-06" in context["closed_activity_ids_by_date"]["2027-03-13"]


def test_itinerary_agent_preserves_locked_destination():
    client = MockGeminiClient(_valid_itinerary_proposal())
    result = run_itinerary(_load_input("itinerary-agent"), client)
    assert result["ok"] is True
    assert result["proposal"]["destination"] == "ETH"
    assert result["validation_report"]["scope"] == "full_plan"

    changed = _valid_itinerary_proposal()
    changed["destination"] = "ATH"
    with pytest.raises(AgentRunError, match="locked logistics destination"):
        run_itinerary(_load_input("itinerary-agent"), MockGeminiClient(changed))


def test_itinerary_revision_cannot_change_preserved_dates():
    payload = _load_input("itinerary-agent")
    previous = _valid_itinerary_proposal()
    payload["previous_itinerary"] = previous
    payload["preserve_dates"] = ["2027-03-12"]
    revised = _valid_itinerary_proposal()
    revised["days"][1]["items"][0]["start"] = "13:00"
    revised["days"][1]["items"][0]["end"] = "14:30"
    with pytest.raises(AgentRunError, match="preserved itinerary date"):
        run_itinerary(payload, MockGeminiClient(revised))


def test_advocate_context_includes_engine_report_and_excluded_traveler():
    context = build_advocate_context(_load_input("traveler-advocate-agent"))
    codes = {item["code"] for item in context["validation_report"]["violations"]}
    assert "ACTIVITY_STEPS" in codes
    assert {traveler["id"] for traveler in context["original_travelers"]} == set(
        ALL_TRAVELERS
    )
    assert "yael" not in context["candidate_logistics"]["traveler_ids"]
    original = {item["destination"]: item for item in context["original_eligibility"]}
    candidate = {item["destination"]: item for item in context["candidate_eligibility"]}
    assert original["ATH"]["eligible"] is False
    assert candidate["ATH"]["eligible"] is True
    hotel_ids = {hotel["id"] for hotel in context["destination_hotels"]}
    activity_ids = {activity["id"] for activity in context["destination_activities"]}
    assert hotel_ids >= {"H-ATH-1", "H-ATH-2", "H-ATH-3"}
    assert "A-ATH-02" in activity_ids
    assert "A-ATH-04" in activity_ids
    dana_dates = [
        item["date"]
        for item in context["scheduled_items"]
        if item["activity_id"] == "A-ATH-03" and "dana" in item["traveler_ids"]
    ]
    assert dana_dates == ["2027-03-11", "2027-03-13"]


def test_advocate_requires_full_traveler_coverage():
    payload = _load_input("traveler-advocate-agent")
    review = _complete_review()
    review["findings"] = review["findings"][:-1]
    with pytest.raises(AgentRunError, match="missing travelers"):
        run_advocate(payload, MockGeminiClient(review))


def test_advocate_accepts_supported_veto_and_rejects_unsupported_veto():
    payload = _load_input("traveler-advocate-agent")
    supported = _complete_review(
        veto={
            "traveler_id": "dana",
            "violation_code": "ACTIVITY_STEPS",
            "explanation": "Dana cannot climb 14 steps at A-ATH-03.",
        }
    )
    result = run_advocate(payload, MockGeminiClient(supported))
    assert result["ok"] is True
    assert result["review"]["veto"]["violation_code"] == "ACTIVITY_STEPS"

    unsupported = _complete_review(
        veto={
            "traveler_id": "noa",
            "violation_code": "WISH_QUIET_UNMET",
            "explanation": "The hotel is not quiet.",
        }
    )
    with pytest.raises(AgentRunError, match="Unsupported veto code"):
        run_advocate(payload, MockGeminiClient(unsupported))


def test_advocate_rejects_invented_alternative_ids():
    payload = _load_input("traveler-advocate-agent")
    review = _complete_review()
    review["recommendations"][0]["suggestion"] = "Move Dana to A-ATH-99."
    with pytest.raises(AgentRunError, match="not in the supplied package"):
        run_advocate(payload, MockGeminiClient(review))


def test_soft_preference_recommendation_cannot_be_binding():
    review = TravelerReview.model_validate(_complete_review())
    report = ValidationReport.model_validate(
        build_advocate_context(_load_input("traveler-advocate-agent"))[
            "validation_report"
        ]
    )
    verify_review(review, load_scenario("s2"), report)
    assert review.recommendations[0].binding is False


def test_model_failures_are_controlled_and_not_replaced():
    with pytest.raises(AgentRunError, match="empty response"):
        run_logistics(_load_input("logistics-agent"), EmptyGeminiClient())
    with pytest.raises(AgentRunError, match="non-JSON"):
        run_itinerary(
            _load_input("itinerary-agent"),
            MockGeminiClient(GeminiResponseError("Gemini returned a non-JSON response.")),
        )


def test_specialists_do_not_import_each_other():
    code_dir = Path(__file__).resolve().parents[1]
    logistics_source = (code_dir / "trip_quest/agents/logistics.py").read_text(encoding="utf-8")
    itinerary_source = (code_dir / "trip_quest/agents/itinerary.py").read_text(encoding="utf-8")
    advocate_source = (code_dir / "trip_quest/agents/advocate.py").read_text(encoding="utf-8")
    assert "run_itinerary" not in logistics_source
    assert "run_advocate" not in logistics_source
    assert "run_logistics" not in itinerary_source
    assert "run_advocate" not in itinerary_source
    assert "run_logistics" not in advocate_source
    assert "run_itinerary" not in advocate_source
