"""Deterministic evaluation and comparison of verified candidates.

A candidate reaches this module only after the validation engine passed it, so
every hard constraint already holds. What remains are soft quality criteria,
each a plain count or a verified shekel amount:

1. travelers_without_activity            (lower is better)
2. traveler_days_without_activity        (lower is better)
3. personal_overrun_ils                  (lower; only non-zero when the budget is relaxed)
4. avoidable_missed_shared_items         (lower)
5. min_activities_per_traveler           (higher)
6. total_participations                  (higher)
7. avoidably_isolated_travelers          (lower; alone in a hotel with no verified cost or wish reason)
8. unmet_wishes                          (lower)
9. min_distinct_activities_per_traveler  (higher; variety of the least varied traveler)
10. group_overrun_ils                    (lower; only non-zero when the budget is relaxed)

Repetition is measured as variety (criterion 9), not as a repeat count: a
repeat count would reward deleting activities, while variety only rewards
offering different activities.

There are no weights. ``compare`` uses Pareto dominance: a candidate is worse
than another only when it is no better on any criterion and worse on at least
one. Everything else is a genuine tradeoff that the orchestrator (Gemini)
decides with both profiles in its context. The numbered order above is used
only to choose which verified candidate is kept as the stored best when two
candidates trade off; total verified cost then breaks ties. Spending within a
satisfied budget is a resource, not a quality criterion, so a cheaper plan
never beats a better-served plan on cost alone.

The accommodation review answers one question with verified alternatives:
is a traveler who sleeps alone in a hotel (while the rest of the group is in
another hotel) there because the data requires it, because a wish or cost
requires it, or for no verified reason? A single room in the group's hotel is
not isolation.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import statistics
from collections import Counter
from fractions import Fraction
from typing import Any, Iterable, Sequence

from trip_quest.contracts import ItineraryProposal, LogisticsProposal, ValidationReport
from trip_quest.costs import trip_dates, trip_nights
from trip_quest.data_access import World, filter_hotels, get_activity
from trip_quest.engine import validate_logistics, validate_plan
from trip_quest.feasibility import QUIET_WISH, _room_partitions
from trip_quest.orchestrator.quality import participation_facts, quality_summary, schedulable_options
from trip_quest.orchestrator.routing import fingerprint

WISH_CODES = ("WISH_QUIET_UNMET", "WISH_NATURE_UNMET", "WISH_NIGHTLIFE_UNMET")

CRITERIA: tuple[tuple[str, str], ...] = (
    ("travelers_without_activity", "min"),
    ("traveler_days_without_activity", "min"),
    ("personal_overrun_ils", "min"),
    ("avoidable_missed_shared_items", "min"),
    ("min_activities_per_traveler", "max"),
    ("total_participations", "max"),
    ("avoidably_isolated_travelers", "min"),
    ("unmet_wishes", "min"),
    ("min_distinct_activities_per_traveler", "max"),
    ("group_overrun_ils", "min"),
)

CRITERION_HE = {
    "travelers_without_activity": "מטיילים בלי אף פעילות",
    "traveler_days_without_activity": "ימים מלאים בלי פעילות",
    "personal_overrun_ils": "חריגה מתקרות אישיות",
    "avoidable_missed_shared_items": "החמצות של פעילויות משותפות בלי סיבה",
    "min_activities_per_traveler": "פעילויות למטייל שמשתתף הכי מעט",
    "total_participations": "סך ההשתתפויות",
    "avoidably_isolated_travelers": "מטיילים לבד במלון בלי סיבה מאומתת",
    "unmet_wishes": "רצונות שלא נענו",
    "min_distinct_activities_per_traveler": "מגוון הפעילויות של המטייל עם הכי פחות גיוון",
    "group_overrun_ils": "חריגה מתקציב הקבוצה",
}

PRIORITY_RULE = (
    "Pareto dominance decides 'worse' (no better on any criterion, worse on one). Order used only to keep "
    "one stored best among tradeoffs: " + ", ".join(name for name, _ in CRITERIA) + ", then lower total cost."
)

MAX_ENGINE_CHECKS = 12
LOW_PARTICIPATION_SHARE = Fraction(1, 2)

_profile_cache: dict[tuple, dict[str, Any]] = {}
_review_cache: dict[tuple, dict[str, Any]] = {}
_config_cache: dict[tuple, list[tuple]] = {}
_options_cache: dict[tuple, list[dict[str, Any]]] = {}


def _travelers(scenario: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {item["id"]: item for item in scenario["travelers"]}


def _scenario_key(scenario: dict[str, Any]) -> str:
    encoded = json.dumps(scenario, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]


def _caps(scenario: dict[str, Any], traveler_ids: Iterable[str]) -> dict[str, int]:
    travelers = _travelers(scenario)
    return {
        t: travelers[t]["personal_budget_ils"]
        for t in traveler_ids
        if travelers[t].get("personal_budget_ils") is not None
    }


def _quiet_wishers(scenario: dict[str, Any], traveler_ids: Iterable[str]) -> list[str]:
    travelers = _travelers(scenario)
    return [t for t in traveler_ids if QUIET_WISH in travelers[t].get("wishes", [])]


def _overrun(per_traveler: dict[str, int], caps: dict[str, int]) -> dict[str, int]:
    return {t: per_traveler[t] - cap for t, cap in caps.items() if per_traveler.get(t, 0) > cap}


# --------------------------------------------------------------------------
# Accommodation facts
# --------------------------------------------------------------------------


def night_assignments(scenario: dict[str, Any], logistics: LogisticsProposal) -> dict[str, dict[str, str]]:
    """Hotel of every traveler on every trip night."""

    result: dict[str, dict[str, str]] = {night: {} for night in trip_nights(scenario)}
    for stay in logistics.lodging:
        for night in result:
            if stay.check_in <= night < stay.check_out:
                for room in stay.rooms:
                    for traveler_id in room.traveler_ids:
                        result[night][traveler_id] = stay.hotel_id
    return result


def alone_in_hotel(scenario: dict[str, Any], logistics: LogisticsProposal) -> dict[str, dict[str, Any]]:
    """Travelers who are the only group member in their hotel on a night the group is split."""

    alone: dict[str, dict[str, Any]] = {}
    for night, by_traveler in night_assignments(scenario, logistics).items():
        counts = Counter(by_traveler.values())
        if len(counts) < 2:
            continue
        for traveler_id, hotel_id in by_traveler.items():
            if counts[hotel_id] == 1:
                entry = alone.setdefault(traveler_id, {"hotel_ids": [], "nights": []})
                if hotel_id not in entry["hotel_ids"]:
                    entry["hotel_ids"].append(hotel_id)
                entry["nights"].append(night)
    return alone


def _lodging_shares(world: World, scenario: dict[str, Any], logistics: LogisticsProposal) -> tuple[int, dict[str, Fraction]]:
    total = 0
    shares: dict[str, Fraction] = {t: Fraction(0) for t in logistics.traveler_ids}
    nights = trip_nights(scenario)
    for stay in logistics.lodging:
        count = sum(1 for night in nights if stay.check_in <= night < stay.check_out)
        prices = world.hotels[stay.hotel_id]["room_price_per_night"]
        for room in stay.rooms:
            room_total = prices[room.room_type] * count
            total += room_total
            for traveler_id in room.traveler_ids:
                shares[traveler_id] += Fraction(room_total, len(room.traveler_ids))
    return total, shares


def _constant_configs(world: World, scenario: dict[str, Any], destination: str, traveler_ids: Sequence[str]) -> list[tuple]:
    """Every same-hotel-all-stay room arrangement that respects each occupant's max_steps."""

    travelers = _travelers(scenario)
    limits = tuple(travelers[t].get("max_steps") for t in traveler_ids)
    key = (destination, tuple(traveler_ids), limits)
    if key in _config_cache:
        return _config_cache[key]
    hotels = filter_hotels(world, city=destination)
    capacity = world.rules["room_types"]
    options: dict[tuple[str, ...], list[tuple]] = {}
    configs: list[tuple] = []
    for partition in _room_partitions(list(traveler_ids)):
        per_group = []
        for group in partition:
            if group not in options:
                options[group] = [
                    (group, hotel["id"], room_type, price)
                    for hotel in hotels
                    if all(travelers[t].get("max_steps") is None or hotel["steps"] <= travelers[t]["max_steps"] for t in group)
                    for room_type, price in sorted(hotel["room_price_per_night"].items())
                    if capacity.get(room_type, 0) >= len(group)
                ]
            per_group.append(options[group])
        configs.extend(itertools.product(*per_group))
    _config_cache[key] = configs
    return configs


