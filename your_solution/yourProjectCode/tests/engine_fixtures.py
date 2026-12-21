"""Focused fixtures for deterministic engine tests."""

from __future__ import annotations

import json
from pathlib import Path

from trip_quest.contracts import ItineraryProposal, LogisticsProposal

REPO_ROOT = Path(__file__).resolve().parents[3]
EVIDENCE_ROOT = (
    REPO_ROOT / "your_solution" / "stage1-single-agent" / "baseline_evidence"
)
ALL_TRAVELERS = ["noa", "dana", "itai", "ran", "yael"]


def s1_logistics() -> LogisticsProposal:
    return LogisticsProposal.model_validate(
        {
            "destination": "ETH",
            "traveler_ids": ALL_TRAVELERS,
            "transport": [
                {
                    "transport_id": "T-ETH-F1",
                    "date": "2027-03-07",
                    "traveler_ids": ALL_TRAVELERS,
                },
                {
                    "transport_id": "T-ETH-R2",
                    "date": "2027-03-11",
                    "traveler_ids": ALL_TRAVELERS,
                },
            ],
            "lodging": [
                {
                    "hotel_id": "H-ETH-1",
                    "check_in": "2027-03-07",
                    "check_out": "2027-03-11",
                    "rooms": [
                        {"room_type": "double", "traveler_ids": ["noa", "dana"]},
                        {"room_type": "double", "traveler_ids": ["itai", "ran"]},
                        {"room_type": "single", "traveler_ids": ["yael"]},
                    ],
                }
            ],
            "documents": [],
        }
    )


def s1_itinerary() -> ItineraryProposal:
    return ItineraryProposal.model_validate(
        {
            "destination": "ETH",
            "days": [
                {
                    "date": "2027-03-07",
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
                    "date": "2027-03-08",
                    "items": [
                        {
                            "activity_id": "A-ETH-06",
                            "start": "12:30",
                            "end": "14:00",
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
                    "date": "2027-03-09",
                    "items": [
                        {
                            "activity_id": "A-ETH-01",
                            "start": "09:00",
                            "end": "12:00",
                            "traveler_ids": ALL_TRAVELERS,
                        }
                    ],
                },
                {
                    "date": "2027-03-10",
                    "items": [
                        {
                            "activity_id": "A-ETH-06",
                            "start": "12:00",
                            "end": "13:30",
                            "traveler_ids": ALL_TRAVELERS,
                        }
                    ],
                },
                {"date": "2027-03-11", "items": []},
            ],
        }
    )


def load_baseline_alternative(scenario_id: str, index: int) -> dict:
    path = EVIDENCE_ROOT / scenario_id / "raw_response.txt"
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload["alternatives"][index]


def proposals_from_baseline(alternative: dict) -> tuple[LogisticsProposal, ItineraryProposal]:
    logistics = LogisticsProposal.model_validate(
        {
            "destination": alternative["destination"],
            "traveler_ids": alternative["traveler_ids"],
            "transport": alternative["transport"],
            "lodging": alternative["lodging"],
            "documents": alternative.get("documents", []),
        }
    )
    itinerary = ItineraryProposal.model_validate(
        {
            "destination": alternative["destination"],
            "days": alternative["days"],
        }
    )
    return logistics, itinerary
