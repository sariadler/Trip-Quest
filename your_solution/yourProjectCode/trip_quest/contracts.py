"""Typed contracts between agents, the orchestrator, and the validation engine.

These models check structure only: required fields, types, enums, and simple
value shapes. Dataset lookups, budget arithmetic, passport rules, and
scheduling checks belong to the deterministic validation engine.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

Destination = Literal["ETH", "ATH", "LON"]
TravelerId = Literal["noa", "dana", "itai", "ran", "yael"]
RoomType = Literal["single", "double"]
RevisionTarget = Literal["logistics", "itinerary", "destination"]
RelaxationName = Literal["budget", "passport", "abroad_only", "everyone_travels"]
ALLOWED_RELAXATIONS: tuple[RelaxationName, ...] = (
    "budget",
    "passport",
    "abroad_only",
    "everyone_travels",
)
FindingKind = Literal[
    "verified_hard_constraint",
    "preference",
    "participation",
    "exclusion",
    "compromise",
]
RecommendationKind = Literal["preference", "participation", "compromise"]
FeasibilityOutcome = Literal[
    "verified_feasible",
    "verified_under_relaxations",
    "evidence_supported_infeasible",
    "insufficient_evidence",
]
ValidationScope = Literal["logistics", "full_plan", "feasibility"]

NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
IsoDate = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
ClockTime = Annotated[
    str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
]
TransportId = Annotated[str, StringConstraints(pattern=r"^T-[A-Z]+-[A-Z0-9]+$")]
HotelId = Annotated[str, StringConstraints(pattern=r"^H-[A-Z]+-\d+$")]
ActivityId = Annotated[str, StringConstraints(pattern=r"^A-[A-Z]+-\d+$")]
DocumentId = Annotated[str, StringConstraints(pattern=r"^DOC-[A-Z0-9-]+$")]
ViolationCode = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]+$")]
FieldName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*$")]


class ContractModel(BaseModel):
    """Base model: reject unknown fields and avoid silent type coercion."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
        validate_assignment=True,
    )


def _require_unique(values: list[str], field_name: str) -> list[str]:
    if len(values) != len(set(values)):
        raise ValueError(f"{field_name} must not contain duplicates")
    return values


def _parse_iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("date must be a real calendar day in YYYY-MM-DD form") from exc


class TransportTicket(ContractModel):
    """One outbound or return ticket assignment, matching trip_plan.transport."""

    transport_id: TransportId
    date: IsoDate
    traveler_ids: list[TravelerId] = Field(min_length=1)

    @field_validator("date")
    @classmethod
    def date_must_exist(cls, value: str) -> str:
        _parse_iso_date(value)
        return value

    @field_validator("traveler_ids")
    @classmethod
    def travelers_must_be_unique(cls, value: list[TravelerId]) -> list[TravelerId]:
        return _require_unique(value, "traveler_ids")


class RoomAssignment(ContractModel):
    """One room and the travelers assigned to it."""

    room_type: RoomType
    traveler_ids: list[TravelerId] = Field(min_length=1)

    @field_validator("traveler_ids")
    @classmethod
    def travelers_must_be_unique(cls, value: list[TravelerId]) -> list[TravelerId]:
        return _require_unique(value, "traveler_ids")


class LodgingStay(ContractModel):
    """Hotel stay and room assignments, matching trip_plan.lodging."""

    hotel_id: HotelId
    check_in: IsoDate
    check_out: IsoDate
    rooms: list[RoomAssignment] = Field(min_length=1)

    @field_validator("check_in", "check_out")
    @classmethod
    def dates_must_exist(cls, value: str) -> str:
        _parse_iso_date(value)
        return value

    @model_validator(mode="after")
    def check_out_after_check_in(self) -> LodgingStay:
        if _parse_iso_date(self.check_out) <= _parse_iso_date(self.check_in):
            raise ValueError("check_out must be after check_in")
        return self


class DocumentAssignment(ContractModel):
    """Required destination document and the travelers who need it."""

    doc_id: DocumentId
    traveler_ids: list[TravelerId] = Field(min_length=1)

    @field_validator("traveler_ids")
    @classmethod
    def travelers_must_be_unique(cls, value: list[TravelerId]) -> list[TravelerId]:
        return _require_unique(value, "traveler_ids")


class RejectedLogisticsOption(ContractModel):
    """A grounded logistics alternative that was considered and not chosen."""

    destination: Destination
    reason: NonEmptyStr
    transport_ids: list[TransportId] = Field(default_factory=list)
    hotel_id: HotelId | None = None


