"""Authoritative cost and time-window calculations from supplied records."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from trip_quest.contracts import (
    BudgetByCategory,
    ComputedBudget,
    ItineraryProposal,
    LogisticsProposal,
)
from trip_quest.data_access import World, get_activity, get_document, get_hotel, get_transport


class UncomputableCost(ValueError):
    """Raised when a required package record is missing or a split is not exact."""


def clock_to_minutes(value: str) -> int:
    hours, minutes = value.split(":")
    return int(hours) * 60 + int(minutes)


def minutes_to_clock(value: int) -> str:
    if value < 0 or value >= 24 * 60:
        raise UncomputableCost(f"time window {value} is outside a single local day")
    return f"{value // 60:02d}:{value % 60:02d}"


def trip_dates(scenario: dict[str, Any]) -> list[str]:
    start = date.fromisoformat(scenario["trip"]["start_date"])
    end = date.fromisoformat(scenario["trip"]["end_date"])
    days = (end - start).days
    return [(start + timedelta(days=offset)).isoformat() for offset in range(days + 1)]


def trip_nights(scenario: dict[str, Any]) -> list[str]:
    return trip_dates(scenario)[:-1]


def split_room_cost(room_total: int, occupants: int) -> int:
    if occupants <= 0:
        raise UncomputableCost("room occupancy must be at least 1 to split lodging cost")
    if room_total % occupants != 0:
        raise UncomputableCost(
            f"room cost {room_total} cannot be split exactly among {occupants} travelers"
        )
    return room_total // occupants


def traveler_windows(
    world: World,
    logistics: LogisticsProposal,
) -> tuple[dict[str, int], dict[str, int]]:
    destination = world.destinations[logistics.destination]
    transfer = destination["transfer_min"]
    arrive_ready: dict[str, int] = {}
    latest_leave: dict[str, int] = {}

    for ticket in logistics.transport:
        record = get_transport(world, ticket.transport_id)
        if record is None:
            continue
        if record["direction"] == "outbound":
            ready = clock_to_minutes(record["arrive"]) + transfer
            for traveler_id in ticket.traveler_ids:
                arrive_ready[traveler_id] = ready
        elif record["direction"] == "return":
            buffer = (
                world.rules["timing"]["flight_checkin_buffer_min"]
                if record["mode"] == "flight"
                else world.rules["timing"]["bus_buffer_min"]
            )
            leave = clock_to_minutes(record["depart"]) - buffer - transfer
            for traveler_id in ticket.traveler_ids:
                latest_leave[traveler_id] = leave
    return arrive_ready, latest_leave


def compute_budget(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal | None = None,
) -> ComputedBudget:
    destination = world.destinations.get(logistics.destination)
    if destination is None:
        raise UncomputableCost(f"unknown destination {logistics.destination}")

    traveler_ids = list(logistics.traveler_ids)
    personal = {traveler_id: 0 for traveler_id in traveler_ids}
    categories = {
        "transport": 0,
        "lodging": 0,
        "activities": 0,
        "documents": 0,
        "local_transport": 0,
    }

    for ticket in logistics.transport:
        record = get_transport(world, ticket.transport_id)
        if record is None:
            raise UncomputableCost(f"missing transport {ticket.transport_id}")
        for traveler_id in ticket.traveler_ids:
            if traveler_id not in personal:
                continue
            personal[traveler_id] += record["price_pp"]
            categories["transport"] += record["price_pp"]

    for stay in logistics.lodging:
        hotel = get_hotel(world, stay.hotel_id)
        if hotel is None:
            raise UncomputableCost(f"missing hotel {stay.hotel_id}")
        nights = (
            date.fromisoformat(stay.check_out) - date.fromisoformat(stay.check_in)
        ).days
        if nights <= 0:
            raise UncomputableCost(f"invalid lodging dates for {stay.hotel_id}")
        for room in stay.rooms:
            price = hotel["room_price_per_night"].get(room.room_type)
            if price is None:
                raise UncomputableCost(
                    f"missing {room.room_type} price for {stay.hotel_id}"
                )
            room_total = price * nights
            share = split_room_cost(room_total, len(room.traveler_ids))
            categories["lodging"] += room_total
            for traveler_id in room.traveler_ids:
                if traveler_id in personal:
                    personal[traveler_id] += share

    charged_documents: set[tuple[str, str]] = set()
    for assignment in logistics.documents:
        document = get_document(world, assignment.doc_id)
        if document is None:
            raise UncomputableCost(f"missing document {assignment.doc_id}")
        for traveler_id in assignment.traveler_ids:
            if traveler_id not in personal:
                continue
            charge_key = (assignment.doc_id, traveler_id)
            if charge_key in charged_documents:
                continue
            charged_documents.add(charge_key)
            personal[traveler_id] += document["fee_pp_ils"]
            categories["documents"] += document["fee_pp_ils"]

    local_daily = destination["local_transport_pp_per_day"]
    local_total = local_daily * len(trip_dates(scenario))
    for traveler_id in traveler_ids:
        personal[traveler_id] += local_total
        categories["local_transport"] += local_total

    if itinerary is not None:
        for day in itinerary.days:
            for item in day.items:
                activity = get_activity(world, item.activity_id)
                if activity is None:
                    raise UncomputableCost(f"missing activity {item.activity_id}")
                for traveler_id in item.traveler_ids:
                    if traveler_id not in personal:
                        continue
                    personal[traveler_id] += activity["price_pp"]
                    categories["activities"] += activity["price_pp"]

    total = sum(categories.values())
    if sum(personal.values()) != total:
        raise UncomputableCost("personal costs do not reconcile with the group total")

    return ComputedBudget(
        total=total,
        by_category=BudgetByCategory(**categories),
        per_traveler=personal,
    )
