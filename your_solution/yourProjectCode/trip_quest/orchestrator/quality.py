"""Participation, exclusion, and variety facts for an itinerary.

These facts inform the orchestrator, the specialists, and the final
tradeoffs. They are soft signals: they never block approval by themselves and
never add a hard constraint. Every reason attached to an exclusion is derived
from data fields (steps, diet, transport windows, prices, verified budgets).
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from trip_quest.contracts import ItineraryProposal, LogisticsProposal, ValidationReport
from trip_quest.costs import clock_to_minutes, minutes_to_clock, traveler_windows, trip_dates
from trip_quest.data_access import World, activity_hours, filter_activities, get_activity, weekday_code
from trip_quest.product_policy import clip_activity_window

MAX_SUGGESTIONS_PER_DAY = 3


def _travelers(scenario: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in scenario["travelers"]}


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
                begin, finish = clip_activity_window(iso_date, begin, finish)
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


def participation_facts(
    world: World,
    scenario: dict[str, Any],
    itinerary: ItineraryProposal,
    traveler_ids: Iterable[str],
) -> dict[str, Any]:
    dates = trip_dates(scenario)
    full_days = dates[1:-1]
    travelers = list(traveler_ids)
    per_traveler: dict[str, dict[str, Any]] = {}
    for traveler_id in travelers:
        joined = []
        for day in itinerary.days:
            for item in day.items:
                if traveler_id in item.traveler_ids:
                    activity = get_activity(world, item.activity_id) or {}
                    joined.append((day.date, item.activity_id, activity.get("category")))
        counts = Counter(activity_id for _, activity_id, _ in joined)
        active_days = {date for date, _, _ in joined}
        per_traveler[traveler_id] = {
            "activities": len(joined),
            "distinct_activities": len(counts),
            "categories": sorted({category for _, _, category in joined if category}),
            "repeated_activities": {key: value for key, value in counts.items() if value > 1},
            "full_days_without_activity": [date for date in full_days if date not in active_days],
        }

    usage = Counter(
        item.activity_id for day in itinerary.days for item in day.items
    )
    items_per_day = {day.date: len(day.items) for day in itinerary.days}
    return {
        "items_total": sum(items_per_day.values()),
        "items_per_day": items_per_day,
        "distinct_activities": len(usage),
        "activity_usage": dict(usage),
        "per_traveler": per_traveler,
    }


def _repeated_non_food(world: World, repeated: dict[str, int]) -> dict[str, int]:
    """Repetition worth reporting: more than twice, and not an ordinary meal."""

    return {
        activity_id: count
        for activity_id, count in repeated.items()
        if count > 2 and (get_activity(world, activity_id) or {}).get("category") != "food"
    }


def quality_flags(facts: dict[str, Any], world: World | None = None) -> list[str]:
    flags = []
    for traveler_id, item in facts["per_traveler"].items():
        if item["activities"] == 0:
            flags.append(f"{traveler_id} has no activities")
        if item["full_days_without_activity"]:
            flags.append(
                f"{traveler_id} has no activity on {', '.join(item['full_days_without_activity'])}"
            )
        repeated = _repeated_non_food(world, item["repeated_activities"]) if world else {
            key: value for key, value in item["repeated_activities"].items() if value > 2
        }
        for activity_id, count in repeated.items():
            flags.append(f"{traveler_id} repeats {activity_id} {count} times")
    return flags


# --------------------------------------------------------------------------
# Exclusions from shared items
# --------------------------------------------------------------------------


def _minutes(item: Any) -> tuple[int, int]:
    return clock_to_minutes(item.start), clock_to_minutes(item.end)


def _clock(value: int) -> str:
    return minutes_to_clock(min(max(value, 0), 24 * 60 - 1))


def exclusion_review(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    report: ValidationReport | None,
    relax: Iterable[str] = (),
) -> dict[str, Any]:
    """Why each traveler misses each shared item, using only data fields.

    A shared item is one that at least half of the plan's travelers join.
    Reasons are checked in a fixed order: steps, diet, arrival or departure
    window, overlap with the traveler's other item, personal cap, group
    budget. A miss with none of these reasons is a planning choice that the
    traveler could have joined (``avoidable``). Joint affordability of several
    avoidable misses is not claimed; the engine checks any change.
    """

    travelers = _travelers(scenario)
    members = list(logistics.traveler_ids)
    arrive, leave = traveler_windows(world, logistics)
    start, end = scenario["trip"]["start_date"], scenario["trip"]["end_date"]
    budget = report.computed_budget if report is not None else None
    budget_relaxed = "budget" in set(relax)
    per_traveler: dict[str, list[dict[str, Any]]] = {traveler_id: [] for traveler_id in members}
    shared = 0
    for day in itinerary.days:
        for item in day.items:
            if 2 * len(item.traveler_ids) < len(members):
                continue
            shared += 1
            activity = get_activity(world, item.activity_id) or {}
            begin, finish = _minutes(item)
            for traveler_id in members:
                if traveler_id in item.traveler_ids:
                    continue
                traveler = travelers[traveler_id]
                facts: dict[str, Any] = {}
                if traveler.get("max_steps") is not None and activity.get("steps", 0) > traveler["max_steps"]:
                    reason = "steps"
                    facts = {"steps": activity["steps"], "max_steps": traveler["max_steps"]}
                elif (
                    traveler.get("dietary") == "vegetarian"
                    and activity.get("category") == "food"
                    and not activity.get("vegetarian_ok")
                ):
                    reason = "diet"
                elif day.date == start and traveler_id in arrive and begin < arrive[traveler_id]:
                    reason = "arrival"
                    facts = {"ready_at": _clock(arrive[traveler_id]), "item_start": item.start}
                elif day.date == end and traveler_id in leave and finish > leave[traveler_id]:
                    reason = "departure"
                    facts = {"must_leave_at": _clock(leave[traveler_id]), "item_end": item.end}
                elif any(
                    traveler_id in other.traveler_ids
                    and other is not item
                    and _minutes(other)[0] < finish
                    and begin < _minutes(other)[1]
                    for other in day.items
                ):
                    reason = "overlap"
                elif (
                    budget is not None
                    and not budget_relaxed
                    and traveler.get("personal_budget_ils") is not None
                    and budget.per_traveler.get(traveler_id, 0) + activity.get("price_pp", 0)
                    > traveler["personal_budget_ils"]
                ):
                    reason = "personal_budget"
                    facts = {
                        "personal_cost_ils": budget.per_traveler[traveler_id],
                        "personal_budget_ils": traveler["personal_budget_ils"],
                    }
                elif (
                    budget is not None
                    and not budget_relaxed
                    and budget.total + activity.get("price_pp", 0) > scenario["group_budget_ils"]
                ):
                    reason = "group_budget"
                    facts = {"plan_total_ils": budget.total, "group_budget_ils": scenario["group_budget_ils"]}
                else:
                    reason = "avoidable"
                per_traveler[traveler_id].append(
                    {
                        "date": day.date,
                        "activity_id": item.activity_id,
                        "category": activity.get("category"),
                        "price_pp": activity.get("price_pp", 0),
                        "joined_by": len(item.traveler_ids),
                        "reason": reason,
                        **facts,
                    }
                )
    return {
        "shared_items": shared,
        "missed_shared_items": per_traveler,
        "avoidable_count": sum(
            1 for misses in per_traveler.values() for miss in misses if miss["reason"] == "avoidable"
        ),
    }


def gap_suggestions(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    report: ValidationReport | None,
    relax: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Cheapest options a traveler may join on a full day without any activity."""

    if report is None:
        return []
    facts = participation_facts(world, scenario, itinerary, logistics.traveler_ids)
    options = schedulable_options(world, scenario, logistics)
    remaining = report.remaining_personal_budget_ils or {}
    group_left = report.remaining_group_budget_ils
    budget_relaxed = "budget" in set(relax)

    def affordable(traveler_id: str, price: int) -> bool:
        if budget_relaxed:
            return True
        if remaining.get(traveler_id) is not None and price > remaining[traveler_id]:
            return False
        return group_left is None or price <= group_left

    suggestions = []
    for traveler_id, item in facts["per_traveler"].items():
        for date in item["full_days_without_activity"]:
            fitting = [
                option
                for option in options.get(date, [])
                if traveler_id in option["allowed_travelers"] and affordable(traveler_id, option["price_pp"])
            ]
            fitting.sort(key=lambda option: (option["price_pp"], option["activity_id"]))
            suggestions.append(
                {
                    "traveler_id": traveler_id,
                    "date": date,
                    "options": [
                        {key: option[key] for key in ("activity_id", "category", "price_pp", "earliest_start", "latest_start")}
                        for option in fitting[:MAX_SUGGESTIONS_PER_DAY]
                    ],
                    "remaining_personal_budget_ils": remaining.get(traveler_id),
                }
            )
    return suggestions


