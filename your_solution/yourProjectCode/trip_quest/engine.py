"""Deterministic validation engine for logistics, itineraries, and eligibility."""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Iterable

from trip_quest.contracts import (
    ALLOWED_RELAXATIONS,
    DestinationEligibility,
    FeasibilityAssessment,
    ItineraryProposal,
    LogisticsProposal,
    RelaxationName,
    ValidationReport,
    Violation,
)
from trip_quest.costs import (
    UncomputableCost,
    clock_to_minutes,
    compute_budget,
    minutes_to_clock,
    traveler_windows,
    trip_dates,
    trip_nights,
)
from trip_quest.product_policy import (
    CATALOG_DEPARTURE_CODE,
    SHABBAT_POLICY_CODE,
    catalog_departure,
    shabbat_overlap,
)
from trip_quest.data_access import (
    World,
    activity_hours,
    filter_hotels,
    filter_transport,
    get_activity,
    get_destination,
    get_document,
    get_hotel,
    get_transport,
    load_world,
    weekday_code,
)

RelaxSet = set[str]


def normalize_relaxations(relax: Iterable[str] | None) -> list[RelaxationName]:
    """Accept only the documented relaxation names, in a stable order."""

    if not relax:
        return []
    unknown = sorted({item for item in relax if item not in ALLOWED_RELAXATIONS})
    if unknown:
        allowed = ", ".join(ALLOWED_RELAXATIONS)
        raise ValueError(
            "Unknown relaxation names: "
            + ", ".join(unknown)
            + f". Allowed: {allowed}."
        )
    return [name for name in ALLOWED_RELAXATIONS if name in set(relax)]


def _violation(
    code: str,
    message: str,
    constraint: str,
    evidence: str,
    *,
    blocking: bool = True,
    traveler_ids: list[str] | None = None,
    item_ids: list[str] | None = None,
) -> Violation:
    return Violation(
        code=code,
        message=message,
        blocking=blocking,
        constraint=constraint,
        evidence=evidence,
        traveler_ids=traveler_ids or [],
        item_ids=item_ids or [],
    )


def _add_months(value: date, months: int) -> date:
    year, month = divmod(value.month - 1 + months, 12)
    year += value.year
    month += 1
    return date(year, month, min(value.day, calendar.monthrange(year, month)[1]))