def _config_facts(world: World, config: tuple, nights: int) -> dict[str, Any]:
    hotel_of = {t: hotel_id for group, hotel_id, _, _ in config for t in group}
    counts = Counter(hotel_of.values())
    alone = sorted(t for t, h in hotel_of.items() if len(counts) > 1 and counts[h] == 1)
    shares = {t: Fraction(price * nights, len(group)) for group, _, _, price in config for t in group}
    quiet = {t for t, h in hotel_of.items() if world.hotels[h].get("quiet")}
    return {
        "lodging_total": sum(price for _, _, _, price in config) * nights,
        "shares": shares,
        "alone": alone,
        "quiet": quiet,
        "hotel_of": hotel_of,
    }


def _lodging_rows(scenario: dict[str, Any], config: tuple) -> list[dict[str, Any]]:
    by_hotel: dict[str, list[dict[str, Any]]] = {}
    for group, hotel_id, room_type, _ in sorted(config, key=lambda item: (item[1], item[0])):
        by_hotel.setdefault(hotel_id, []).append({"room_type": room_type, "traveler_ids": list(group)})
    nights = trip_nights(scenario)
    return [
        {"hotel_id": hotel_id, "check_in": nights[0], "check_out": scenario["trip"]["end_date"], "rooms": rooms}
        for hotel_id, rooms in sorted(by_hotel.items())
    ]


