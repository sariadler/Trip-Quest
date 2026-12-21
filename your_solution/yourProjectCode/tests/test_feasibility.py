"""Exhaustive feasibility screening on the real scenarios."""

from __future__ import annotations

import pytest

from trip_quest.data_access import load_scenario, load_world
from trip_quest.engine import validate_logistics
from trip_quest.feasibility import screen_scenario, search_destination

WORLD = load_world()


@pytest.mark.parametrize(
    ("sid", "verdict", "feasible"),
    [("s1", "feasible", ["ETH", "LON"]), ("s2", "feasible", ["ETH"]),
     ("s3", "feasible", ["ETH", "LON"]), ("s4", "infeasible", [])],
)
def test_screening_verdicts(sid, verdict, feasible):
    result = screen_scenario(load_scenario(sid), world=WORLD)
    assert result.verdict == verdict
    assert result.feasible_destinations == feasible


def test_witness_packages_pass_the_engine():
    for sid in ("s1", "s2", "s3"):
        scenario = load_scenario(sid)
        result = screen_scenario(scenario, world=WORLD)
        for destination in result.feasible_destinations:
            search = result.destinations[destination]
            report = validate_logistics(scenario, search.witness, world=WORLD)
            assert report.passed
            assert report.computed_budget.total == search.witness_total


def test_budget_blocker_reports_the_exact_minimum():
    scenario = load_scenario("s2")
    search = search_destination(scenario, "LON", world=WORLD)
    codes = {blocker.code: blocker.facts for blocker in search.blockers}
    assert not search.exists
    assert codes["GROUP_BUDGET"]["min_logistics_total_ils"] > scenario["group_budget_ils"]


def test_infeasible_scenario_lists_minimal_relaxations():
    result = screen_scenario(load_scenario("s4"), world=WORLD)
    keys = [item.key for item in result.relaxed_options]
    assert {"ETH:abroad_only", "ATH:passport", "LON:budget"} <= set(keys)
    assert all(len(item.relax) == 1 for item in result.relaxed_options)
    cause = next(item for item in result.relaxed_options if item.key.startswith("ATH:everyone_travels"))
    assert cause.excluded == ("yael",) and cause.cause_specific


def test_relaxed_witness_needs_its_relaxation():
    scenario = load_scenario("s4")
    for option in screen_scenario(scenario, world=WORLD).relaxed_options:
        witness = option.search.witness
        assert validate_logistics(scenario, witness, world=WORLD, relax=list(option.relax)).passed
        assert not validate_logistics(scenario, witness, world=WORLD).passed
