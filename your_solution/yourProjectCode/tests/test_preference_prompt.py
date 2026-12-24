"""Exchanged traveler wishes must come from structured fields, not fixed names."""

from __future__ import annotations

import copy

from trip_quest.data_access import load_scenario, load_world
from trip_quest.feasibility import screen_scenario
from trip_quest.orchestrator.contexts import brief_context, traveler_constraints
from trip_quest.orchestrator.decisions import load_orchestrator_prompt

WORLD = load_world()


def _wishes_by_id(travelers: list[dict]) -> dict[str, list[str]]:
    return {item["id"]: list(item["wishes"]) for item in travelers}


def test_orchestrator_prompt_reads_scenario_wishes_without_fixed_traveler_mapping():
    prompt = load_orchestrator_prompt()
    assert "nature for Noa" not in prompt
    assert "nightlife for Itai" not in prompt
    assert "each traveler's actual wishes" in prompt
    assert "structured traveler preference fields" in prompt
    assert "If the scenario narrative conflicts with them, follow the structured fields." in prompt


def test_exchanged_preferences_are_represented_from_structured_fields():
    scenario = copy.deepcopy(load_scenario("s2"))
    original_story = scenario["story"]
    travelers = {item["id"]: item for item in scenario["travelers"]}
    travelers["noa"]["wishes"] = ["חיי לילה"]
    travelers["itai"]["wishes"] = ["שקט", "טבע"]

    screening = screen_scenario(scenario, world=WORLD)
    context = brief_context(scenario, WORLD, screening)
    represented = _wishes_by_id(context["travelers"])
    constrained = _wishes_by_id(traveler_constraints(scenario))

    assert context["scenario"]["story"] == original_story
    assert "נועה רוצה שקט" in original_story
    assert "איתי רוצה לצאת בערב" in original_story
    assert represented["noa"] == ["חיי לילה"]
    assert represented["itai"] == ["שקט", "טבע"]
    assert represented["dana"] == []
    assert constrained == represented
    assert screening.feasible_destinations == screen_scenario(load_scenario("s2"), world=WORLD).feasible_destinations