# --------------------------------------------------------------------------
# Lightweight comparison between verified candidates
# --------------------------------------------------------------------------


def quality_summary(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    report: ValidationReport | None,
    relax: Iterable[str] = (),
) -> dict[str, Any]:
    """A few transparent counts; lower ``key`` is better.

    Order of the key: travelers with no activity, traveler-days without an
    activity, avoidable misses of shared items, then (negated) the smallest
    activity count of any traveler, distinct activities, and shared items.
    """

    facts = participation_facts(world, scenario, itinerary, logistics.traveler_ids)
    exclusions = exclusion_review(world, scenario, logistics, itinerary, report, relax)
    per_traveler = facts["per_traveler"]
    without = sorted(t for t, item in per_traveler.items() if item["activities"] == 0)
    gaps = sum(len(item["full_days_without_activity"]) for item in per_traveler.values())
    least = min((item["activities"] for item in per_traveler.values()), default=0)
    summary = {
        "travelers_without_activity": without,
        "traveler_days_without_activity": gaps,
        "avoidable_missed_shared_items": exclusions["avoidable_count"],
        "min_activities_per_traveler": least,
        "activities_per_traveler": {t: item["activities"] for t, item in per_traveler.items()},
        "distinct_activities": facts["distinct_activities"],
        "shared_items": exclusions["shared_items"],
    }
    summary["key"] = [
        len(without),
        gaps,
        exclusions["avoidable_count"],
        -least,
        -facts["distinct_activities"],
        -exclusions["shared_items"],
    ]
    return summary


