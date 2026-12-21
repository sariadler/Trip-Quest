"""Filtered contexts that the orchestrator sends to specialists and to itself.

The Stage 3 builders stay the base. Stage 4 adds orchestrator facts on top:
the planning brief, grounded candidate filtering (only operating transport,
per-traveler hotel accessibility), explicit scheduling windows per date,
verified remaining budgets, and exact revision feedback. No context exposes
the whole workflow state, and no specialist receives another specialist's
raw output.
"""

from __future__ import annotations

from typing import Any, Iterable

from trip_quest.agent_context import (
    build_advocate_context,
    build_itinerary_context,
    build_logistics_context,
)
from trip_quest.contracts import ItineraryProposal, LogisticsProposal, ValidationReport
from trip_quest.costs import clock_to_minutes, minutes_to_clock, traveler_windows, trip_dates
from trip_quest.data_access import (
    World,
    activity_hours,
    filter_activities,
    filter_hotels,
    filter_transport,
    weekday_code,
)
from trip_quest.feasibility import ScreeningResult
from trip_quest.orchestrator.quality import participation_facts, quality_flags
from trip_quest.orchestrator.routing import (
    ACTION_DESCRIPTIONS,
    blocking,
    owner,
    repeated_failure,
    violation_dates,
)

WISH_CODES = ("WISH_QUIET_UNMET", "WISH_NATURE_UNMET", "WISH_NIGHTLIFE_UNMET")


def _travelers(scenario: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in scenario["travelers"]}


def traveler_constraints(scenario: dict[str, Any], traveler_ids: Iterable[str] | None = None) -> list[dict]:
    wanted = set(traveler_ids) if traveler_ids is not None else None
    return [
        {
            "id": item["id"],
            "name": item["name"],
            "max_steps": item["max_steps"],
            "dietary": item["dietary"],
            "personal_budget_ils": item["personal_budget_ils"],
            "wishes": item["wishes"],
        }
        for item in scenario["travelers"]
        if wanted is None or item["id"] in wanted
    ]


def destination_facts(world: World, destination: str, scenario: dict[str, Any]) -> dict[str, Any]:
    travelers = _travelers(scenario)
    hotels = filter_hotels(world, city=destination)
    activities = filter_activities(world, city=destination)
    return {
        "quiet_hotels": [hotel["id"] for hotel in hotels if hotel.get("quiet")],
        "hotels_by_steps": {hotel["id"]: hotel["steps"] for hotel in hotels},
        "nature_activities": [a["id"] for a in activities if a["category"] == "nature"],
        "nightlife_activities": [a["id"] for a in activities if a["category"] == "nightlife"],
        "vegetarian_food": [
            a["id"] for a in activities if a["category"] == "food" and a.get("vegetarian_ok")
        ],
        "step_limited_travelers": {
            traveler_id: item["max_steps"]
            for traveler_id, item in travelers.items()
            if item.get("max_steps") is not None
        },
    }


# --------------------------------------------------------------------------
# Specialist contexts
# --------------------------------------------------------------------------