def _with_lodging(logistics: LogisticsProposal, rows: list[dict[str, Any]]) -> LogisticsProposal:
    data = logistics.model_dump()
    data["lodging"] = rows
    return LogisticsProposal.model_validate(data)


def accommodation_review(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal | None,
    report: ValidationReport,
    relax: Iterable[str] = (),
) -> dict[str, Any]:
    """Who sleeps alone in a hotel, why, and what verified alternatives cost.

    Alternatives keep transport, documents, and the itinerary unchanged and use
    one hotel per traveler for the whole stay. Each listed alternative passed
    the validation engine under the track's relaxations. Classification of a
    traveler who is alone in a hotel:

    - ``avoidable``: an engine-verified arrangement puts them with others,
      keeps every quiet-wish traveler who has a quiet hotel in one, costs no
      more in total, and adds no personal overrun;
    - ``costlier``: such an arrangement exists but costs more or adds overrun;
    - ``wish_tradeoff``: only arrangements that take a quiet-wish traveler out
      of a quiet hotel avoid it;
    - ``necessary``: no valid arrangement avoids it.
    """

    relax = tuple(sorted(set(relax)))
    key = (_scenario_key(scenario), fingerprint(logistics), fingerprint(itinerary) if itinerary else None, relax)
    if key in _review_cache:
        return _review_cache[key]

    traveler_ids = list(logistics.traveler_ids)
    alone_now = alone_in_hotel(scenario, logistics)
    assignments = night_assignments(scenario, logistics)
    hotels_by_traveler = {
        t: sorted({by_traveler[t] for by_traveler in assignments.values() if t in by_traveler}) for t in traveler_ids
    }
    review: dict[str, Any] = {
        "hotels_by_traveler": hotels_by_traveler,
        "group_split": any(len(set(by.values())) > 1 for by in assignments.values()),
        "alone_in_hotel": [],
        "avoidably_isolated": [],
        "note": "Alone means the only group member in that hotel on a night the group is split; "
        "a single room in the group's hotel is not isolation. Alternatives keep transport, documents "
        "and activities and were checked by the validation engine.",
    }
    budget = report.computed_budget
    if not alone_now or budget is None:
        _review_cache[key] = review
        return review

    budget_relaxed = "budget" in relax
    caps = _caps(scenario, traveler_ids)
    nights = len(trip_nights(scenario))
    current_lodging, current_shares = _lodging_shares(world, scenario, logistics)
    current_overrun = sum(_overrun(budget.per_traveler, caps).values())
    quiet_wishers = _quiet_wishers(scenario, traveler_ids)
    quiet_now = {
        t for t in quiet_wishers
        if all(world.hotels[h].get("quiet") for h in hotels_by_traveler[t])
    }

    scored = []
    for config in _constant_configs(world, scenario, logistics.destination, traveler_ids):
        facts = _config_facts(world, config, nights)
        if len(facts["alone"]) >= len(alone_now):
            continue
        per_traveler = {}
        exact = True
        for t in traveler_ids:
            value = budget.per_traveler[t] - current_shares[t] + facts["shares"][t]
            if value.denominator != 1:
                exact = False
                break
            per_traveler[t] = int(value)
        if not exact:
            continue
        total = budget.total - current_lodging + facts["lodging_total"]
        if not budget_relaxed and (
            total > scenario["group_budget_ils"] or any(per_traveler[t] > cap for t, cap in caps.items())
        ):
            continue
        overrun = _overrun(per_traveler, caps)
        quiet_lost = sorted(t for t in quiet_now if t not in facts["quiet"])
        scored.append((len(quiet_lost) > 0, sum(overrun.values()), total, len(facts["alone"]), config, facts, per_traveler, overrun, quiet_lost))
    scored.sort(key=lambda item: item[:4] + (repr(item[4]),))

    verified: list[dict[str, Any]] = []
    checks = 0

    def first_verified(predicate) -> dict[str, Any] | None:
        nonlocal checks
        for found in verified:
            if predicate(found["_facts"], found["_quiet_lost"]):
                return found
        for keeps_quiet_failed, overrun_sum, total, _, config, facts, per_traveler, overrun, quiet_lost in scored:
            if checks >= MAX_ENGINE_CHECKS:
                return None
            if not predicate(facts, quiet_lost) or any(item["_config"] == config for item in verified):
                continue
            checks += 1
            candidate = _with_lodging(logistics, _lodging_rows(scenario, config))
            if itinerary is not None:
                checked = validate_plan(scenario, candidate, itinerary, world=world, relax=list(relax))
            else:
                checked = validate_logistics(scenario, candidate, world=world, relax=list(relax))
            if not checked.passed or checked.computed_budget is None or checked.computed_budget.total != total:
                continue
            entry = {
                "_config": config,
                "_facts": facts,
                "_quiet_lost": quiet_lost,
                "lodging": [stay.model_dump() for stay in candidate.lodging],
                "total_ils": total,
                "delta_total_ils": total - budget.total,
                "per_traveler_ils": per_traveler,
                "delta_per_traveler_ils": {
                    t: per_traveler[t] - budget.per_traveler[t]
                    for t in traveler_ids
                    if per_traveler[t] != budget.per_traveler[t]
                },
                "personal_overrun_ils": overrun,
                "alone_travelers": facts["alone"],
                "quiet_wish_hotel_lost_for": quiet_lost,
                "verified_by_engine": True,
            }
            verified.append(entry)
            return entry
        return None

    def public(entry: dict[str, Any] | None) -> dict[str, Any] | None:
        return None if entry is None else {k: v for k, v in entry.items() if not k.startswith("_")}

    for traveler_id in sorted(alone_now):
        keep = first_verified(lambda facts, lost, t=traveler_id: t not in facts["alone"] and not lost)
        any_ = keep or first_verified(lambda facts, lost, t=traveler_id: t not in facts["alone"])
        if keep is not None:
            no_cost = keep["total_ils"] <= budget.total and sum(keep["personal_overrun_ils"].values()) <= current_overrun
            classification = "avoidable" if no_cost else "costlier"
        elif any_ is not None:
            classification = "wish_tradeoff"
        else:
            classification = "necessary"
        rooms = [
            room.room_type
            for stay in logistics.lodging
            for room in stay.rooms
            if traveler_id in room.traveler_ids
        ]
        review["alone_in_hotel"].append(
            {
                "traveler_id": traveler_id,
                "hotel_ids": alone_now[traveler_id]["hotel_ids"],
                "nights": alone_now[traveler_id]["nights"],
                "room_types": sorted(set(rooms)),
                "classification": classification,
                "best_alternative": public(keep if keep is not None else any_),
            }
        )
        if classification == "avoidable":
            review["avoidably_isolated"].append(traveler_id)
    _review_cache[key] = review
    return review


