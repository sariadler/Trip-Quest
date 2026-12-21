"""Cross-check the feasibility search against the unchanged official validator.

The search claims a lower bound (``min_total``, ``min_personal``) and a verdict
(``exists``). These tests judge random logistics packages with the official
``compute`` function, not with our own engine, and require that no package the
official tool accepts is cheaper than the claimed minimum or exists where the
search found none. This is a randomized soundness check, not a proof; the
proof argument is in ``stage4-travel-agent/rules.md``.
"""

from __future__ import annotations

import copy
import datetime as dt
import importlib.util
import random

import pytest

from trip_quest.agent_runtime import REPO_ROOT
from trip_quest.data_access import load_scenario, load_world
from trip_quest.feasibility import analyze_relaxations, screen_scenario, search_destination

WORLD = load_world()
VALIDATOR_PATH = REPO_ROOT / "instructions_and_data" / "selfValidationTool" / "validate.py"
_spec = importlib.util.spec_from_file_location("official_validate_feas", VALIDATOR_PATH)
VALIDATOR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(VALIDATOR)
OFFICIAL_WORLD = VALIDATOR.World(str(REPO_ROOT / "instructions_and_data" / "data"))

SAMPLES = 1500
ACCEPTED: dict[tuple[str, str], int] = {}


def _weekday(iso: str) -> str:
    return ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][dt.date.fromisoformat(iso).weekday()]


def random_package(rng, scenario, destination, traveler_ids):
    """A random package that respects tickets' operating days but nothing else."""

    trip = scenario["trip"]
    start, end = trip["start_date"], trip["end_date"]
    out = [t for t in WORLD.transport.values()
           if t["city"] == destination and t["direction"] == "outbound" and _weekday(start) in t["days"]]
    back = [t for t in WORLD.transport.values()
            if t["city"] == destination and t["direction"] == "return" and _weekday(end) in t["days"]]
    hotels = [h for h in WORLD.hotels.values() if h["city"] == destination]
    ids = list(traveler_ids)
    transport = []
    for ticket, date in ((rng.choice(out), start), (rng.choice(back), end)):
        transport.append({"transport_id": ticket["id"], "date": date, "traveler_ids": ids})
    shuffled = ids[:]
    rng.shuffle(shuffled)
    groups, index = [], 0
    while index < len(shuffled):
        size = rng.choice([1, 2]) if index + 1 < len(shuffled) else 1
        groups.append(shuffled[index:index + size])
        index += size
    travelers = {t["id"]: t for t in scenario["travelers"]}
    lodging = []
    day = dt.date.fromisoformat(start)
    while day < dt.date.fromisoformat(end):
        for group in groups:
            ok = [h for h in hotels if all(
                travelers[t]["max_steps"] is None or h["steps"] <= travelers[t]["max_steps"] for t in group)]
            hotel = rng.choice(ok or hotels)
            room = rng.choice([r for r in hotel["room_price_per_night"]
                               if WORLD.rules["room_types"][r] >= len(group)] or ["double"])
            lodging.append({"hotel_id": hotel["id"], "check_in": day.isoformat(),
                            "check_out": (day + dt.timedelta(days=1)).isoformat(),
                            "rooms": [{"room_type": room, "traveler_ids": group}]})
        day += dt.timedelta(days=1)
    documents = [{"doc_id": doc, "traveler_ids": ids} for doc in WORLD.destinations[destination].get("documents", [])]
    return {
        "scenario_id": scenario["scenario_id"], "status": "feasible", "destination": destination,
        "traveler_ids": ids, "transport": transport, "lodging": lodging, "days": [],
        "documents": documents, "tradeoffs": [], "budget": {"total": 0},
    }


def official_verdict(scenario, plan, relax=()):
    plan = copy.deepcopy(plan)
    plan["_relax"] = list(relax)
    probe = []
    VALIDATOR.compute(OFFICIAL_WORLD, scenario, plan, probe)
    plan["budget"]["total"] = plan["_computed"]["total"]
    fails: list[str] = []
    VALIDATOR.compute(OFFICIAL_WORLD, scenario, plan, fails)
    return fails, plan["_computed"]


@pytest.mark.parametrize("sid", ["s1", "s2", "s3", "s4"])
def test_no_official_valid_package_beats_the_claimed_minimum(sid):
    scenario = load_scenario(sid)
    everyone = [t["id"] for t in scenario["travelers"]]
    rng = random.Random(20270311)
    for destination in scenario["destinations_allowed"]:
        search = search_destination(scenario, destination, world=WORLD)
        accepted = 0
        for _ in range(SAMPLES):
            plan = random_package(rng, scenario, destination, everyone)
            fails, computed = official_verdict(scenario, plan)
            if fails:
                continue
            accepted += 1
            assert search.exists, f"{sid}/{destination}: official validator accepts a package the search rejected"
            assert computed["total"] >= search.min_total - 1
            for traveler_id, cost in computed["per_traveler"].items():
                if traveler_id in search.min_personal:
                    assert cost >= search.min_personal[traveler_id] - 1
        if not search.exists:
            assert accepted == 0
        ACCEPTED[(sid, destination)] = accepted


def test_every_witness_and_relaxed_witness_passes_the_official_validator():
    for sid in ("s1", "s2", "s3", "s4"):
        scenario = load_scenario(sid)
        screening = screen_scenario(scenario, world=WORLD)
        candidates = [(item, ()) for item in screening.destinations.values() if item.exists]
        candidates += [(item.search, item.relax) for item in screening.relaxed_options]
        assert candidates, sid
        for search, relax in candidates:
            witness = search.witness.model_dump()
            plan = {
                "scenario_id": sid, "status": "feasible", **witness, "days": [],
                "tradeoffs": [], "budget": {"total": search.witness_total},
            }
            fails, computed = official_verdict(scenario, plan, relax)
            assert fails == [], (sid, search.destination, relax, fails)
            assert computed["total"] == search.witness_total


def test_relaxed_alternatives_are_minimal_and_need_their_relaxation():
    scenario = load_scenario("s4")
    screening = screen_scenario(scenario, world=WORLD)
    for option in screening.relaxed_options:
        witness = option.search.witness.model_dump()
        plan = {"scenario_id": "s4", "status": "feasible", **witness, "days": [],
                "tradeoffs": [], "budget": {"total": option.search.witness_total}}
        assert official_verdict(scenario, plan, option.relax)[0] == []
        assert official_verdict(scenario, plan, ())[0] != []
        for dropped in option.relax:
            smaller = tuple(item for item in option.relax if item != dropped)
            if "everyone_travels" in option.relax:
                continue
            retry = search_destination(scenario, option.destination, relax=smaller, world=WORLD)
            assert not retry.exists, (option.key, dropped)


def test_relaxation_options_do_not_depend_on_scenario_ids():
    """The analysis reads only the scenario JSON and the datasets."""

    scenario = copy.deepcopy(load_scenario("s4"))
    scenario["scenario_id"] = "s9"
    first = analyze_relaxations(scenario, world=WORLD)
    second = analyze_relaxations(load_scenario("s4"), world=WORLD)
    assert [item.key for item in first] == [item.key for item in second]
