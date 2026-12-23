"""Workflow state owned by the Travel Orchestrator.

The graph state holds the scenario, the deterministic screening evidence, one
or more negotiation tracks, the decision history, and the event log. A track
is one plan under negotiation: the main plan (no relaxations), or one relaxed
alternative after a proven infeasibility. Each track has its own round
counter, capped at ``MAX_ROUNDS``.
"""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, TypedDict

from trip_quest.contracts import (
    ItineraryProposal,
    LogisticsProposal,
    TravelerReview,
    ValidationReport,
)
from trip_quest.feasibility import ScreeningResult

MAX_ROUNDS = 3

Phase = Literal[
    "logistics",
    "check_logistics",
    "itinerary",
    "check_plan",
    "review",
    "decide",
    "done",
]
TrackStatus = Literal["active", "approved", "unresolved"]
Outcome = Literal["feasible", "infeasible", "unresolved", "technical_failure"]


@dataclass
class VerifiedCandidate:
    """A full candidate that passed every hard check for its track."""

    round: int
    logistics: LogisticsProposal
    itinerary: ItineraryProposal
    report: ValidationReport


@dataclass
class Track:
    """One plan negotiation. The orchestrator is the only writer."""

    key: str
    relax: tuple[str, ...]
    traveler_ids: tuple[str, ...]
    destinations: tuple[str, ...]
    label: str = ""
    round: int = 1
    phase: Phase = "logistics"
    status: TrackStatus = "active"
    logistics: LogisticsProposal | None = None
    logistics_report: ValidationReport | None = None
    itinerary: ItineraryProposal | None = None
    plan_report: ValidationReport | None = None
    review: TravelerReview | None = None
    veto_status: str = "none"
    veto_note: str | None = None
    contract_error: dict[str, str] | None = None
    pending: dict[str, Any] | None = None
    best_verified: VerifiedCandidate | None = None
    tradeoff_peer: VerifiedCandidate | None = None
    approved: VerifiedCandidate | None = None
    blocking_signatures: list[tuple] = field(default_factory=list)
    itinerary_fingerprints: list[str] = field(default_factory=list)
    logistics_fingerprints: list[str] = field(default_factory=list)
    advocate_round: int | None = None
    restored_preserved: list[str] = field(default_factory=list)

    @property
    def is_relaxed(self) -> bool:
        return bool(self.relax)

    def payload(self, scenario_id: str) -> dict[str, Any]:
        """Base specialist payload: only facts this track is allowed to use."""

        return {
            "scenario_id": scenario_id,
            "relax": list(self.relax),
            "traveler_ids": list(self.traveler_ids),
        }


def merge_tracks(
    left: dict[str, Track] | None, right: dict[str, Track] | None
) -> dict[str, Track]:
    merged = dict(left or {})
    merged.update(right or {})
    return merged


class WorkflowState(TypedDict, total=False):
    scenario_id: str
    scenario: dict[str, Any]
    screening: ScreeningResult
    brief: dict[str, Any]
    selection: dict[str, Any]
    mode: Literal["plan", "alternatives"]
    tracks: Annotated[dict[str, Track], merge_tracks]
    active_track: str | None
    pending_options: list[str]
    decisions: Annotated[list[dict[str, Any]], operator.add]
    events: Annotated[list[dict[str, Any]], operator.add]
    outcome: Outcome
    outcome_reason: str
    trip_plan: dict[str, Any]
    error: dict[str, Any]