def lodging_options(
    world: World,
    scenario: dict[str, Any],
    destination: str,
    traveler_ids: Sequence[str],
    relax: Iterable[str],
    transport: dict[str, Any],
    documents: list[str],
) -> list[dict[str, Any]]:
    """Cheapest verified packages in which nobody sleeps alone in a hotel.

    ``transport`` holds the outbound and return records to price with (the
    cheapest operating ones). One option without wish filtering, and one that
    also keeps quiet-wish travelers in quiet hotels, when those exist.
    """

    relax = tuple(sorted(set(relax)))
    key = (_scenario_key(scenario), destination, tuple(traveler_ids), relax, transport["outbound"]["id"], transport["return"]["id"])
    if key in _options_cache:
        return _options_cache[key]
    caps = _caps(scenario, traveler_ids)
    nights = len(trip_nights(scenario))
    info = world.destinations[destination]
    fixed_pp = (
        transport["outbound"]["price_pp"]
        + transport["return"]["price_pp"]
        + sum(world.documents[doc_id]["fee_pp_ils"] for doc_id in documents)
        + info["local_transport_pp_per_day"] * len(trip_dates(scenario))
    )
    quiet_wishers = _quiet_wishers(scenario, traveler_ids)
    variants = [("cheapest_package_with_nobody_alone_in_a_hotel", ())]
    if quiet_wishers and any(h.get("quiet") for h in filter_hotels(world, city=destination)):
        variants.append((f"cheapest_package_with_nobody_alone_and_quiet_hotel_for_{'_'.join(quiet_wishers)}", tuple(quiet_wishers)))
    budget_relaxed = "budget" in relax
    scored = []
    for config in _constant_configs(world, scenario, destination, traveler_ids):
        facts = _config_facts(world, config, nights)
        if facts["alone"]:
            continue
        if any(value.denominator != 1 for value in facts["shares"].values()):
            continue
        per_traveler = {t: fixed_pp + int(facts["shares"][t]) for t in traveler_ids}
        total = fixed_pp * len(traveler_ids) + facts["lodging_total"]
        if not budget_relaxed and (
            total > scenario["group_budget_ils"] or any(per_traveler[t] > cap for t, cap in caps.items())
        ):
            continue
        overrun = _overrun(per_traveler, caps)
        scored.append((sum(overrun.values()), total, repr(config), config, facts, per_traveler, overrun))
    scored.sort(key=lambda item: item[:3])
    result: list[dict[str, Any]] = []
    for label, quiet_for in variants:
        for _, total, _, config, facts, per_traveler, overrun in scored:
            if not all(t in facts["quiet"] for t in quiet_for):
                continue
            proposal = LogisticsProposal.model_validate(
                {
                    "destination": destination,
                    "traveler_ids": list(traveler_ids),
                    "transport": [
                        {"transport_id": transport["outbound"]["id"], "date": scenario["trip"]["start_date"], "traveler_ids": list(traveler_ids)},
                        {"transport_id": transport["return"]["id"], "date": scenario["trip"]["end_date"], "traveler_ids": list(traveler_ids)},
                    ],
                    "lodging": _lodging_rows(scenario, config),
                    "documents": [{"doc_id": doc_id, "traveler_ids": list(traveler_ids)} for doc_id in documents],
                }
            )
            checked = validate_logistics(scenario, proposal, world=world, relax=list(relax))
            if not checked.passed or checked.computed_budget is None or checked.computed_budget.total != total:
                continue
            if any(item["package"]["lodging"] == [s.model_dump() for s in proposal.lodging] for item in result):
                break
            result.append(
                {
                    "label": label,
                    "logistics_total_ils": total,
                    "logistics_per_traveler_ils": per_traveler,
                    "personal_overrun_ils": overrun,
                    "left_for_activities_group_ils": None if budget_relaxed else scenario["group_budget_ils"] - total,
                    "package": {"lodging": [s.model_dump() for s in proposal.lodging]},
                }
            )
            break
    _options_cache[key] = result
    return result