def logistics_context(
    scenario: dict[str, Any],
    world: World,
    track: Any,
    screening: ScreeningResult,
    brief: dict[str, Any],
    bounds: dict[str, Any],
) -> dict[str, Any]:
    payload = track.payload(scenario["scenario_id"])
    pending = track.pending or {}
    if pending.get("target") == "logistics":
        payload["revision"] = pending["revision_request"]
        if track.logistics is not None:
            payload["previous_proposal"] = track.logistics.model_dump()
    ctx = build_logistics_context(payload)

    allowed = list(track.destinations)
    travelers = _travelers(scenario)
    start, end = scenario["trip"]["start_date"], scenario["trip"]["end_date"]
    timing = world.rules["timing"]
    destinations = {}
    for destination in allowed:
        info = world.destinations[destination]
        outbound = []
        for record in filter_transport(world, city=destination, direction="outbound"):
            if weekday_code(start) in record["days"]:
                ready = clock_to_minutes(record["arrive"]) + info["transfer_min"]
                outbound.append({**record, "ready_for_activities_at": minutes_to_clock(ready)})
        inbound = []
        for record in filter_transport(world, city=destination, direction="return"):
            if weekday_code(end) in record["days"]:
                buffer = timing["flight_checkin_buffer_min"] if record["mode"] == "flight" else timing["bus_buffer_min"]
                leave = clock_to_minutes(record["depart"]) - buffer - info["transfer_min"]
                inbound.append({**record, "activities_must_end_by": minutes_to_clock(max(leave, 0))})
        hotels = []
        for hotel in filter_hotels(world, city=destination):
            blocked = [
                traveler_id
                for traveler_id in track.traveler_ids
                if travelers[traveler_id].get("max_steps") is not None
                and hotel["steps"] > travelers[traveler_id]["max_steps"]
            ]
            hotels.append({**hotel, "not_allowed_for_travelers": blocked})
        destinations[destination] = {
            "rules": ctx["destinations"][destination]["rules"],
            "outbound_operating_on_start_date": outbound,
            "return_operating_on_end_date": inbound,
            "hotels": hotels,
        }
    excluded = {
        item["destination"]: item
        for item in ctx["eligibility"]
        if item["destination"] not in allowed
    }
    ctx["destinations"] = destinations
    ctx["eligibility"] = [item for item in ctx["eligibility"] if item["destination"] in allowed]
    ctx["destinations_not_offered"] = {
        destination: [blocker.text() for blocker in screening.destinations[destination].blockers]
        or ["not selected in the orchestrator brief"]
        for destination in excluded
        if destination in screening.destinations
    }
    ctx["required_traveler_ids"] = list(track.traveler_ids)
    ctx["verified_package_bounds"] = bounds
    ctx["orchestrator_brief"] = {
        "priorities": brief.get("priorities", []),
        "logistics_guidance": brief.get("logistics_guidance", ""),
    }
    ctx["revision_feedback"] = pending.get("feedback") if pending.get("target") == "logistics" else None
    ctx["orchestrator_instructions"] = pending.get("instructions") if pending.get("target") == "logistics" else None
    ctx["notes"] = ctx["notes"] + [
        "Choose the destination only from destinations; the orchestrator did not offer the others.",
        "transport lists contain only records that operate on the trip dates.",
        "Never assign a traveler to a hotel whose not_allowed_for_travelers lists that traveler.",
        "traveler_ids must equal required_traveler_ids.",
        "verified_package_bounds is the Python-verified minimum logistics cost with zero activities; "
        "leave budget for meaningful activities.",
    ]
    return ctx


def schedulable_options(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
) -> dict[str, list[dict[str, Any]]]:
    """Per date: activities that fit, with the legal start window and who may join."""

    travelers = _travelers(scenario)
    arrive, leave = traveler_windows(world, logistics)
    start, end = scenario["trip"]["start_date"], scenario["trip"]["end_date"]
    options: dict[str, list[dict[str, Any]]] = {}
    for iso_date in trip_dates(scenario):
        weekday = weekday_code(iso_date)
        day_options = []
        for activity in filter_activities(world, city=logistics.destination):
            if weekday not in activity["days"]:
                continue
            open_at, close_at = activity_hours(activity, weekday)
            duration = activity["duration_min"]
            windows: dict[str, tuple[int, int]] = {}
            not_allowed: dict[str, str] = {}
            for traveler_id in logistics.traveler_ids:
                traveler = travelers[traveler_id]
                if traveler.get("max_steps") is not None and activity["steps"] > traveler["max_steps"]:
                    not_allowed[traveler_id] = f"steps {activity['steps']} > max_steps {traveler['max_steps']}"
                    continue
                if (
                    traveler.get("dietary") == "vegetarian"
                    and activity["category"] == "food"
                    and not activity.get("vegetarian_ok")
                ):
                    not_allowed[traveler_id] = "not vegetarian_ok"
                    continue
                begin, finish = clock_to_minutes(open_at), clock_to_minutes(close_at)
                if iso_date == start and traveler_id in arrive:
                    begin = max(begin, arrive[traveler_id])
                if iso_date == end and traveler_id in leave:
                    finish = min(finish, leave[traveler_id])
                if finish - begin < duration:
                    not_allowed[traveler_id] = "does not fit the arrival or leave window"
                    continue
                windows[traveler_id] = (begin, finish)
            if not windows:
                continue
            begin = max(item[0] for item in windows.values())
            finish = min(item[1] for item in windows.values())
            if finish - begin < duration:
                continue
            day_options.append(
                {
                    "activity_id": activity["id"],
                    "name": activity["name"],
                    "category": activity["category"],
                    "price_pp": activity["price_pp"],
                    "duration_min": duration,
                    "earliest_start": minutes_to_clock(begin),
                    "latest_start": minutes_to_clock(finish - duration),
                    "must_end_by": minutes_to_clock(finish),
                    "allowed_travelers": sorted(windows),
                    "not_allowed": not_allowed,
                    "quiet": activity.get("quiet"),
                }
            )
        options[iso_date] = day_options
    return options


