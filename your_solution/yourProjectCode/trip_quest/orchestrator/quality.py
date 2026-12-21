"""Participation and variety facts for an itinerary.

These numbers inform the orchestrator and the Traveler Advocate. They are
soft signals, never hard constraints, and never block approval by themselves.
"""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable

from trip_quest.contracts import ItineraryProposal
from trip_quest.costs import trip_dates
from trip_quest.data_access import World, get_activity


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


def quality_flags(facts: dict[str, Any]) -> list[str]:
    flags = []
    for traveler_id, item in facts["per_traveler"].items():
        if item["activities"] == 0:
            flags.append(f"{traveler_id} has no activities")
        if item["full_days_without_activity"]:
            flags.append(
                f"{traveler_id} has no activity on {', '.join(item['full_days_without_activity'])}"
            )
        for activity_id, count in item["repeated_activities"].items():
            if count > 2:
                flags.append(f"{traveler_id} repeats {activity_id} {count} times")
    return flags
