"""Read-only access to the supplied Trip Quest datasets and scenarios."""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

CODE_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = CODE_DIR.parents[1]
DATA_DIR = REPO_ROOT / "instructions_and_data" / "data"
SCENARIO_DIR = REPO_ROOT / "instructions_and_data" / "scenarios"

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


class World:
    """Indexed view of the official travel package."""

    def __init__(
        self,
        rules: dict[str, Any],
        transport: list[dict[str, Any]],
        hotels: list[dict[str, Any]],
        activities: list[dict[str, Any]],
    ) -> None:
        self.rules = rules
        self.transport = {item["id"]: item for item in transport}
        self.hotels = {item["id"]: item for item in hotels}
        self.activities = {item["id"]: item for item in activities}
        self.destinations = rules["destinations"]
        self.documents = rules["documents"]


@lru_cache(maxsize=1)
def load_world() -> World:
    """Load and index the supplied datasets once per process."""

    return World(
        rules=_read_json(DATA_DIR / "rules.json"),
        transport=_read_json(DATA_DIR / "transport.json"),
        hotels=_read_json(DATA_DIR / "hotels.json"),
        activities=_read_json(DATA_DIR / "activities.json"),
    )


@lru_cache(maxsize=8)
def _load_scenario_cached(scenario_id: str) -> dict[str, Any]:
    path = SCENARIO_DIR / f"{scenario_id}.json"
    if not path.is_file():
        raise ValueError(f"Unknown scenario_id: {scenario_id}")
    return _read_json(path)


def load_scenario(scenario_id: str) -> dict[str, Any]:
    """Return an isolated copy so callers cannot mutate the shared cache."""

    return deepcopy(_load_scenario_cached(scenario_id))


def weekday_code(iso_date: str) -> str:
    return WEEKDAYS[date.fromisoformat(iso_date).weekday()]


def get_destination(world: World, destination: str) -> dict[str, Any] | None:
    return world.destinations.get(destination)


def get_transport(world: World, transport_id: str) -> dict[str, Any] | None:
    return world.transport.get(transport_id)


def get_hotel(world: World, hotel_id: str) -> dict[str, Any] | None:
    return world.hotels.get(hotel_id)


def get_activity(world: World, activity_id: str) -> dict[str, Any] | None:
    return world.activities.get(activity_id)


def get_document(world: World, doc_id: str) -> dict[str, Any] | None:
    return world.documents.get(doc_id)


def filter_transport(
    world: World,
    *,
    city: str | None = None,
    direction: str | None = None,
) -> list[dict[str, Any]]:
    records = list(world.transport.values())
    if city is not None:
        records = [item for item in records if item["city"] == city]
    if direction is not None:
        records = [item for item in records if item["direction"] == direction]
    return records


def filter_hotels(world: World, *, city: str | None = None) -> list[dict[str, Any]]:
    records = list(world.hotels.values())
    if city is not None:
        records = [item for item in records if item["city"] == city]
    return records


def filter_activities(
    world: World,
    *,
    city: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    records = list(world.activities.values())
    if city is not None:
        records = [item for item in records if item["city"] == city]
    if category is not None:
        records = [item for item in records if item["category"] == category]
    return records


def activity_hours(activity: dict[str, Any], weekday: str) -> tuple[str, str]:
    override = activity.get("hours_override", {}).get(weekday)
    if override:
        return override[0], override[1]
    return activity["open"], activity["close"]