class LogisticsProposal(ContractModel):
    """Logistics Agent output: destination package without itinerary or prices."""

    destination: Destination
    traveler_ids: list[TravelerId] = Field(min_length=1)
    transport: list[TransportTicket] = Field(min_length=1)
    lodging: list[LodgingStay] = Field(min_length=1)
    documents: list[DocumentAssignment] = Field(default_factory=list)
    rejected_alternatives: list[RejectedLogisticsOption] = Field(default_factory=list)
    open_risks: list[NonEmptyStr] = Field(default_factory=list)
    notes: str | None = None

    @field_validator("traveler_ids")
    @classmethod
    def travelers_must_be_unique(cls, value: list[TravelerId]) -> list[TravelerId]:
        return _require_unique(value, "traveler_ids")


class ActivityItem(ContractModel):
    """One scheduled activity, matching trip_plan.days.items."""

    activity_id: ActivityId
    start: ClockTime
    end: ClockTime
    traveler_ids: list[TravelerId] = Field(min_length=1)

    @field_validator("traveler_ids")
    @classmethod
    def travelers_must_be_unique(cls, value: list[TravelerId]) -> list[TravelerId]:
        return _require_unique(value, "traveler_ids")

    @model_validator(mode="after")
    def end_after_start(self) -> ActivityItem:
        if self.end <= self.start:
            raise ValueError("end must be after start")
        return self


class DayPlan(ContractModel):
    """Activities for one trip date."""

    date: IsoDate
    items: list[ActivityItem] = Field(default_factory=list)

    @field_validator("date")
    @classmethod
    def date_must_exist(cls, value: str) -> str:
        _parse_iso_date(value)
        return value


class ItineraryProposal(ContractModel):
    """Itinerary Agent output: five-day activity plan without logistics edits."""

    destination: Destination
    days: list[DayPlan] = Field(min_length=1)
    participation_notes: list[NonEmptyStr] = Field(default_factory=list)

    @field_validator("days")
    @classmethod
    def dates_must_be_unique(cls, value: list[DayPlan]) -> list[DayPlan]:
        dates = [day.date for day in value]
        _require_unique(dates, "days.date")
        return value


class Tradeoff(ContractModel):
    """Official trip_plan tradeoff record for an unmet wish or compromise."""

    traveler_id: TravelerId
    issue: NonEmptyStr
    decision: NonEmptyStr
    reason: NonEmptyStr


class ReviewFinding(ContractModel):
    """One traveler-level observation from the Traveler Advocate."""

    traveler_id: TravelerId
    kind: FindingKind
    summary: NonEmptyStr
    evidence: NonEmptyStr
    activity_ids: list[ActivityId] = Field(default_factory=list)
    hotel_id: HotelId | None = None


class Recommendation(ContractModel):
    """Non-binding improvement or compromise. Preferences cannot become vetoes."""

    traveler_id: TravelerId | None = None
    kind: RecommendationKind
    issue: NonEmptyStr
    suggestion: NonEmptyStr
    evidence: NonEmptyStr
    binding: Literal[False] = False


class AdvocateVeto(ContractModel):
    """Binding personal veto. It must cite a machine-readable violation code."""

    traveler_id: TravelerId
    violation_code: ViolationCode
    explanation: NonEmptyStr


class TravelerReview(ContractModel):
    """Traveler Advocate output: participation review, tradeoffs, optional veto.

    At least one finding is required so an empty object cannot pass as a
    completed review. Full traveler coverage is not checked here. A later
    business-rule check must compare the findings with the actual scenario
    and candidate plan, including any traveler excluded from an alternative.
    """

    findings: list[ReviewFinding] = Field(min_length=1)
    recommendations: list[Recommendation] = Field(default_factory=list)
    tradeoffs: list[Tradeoff] = Field(default_factory=list)
    veto: AdvocateVeto | None = None


class Violation(ContractModel):
    """One engine or review issue, with a machine code and a human explanation."""

    code: ViolationCode
    message: NonEmptyStr
    blocking: bool
    constraint: NonEmptyStr
    evidence: NonEmptyStr
    traveler_ids: list[TravelerId] = Field(default_factory=list)
    item_ids: list[NonEmptyStr] = Field(default_factory=list)

    @field_validator("traveler_ids")
    @classmethod
    def travelers_must_be_unique(cls, value: list[TravelerId]) -> list[TravelerId]:
        return _require_unique(value, "traveler_ids")


class BudgetByCategory(ContractModel):
    """Engine-computed cost split. These figures are not taken from an LLM."""

    transport: int = Field(ge=0)
    lodging: int = Field(ge=0)
    activities: int = Field(ge=0)
    documents: int = Field(ge=0)
    local_transport: int = Field(ge=0)


