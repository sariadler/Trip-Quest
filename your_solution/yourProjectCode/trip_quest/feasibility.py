"""Exact, bounded feasibility search over the supplied travel package.

Activities are optional and their prices are non-negative, so a scenario has a
valid trip plan if and only if it has a valid logistics package (tickets,
beds, documents, local transport) under every hard constraint. An empty
itinerary satisfies every activity rule, and adding activities can only add
cost and constraints.

The logistics space is finite. This module searches it exhaustively:
- transport: every outbound and return record that operates on the trip dates;
- lodging: every split of the travelers into single or double rooms, every
  hotel and room type that respects each occupant's ``max_steps``, chosen
  independently for every night;
- fixed per-traveler costs: documents and local transport.

Room choices are combined with Pareto pruning over the group cost and the
cost of each traveler who has a personal budget cap. Every budget rule is a
"less than or equal" bound, so pruning dominated points cannot remove a
feasible package. The cheapest feasible package is rebuilt as a
``LogisticsProposal`` and checked again by the validation engine.

This module is evidence for the orchestrator. It never writes a trip plan.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from itertools import combinations
from typing import Any, Iterable, Sequence

from trip_quest.contracts import ALLOWED_RELAXATIONS, LogisticsProposal
from trip_quest.costs import trip_dates, trip_nights
from trip_quest.data_access import (
    World,
    filter_hotels,
    filter_transport,
    get_document,
    load_world,
    weekday_code,
)
from trip_quest.engine import _add_months, normalize_relaxations, validate_logistics

NON_BUDGET_BLOCKERS = {
    "DESTINATION_NOT_ALLOWED",
    "ABROAD_ONLY",
    "PASSPORT_INVALID",
    "DOCUMENT_UNKNOWN",
    "NO_OUTBOUND_TRANSPORT",
    "NO_RETURN_TRANSPORT",
    "NO_ACCESSIBLE_HOTEL",
}


@dataclass
class Blocker:
    """One verified reason why a destination cannot host a valid package."""

    code: str
    destination: str
    traveler_ids: tuple[str, ...] = ()
    facts: dict[str, Any] = field(default_factory=dict)

    def text(self) -> str:
        facts = ", ".join(f"{key}={value}" for key, value in self.facts.items())
        who = f" [{', '.join(self.traveler_ids)}]" if self.traveler_ids else ""
        return f"{self.destination} {self.code}{who}: {facts}"


@dataclass
class PackageSearch:
    """Result of the exhaustive logistics search for one destination."""

    destination: str
    traveler_ids: tuple[str, ...]
    relax: tuple[str, ...]
    exists: bool
    blockers: list[Blocker]
    min_total: int | None = None
    min_personal: dict[str, int] = field(default_factory=dict)
    witness: LogisticsProposal | None = None
    witness_total: int | None = None
    witness_per_traveler: dict[str, int] = field(default_factory=dict)
    lodging_points_examined: int = 0

    def summary(self) -> dict[str, Any]:
        return {
            "destination": self.destination,
            "traveler_ids": list(self.traveler_ids),
            "relax": list(self.relax),
            "valid_package_exists": self.exists,
            "min_logistics_total_ils": self.min_total,
            "min_personal_logistics_ils": dict(self.min_personal),
            "cheapest_valid_package_total_ils": self.witness_total,
            "blockers": [
                {
                    "code": item.code,
                    "traveler_ids": list(item.traveler_ids),
                    "facts": item.facts,
                }
                for item in self.blockers
            ],
        }


@dataclass
class RelaxedOption:
    """A minimal documented relaxation under which a valid package exists."""

    key: str
    destination: str
    relax: tuple[str, ...]
    traveler_ids: tuple[str, ...]
    excluded: tuple[str, ...]
    cause_specific: bool
    search: PackageSearch

    def summary(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "destination": self.destination,
            "relaxes": list(self.relax),
            "traveler_ids": list(self.traveler_ids),
            "excluded_travelers": list(self.excluded),
            "exclusion_matches_blocker": self.cause_specific,
            "cheapest_valid_package_total_ils": self.search.witness_total,
            "cheapest_package_per_traveler_ils": dict(self.search.witness_per_traveler),
        }


@dataclass
class ScreeningResult:
    """Deterministic feasibility evidence for a whole scenario."""

    scenario_id: str
    verdict: str  # "feasible" or "infeasible"
    destinations: dict[str, PackageSearch]
    relaxed_options: list[RelaxedOption] = field(default_factory=list)

    @property
    def feasible_destinations(self) -> list[str]:
        return [key for key, item in self.destinations.items() if item.exists]

    def summary(self) -> dict[str, Any]:
        return {
            "scenario_id": self.scenario_id,
            "verdict": self.verdict,
            "method": (
                "Exhaustive search of transport, hotels, room splits and per-night "
                "assignments with zero activities. Activities are optional and "
                "non-negative, so this decides whether any valid plan exists."
            ),
            "destinations": {
                key: item.summary() for key, item in self.destinations.items()
            },
            "relaxed_options": [item.summary() for item in self.relaxed_options],
        }


# --------------------------------------------------------------------------
# Pareto helpers. A point is (vector, payload); vector[0] is the group cost and
# the remaining entries are personal costs of budget-capped travelers.
# --------------------------------------------------------------------------

Vector = tuple[Fraction, ...]
Point = tuple[Vector, tuple]


def _dominates(a: Vector, b: Vector) -> bool:
    return all(x <= y for x, y in zip(a, b))


def _pareto(points: Iterable[Point]) -> list[Point]:
    ordered = sorted(points, key=lambda item: item[0])
    front: list[Point] = []
    for vector, payload in ordered:
        if any(_dominates(kept, vector) for kept, _ in front):
            continue
        front.append((vector, payload))
    return front


def _minkowski(left: list[Point], right: list[Point]) -> list[Point]:
    combined = [
        (tuple(a + b for a, b in zip(lv, rv)), lp + rp)
        for lv, lp in left
        for rv, rp in right
    ]
    return _pareto(combined)


def _room_partitions(traveler_ids: Sequence[str]) -> Iterable[list[tuple[str, ...]]]:
    if not traveler_ids:
        yield []
        return
    first, rest = traveler_ids[0], list(traveler_ids[1:])
    for tail in _room_partitions(rest):
        yield [(first,)] + tail
    for index, other in enumerate(rest):
        remaining = rest[:index] + rest[index + 1 :]
        for tail in _room_partitions(remaining):
            yield [(first, other)] + tail


# --------------------------------------------------------------------------
# Search
# --------------------------------------------------------------------------


def _non_budget_blockers(
    world: World,
    scenario: dict[str, Any],
    destination: str,
    active: list[str],
    relax: set[str],
) -> tuple[list[Blocker], list[dict], list[dict], list[dict]]:
    travelers = {item["id"]: item for item in scenario["travelers"]}
    blockers: list[Blocker] = []
    info = world.destinations.get(destination)
    if info is None or destination not in scenario["destinations_allowed"]:
        return [Blocker("DESTINATION_NOT_ALLOWED", destination)], [], [], []

    if scenario.get("abroad_only") and not info["abroad"] and "abroad_only" not in relax:
        blockers.append(
            Blocker("ABROAD_ONLY", destination, facts={"abroad": False})
        )

    rule = info.get("passport")
    end = date.fromisoformat(scenario["trip"]["end_date"])
    if rule and "passport" not in relax:
        for traveler_id in active:
            expires = date.fromisoformat(travelers[traveler_id]["passport_expires"])
            if rule["type"] == "schengen":
                needed = _add_months(end, rule["min_validity_months_after_departure"])
            elif rule["type"] == "valid_through_stay":
                needed = end
            else:
                continue
            if expires < needed:
                blockers.append(
                    Blocker(
                        "PASSPORT_INVALID",
                        destination,
                        (traveler_id,),
                        {
                            "rule": rule["type"],
                            "passport_expires": expires.isoformat(),
                            "required_valid_through": needed.isoformat(),
                            "trip_end": end.isoformat(),
                        },
                    )
                )

    for doc_id in info.get("documents", []):
        if get_document(world, doc_id) is None:
            blockers.append(Blocker("DOCUMENT_UNKNOWN", destination, facts={"doc_id": doc_id}))

    start_day = weekday_code(scenario["trip"]["start_date"])
    end_day = weekday_code(scenario["trip"]["end_date"])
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
        blockers.append(
            Blocker("NO_OUTBOUND_TRANSPORT", destination, facts={"weekday": start_day})
        )
    if not inbound:
        blockers.append(
            Blocker("NO_RETURN_TRANSPORT", destination, facts={"weekday": end_day})
        )

    hotels = filter_hotels(world, city=destination)
    for traveler_id in active:
        limit = travelers[traveler_id].get("max_steps")
        if limit is None:
            continue
        if not any(hotel["steps"] <= limit for hotel in hotels):
            blockers.append(
                Blocker(
                    "NO_ACCESSIBLE_HOTEL",
                    destination,
                    (traveler_id,),
                    {"max_steps": limit},
                )
            )
    return blockers, outbound, inbound, hotels


def _room_options(
    world: World,
    group: tuple[str, ...],
    hotels: list[dict],
    travelers: dict[str, dict],
    capped: list[str],
    quiet_for: frozenset[str] = frozenset(),
) -> list[Point]:
    points: list[Point] = []
    for hotel in hotels:
        if any(
            travelers[traveler_id].get("max_steps") is not None
            and hotel["steps"] > travelers[traveler_id]["max_steps"]
            for traveler_id in group
        ):
            continue
        if not hotel.get("quiet") and any(traveler_id in quiet_for for traveler_id in group):
            continue
        for room_type, capacity in world.rules["room_types"].items():
            price = hotel["room_price_per_night"].get(room_type)
            if price is None or capacity < len(group):
                continue
            share = Fraction(price, len(group))
            vector = (Fraction(price),) + tuple(
                share if traveler_id in group else Fraction(0) for traveler_id in capped
            )
            points.append((vector, ((group, hotel["id"], room_type),)))
    return _pareto(points)


def _night_front(
    world: World,
    active: list[str],
    hotels: list[dict],
    travelers: dict[str, dict],
    capped: list[str],
    quiet_for: frozenset[str] = frozenset(),
) -> tuple[list[Point], int]:
    zero: Point = (tuple(Fraction(0) for _ in range(len(capped) + 1)), ())
    candidates: list[Point] = []
    examined = 0
    option_cache: dict[tuple[str, ...], list[Point]] = {}
    for partition in _room_partitions(active):
        front = [zero]
        for group in partition:
            if group not in option_cache:
                option_cache[group] = _room_options(world, group, hotels, travelers, capped, quiet_for)
            options = option_cache[group]
            examined += len(front) * len(options)
            front = _minkowski(front, options)
            if not front:
                break
        candidates.extend(front)
    return _pareto(candidates), examined


def _witness(
    scenario: dict[str, Any],
    destination: str,
    active: list[str],
    outbound: dict,
    inbound: dict,
    night_configs: tuple,
    documents: list[str],
) -> LogisticsProposal:
    nights = trip_nights(scenario)
    dates = trip_dates(scenario)
    segments: list[tuple[int, int, tuple]] = []
    for index, config in enumerate(night_configs):
        canonical = tuple(sorted(config))
        if segments and segments[-1][2] == canonical:
            segments[-1] = (segments[-1][0], index + 1, canonical)
        else:
            segments.append((index, index + 1, canonical))

    lodging = []
    for first, last, config in segments:
        by_hotel: dict[str, list[dict]] = {}
        for group, hotel_id, room_type in config:
            by_hotel.setdefault(hotel_id, []).append(
                {"room_type": room_type, "traveler_ids": list(group)}
            )
        for hotel_id, rooms in sorted(by_hotel.items()):
            lodging.append(
                {
                    "hotel_id": hotel_id,
                    "check_in": nights[first],
                    "check_out": dates[last],
                    "rooms": rooms,
                }
            )
    return LogisticsProposal.model_validate(
        {
            "destination": destination,
            "traveler_ids": active,
            "transport": [
                {
                    "transport_id": outbound["id"],
                    "date": scenario["trip"]["start_date"],
                    "traveler_ids": active,
                },
                {
                    "transport_id": inbound["id"],
                    "date": scenario["trip"]["end_date"],
                    "traveler_ids": active,
                },
            ],
            "lodging": lodging,
            "documents": [
                {"doc_id": doc_id, "traveler_ids": active} for doc_id in documents
            ],
        }
    )


def search_destination(
    scenario: dict[str, Any],
    destination: str,
    *,
    traveler_ids: Sequence[str] | None = None,
    relax: Iterable[str] | None = None,
    world: World | None = None,
    quiet_for: Iterable[str] = (),
) -> PackageSearch:
    """Exhaustively decide whether a valid logistics package exists.

    ``quiet_for`` restricts the named travelers to quiet hotels. It is a
    preference filter used only for reference packages, never for verdicts.
    """

    world = world or load_world()
    relax_list = normalize_relaxations(relax)
    relax_set = set(relax_list)
    travelers = {item["id"]: item for item in scenario["travelers"]}
    active = list(traveler_ids) if traveler_ids is not None else list(travelers)

    blockers, outbound, inbound, hotels = _non_budget_blockers(
        world, scenario, destination, active, relax_set
    )
    if blockers:
        return PackageSearch(
            destination=destination,
            traveler_ids=tuple(active),
            relax=tuple(relax_list),
            exists=False,
            blockers=blockers,
        )

    info = world.destinations[destination]
    cheapest_out = min(outbound, key=lambda item: (item["price_pp"], item["id"]))
    cheapest_in = min(inbound, key=lambda item: (item["price_pp"], item["id"]))
    documents = list(info.get("documents", []))
    doc_fee = sum(world.documents[doc_id]["fee_pp_ils"] for doc_id in documents)
    local = info["local_transport_pp_per_day"] * len(trip_dates(scenario))
    fixed_pp = cheapest_out["price_pp"] + cheapest_in["price_pp"] + doc_fee + local

    capped = [
        traveler_id
        for traveler_id in active
        if travelers[traveler_id].get("personal_budget_ils") is not None
    ]
    night, examined = _night_front(world, active, hotels, travelers, capped, frozenset(quiet_for))
    if not night:
        return PackageSearch(
            destination=destination,
            traveler_ids=tuple(active),
            relax=tuple(relax_list),
            exists=False,
            blockers=[Blocker("NO_LODGING_OPTION", destination, tuple(sorted(quiet_for)))],
        )
    stay = [(tuple(Fraction(0) for _ in range(len(capped) + 1)), ())]
    for _ in trip_nights(scenario):
        stay = _minkowski(stay, [(vector, (payload,)) for vector, payload in night])
        examined += len(stay)

    fixed_total = fixed_pp * len(active)
    totals = []
    for vector, nights in stay:
        total = fixed_total + vector[0]
        personal = {
            traveler_id: fixed_pp + vector[index + 1]
            for index, traveler_id in enumerate(capped)
        }
        totals.append((total, personal, nights))

    min_total = int(min(item[0] for item in totals))
    min_personal = {
        traveler_id: int(min(item[1][traveler_id] for item in totals))
        for traveler_id in capped
    }
    if "budget" in relax_set:
        feasible = totals
    else:
        feasible = [
            item
            for item in totals
            if item[0] <= scenario["group_budget_ils"]
            and all(
                item[1][traveler_id] <= travelers[traveler_id]["personal_budget_ils"]
                for traveler_id in capped
            )
        ]

    result = PackageSearch(
        destination=destination,
        traveler_ids=tuple(active),
        relax=tuple(relax_list),
        exists=bool(feasible),
        blockers=[],
        min_total=min_total,
        min_personal=min_personal,
        lodging_points_examined=examined,
    )
    if not feasible:
        if min_total > scenario["group_budget_ils"]:
            result.blockers.append(
                Blocker(
                    "GROUP_BUDGET",
                    destination,
                    facts={
                        "min_logistics_total_ils": min_total,
                        "group_budget_ils": scenario["group_budget_ils"],
                    },
                )
            )
        for traveler_id in capped:
            cap = travelers[traveler_id]["personal_budget_ils"]
            if min_personal[traveler_id] > cap:
                result.blockers.append(
                    Blocker(
                        "PERSONAL_BUDGET",
                        destination,
                        (traveler_id,),
                        {
                            "min_personal_logistics_ils": min_personal[traveler_id],
                            "personal_budget_ils": cap,
                        },
                    )
                )
        if not result.blockers:
            result.blockers.append(
                Blocker(
                    "BUDGET_COMBINATION",
                    destination,
                    facts={
                        "group_budget_ils": scenario["group_budget_ils"],
                        "note": "no package meets the group and personal caps together",
                    },
                )
            )
        return result

    best_total, _, best_nights = min(feasible, key=lambda item: item[0])
    witness = _witness(
        scenario, destination, active, cheapest_out, cheapest_in, best_nights, documents
    )
    report = validate_logistics(scenario, witness, world=world, relax=relax_set)
    if not report.passed or report.computed_budget is None:
        raise RuntimeError(
            "Feasibility search and validation engine disagree for "
            f"{destination}: {[item.code for item in report.violations if item.blocking]}"
        )
    if report.computed_budget.total != int(best_total):
        raise RuntimeError(
            f"Feasibility search cost {best_total} differs from engine cost "
            f"{report.computed_budget.total} for {destination}."
        )
    result.witness = witness
    result.witness_total = report.computed_budget.total
    result.witness_per_traveler = dict(report.computed_budget.per_traveler)
    return result


QUIET_WISH = "שקט"


def reference_packages(
    scenario: dict[str, Any],
    destination: str,
    *,
    traveler_ids: Sequence[str],
    relax: Iterable[str] = (),
    world: World | None = None,
) -> list[dict[str, Any]]:
    """Verified packages that show what cheaper or wish-aware lodging costs.

    Each package passed the validation engine. Remaining budgets are what is
    left for activities after that package.
    """

    world = world or load_world()
    relax = tuple(relax)
    travelers = {item["id"]: item for item in scenario["travelers"]}
    variants = [("cheapest_valid_package", ())]
    quiet = tuple(t for t in traveler_ids if QUIET_WISH in travelers[t].get("wishes", []))
    if quiet:
        variants.append((f"cheapest_valid_package_with_quiet_hotel_for_{'_'.join(quiet)}", quiet))
    packages: list[dict[str, Any]] = []
    seen: set[str] = set()
    for label, quiet_for in variants:
        search = search_destination(
            scenario, destination, traveler_ids=traveler_ids, relax=relax, world=world, quiet_for=quiet_for
        )
        if not search.exists:
            continue
        encoded = search.witness.model_dump_json()
        if encoded in seen:
            continue
        seen.add(encoded)
        budget_relaxed = "budget" in relax
        packages.append(
            {
                "label": label,
                "logistics_total_ils": search.witness_total,
                "logistics_per_traveler_ils": search.witness_per_traveler,
                "left_for_activities_group_ils": None if budget_relaxed
                else scenario["group_budget_ils"] - search.witness_total,
                "left_for_activities_personal_ils": {
                    t: travelers[t]["personal_budget_ils"] - search.witness_per_traveler[t]
                    for t in traveler_ids
                    if travelers[t].get("personal_budget_ils") is not None and not budget_relaxed
                },
                "package": search.witness.model_dump(
                    include={"destination", "traveler_ids", "transport", "lodging", "documents"}
                ),
            }
        )
    return packages


def _relaxation_sets() -> list[tuple[str, ...]]:
    sets: list[tuple[str, ...]] = []
    for size in range(1, len(ALLOWED_RELAXATIONS) + 1):
        sets.extend(combinations(ALLOWED_RELAXATIONS, size))
    return sets


def analyze_relaxations(
    scenario: dict[str, Any],
    *,
    world: World | None = None,
    unrestricted: dict[str, PackageSearch] | None = None,
) -> list[RelaxedOption]:
    """List minimal documented relaxations that admit a valid package.

    A relaxation set is minimal for a destination when no proper subset of it
    already admits a valid package there. With ``everyone_travels`` only the
    largest traveler groups that work are kept.
    """

    world = world or load_world()
    all_ids = [item["id"] for item in scenario["travelers"]]
    options: list[RelaxedOption] = []
    for destination in scenario["destinations_allowed"]:
        blocked_by_rule = set()
        if unrestricted and destination in unrestricted:
            for blocker in unrestricted[destination].blockers:
                if blocker.code in NON_BUDGET_BLOCKERS:
                    blocked_by_rule.update(blocker.traveler_ids)
        working: list[set[str]] = []
        for relax in _relaxation_sets():
            if any(found <= set(relax) for found in working):
                continue
            if "everyone_travels" not in relax:
                result = search_destination(
                    scenario, destination, relax=relax, world=world
                )
                if result.exists:
                    working.append(set(relax))
                    options.append(
                        RelaxedOption(
                            key=f"{destination}:{'+'.join(relax)}",
                            destination=destination,
                            relax=tuple(relax),
                            traveler_ids=tuple(all_ids),
                            excluded=(),
                            cause_specific=True,
                            search=result,
                        )
                    )
                continue
            for size in range(len(all_ids) - 1, 0, -1):
                found_any = False
                for group in combinations(all_ids, size):
                    result = search_destination(
                        scenario,
                        destination,
                        traveler_ids=list(group),
                        relax=relax,
                        world=world,
                    )
                    if not result.exists:
                        continue
                    found_any = True
                    excluded = tuple(item for item in all_ids if item not in group)
                    options.append(
                        RelaxedOption(
                            key=f"{destination}:{'+'.join(relax)}:-{'-'.join(excluded)}",
                            destination=destination,
                            relax=tuple(relax),
                            traveler_ids=tuple(group),
                            excluded=excluded,
                            cause_specific=bool(excluded)
                            and set(excluded) <= blocked_by_rule,
                            search=result,
                        )
                    )
                if found_any:
                    working.append(set(relax))
                    break
    options.sort(
        key=lambda item: (
            len(item.relax),
            len(item.excluded),
            not item.cause_specific,
            item.search.witness_total or 0,
            item.key,
        )
    )
    return options


def screen_scenario(
    scenario: dict[str, Any],
    *,
    world: World | None = None,
) -> ScreeningResult:
    """Decide feasibility deterministically and, if needed, list relaxed options."""

    world = world or load_world()
    results = {
        destination: search_destination(scenario, destination, world=world)
        for destination in scenario["destinations_allowed"]
    }
    if any(item.exists for item in results.values()):
        return ScreeningResult(scenario["scenario_id"], "feasible", results)
    return ScreeningResult(
        scenario["scenario_id"],
        "infeasible",
        results,
        analyze_relaxations(scenario, world=world, unrestricted=results),
    )
