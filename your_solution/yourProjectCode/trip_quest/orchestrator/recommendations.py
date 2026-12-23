"""Screen Traveler Advocate recommendations before the orchestrator may adopt them.

Recommendations are free text from a model. Before one can be passed to a
specialist as an instruction, Python checks the package IDs it names:

- an unknown ID, or an ID from another destination, is rejected;
- a hotel or activity that a hard rule forbids for the recommending traveler
  (steps, vegetarian food) is rejected;
- while the whole group shares one hotel, a hotel that a hard rule forbids for
  any group member is rejected: following it would break that member's limit,
  or split a group that already shares a verified hotel.

Everything else stays adoptable; the orchestrator keeps its discretion among
those. Rejected recommendations are kept, with the verified reason, in the
decision context and the run evidence, but cannot be adopted. The check only
reads IDs; recommendations that name no ID are never rejected by it.

Each recommendation is routed to the specialist who owns what it names:
hotels, rooms and tickets belong to Logistics, everything else to Itinerary.
"""

from __future__ import annotations

import re
from typing import Any

from trip_quest.data_access import World

ID_PATTERN = re.compile(r"\b(?:H|A|T)-[A-Z]{3}-[A-Z]?\d+\b")
LODGING_WORDS = re.compile(r"\b(?:hotel|lodging|room|rooms|accommodation)\b|מלון|לינה|חדר", re.IGNORECASE)


def referenced_ids(recommendation: Any) -> list[str]:
    text = " ".join([recommendation.issue, recommendation.suggestion, recommendation.evidence])
    return list(dict.fromkeys(ID_PATTERN.findall(text)))


def _owner(recommendation: Any, ids: list[str]) -> str:
    if any(item.startswith(("H-", "T-")) for item in ids):
        return "logistics"
    if any(item.startswith("A-") for item in ids):
        return "itinerary"
    text = " ".join([recommendation.issue, recommendation.suggestion])
    return "logistics" if LODGING_WORDS.search(text) else "itinerary"


def _blocked_travelers(item: dict[str, Any], travelers: list[dict[str, Any]], *, activity: bool) -> dict[str, str]:
    blocked: dict[str, str] = {}
    for traveler in travelers:
        limit = traveler.get("max_steps")
        if limit is not None and item.get("steps", 0) > limit:
            blocked[traveler["id"]] = f"steps {item['steps']} > max_steps {limit}"
        elif activity and traveler.get("dietary") == "vegetarian" and item.get("category") == "food" and not item.get("vegetarian_ok"):
            blocked[traveler["id"]] = "not vegetarian_ok for a vegetarian traveler"
    return blocked


def screen_recommendations(
    world: World,
    scenario: dict[str, Any],
    recommendations: list[Any],
    *,
    destination: str | None,
    traveler_ids: list[str],
    group_shares_one_hotel: bool,
) -> list[dict[str, Any]]:
    """Return one entry per recommendation: owner, referenced IDs, and a rejection or None."""

    travelers = [t for t in scenario["travelers"] if t["id"] in traveler_ids]
    screened = []
    for index, recommendation in enumerate(recommendations):
        ids = referenced_ids(recommendation)
        reasons: list[dict[str, Any]] = []
        for item_id in ids:
            source = world.hotels if item_id.startswith("H-") else world.activities if item_id.startswith("A-") else world.transport
            item = source.get(item_id)
            if item is None:
                reasons.append({"code": "UNKNOWN_ID", "id": item_id})
                continue
            if destination is not None and item.get("city") not in (None, destination):
                reasons.append({"code": "OTHER_DESTINATION", "id": item_id, "city": item.get("city"), "destination": destination})
                continue
            if item_id.startswith("T-"):
                continue
            blocked = _blocked_travelers(item, travelers, activity=item_id.startswith("A-"))
            own = recommendation.traveler_id
            if own is not None and own in blocked:
                reasons.append({"code": "BLOCKED_FOR_TRAVELER", "id": item_id, "blocked_for": {own: blocked[own]}})
            elif item_id.startswith("H-") and group_shares_one_hotel and blocked:
                reasons.append({"code": "HOTEL_CANNOT_HOST_WHOLE_GROUP", "id": item_id, "blocked_for": blocked})
        screened.append({
            "index": index,
            "owner": _owner(recommendation, ids),
            "referenced_ids": ids,
            "rejected": bool(reasons),
            "rejection_reasons": reasons,
        })
    return screened


def adoptable_indexes(screened: list[dict[str, Any]]) -> list[int]:
    return [entry["index"] for entry in screened if not entry["rejected"]]
