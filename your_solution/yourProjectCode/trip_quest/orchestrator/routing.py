"""Deterministic routing controls used by the orchestrator.

Gemini chooses among the actions this module allows. It cannot approve a plan
with a verified hard violation, exceed the round limit, or skip a violation
when a revision is routed: those rules are enforced here in Python.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Iterable

from trip_quest.agents.advocate import PERSONAL_VETO_CODES
from trip_quest.contracts import ItineraryProposal, LogisticsProposal, Violation
from trip_quest.costs import UncomputableCost, compute_budget, trip_dates
from trip_quest.data_access import World, get_activity

DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")

LOGISTICS_FIELDS_BY_CODE = {
    "DESTINATION_NOT_ALLOWED": "destination",
    "DESTINATION_INELIGIBLE": "destination",
    "ABROAD_ONLY": "destination",
    "PASSPORT_INVALID": "destination",
    "EVERYONE_TRAVELS": "traveler_ids",
    "TRAVELER_UNKNOWN": "traveler_ids",
    "TRANSPORT_UNKNOWN": "transport",
    "TRANSPORT_DESTINATION_MISMATCH": "transport",
    "TRANSPORT_DATE": "transport",
    "TRANSPORT_UNAVAILABLE": "transport",
    "TRANSPORT_TICKET_COUNT": "transport",
    "HOTEL_UNKNOWN": "lodging",
    "HOTEL_DESTINATION_MISMATCH": "lodging",
    "ROOM_TYPE_UNAVAILABLE": "lodging",
    "ROOM_CAPACITY": "lodging",
    "HOTEL_STEPS": "lodging",
    "LODGING_NIGHT_COVERAGE": "lodging",
    "DOCUMENT_UNKNOWN": "documents",
    "DOCUMENT_MISSING": "documents",
    "BUDGET_UNCOMPUTABLE": "lodging",
}
ITINERARY_CODES = {
    "DESTINATION_MISMATCH",
    "TRIP_DATES_MISSING",
    "TRIP_DATES_EXTRA",
    "ACTIVITY_UNKNOWN",
    "ACTIVITY_DESTINATION_MISMATCH",
    "ACTIVITY_CLOSED_DAY",
    "ACTIVITY_HOURS",
    "ACTIVITY_DURATION",
    "ACTIVITY_STEPS",
    "DIETARY_VEGETARIAN",
    "ARRIVAL_WINDOW",
    "DEPARTURE_WINDOW",
    "ACTIVITY_OVERLAP",
    "PRODUCT_SHABBAT_REST",
}
BUDGET_CODES = {"GROUP_BUDGET", "PERSONAL_BUDGET"}
REMOVE_ITEM_CODES = {
    "ACTIVITY_UNKNOWN",
    "ACTIVITY_DESTINATION_MISMATCH",
    "ACTIVITY_CLOSED_DAY",
    "ACTIVITY_HOURS",
    "ACTIVITY_DURATION",
    "PRODUCT_SHABBAT_REST",
}
REMOVE_TRAVELER_CODES = {
    "ACTIVITY_STEPS",
    "DIETARY_VEGETARIAN",
    "ARRIVAL_WINDOW",
    "DEPARTURE_WINDOW",
    "ACTIVITY_OVERLAP",
    "TRAVELER_NOT_IN_PLAN",
}
STRIPPABLE_CODES = REMOVE_ITEM_CODES | REMOVE_TRAVELER_CODES | BUDGET_CODES | {
    "TRIP_DATES_MISSING",
    "TRIP_DATES_EXTRA",
}

ACTION_DESCRIPTIONS = {
    "approve": "Approve the verified candidate as this track's plan.",
    "revise_itinerary": "Send named dates back to the Itinerary Agent. Other dates are preserved.",
    "revise_logistics": "Send named logistics fields back to the Logistics Agent. The itinerary is kept and revalidated when possible.",
    "strip_flagged_items": "Orchestrator correction without a specialist call: remove only the items or participants the engine flagged (see strip_preview). It opens the next round, where the result is revalidated and reviewed.",
    "revert_to_verified": "Discard the current candidate and approve the earlier candidate that passed every hard check (see best_verified_candidate and its comparison with the current candidate).",
    "escalate": "Stop this track as unresolved. No plan is approved for it.",
}


def owner(violation: Violation) -> str:
    """Return the specialist that owns a blocking violation."""

    if violation.code in BUDGET_CODES:
        return "budget"
    if violation.code == "TRAVELER_NOT_IN_PLAN":
        if any(item.startswith("A-") for item in violation.item_ids):
            return "itinerary"
        return "logistics"
    if violation.code in ITINERARY_CODES:
        return "itinerary"
    return "logistics"


def blocking(violations: Iterable[Violation]) -> list[Violation]:
    return [item for item in violations if item.blocking]


def logistics_fields(violations: Iterable[Violation]) -> list[str]:
    fields = []
    for violation in violations:
        name = LOGISTICS_FIELDS_BY_CODE.get(violation.code)
        if name and name not in fields:
            fields.append(name)
    return fields


def signature(violations: Iterable[Violation]) -> tuple:
    return tuple(
        sorted(
            (
                item.code,
                tuple(item.traveler_ids),
                tuple(item.item_ids),
                tuple(DATE_PATTERN.findall(item.evidence)),
            )
            for item in blocking(violations)
        )
    )


def fingerprint(model: ItineraryProposal | LogisticsProposal) -> str:
    payload = model.model_dump()
    payload.pop("participation_notes", None)
    payload.pop("notes", None)
    payload.pop("rejected_alternatives", None)
    payload.pop("open_risks", None)
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------
# Locating violations inside an itinerary
# --------------------------------------------------------------------------


def _items_with(
    days: list[dict], activity_id: str, *, date: str | None = None, traveler: str | None = None
) -> list[tuple[int, int]]:
    hits = []
    for day_index, day in enumerate(days):
        if date is not None and day["date"] != date:
            continue
        for item_index, item in enumerate(day["items"]):
            if item["activity_id"] != activity_id:
                continue
            if traveler is not None and traveler not in item["traveler_ids"]:
                continue
            hits.append((day_index, item_index))
    return hits


def violation_dates(
    violation: Violation, itinerary: ItineraryProposal, scenario: dict[str, Any]
) -> list[str]:
    """Dates of the itinerary touched by one violation (empty if not dated)."""

    days = [day.model_dump() for day in itinerary.days]
    dates = set(DATE_PATTERN.findall(violation.evidence))
    if violation.code == "ARRIVAL_WINDOW":
        dates.add(scenario["trip"]["start_date"])
    elif violation.code == "DEPARTURE_WINDOW":
        dates.add(scenario["trip"]["end_date"])
    elif violation.code in {"ACTIVITY_STEPS", "DIETARY_VEGETARIAN", "TRAVELER_NOT_IN_PLAN",
                            "ACTIVITY_UNKNOWN", "ACTIVITY_DESTINATION_MISMATCH"}:
        for activity_id in violation.item_ids:
            travelers = violation.traveler_ids or [None]
            for traveler in travelers:
                for day_index, _ in _items_with(days, activity_id, traveler=traveler):
                    dates.add(days[day_index]["date"])
    elif violation.code == "PERSONAL_BUDGET":
        for day in days:
            for item in day["items"]:
                if any(t in item["traveler_ids"] for t in violation.traveler_ids):
                    dates.add(day["date"])
    valid = set(trip_dates(scenario))
    return sorted(item for item in dates if item in valid)


# --------------------------------------------------------------------------
# Remove-only repair
# --------------------------------------------------------------------------


def strip_flagged_items(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    violations: list[Violation],
    relax: Iterable[str],
) -> tuple[ItineraryProposal, list[str]] | None:
    """Remove only what the engine flagged. Never adds or moves anything.

    Returns ``None`` when a blocking violation is not item-level, because
    removal cannot repair logistics or destination problems.
    """

    hard = blocking(violations)
    if not hard or any(item.code not in STRIPPABLE_CODES for item in hard):
        return None
    if any(item.code == "TRAVELER_NOT_IN_PLAN" and owner(item) != "itinerary" for item in hard):
        return None

    days = [day.model_dump() for day in itinerary.days]
    changes: list[str] = []
    drop: set[tuple[int, int]] = set()
    structural = {"TRIP_DATES_EXTRA": 0, "TRIP_DATES_MISSING": 1}
    hard = sorted(hard, key=lambda item: structural.get(item.code, 2))

    def remove_traveler(day_index: int, item_index: int, traveler: str, why: str) -> None:
        item = days[day_index]["items"][item_index]
        if traveler in item["traveler_ids"]:
            item["traveler_ids"] = [t for t in item["traveler_ids"] if t != traveler]
            changes.append(
                f"removed {traveler} from {item['activity_id']} on {days[day_index]['date']} ({why})"
            )

    for violation in hard:
        code = violation.code
        dates = DATE_PATTERN.findall(violation.evidence)
        if code in REMOVE_ITEM_CODES:
            for activity_id in violation.item_ids:
                for hit in _items_with(days, activity_id, date=dates[0] if dates else None):
                    if hit not in drop:
                        drop.add(hit)
                        changes.append(
                            f"removed {activity_id} on {days[hit[0]]['date']} ({code})"
                        )
        elif code in {"ACTIVITY_STEPS", "DIETARY_VEGETARIAN", "TRAVELER_NOT_IN_PLAN"}:
            for activity_id in violation.item_ids:
                for traveler in violation.traveler_ids:
                    for hit in _items_with(days, activity_id, traveler=traveler):
                        remove_traveler(*hit, traveler, code)
        elif code in {"ARRIVAL_WINDOW", "DEPARTURE_WINDOW"}:
            date = scenario["trip"]["start_date" if code == "ARRIVAL_WINDOW" else "end_date"]
            for activity_id in violation.item_ids:
                for traveler in violation.traveler_ids:
                    for hit in _items_with(days, activity_id, date=date, traveler=traveler):
                        remove_traveler(*hit, traveler, code)
        elif code == "ACTIVITY_OVERLAP" and len(violation.item_ids) == 2 and dates:
            later = violation.item_ids[1]
            for traveler in violation.traveler_ids:
                hits = _items_with(days, later, date=dates[0], traveler=traveler)
                if hits:
                    remove_traveler(*hits[-1], traveler, code)
        elif code == "TRIP_DATES_EXTRA":
            valid = set(trip_dates(scenario))
            before = len(days)
            days = [day for day in days if day["date"] in valid]
            if len(days) != before:
                changes.append("removed dates outside the trip")
        elif code == "TRIP_DATES_MISSING":
            present = {day["date"] for day in days}
            for missing in trip_dates(scenario):
                if missing not in present:
                    days.append({"date": missing, "items": []})
                    changes.append(f"added empty day {missing}")

    for day_index, day in enumerate(days):
        day["items"] = [
            item
            for item_index, item in enumerate(day["items"])
            if (day_index, item_index) not in drop and item["traveler_ids"]
        ]
    days.sort(key=lambda day: day["date"])

    relax_set = set(relax)
    if "budget" not in relax_set and any(item.code in BUDGET_CODES for item in hard):
        budget_changes = _trim_budget(world, scenario, logistics, itinerary.destination, days)
        if budget_changes is None:
            return None
        changes.extend(budget_changes)

    repaired = ItineraryProposal.model_validate(
        {
            "destination": itinerary.destination,
            "days": days,
            "participation_notes": [],
        }
    )
    return repaired, changes


def _trim_budget(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    destination: str,
    days: list[dict],
) -> list[str] | None:
    travelers = {item["id"]: item for item in scenario["travelers"]}
    changes: list[str] = []

    def current() -> Any:
        cleaned = [
            {"date": day["date"], "items": [item for item in day["items"] if item["traveler_ids"]]}
            for day in days
        ]
        draft = ItineraryProposal.model_validate(
            {"destination": destination, "days": cleaned, "participation_notes": []}
        )
        return compute_budget(world, scenario, logistics, draft)

    def participations(traveler: str | None) -> list[tuple[int, int, int, str]]:
        found = []
        for day_index, day in enumerate(days):
            for item_index, item in enumerate(day["items"]):
                price = (get_activity(world, item["activity_id"]) or {}).get("price_pp", 0)
                if price <= 0:
                    continue
                for member in item["traveler_ids"]:
                    if traveler is None or member == traveler:
                        found.append((price, day_index, item_index, member))
        return sorted(found, key=lambda entry: (-entry[0], -entry[1], entry[3]))

    def drop_participation(entry: tuple[int, int, int, str]) -> None:
        price, day_index, item_index, member = entry
        item = days[day_index]["items"][item_index]
        item["traveler_ids"] = [t for t in item["traveler_ids"] if t != member]
        changes.append(
            f"removed {member} from {item['activity_id']} on {days[day_index]['date']} (budget, {price} ILS)"
        )

    try:
        budget = current()
        for traveler_id, cost in budget.per_traveler.items():
            cap = travelers[traveler_id]["personal_budget_ils"]
            while cap is not None and cost > cap:
                options = participations(traveler_id)
                if not options:
                    return None
                drop_participation(options[0])
                cost = current().per_traveler[traveler_id]
        while current().total > scenario["group_budget_ils"]:
            options = participations(None)
            if not options:
                return None
            drop_participation(options[0])
    except UncomputableCost:
        return None
    for day in days:
        day["items"] = [item for item in day["items"] if item["traveler_ids"]]
    return changes


def is_meaningful(itinerary: ItineraryProposal, scenario: dict[str, Any], traveler_ids: Iterable[str]) -> bool:
    """Minimal content check for a repaired itinerary (not a hard constraint).

    Every full day (not the arrival or departure day) keeps at least one item,
    and every traveler keeps at least one activity.
    """

    full_days = trip_dates(scenario)[1:-1]
    by_date = {day.date: day.items for day in itinerary.days}
    if any(not by_date.get(date) for date in full_days):
        return False
    joined = {t for day in itinerary.days for item in day.items for t in item.traveler_ids}
    return set(traveler_ids) <= joined


# --------------------------------------------------------------------------
# Allowed actions
# --------------------------------------------------------------------------


def repeated_failure(track: Any) -> bool:
    """True when the same rejected proposal or the same violations came back."""

    prints = track.itinerary_fingerprints
    if len(prints) >= 2 and prints[-1] in prints[:-1]:
        return True
    sigs = track.blocking_signatures
    return len(sigs) >= 2 and bool(sigs[-1]) and sigs[-1] == sigs[-2]


def budget_failure_repeated(track: Any) -> bool:
    """True when the last two checks both failed on a budget rule."""

    sigs = track.blocking_signatures
    return len(sigs) >= 2 and all(
        any(entry[0] in BUDGET_CODES for entry in sig) for sig in sigs[-2:]
    )


def allowed_actions(
    track: Any,
    *,
    max_rounds: int,
    strip_available: bool,
    cheaper_logistics: bool = False,
    best_is_better: bool = False,
    best_dominates: bool = False,
) -> list[str]:
    """Legal next actions. Every material change consumes a round.

    Round 1 is the first proposal; rounds 2 and 3 are corrections. In the last
    round only approve, revert_to_verified, or escalate remain. The remove-only
    strip is a correction like any other: it opens the next round, and the
    stripped candidate is fully revalidated and reviewed in that round.
    ``best_dominates`` means an earlier verified candidate is at least as good
    on every quality criterion and better on one: the current candidate cannot
    be approved, only revised or replaced by that candidate.
    """

    report = track.plan_report
    rounds_left = track.round < max_rounds
    candidate_ok = (
        track.contract_error is None
        and track.itinerary is not None
        and report is not None
        and report.passed
        and track.veto_status != "verified"
    )
    if candidate_ok:
        if best_dominates and track.best_verified is not None:
            return (["revise_itinerary", "revise_logistics"] if rounds_left else []) + ["revert_to_verified"]
        actions = ["approve"]
        if rounds_left:
            actions += ["revise_itinerary", "revise_logistics"]
        if best_is_better and track.best_verified is not None:
            actions.append("revert_to_verified")
        return actions

    actions: list[str] = []
    owners = set()
    if track.contract_error is not None:
        owners.add(track.contract_error["agent"])
    elif report is not None:
        owners = {owner(item) for item in blocking(report.violations)}
    elif track.logistics_report is not None:
        owners = {owner(item) for item in blocking(track.logistics_report.violations)}
        owners.discard("itinerary")
        owners = owners or {"logistics"}

    repeated = repeated_failure(track)
    reopen_logistics = "budget" in owners and cheaper_logistics and budget_failure_repeated(track)
    if rounds_left:
        if "logistics" in owners:
            actions.append("revise_logistics")
        else:
            if not (repeated and strip_available) and not reopen_logistics:
                actions.append("revise_itinerary")
            if "budget" in owners:
                actions.append("revise_logistics")
        if strip_available:
            actions.append("strip_flagged_items")
    if track.best_verified is not None:
        actions.append("revert_to_verified")
    if not actions:
        actions.append("escalate")
    return actions


def personal_veto_supported(veto: Any, report: Any) -> bool:
    if veto is None or report is None:
        return False
    if veto.violation_code not in PERSONAL_VETO_CODES:
        return False
    return any(
        item.blocking
        and item.code == veto.violation_code
        and veto.traveler_id in item.traveler_ids
        for item in report.violations
    )


def needs_advocate(report: Any) -> bool:
    """Advocacy runs on verified candidates and on candidates with personal violations."""

    if report is None:
        return False
    if report.passed:
        return True
    return any(item.blocking and item.code in PERSONAL_VETO_CODES for item in report.violations)