def _option_index(options: dict[str, list[dict]]) -> dict[tuple[str, str], dict]:
    return {(date, item["activity_id"]): item for date, items in options.items() for item in items}


def revision_feedback(
    scenario: dict[str, Any],
    report: ValidationReport,
    itinerary: ItineraryProposal | None,
    options: dict[str, list[dict]] | None = None,
    world: World | None = None,
) -> list[dict[str, Any]]:
    """Exact, verified feedback for every blocking violation."""

    index = _option_index(options or {})
    travelers = _travelers(scenario)
    budget = report.computed_budget
    paid: dict[str, list[dict[str, Any]]] = {}
    for day in itinerary.days if itinerary else []:
        for item in day.items:
            price = (world.activities.get(item.activity_id) or {}).get("price_pp", 0) if world else 0
            if price > 0:
                for traveler_id in item.traveler_ids:
                    paid.setdefault(traveler_id, []).append(
                        {"date": day.date, "activity_id": item.activity_id, "price_pp": price}
                    )
    feedback = []
    for violation in blocking(report.violations):
        dates = violation_dates(violation, itinerary, scenario) if itinerary else []
        hint = ""
        extra: dict[str, Any] = {}
        code = violation.code
        if code in {"ACTIVITY_CLOSED_DAY", "ACTIVITY_HOURS", "ACTIVITY_DURATION", "ARRIVAL_WINDOW", "DEPARTURE_WINDOW"}:
            windows = []
            for date in dates:
                for activity_id in violation.item_ids:
                    option = index.get((date, activity_id))
                    windows.append(
                        f"{activity_id} on {date}: start {option['earliest_start']}-{option['latest_start']}, "
                        f"end by {option['must_end_by']}, full {option['duration_min']} minutes"
                        if option
                        else f"{activity_id} cannot be scheduled on {date}; choose from schedulable_options_by_date[{date}]"
                    )
            hint = "; ".join(windows)
        elif code in {"ACTIVITY_STEPS", "DIETARY_VEGETARIAN"}:
            hint = f"Remove {', '.join(violation.traveler_ids)} from {', '.join(violation.item_ids)} on every date."
        elif code == "ACTIVITY_OVERLAP":
            hint = "One traveler is in two overlapping items; move one item or remove the traveler from one of them."
        elif code == "PERSONAL_BUDGET" and budget:
            traveler_id = violation.traveler_ids[0]
            cap = travelers[traveler_id]["personal_budget_ils"]
            over = budget.per_traveler[traveler_id] - cap
            activity_cost = sum(item["price_pp"] for item in paid.get(traveler_id, []))
            hint = (
                f"{traveler_id} is {over} ILS over the personal cap {cap}. Of {budget.per_traveler[traveler_id]} ILS, "
                f"{budget.per_traveler[traveler_id] - activity_cost} ILS is logistics and {activity_cost} ILS is the paid "
                f"participations listed in paid_participations; remove {traveler_id} from paid items worth at least {over} ILS."
            )
            extra = {"paid_participations": paid.get(traveler_id, [])}
        elif code == "GROUP_BUDGET" and budget:
            over = budget.total - scenario["group_budget_ils"]
            activities = budget.by_category.activities
            hint = (
                f"The plan is {over} ILS over the group budget. Activities cost {activities} ILS and logistics "
                f"{budget.total - activities} ILS; cut paid participations worth at least {over} ILS."
            )
        elif code == "HOTEL_STEPS":
            hint = "Move that traveler to a hotel whose not_allowed_for_travelers does not list them."
        feedback.append(
            {
                "code": code,
                "owner": owner(violation),
                "message": violation.message,
                "evidence": violation.evidence,
                "traveler_ids": list(violation.traveler_ids),
                "item_ids": list(violation.item_ids),
                "dates": dates,
                "fix_hint": hint,
                **extra,
            }
        )
    return feedback