def experience_review(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
) -> dict[str, Any]:
    """Measured travel-experience facts. They inform judgment and never veto."""

    timing = world.rules["timing"]
    destination = world.destinations[logistics.destination]
    legs = []
    for ticket in logistics.transport:
        record = world.transport.get(ticket.transport_id) or {}
        if not record:
            continue
        ride = clock_to_minutes(record["arrive"]) - clock_to_minutes(record["depart"])
        buffer = (
            timing["flight_checkin_buffer_min"]
            if record.get("mode") == "flight"
            else timing["bus_buffer_min"]
        )
        legs.append(
            {
                "transport_id": ticket.transport_id,
                "mode": record.get("mode"),
                "depart": record.get("depart"),
                "arrive": record.get("arrive"),
                "ride_min": ride,
                "buffer_min": buffer,
                "transfer_min": destination.get("transfer_min"),
                "price_pp": record.get("price_pp"),
            }
        )
    hotels = []
    stars = []
    for stay in logistics.lodging:
        hotel = world.hotels.get(stay.hotel_id) or {}
        hotels.append(
            {
                "hotel_id": stay.hotel_id,
                "stars": hotel.get("stars"),
                "quiet": hotel.get("quiet"),
                "steps": hotel.get("steps"),
                "travelers": [traveler for room in stay.rooms for traveler in room.traveler_ids],
            }
        )
        if hotel.get("stars") is not None:
            stars.append(hotel["stars"])
    gaps = []
    repeats: dict[str, int] = {}
    for day in itinerary.days:
        items = sorted(day.items, key=lambda item: item.start)
        for item in items:
            repeats[item.activity_id] = repeats.get(item.activity_id, 0) + 1
        for left, right in zip(items, items[1:]):
            gap = clock_to_minutes(right.start) - clock_to_minutes(left.end)
            if gap >= 180:
                gaps.append(
                    {
                        "date": day.date,
                        "after": left.activity_id,
                        "before": right.activity_id,
                        "gap_min": gap,
                    }
                )
    return {
        "transport_legs": legs,
        "hotels": hotels,
        "star_spread": (max(stars) - min(stars)) if stars else 0,
        "gaps_of_at_least_180_min": gaps,
        "repeated_activities": {key: value for key, value in repeats.items() if value > 1},
        "rule": (
            "These figures are measured from the candidate and the package. "
            "They are not a score and they do not decide the plan."
        ),
    }