def _scenario_travelers(scenario: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {traveler["id"]: traveler for traveler in scenario["travelers"]}


def _active_travelers(
    scenario: dict[str, Any],
    traveler_ids: Iterable[str] | None,
) -> list[str]:
    if traveler_ids is None:
        return [traveler["id"] for traveler in scenario["travelers"]]
    return list(traveler_ids)


def _passport_reasons(
    world: World,
    scenario: dict[str, Any],
    destination: str,
    traveler_ids: list[str],
) -> list[str]:
    info = get_destination(world, destination)
    if info is None or not info.get("passport"):
        return []

    rule = info["passport"]
    end = date.fromisoformat(scenario["trip"]["end_date"])
    travelers = _scenario_travelers(scenario)
    reasons: list[str] = []
    for traveler_id in traveler_ids:
        traveler = travelers.get(traveler_id)
        if traveler is None:
            continue
        expires = date.fromisoformat(traveler["passport_expires"])
        if rule["type"] == "schengen":
            needed = _add_months(end, rule["min_validity_months_after_departure"])
            if expires < needed:
                reasons.append(
                    f"{traveler_id} passport expires {expires.isoformat()}, "
                    f"Athens requires validity through {needed.isoformat()} "
                    f"(3 months after trip end {end.isoformat()})."
                )
        elif rule["type"] == "valid_through_stay" and expires < end:
            reasons.append(
                f"{traveler_id} passport expires {expires.isoformat()}, "
                f"London requires validity through the stay ending {end.isoformat()}."
            )
    return reasons


def assess_destination_eligibility(
    scenario: dict[str, Any],
    *,
    world: World | None = None,
    traveler_ids: list[str] | None = None,
    relax: RelaxSet | None = None,
) -> list[DestinationEligibility]:
    """Return preliminary eligibility for each allowed destination.

    Eligibility is not proof that a complete feasible trip exists.
    """

    world = world or load_world()
    applied = set(normalize_relaxations(relax))
    active = _active_travelers(scenario, traveler_ids)
    travelers = _scenario_travelers(scenario)
    start_day = weekday_code(scenario["trip"]["start_date"])
    end_day = weekday_code(scenario["trip"]["end_date"])
    results: list[DestinationEligibility] = []

    for destination in scenario["destinations_allowed"]:
        reasons: list[str] = []
        info = get_destination(world, destination)
        if info is None:
            reasons.append(f"{destination} is not in the supplied destination rules.")
            results.append(
                DestinationEligibility(
                    destination=destination, eligible=False, reasons=reasons
                )
            )
            continue

        if scenario.get("abroad_only") and not info["abroad"] and "abroad_only" not in applied:
            reasons.append(f"{destination} is domestic, but this scenario requires abroad_only.")

        if "passport" not in applied:
            reasons.extend(_passport_reasons(world, scenario, destination, active))

        for doc_id in info.get("documents", []):
            if get_document(world, doc_id) is None:
                reasons.append(f"Required document {doc_id} is missing from the supplied rules.")

        outbound = [
            item
            for item in filter_transport(world, city=destination, direction="outbound")
            if start_day in item["days"]
        ]
        inbound = [
            item
            for item in filter_transport(world, city=destination, direction="return")
            if end_day in item["days"]
        ]
        if not outbound:
            reasons.append(
                f"No outbound transport to {destination} operates on {start_day}."
            )
        if not inbound:
            reasons.append(
                f"No return transport from {destination} operates on {end_day}."
            )

        hotels = filter_hotels(world, city=destination)
        for traveler_id in active:
            traveler = travelers.get(traveler_id)
            if traveler is None or traveler.get("max_steps") is None:
                continue
            accessible = [
                hotel for hotel in hotels if hotel["steps"] <= traveler["max_steps"]
            ]
            if not accessible:
                reasons.append(
                    f"No {destination} hotel has steps <= {traveler['max_steps']} "
                    f"for {traveler_id}."
                )

        results.append(
            DestinationEligibility(
                destination=destination,
                eligible=not reasons,
                reasons=reasons,
            )
        )
    return results


def _report(
    *,
    scope: str,
    violations: list[Violation],
    computed_budget=None,
    destination_eligibility: list[DestinationEligibility] | None = None,
    applied_relaxations: list[RelaxationName] | None = None,
    arrival_ready_time: str | None = None,
    latest_leave_time: str | None = None,
    traveler_arrival_ready_times: dict[str, str] | None = None,
    traveler_latest_leave_times: dict[str, str] | None = None,
    remaining_group_budget_ils: int | None = None,
    remaining_personal_budget_ils: dict[str, int] | None = None,
    feasibility_assessment: FeasibilityAssessment | None = None,
) -> ValidationReport:
    blocking = [item for item in violations if item.blocking]
    return ValidationReport(
        scope=scope,
        passed=not blocking,
        violations=violations,
        computed_budget=computed_budget,
        destination_eligibility=destination_eligibility or [],
        applied_relaxations=applied_relaxations or [],
        arrival_ready_time=arrival_ready_time,
        latest_leave_time=latest_leave_time,
        traveler_arrival_ready_times=traveler_arrival_ready_times,
        traveler_latest_leave_times=traveler_latest_leave_times,
        remaining_group_budget_ils=remaining_group_budget_ils,
        remaining_personal_budget_ils=remaining_personal_budget_ils,
        feasibility_assessment=feasibility_assessment,
    )


def _clock_windows(windows: dict[str, int]) -> dict[str, str]:
    clocks: dict[str, str] = {}
    for traveler_id, value in windows.items():
        try:
            clocks[traveler_id] = minutes_to_clock(value)
        except UncomputableCost:
            continue
    return clocks


def _budget_violations(
    scenario: dict[str, Any],
    travelers: dict[str, dict[str, Any]],
    computed,
    applied: set[str],
    *,
    scope_label: str,
) -> list[Violation]:
    blocking = "budget" not in applied
    violations: list[Violation] = []
    if computed.total > scenario["group_budget_ils"]:
        overage = computed.total - scenario["group_budget_ils"]
        violations.append(
            _violation(
                "GROUP_BUDGET",
                "Verified cost exceeds the group budget.",
                "budget",
                (
                    f"{scope_label} total {computed.total} > group budget "
                    f"{scenario['group_budget_ils']} by {overage}."
                ),
                blocking=blocking,
            )
        )
    for traveler_id, cost in computed.per_traveler.items():
        cap = travelers[traveler_id]["personal_budget_ils"]
        if cap is not None and cost > cap:
            violations.append(
                _violation(
                    "PERSONAL_BUDGET",
                    "Verified personal cost exceeds a traveler's personal budget.",
                    "budget",
                    f"{traveler_id} cost {cost} > personal budget {cap} by {cost - cap}.",
                    blocking=blocking,
                    traveler_ids=[traveler_id],
                )
            )
    return violations


def _remaining_budgets(
    scenario: dict[str, Any],
    budget,
) -> tuple[int, dict[str, int]]:
    remaining_group = scenario["group_budget_ils"] - budget.total
    remaining_personal: dict[str, int] = {}
    travelers = _scenario_travelers(scenario)
    for traveler_id, cost in budget.per_traveler.items():
        cap = travelers[traveler_id]["personal_budget_ils"]
        if cap is not None:
            remaining_personal[traveler_id] = cap - cost
    return remaining_group, remaining_personal


def _check_travelers(
    scenario: dict[str, Any],
    traveler_ids: list[str],
    relax: RelaxSet,
    violations: list[Violation],
) -> None:
    known = _scenario_travelers(scenario)
    unknown = [traveler_id for traveler_id in traveler_ids if traveler_id not in known]
    if unknown:
        violations.append(
            _violation(
                "TRAVELER_UNKNOWN",
                "The proposal includes travelers who are not in the scenario.",
                "traveler_membership",
                f"Unknown traveler IDs: {', '.join(unknown)}.",
                traveler_ids=unknown,
            )
        )
    missing = [traveler_id for traveler_id in known if traveler_id not in traveler_ids]
    if missing:
        relaxed = "everyone_travels" in relax
        violations.append(
            _violation(
                "EVERYONE_TRAVELS",
                "Every scenario traveler must be included unless everyone_travels is relaxed.",
                "everyone_travels",
                f"Missing travelers: {', '.join(missing)}.",
                blocking=not relaxed,
                traveler_ids=missing,
            )
        )


def validate_logistics(
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    *,
    world: World | None = None,
    relax: RelaxSet | None = None,
) -> ValidationReport:
    """Validate a logistics proposal and compute verified non-activity costs."""

    world = world or load_world()
    applied_relaxations = normalize_relaxations(relax)
    relax = set(applied_relaxations)
    violations: list[Violation] = []
    travelers = _scenario_travelers(scenario)
    eligibility = assess_destination_eligibility(
        scenario, world=world, traveler_ids=logistics.traveler_ids, relax=relax
    )

    info = get_destination(world, logistics.destination)
    if info is None or logistics.destination not in scenario["destinations_allowed"]:
        violations.append(
            _violation(
                "DESTINATION_NOT_ALLOWED",
                "The chosen destination is not allowed for this scenario.",
                "destination",
                f"destination={logistics.destination}, allowed={scenario['destinations_allowed']}.",
                item_ids=[logistics.destination],
            )
        )
    else:
        match = next(
            (item for item in eligibility if item.destination == logistics.destination),
            None,
        )
        if match and not match.eligible:
            for reason in match.reasons:
                code = "ABROAD_ONLY" if "abroad_only" in reason else (
                    "PASSPORT_INVALID" if "passport" in reason else "DESTINATION_INELIGIBLE"
                )
                violations.append(
                    _violation(
                        code,
                        "The chosen destination fails a preliminary eligibility check.",
                        "destination_eligibility",
                        reason,
                        item_ids=[logistics.destination],
                    )
                )
        if "abroad_only" in relax and scenario.get("abroad_only") and info and not info["abroad"]:
            violations.append(
                _violation(
                    "ABROAD_ONLY",
                    "The chosen destination is domestic, but this scenario requires abroad_only.",
                    "abroad_only",
                    f"{logistics.destination} is domestic; abroad_only was relaxed.",
                    blocking=False,
                    item_ids=[logistics.destination],
                )
            )
        if "passport" in relax:
            for reason in _passport_reasons(
                world, scenario, logistics.destination, logistics.traveler_ids
            ):
                violations.append(
                    _violation(
                        "PASSPORT_INVALID",
                        "A traveler passport does not meet the destination rule.",
                        "passport",
                        reason,
                        blocking=False,
                        item_ids=[logistics.destination],
                    )
                )

    _check_travelers(scenario, logistics.traveler_ids, relax, violations)
    active = set(logistics.traveler_ids)
    start = scenario["trip"]["start_date"]
    end = scenario["trip"]["end_date"]
    seen: dict[tuple[str, str], list[str]] = {}

    for ticket in logistics.transport:
        record = get_transport(world, ticket.transport_id)
        if record is None:
            violations.append(
                _violation(
                    "TRANSPORT_UNKNOWN",
                    "A transport ID is not in the supplied package.",
                    "grounding",
                    f"{ticket.transport_id} was not found in transport.json.",
                    item_ids=[ticket.transport_id],
                )
            )
            continue
        if record["city"] != logistics.destination:
            violations.append(
                _violation(
                    "TRANSPORT_DESTINATION_MISMATCH",
                    "A transport option belongs to a different destination.",
                    "transport",
                    f"{ticket.transport_id} city is {record['city']}, plan destination is {logistics.destination}.",
                    item_ids=[ticket.transport_id],
                )
            )
            continue
        expected_date = start if record["direction"] == "outbound" else end
        if ticket.date != expected_date:
            violations.append(
                _violation(
                    "TRANSPORT_DATE",
                    "A ticket date does not match the trip start or end date.",
                    "transport",
                    f"{ticket.transport_id} is dated {ticket.date}, expected {expected_date}.",
                    item_ids=[ticket.transport_id],
                )
            )
        weekday = weekday_code(ticket.date)
        if weekday not in record["days"]:
            violations.append(
                _violation(
                    "TRANSPORT_UNAVAILABLE",
                    "A transport option does not operate on the selected date.",
                    "transport",
                    f"{ticket.transport_id} days={record['days']}, date={ticket.date} ({weekday}).",
                    item_ids=[ticket.transport_id],
                )
            )
        extra = [traveler_id for traveler_id in ticket.traveler_ids if traveler_id not in active]
        if extra:
            violations.append(
                _violation(
                    "TRAVELER_NOT_IN_PLAN",
                    "A ticket includes a traveler who is not in the logistics traveler set.",
                    "traveler_membership",
                    f"{ticket.transport_id} includes {', '.join(extra)}.",
                    traveler_ids=extra,
                    item_ids=[ticket.transport_id],
                )
            )
        for traveler_id in ticket.traveler_ids:
            if traveler_id in active:
                seen.setdefault((traveler_id, record["direction"]), []).append(ticket.transport_id)

    for traveler_id in logistics.traveler_ids:
        for direction in ("outbound", "return"):
            tickets = seen.get((traveler_id, direction), [])
            if len(tickets) != 1:
                violations.append(
                    _violation(
                        "TRANSPORT_TICKET_COUNT",
                        "Each traveler needs exactly one outbound ticket and one return ticket.",
                        "transport",
                        f"{traveler_id} has {len(tickets)} {direction} tickets: {tickets or ['none']}.",
                        traveler_ids=[traveler_id],
                        item_ids=tickets,
                    )
                )

    beds: dict[tuple[str, str], list[str]] = {}
    nights = trip_nights(scenario)
    for stay in logistics.lodging:
        hotel = get_hotel(world, stay.hotel_id)
        if hotel is None:
            violations.append(
                _violation(
                    "HOTEL_UNKNOWN",
                    "A hotel ID is not in the supplied package.",
                    "grounding",
                    f"{stay.hotel_id} was not found in hotels.json.",
                    item_ids=[stay.hotel_id],
                )
            )
            continue
        if hotel["city"] != logistics.destination:
            violations.append(
                _violation(
                    "HOTEL_DESTINATION_MISMATCH",
                    "A hotel belongs to a different destination.",
                    "lodging",
                    f"{stay.hotel_id} city is {hotel['city']}, plan destination is {logistics.destination}.",
                    item_ids=[stay.hotel_id],
                )
            )
            continue
        stay_nights = []
        cursor = date.fromisoformat(stay.check_in)
        checkout = date.fromisoformat(stay.check_out)
        while cursor < checkout:
            stay_nights.append(cursor.isoformat())
            cursor = date.fromordinal(cursor.toordinal() + 1)
        for room in stay.rooms:
            capacity = world.rules["room_types"][room.room_type]
            if room.room_type not in hotel["room_price_per_night"]:
                violations.append(
                    _violation(
                        "ROOM_TYPE_UNAVAILABLE",
                        "The hotel does not offer the selected room type.",
                        "lodging",
                        f"{stay.hotel_id} has no {room.room_type} price.",
                        item_ids=[stay.hotel_id],
                    )
                )
            if len(room.traveler_ids) > capacity:
                violations.append(
                    _violation(
                        "ROOM_CAPACITY",
                        "A room has more travelers than its capacity.",
                        "lodging",
                        f"{room.room_type} capacity is {capacity}, assigned {room.traveler_ids}.",
                        traveler_ids=list(room.traveler_ids),
                        item_ids=[stay.hotel_id],
                    )
                )
            extra = [traveler_id for traveler_id in room.traveler_ids if traveler_id not in active]
            if extra:
                violations.append(
                    _violation(
                        "TRAVELER_NOT_IN_PLAN",
                        "A room includes a traveler who is not in the logistics traveler set.",
                        "traveler_membership",
                        f"{stay.hotel_id} room includes {', '.join(extra)}.",
                        traveler_ids=extra,
                        item_ids=[stay.hotel_id],
                    )
                )
            for traveler_id in room.traveler_ids:
                traveler = travelers.get(traveler_id)
                if traveler and traveler.get("max_steps") is not None and hotel["steps"] > traveler["max_steps"]:
                    violations.append(
                        _violation(
                            "HOTEL_STEPS",
                            "A traveler cannot use a hotel whose steps exceed max_steps.",
                            "max_steps",
                            f"{traveler_id} max_steps={traveler['max_steps']}, {stay.hotel_id} steps={hotel['steps']}.",
                            traveler_ids=[traveler_id],
                            item_ids=[stay.hotel_id],
                        )
                    )
                if traveler_id in active:
                    for night in stay_nights:
                        beds.setdefault((traveler_id, night), []).append(stay.hotel_id)

    for traveler_id in logistics.traveler_ids:
        for night in nights:
            assigned = beds.get((traveler_id, night), [])
            if len(assigned) != 1:
                violations.append(
                    _violation(
                        "LODGING_NIGHT_COVERAGE",
                        "Each traveler needs exactly one bed on every trip night.",
                        "lodging",
                        f"{traveler_id} has {len(assigned)} beds on {night}: {assigned or ['none']}.",
                        traveler_ids=[traveler_id],
                        item_ids=assigned,
                    )
                )

    assigned_docs: dict[str, set[str]] = {}
    for assignment in logistics.documents:
        document = get_document(world, assignment.doc_id)
        if document is None:
            violations.append(
                _violation(
                    "DOCUMENT_UNKNOWN",
                    "A document ID is not in the supplied rules.",
                    "grounding",
                    f"{assignment.doc_id} was not found in rules.json.",
                    item_ids=[assignment.doc_id],
                )
            )
            continue
        assigned_docs.setdefault(assignment.doc_id, set()).update(assignment.traveler_ids)
    if info is not None:
        for doc_id in info.get("documents", []):
            missing = [
                traveler_id
                for traveler_id in logistics.traveler_ids
                if traveler_id not in assigned_docs.get(doc_id, set())
            ]
            if missing:
                violations.append(
                    _violation(
                        "DOCUMENT_MISSING",
                        "A required destination document is missing for one or more travelers.",
                        "documents",
                        f"{doc_id} is required for {logistics.destination}; missing for {', '.join(missing)}.",
                        traveler_ids=missing,
                        item_ids=[doc_id],
                    )
                )

    computed = None
    remaining_group = None
    remaining_personal = None
    try:
        computed = compute_budget(world, scenario, logistics)
        remaining_group, remaining_personal = _remaining_budgets(scenario, computed)
        violations.extend(
            _budget_violations(
                scenario, travelers, computed, relax, scope_label="logistics"
            )
        )
    except UncomputableCost as exc:
        violations.append(
            _violation(
                "BUDGET_UNCOMPUTABLE",
                "The engine could not compute a verified budget from the supplied records.",
                "budget",
                str(exc),
            )
        )

    arrive_ready, latest_leave = traveler_windows(world, logistics)
    traveler_arrival = _clock_windows(arrive_ready)
    traveler_leave = _clock_windows(latest_leave)
    arrival_clock = None
    leave_clock = None
    if arrive_ready:
        try:
            arrival_clock = minutes_to_clock(max(arrive_ready.values()))
        except UncomputableCost:
            arrival_clock = None
    if latest_leave:
        try:
            leave_clock = minutes_to_clock(min(latest_leave.values()))
        except UncomputableCost:
            leave_clock = None

    return _report(
        scope="logistics",
        violations=violations,
        computed_budget=computed,
        destination_eligibility=eligibility,
        applied_relaxations=applied_relaxations,
        arrival_ready_time=arrival_clock,
        latest_leave_time=leave_clock,
        traveler_arrival_ready_times=traveler_arrival or None,
        traveler_latest_leave_times=traveler_leave or None,
        remaining_group_budget_ils=remaining_group,
        remaining_personal_budget_ils=remaining_personal,
    )


def _preference_observations(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
) -> list[Violation]:
    observations: list[Violation] = []
    travelers = _scenario_travelers(scenario)
    nature = {traveler_id: 0 for traveler_id in logistics.traveler_ids}
    nightlife = {traveler_id: 0 for traveler_id in logistics.traveler_ids}
    for day in itinerary.days:
        for item in day.items:
            activity = get_activity(world, item.activity_id)
            if activity is None:
                continue
            for traveler_id in item.traveler_ids:
                if traveler_id in nature:
                    nature[traveler_id] += activity["category"] == "nature"
                    nightlife[traveler_id] += activity["category"] == "nightlife"

    # Wishes are read from every traveler in the scenario, not from fixed IDs,
    # so the check keeps working for any scenario JSON.
    for traveler_id in logistics.traveler_ids:
        traveler = travelers.get(traveler_id)
        if not traveler:
            continue
        wishes = traveler.get("wishes") or []
        who = traveler_id.capitalize()
        if "טבע" in wishes and nature.get(traveler_id, 0) == 0:
            observations.append(
                _violation(
                    "WISH_NATURE_UNMET",
                    f"{who} asked for nature, and the candidate plan has no nature activity for them.",
                    "wish",
                    "Wish 'טבע' is a soft preference, not a hard constraint.",
                    blocking=False,
                    traveler_ids=[traveler_id],
                )
            )
        if "שקט" in wishes:
            for stay in logistics.lodging:
                hotel = get_hotel(world, stay.hotel_id)
                assigned = any(traveler_id in room.traveler_ids for room in stay.rooms)
                if hotel and assigned and not hotel.get("quiet"):
                    observations.append(
                        _violation(
                            "WISH_QUIET_UNMET",
                            f"{who} asked for quiet lodging, and the selected hotel is not quiet.",
                            "wish",
                            f"{stay.hotel_id}.quiet is false.",
                            blocking=False,
                            traveler_ids=[traveler_id],
                            item_ids=[stay.hotel_id],
                        )
                    )
        if "חיי לילה" in wishes and nightlife.get(traveler_id, 0) == 0:
            observations.append(
                _violation(
                    "WISH_NIGHTLIFE_UNMET",
                    f"{who} asked for nightlife, and the candidate plan has no nightlife activity for them.",
                    "wish",
                    "Wish 'חיי לילה' is a soft preference, not a hard constraint.",
                    blocking=False,
                    traveler_ids=[traveler_id],
                )
            )
    return observations


def validate_plan(
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    *,
    world: World | None = None,
    relax: RelaxSet | None = None,
) -> ValidationReport:
    """Validate a combined logistics and itinerary candidate."""

    world = world or load_world()
    applied_relaxations = normalize_relaxations(relax)
    relax = set(applied_relaxations)
    logistics_report = validate_logistics(
        scenario, logistics, world=world, relax=relax
    )
    violations = [
        item
        for item in logistics_report.violations
        if item.constraint != "budget"
    ]
    travelers = _scenario_travelers(scenario)
    active = set(logistics.traveler_ids)

    if itinerary.destination != logistics.destination:
        violations.append(
            _violation(
                "DESTINATION_MISMATCH",
                "The itinerary destination does not match the logistics destination.",
                "destination",
                f"logistics={logistics.destination}, itinerary={itinerary.destination}.",
                item_ids=[logistics.destination, itinerary.destination],
            )
        )

    expected_dates = trip_dates(scenario)
    seen_dates = [day.date for day in itinerary.days]
    missing_dates = [value for value in expected_dates if value not in seen_dates]
    extra_dates = [value for value in seen_dates if value not in expected_dates]
    if missing_dates:
        violations.append(
            _violation(
                "TRIP_DATES_MISSING",
                "The itinerary does not cover every trip date.",
                "days",
                f"Missing dates: {', '.join(missing_dates)}.",
            )
        )
    if extra_dates:
        violations.append(
            _violation(
                "TRIP_DATES_EXTRA",
                "The itinerary includes dates outside the trip.",
                "days",
                f"Unexpected dates: {', '.join(extra_dates)}.",
            )
        )

    arrive_ready, latest_leave = traveler_windows(world, logistics)
    start = scenario["trip"]["start_date"]
    end = scenario["trip"]["end_date"]
    busy: dict[tuple[str, str], list[tuple[int, int, str]]] = {}

    for day in itinerary.days:
        weekday = weekday_code(day.date)
        for item in day.items:
            activity = get_activity(world, item.activity_id)
            if activity is None:
                violations.append(
                    _violation(
                        "ACTIVITY_UNKNOWN",
                        "An activity ID is not in the supplied package.",
                        "grounding",
                        f"{item.activity_id} was not found in activities.json.",
                        item_ids=[item.activity_id],
                    )
                )
                continue
            if activity["city"] != logistics.destination:
                violations.append(
                    _violation(
                        "ACTIVITY_DESTINATION_MISMATCH",
                        "An activity belongs to a different destination.",
                        "activity",
                        f"{item.activity_id} city is {activity['city']}, plan destination is {logistics.destination}.",
                        item_ids=[item.activity_id],
                    )
                )
                continue
            start_min = clock_to_minutes(item.start)
            end_min = clock_to_minutes(item.end)
            if weekday not in activity["days"]:
                violations.append(
                    _violation(
                        "ACTIVITY_CLOSED_DAY",
                        "An activity is closed on the scheduled weekday.",
                        "opening_days",
                        f"{item.activity_id} days={activity['days']}, date={day.date} ({weekday}).",
                        traveler_ids=list(item.traveler_ids),
                        item_ids=[item.activity_id],
                    )
                )
            else:
                open_at, close_at = activity_hours(activity, weekday)
                if start_min < clock_to_minutes(open_at) or end_min > clock_to_minutes(close_at):
                    violations.append(
                        _violation(
                            "ACTIVITY_HOURS",
                            "An activity is scheduled outside its opening hours.",
                            "opening_hours",
                            (
                                f"{item.activity_id} on {day.date} is open {open_at}-{close_at}, "
                                f"plan is {item.start}-{item.end}."
                            ),
                            traveler_ids=list(item.traveler_ids),
                            item_ids=[item.activity_id],
                        )
                    )
                if end_min - start_min < activity["duration_min"]:
                    violations.append(
                        _violation(
                            "ACTIVITY_DURATION",
                            "An activity is shorter than its required minimum duration.",
                            "duration_min",
                            (
                                f"{item.activity_id} on {day.date} needs {activity['duration_min']} "
                                f"minutes, plan lasts {end_min - start_min}."
                            ),
                            traveler_ids=list(item.traveler_ids),
                            item_ids=[item.activity_id],
                        )
                    )
            boundary = shabbat_overlap(day.date, item.start, item.end)
            if boundary is not None:
                violations.append(
                    _violation(
                        SHABBAT_POLICY_CODE,
                        "A group activity overlaps the product Shabbat rest window.",
                        "product_policy",
                        (
                            f"{item.activity_id} on {day.date} runs {item.start}-{item.end}; {boundary}. "
                            "This is a product policy, not an official challenge rule."
                        ),
                        traveler_ids=list(item.traveler_ids),
                        item_ids=[item.activity_id],
                    )
                )
            departure = catalog_departure(activity)
            if departure is not None and item.start != departure["stated_departure"]:
                violations.append(
                    _violation(
                        CATALOG_DEPARTURE_CODE,
                        "The scheduled start differs from the departure clock stated in the catalog note.",
                        "catalog_note",
                        (
                            f"{item.activity_id} note states departure {departure['stated_departure']}; "
                            f"plan starts {item.start}. The note is catalog text, not an official validator rule."
                        ),
                        traveler_ids=list(item.traveler_ids),
                        item_ids=[item.activity_id],
                        blocking=False,
                    )
                )

            extra = [traveler_id for traveler_id in item.traveler_ids if traveler_id not in active]
            if extra:
                violations.append(
                    _violation(
                        "TRAVELER_NOT_IN_PLAN",
                        "An activity includes a traveler who is not in the logistics traveler set.",
                        "traveler_membership",
                        f"{item.activity_id} includes {', '.join(extra)}.",
                        traveler_ids=extra,
                        item_ids=[item.activity_id],
                    )
                )

            for traveler_id in item.traveler_ids:
                traveler = travelers.get(traveler_id)
                if traveler is None:
                    continue
                if traveler.get("max_steps") is not None and activity["steps"] > traveler["max_steps"]:
                    violations.append(
                        _violation(
                            "ACTIVITY_STEPS",
                            "A traveler cannot join an activity whose steps exceed max_steps.",
                            "max_steps",
                            f"{traveler_id} max_steps={traveler['max_steps']}, {item.activity_id} steps={activity['steps']}.",
                            traveler_ids=[traveler_id],
                            item_ids=[item.activity_id],
                        )
                    )
                if (
                    traveler.get("dietary") == "vegetarian"
                    and activity["category"] == "food"
                    and not activity.get("vegetarian_ok")
                ):
                    violations.append(
                        _violation(
                            "DIETARY_VEGETARIAN",
                            "A vegetarian traveler was assigned to a food activity that is not vegetarian-ok.",
                            "dietary",
                            f"{traveler_id} is vegetarian, {item.activity_id} vegetarian_ok={activity.get('vegetarian_ok')}.",
                            traveler_ids=[traveler_id],
                            item_ids=[item.activity_id],
                        )
                    )
                if day.date == start and traveler_id in arrive_ready and start_min < arrive_ready[traveler_id]:
                    violations.append(
                        _violation(
                            "ARRIVAL_WINDOW",
                            "An arrival-day activity starts before the traveler can reach the destination.",
                            "timing",
                            f"{traveler_id} is ready at {minutes_to_clock(arrive_ready[traveler_id])}, {item.activity_id} starts at {item.start}.",
                            traveler_ids=[traveler_id],
                            item_ids=[item.activity_id],
                        )
                    )
                if day.date == end and traveler_id in latest_leave and end_min > latest_leave[traveler_id]:
                    violations.append(
                        _violation(
                            "DEPARTURE_WINDOW",
                            "A return-day activity ends after the traveler must leave for departure.",
                            "timing",
                            f"{traveler_id} must leave by {minutes_to_clock(latest_leave[traveler_id])}, {item.activity_id} ends at {item.end}.",
                            traveler_ids=[traveler_id],
                            item_ids=[item.activity_id],
                        )
                    )
                for busy_start, busy_end, busy_id in busy.get((traveler_id, day.date), []):
                    if start_min < busy_end and busy_start < end_min:
                        violations.append(
                            _violation(
                                "ACTIVITY_OVERLAP",
                                "A traveler is assigned to two overlapping activities.",
                                "overlap",
                                f"{traveler_id} overlaps {busy_id} and {item.activity_id} on {day.date}.",
                                traveler_ids=[traveler_id],
                                item_ids=[busy_id, item.activity_id],
                            )
                        )
                busy.setdefault((traveler_id, day.date), []).append(
                    (start_min, end_min, item.activity_id)
                )

    computed = None
    remaining_group = None
    remaining_personal = None
    try:
        computed = compute_budget(world, scenario, logistics, itinerary)
        remaining_group, remaining_personal = _remaining_budgets(scenario, computed)
        violations.extend(
            _budget_violations(
                scenario, travelers, computed, relax, scope_label="plan"
            )
        )
    except UncomputableCost as exc:
        violations.append(
            _violation(
                "BUDGET_UNCOMPUTABLE",
                "The engine could not compute a verified budget from the supplied records.",
                "budget",
                str(exc),
            )
        )

    violations.extend(
        _preference_observations(world, scenario, logistics, itinerary)
    )
    return _report(
        scope="full_plan",
        violations=violations,
        computed_budget=computed,
        destination_eligibility=logistics_report.destination_eligibility,
        applied_relaxations=applied_relaxations,
        arrival_ready_time=logistics_report.arrival_ready_time,
        latest_leave_time=logistics_report.latest_leave_time,
        traveler_arrival_ready_times=logistics_report.traveler_arrival_ready_times,
        traveler_latest_leave_times=logistics_report.traveler_latest_leave_times,
        remaining_group_budget_ils=remaining_group,
        remaining_personal_budget_ils=remaining_personal,
    )


def assess_feasibility(
    scenario: dict[str, Any],
    *,
    world: World | None = None,
    logistics: LogisticsProposal | None = None,
    itinerary: ItineraryProposal | None = None,
    relax: RelaxSet | None = None,
) -> ValidationReport:
    """Return destination evidence and, if a full candidate exists, its verification.

    A failed candidate or incomplete search is not treated as proven infeasibility.
    """

    world = world or load_world()
    applied_relaxations = normalize_relaxations(relax)
    relax = set(applied_relaxations)
    eligibility = assess_destination_eligibility(scenario, world=world, relax=relax)
    plan_report = None
    if logistics is not None and itinerary is not None:
        plan_report = validate_plan(
            scenario, logistics, itinerary, world=world, relax=relax
        )

    if plan_report is not None and plan_report.unrestricted_passed:
        outcome = "verified_feasible"
        summary = "The supplied candidate passed the deterministic hard-constraint checks."
        violations: list[Violation] = []
        computed = plan_report.computed_budget
    elif plan_report is not None and plan_report.passed and applied_relaxations:
        outcome = "verified_under_relaxations"
        summary = (
            "The supplied candidate passed only under the applied relaxations. "
            "This is not unrestricted verified_feasible status."
        )
        violations = [item for item in plan_report.violations if not item.blocking]
        computed = plan_report.computed_budget
    elif all(not item.eligible for item in eligibility):
        outcome = "evidence_supported_infeasible"
        summary = (
            "Every allowed destination failed preliminary eligibility checks. "
            "This is destination-level evidence, not a claim that every itinerary was searched."
        )
        violations = [
            _violation(
                "NO_ELIGIBLE_DESTINATION",
                "No allowed destination passed the preliminary eligibility checks.",
                "destination_eligibility",
                "; ".join(
                    f"{item.destination}: {', '.join(item.reasons)}" for item in eligibility
                ),
            )
        ]
        computed = None if plan_report is None else plan_report.computed_budget
    else:
        outcome = "insufficient_evidence"
        summary = (
            "At least one destination remains eligible, but no verified complete plan "
            "was supplied. A failed candidate is not proof of infeasibility."
        )
        if plan_report is None:
            violations = [
                _violation(
                    "FEASIBILITY_INCOMPLETE",
                    "Feasibility cannot be decided from destination screening alone.",
                    "feasibility",
                    "No complete candidate plan was supplied for verification.",
                )
            ]
        else:
            violations = [item for item in plan_report.violations if item.blocking]
        computed = None if plan_report is None else plan_report.computed_budget

    assessment = FeasibilityAssessment(
        outcome=outcome,
        destination_eligibility=eligibility,
        summary=summary,
        applied_relaxations=applied_relaxations,
    )
    if outcome == "verified_under_relaxations" and not violations:
        violations = [
            _violation(
                "RELAXED_CONSTRAINTS_APPLIED",
                "The candidate passed only because one or more constraints were relaxed.",
                "feasibility",
                "Applied relaxations: " + ", ".join(applied_relaxations) + ".",
                blocking=False,
            )
        ]
    return _report(
        scope="feasibility",
        violations=violations,
        computed_budget=computed,
        destination_eligibility=eligibility,
        applied_relaxations=applied_relaxations,
        arrival_ready_time=None if plan_report is None else plan_report.arrival_ready_time,
        latest_leave_time=None if plan_report is None else plan_report.latest_leave_time,
        traveler_arrival_ready_times=None if plan_report is None else plan_report.traveler_arrival_ready_times,
        traveler_latest_leave_times=None if plan_report is None else plan_report.traveler_latest_leave_times,
        remaining_group_budget_ils=None if plan_report is None else plan_report.remaining_group_budget_ils,
        remaining_personal_budget_ils=None if plan_report is None else plan_report.remaining_personal_budget_ils,
        feasibility_assessment=assessment,
    )