def itinerary_context(
    scenario: dict[str, Any],
    world: World,
    track: Any,
    brief: dict[str, Any],
) -> dict[str, Any]:
    payload = track.payload(scenario["scenario_id"])
    payload["logistics"] = track.logistics.model_dump()
    pending = track.pending or {}
    revising = pending.get("target") == "itinerary" and track.itinerary is not None
    if revising:
        payload["revision"] = pending["revision_request"]
        payload["previous_itinerary"] = track.itinerary.model_dump()
        payload["preserve_dates"] = pending.get("preserve_dates", [])
    ctx = build_itinerary_context(payload)
    ctx.pop("logistics_validation", None)
    options = schedulable_options(world, scenario, track.logistics)
    remaining = ctx["remaining_personal_budget_ils"] or {}
    for day_options in options.values():
        for option in day_options:
            option["price_exceeds_remaining_personal_budget_for"] = [
                traveler_id
                for traveler_id in option["allowed_travelers"]
                if remaining.get(traveler_id) is not None and option["price_pp"] > remaining[traveler_id]
            ]
    ctx["schedulable_options_by_date"] = options
    ctx["spend_limits"] = {
        "remaining_group_budget_ils": ctx["remaining_group_budget_ils"],
        "remaining_personal_budget_ils": ctx["remaining_personal_budget_ils"],
        "rule": "Each participation costs that activity's price_pp. Python computes the official totals.",
    }
    ctx["wish_support"] = destination_facts(world, track.logistics.destination, scenario)
    ctx["orchestrator_guidance"] = brief.get("itinerary_guidance", "")
    targeted = pending.get("target") == "itinerary"
    ctx["revision_feedback"] = pending.get("feedback") if targeted else None
    ctx["orchestrator_instructions"] = pending.get("instructions") if targeted else None
    ctx["dates_to_change"] = pending.get("dates") if revising else None
    ctx["notes"] = ctx["notes"] + [
        "schedulable_options_by_date lists every activity that fits a date. Use only those, "
        "start between earliest_start and latest_start, and end by must_end_by.",
        "Only travelers in allowed_travelers may join that option on that date.",
        "Paid participations add up per traveler; the sum for each capped traveler must stay within "
        "remaining_personal_budget_ils, and the sum for all travelers within remaining_group_budget_ils.",
        "If this is a revision, change only dates_to_change; every other date is preserved by the orchestrator.",
        "participation_notes are not used for any official figure.",
    ]
    return ctx


def advocate_context(scenario: dict[str, Any], world: World, track: Any) -> dict[str, Any]:
    payload = track.payload(scenario["scenario_id"])
    payload["logistics"] = track.logistics.model_dump()
    payload["itinerary"] = track.itinerary.model_dump() | {"participation_notes": []}
    ctx = build_advocate_context(payload)
    facts = participation_facts(world, scenario, track.itinerary, track.traveler_ids)
    ctx["participation_facts"] = facts
    ctx["participation_flags"] = quality_flags(facts)
    return ctx


# --------------------------------------------------------------------------
# Orchestrator decision contexts
# --------------------------------------------------------------------------


def brief_context(scenario: dict[str, Any], world: World, screening: ScreeningResult) -> dict[str, Any]:
    feasible = screening.feasible_destinations
    return {
        "scenario": {
            "scenario_id": scenario["scenario_id"],
            "story": scenario["story"],
            "trip": scenario["trip"],
            "weekdays": {d: weekday_code(d) for d in trip_dates(scenario)},
            "group_budget_ils": scenario["group_budget_ils"],
            "abroad_only": scenario["abroad_only"],
        },
        "travelers": traveler_constraints(scenario),
        "screening": screening.summary(),
        "allowed_destinations": feasible,
        "destination_facts": {
            destination: {
                **destination_facts(world, destination, scenario),
                "budget_left_for_activities_after_cheapest_package_ils": scenario["group_budget_ils"]
                - screening.destinations[destination].witness_total,
            }
            for destination in feasible
        },
    }


def _candidate_summary(world: World, track: Any) -> dict[str, Any]:
    logistics = track.logistics
    if logistics is None:
        return {}
    hotels = []
    for stay in logistics.lodging:
        hotel = world.hotels.get(stay.hotel_id, {})
        hotels.append(
            {
                "hotel_id": stay.hotel_id,
                "quiet": hotel.get("quiet"),
                "steps": hotel.get("steps"),
                "rooms": [room.model_dump() for room in stay.rooms],
                "room_price_per_night": hotel.get("room_price_per_night"),
            }
        )
    return {
        "destination": logistics.destination,
        "traveler_ids": list(logistics.traveler_ids),
        "transport": [ticket.model_dump() for ticket in logistics.transport],
        "lodging": hotels,
        "itinerary": track.itinerary.model_dump(exclude={"participation_notes"}) if track.itinerary else None,
    }