class ComputedBudget(ContractModel):
    """Authoritative package-based cost produced only by the validation engine."""

    total: int = Field(ge=0)
    by_category: BudgetByCategory
    per_traveler: dict[TravelerId, int]

    @field_validator("per_traveler")
    @classmethod
    def personal_costs_must_be_non_negative(
        cls, value: dict[TravelerId, int]
    ) -> dict[TravelerId, int]:
        if any(cost < 0 for cost in value.values()):
            raise ValueError("per_traveler costs must be >= 0")
        return value

    @model_validator(mode="after")
    def total_matches_category_sum(self) -> ComputedBudget:
        category_sum = (
            self.by_category.transport
            + self.by_category.lodging
            + self.by_category.activities
            + self.by_category.documents
            + self.by_category.local_transport
        )
        if self.total != category_sum:
            raise ValueError("total must equal the sum of all category amounts")
        return self


class DestinationEligibility(ContractModel):
    """Engine fact: whether one destination is still open under hard rules."""

    destination: Destination
    eligible: bool
    reasons: list[NonEmptyStr] = Field(default_factory=list)


class FeasibilityAssessment(ContractModel):
    """Deterministic feasibility evidence. This is not an official trip_plan status."""

    outcome: FeasibilityOutcome
    destination_eligibility: list[DestinationEligibility] = Field(default_factory=list)
    summary: NonEmptyStr
    applied_relaxations: list[RelaxationName] = Field(default_factory=list)

    @field_validator("applied_relaxations")
    @classmethod
    def relaxations_must_be_unique(
        cls, value: list[RelaxationName]
    ) -> list[RelaxationName]:
        return _require_unique(value, "applied_relaxations")

    @model_validator(mode="after")
    def verified_feasible_is_unrestricted(self) -> FeasibilityAssessment:
        if self.outcome == "verified_feasible" and self.applied_relaxations:
            raise ValueError(
                "verified_feasible cannot be used when relaxations were applied"
            )
        if self.outcome == "verified_under_relaxations" and not self.applied_relaxations:
            raise ValueError(
                "verified_under_relaxations requires at least one applied relaxation"
            )
        return self


class ValidationReport(ContractModel):
    """Validation Engine output consumed by the orchestrator and Advocate."""

    scope: ValidationScope
    passed: bool
    unrestricted_passed: bool = False
    violations: list[Violation] = Field(default_factory=list)
    computed_budget: ComputedBudget | None = None
    destination_eligibility: list[DestinationEligibility] = Field(default_factory=list)
    applied_relaxations: list[RelaxationName] = Field(default_factory=list)
    arrival_ready_time: ClockTime | None = None
    latest_leave_time: ClockTime | None = None
    traveler_arrival_ready_times: dict[TravelerId, ClockTime] | None = None
    traveler_latest_leave_times: dict[TravelerId, ClockTime] | None = None
    remaining_group_budget_ils: int | None = None
    remaining_personal_budget_ils: dict[TravelerId, int] | None = None
    feasibility_assessment: FeasibilityAssessment | None = None

    @field_validator("applied_relaxations")
    @classmethod
    def relaxations_must_be_unique(
        cls, value: list[RelaxationName]
    ) -> list[RelaxationName]:
        return _require_unique(value, "applied_relaxations")

    @model_validator(mode="after")
    def passed_matches_blocking_violations(self) -> ValidationReport:
        has_blocking = any(item.blocking for item in self.violations)
        if self.passed and has_blocking:
            raise ValueError("passed cannot be true when a blocking violation is present")
        if not self.passed and not has_blocking:
            raise ValueError("passed cannot be false unless a blocking violation is present")
        object.__setattr__(
            self,
            "unrestricted_passed",
            self.passed and not self.applied_relaxations,
        )
        return self


class RevisionRequest(ContractModel):
    """Orchestrator request that names the component to revise and why."""

    target: RevisionTarget
    requested_by: Literal["orchestrator"]
    reason: NonEmptyStr
    affected_fields: list[FieldName] = Field(min_length=1)
    violation_codes: list[ViolationCode] = Field(default_factory=list)
    round: int = Field(ge=1, le=3)
    preserve_fields: list[FieldName] = Field(default_factory=list)

    @field_validator("affected_fields", "preserve_fields", "violation_codes")
    @classmethod
    def lists_must_be_unique(cls, value: list[str]) -> list[str]:
        return _require_unique(value, "list")

    @model_validator(mode="after")
    def affected_and_preserve_must_not_overlap(self) -> RevisionRequest:
        overlap = sorted(set(self.affected_fields) & set(self.preserve_fields))
        if overlap:
            raise ValueError(
                "affected_fields and preserve_fields must not overlap: "
                + ", ".join(overlap)
            )
        return self