# --------------------------------------------------------------------------
# Personal overrun relief (budget relaxed)
# --------------------------------------------------------------------------


def personal_overrun_relief(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    report: ValidationReport,
    relax: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """For each traveler above their personal cap: what makes up the cost and cheaper same-day swaps.

    Facts only: the traveler's lodging share against the cheapest share any
    accessible room gives them, their paid participations, and cheaper
    activities they may join on the same date. Nothing here removes anyone.
    """

    budget = report.computed_budget
    if budget is None:
        return []
    caps = _caps(scenario, logistics.traveler_ids)
    overruns = _overrun(budget.per_traveler, caps)
    if not overruns:
        return []
    travelers = _travelers(scenario)
    nights = len(trip_nights(scenario))
    _, shares = _lodging_shares(world, scenario, logistics)
    options = schedulable_options(world, scenario, logistics)
    hotels = filter_hotels(world, city=logistics.destination)
    result = []
    for traveler_id, excess in overruns.items():
        limit = travelers[traveler_id].get("max_steps")
        cheapest_share = min(
            (
                Fraction(price * nights, world.rules["room_types"][room_type])
                if room_type != "single" else Fraction(price * nights)
                for hotel in hotels
                if limit is None or hotel["steps"] <= limit
                for room_type, price in hotel["room_price_per_night"].items()
            ),
            default=None,
        )
        paid = []
        for day in itinerary.days:
            joined = {item.activity_id for item in day.items if traveler_id in item.traveler_ids}
            for item in day.items:
                if traveler_id not in item.traveler_ids:
                    continue
                price = (get_activity(world, item.activity_id) or {}).get("price_pp", 0)
                if price <= 0:
                    continue
                cheaper = sorted(
                    (
                        {"activity_id": o["activity_id"], "price_pp": o["price_pp"], "category": o["category"]}
                        for o in options.get(day.date, [])
                        if traveler_id in o["allowed_travelers"] and o["price_pp"] < price and o["activity_id"] not in joined
                    ),
                    key=lambda o: (o["price_pp"], o["activity_id"]),
                )[:2]
                paid.append({"date": day.date, "activity_id": item.activity_id, "price_pp": price, "cheaper_same_day": cheaper})
        result.append(
            {
                "traveler_id": traveler_id,
                "cost_ils": budget.per_traveler[traveler_id],
                "cap_ils": caps[traveler_id],
                "excess_ils": excess,
                "lodging_share_ils": int(shares[traveler_id]) if shares[traveler_id].denominator == 1 else float(shares[traveler_id]),
                "cheapest_accessible_room_share_ils": None if cheapest_share is None else (
                    int(cheapest_share) if cheapest_share.denominator == 1 else float(cheapest_share)
                ),
                "paid_participations": paid,
            }
        )
    return result


# --------------------------------------------------------------------------
# Profiles and comparison
# --------------------------------------------------------------------------


def candidate_profile(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    report: ValidationReport,
    relax: Iterable[str] = (),
) -> dict[str, Any]:
    """Soft quality criteria of a candidate that passed every hard check."""

    relax = tuple(sorted(set(relax)))
    key = (_scenario_key(scenario), fingerprint(logistics), fingerprint(itinerary), relax)
    if key in _profile_cache:
        return _profile_cache[key]
    summary = quality_summary(world, scenario, logistics, itinerary, report, relax)
    facts = participation_facts(world, scenario, itinerary, logistics.traveler_ids)
    budget = report.computed_budget
    caps = _caps(scenario, logistics.traveler_ids)
    personal = _overrun(budget.per_traveler, caps) if budget else {}
    repeated = {
        t: sum(
            count - 1
            for activity_id, count in item["repeated_activities"].items()
            if (get_activity(world, activity_id) or {}).get("category") != "food"
        )
        for t, item in facts["per_traveler"].items()
    }
    accommodation = accommodation_review(world, scenario, logistics, itinerary, report, relax)
    wishes = [
        {"code": v.code, "traveler_ids": list(v.traveler_ids)}
        for v in report.violations
        if not v.blocking and v.code in WISH_CODES
    ]
    criteria = {
        "travelers_without_activity": len(summary["travelers_without_activity"]),
        "traveler_days_without_activity": summary["traveler_days_without_activity"],
        "personal_overrun_ils": sum(personal.values()),
        "avoidable_missed_shared_items": summary["avoidable_missed_shared_items"],
        "min_activities_per_traveler": summary["min_activities_per_traveler"],
        "total_participations": sum(summary["activities_per_traveler"].values()),
        "avoidably_isolated_travelers": len(accommodation["avoidably_isolated"]),
        "unmet_wishes": len(wishes),
        "min_distinct_activities_per_traveler": min(
            (item["distinct_activities"] for item in facts["per_traveler"].values()), default=0
        ),
        "group_overrun_ils": max(0, budget.total - scenario["group_budget_ils"]) if budget else 0,
    }
    profile = {
        "criteria": criteria,
        "total_cost_ils": budget.total if budget else None,
        "per_traveler_cost_ils": dict(budget.per_traveler) if budget else {},
        "personal_overrun_by_traveler_ils": personal,
        "activities_per_traveler": summary["activities_per_traveler"],
        "repeated_non_food_participations": repeated,
        "distinct_activities": summary["distinct_activities"],
        "shared_items": summary["shared_items"],
        "unmet_wishes": wishes,
        "alone_in_hotel": [
            {"traveler_id": item["traveler_id"], "classification": item["classification"]}
            for item in accommodation["alone_in_hotel"]
        ],
    }
    profile["priority_key"] = priority_key(profile)
    _profile_cache[key] = profile
    return profile


def priority_key(profile: dict[str, Any]) -> list[int]:
    criteria = profile["criteria"]
    key = [criteria[name] if direction == "min" else -criteria[name] for name, direction in CRITERIA]
    return key + [profile["total_cost_ils"] or 0, -profile["distinct_activities"], -profile["shared_items"]]


def compare(current: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    """Verdict for ``current`` against ``other``: better, worse, equal, or tradeoff."""

    better, worse = [], []
    for name, direction in CRITERIA:
        a, b = current["criteria"][name], other["criteria"][name]
        if a == b:
            continue
        if (a < b) == (direction == "min"):
            better.append(name)
        else:
            worse.append(name)
    if better and worse:
        verdict = "tradeoff"
    elif better:
        verdict = "better"
    elif worse:
        verdict = "worse"
    else:
        verdict = "equal"
    return {
        "verdict": verdict,
        "better_on": better,
        "worse_on": worse,
        "total_cost_ils": {"current": current["total_cost_ils"], "other": other["total_cost_ils"]},
    }


# --------------------------------------------------------------------------
# Fairness facts for the Traveler Advocate
# --------------------------------------------------------------------------


def fairness_facts(
    world: World,
    scenario: dict[str, Any],
    logistics: LogisticsProposal,
    itinerary: ItineraryProposal,
    report: ValidationReport,
    relax: Iterable[str] = (),
) -> dict[str, Any]:
    """Grounded social and financial facts. Every item is a recommendation topic, never a veto reason."""

    profile = candidate_profile(world, scenario, logistics, itinerary, report, relax)
    activities = profile["activities_per_traveler"]
    median_activities = statistics.median(activities.values()) if activities else 0
    costs = profile["per_traveler_cost_ils"]
    median_cost = statistics.median(costs.values()) if costs else 0
    low = sorted(
        t for t, count in activities.items()
        if median_activities and Fraction(count) <= LOW_PARTICIPATION_SHARE * Fraction(median_activities)
    )
    return {
        "accommodation": accommodation_review(world, scenario, logistics, itinerary, report, relax),
        "participation": {
            "activities_per_traveler": activities,
            "group_median": median_activities,
            "at_most_half_of_group_median": low,
        },
        "personal_costs": {
            "per_traveler_ils": costs,
            "group_median_ils": median_cost,
            "personal_caps_ils": _caps(scenario, logistics.traveler_ids),
            "overrun_by_traveler_ils": profile["personal_overrun_by_traveler_ils"],
            "relief_options": personal_overrun_relief(world, scenario, logistics, itinerary, report, relax),
        },
        "unmet_wishes": profile["unmet_wishes"],
        "rule": "These are recommendation topics. A veto still needs a verified hard violation from the engine.",
    }