def logistics_cost_comparison(track: Any, bounds: dict[str, Any] | None) -> dict[str, Any] | None:
    """Verified logistics cost of the candidate next to the cheapest valid package."""

    report = track.logistics_report
    if not bounds or track.logistics is None or report is None or report.computed_budget is None:
        return None
    cheapest = bounds.get(track.logistics.destination)
    if not cheapest:
        return None
    return {
        "current_logistics_total_ils": report.computed_budget.total,
        "current_logistics_per_traveler_ils": report.computed_budget.per_traveler,
        "cheapest_valid_logistics_total_ils": cheapest["cheapest_package_total_ils"],
        "cheapest_valid_logistics_per_traveler_ils": cheapest["cheapest_package_per_traveler_ils"],
        "note": "Both figures exclude activities. A cheaper valid package exists when the current figure is higher.",
    }


def revision_context(
    scenario: dict[str, Any],
    world: World,
    track: Any,
    allowed: list[str],
    history: list[dict[str, Any]],
    max_rounds: int,
    strip_preview: list[str] | None,
    bounds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    report = track.plan_report
    review = track.review
    options = schedulable_options(world, scenario, track.logistics) if track.logistics else {}
    context: dict[str, Any] = {
        "track": {"key": track.key, "relaxes": list(track.relax), "traveler_ids": list(track.traveler_ids)},
        "round": track.round,
        "max_rounds": max_rounds,
        "rounds_left_after_this": max_rounds - track.round,
        "allowed_actions": {action: ACTION_DESCRIPTIONS[action] for action in allowed},
        "trip_dates": trip_dates(scenario),
        "travelers": traveler_constraints(scenario, track.traveler_ids),
        "candidate": _candidate_summary(world, track),
        "contract_error": track.contract_error,
        "repeated_failure": repeated_failure(track),
        "strip_preview": strip_preview,
        "decision_history": [
            {key: item.get(key) for key in ("round", "action", "decided_by", "rationale")}
            for item in history
            if item.get("track") == track.key and item.get("decision_type") == "revision_decision"
        ],
    }
    if report is not None:
        context["engine"] = {
            "passed": report.passed,
            "blocking_violations": revision_feedback(scenario, report, track.itinerary, options, world),
            "wish_observations": [
                {"code": item.code, "message": item.message, "evidence": item.evidence}
                for item in report.violations
                if not item.blocking and item.code in WISH_CODES
            ],
            "computed_budget": report.computed_budget.model_dump() if report.computed_budget else None,
            "remaining_group_budget_ils": report.remaining_group_budget_ils,
            "remaining_personal_budget_ils": report.remaining_personal_budget_ils,
        }
    elif track.logistics_report is not None:
        context["engine"] = {
            "passed": track.logistics_report.passed,
            "blocking_violations": revision_feedback(scenario, track.logistics_report, None),
        }
    comparison = logistics_cost_comparison(track, bounds)
    if comparison:
        context["logistics_cost_vs_cheapest_valid_package"] = comparison
    if track.itinerary is not None:
        facts = participation_facts(world, scenario, track.itinerary, track.traveler_ids)
        context["participation"] = {"facts": facts, "flags": quality_flags(facts)}
    if track.logistics is not None:
        context["destination_facts"] = destination_facts(world, track.logistics.destination, scenario)
        context["schedulable_options_by_date"] = {
            date: [
                {key: item[key] for key in ("activity_id", "category", "price_pp", "earliest_start", "latest_start", "allowed_travelers")}
                for item in items
            ]
            for date, items in options.items()
        }
    if review is not None:
        context["advocate"] = {
            "veto_status": track.veto_status,
            "veto_note": track.veto_note,
            "findings": [item.model_dump() for item in review.findings],
            "recommendations": [
                {"index": index, **item.model_dump(exclude={"binding"})}
                for index, item in enumerate(review.recommendations)
            ],
        }
    return context


def selection_context(scenario: dict[str, Any], world: World, screening: ScreeningResult) -> dict[str, Any]:
    return {
        "scenario": {
            "scenario_id": scenario["scenario_id"],
            "story": scenario["story"],
            "group_budget_ils": scenario["group_budget_ils"],
            "abroad_only": scenario["abroad_only"],
        },
        "travelers": traveler_constraints(scenario),
        "screening": screening.summary(),
        "candidates": [option.summary() for option in screening.relaxed_options],
        "relaxation_meaning": {
            "budget": "exceed the group budget or a personal cap",
            "passport": "ignore a passport validity rule",
            "abroad_only": "use a domestic destination",
            "everyone_travels": "not every traveler goes",
        },
    }
