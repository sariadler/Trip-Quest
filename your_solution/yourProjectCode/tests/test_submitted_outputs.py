"""Guards for the committed submission files in ``your_solution/outputs/``.

These tests read the files exactly as submitted. They never call a model and
never rewrite anything. They protect three properties:

* the eight official files exist and pass the unchanged official validator,
* every submitted plan and trace is byte-for-byte the content of a recorded
  orchestrator run kept under ``stage4-travel-agent/evidence/`` (nothing was
  edited after the run),
* every submitted trace is chronological, uses only official actions, and
  stays inside the three-round limit per plan track.
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
# By default these tests read the submission. To check a candidate before promoting it, point
# TRIPQUEST_OUTPUTS_DIR at the candidate folder and TRIPQUEST_SCENARIOS at the scenarios it holds.
OUTPUTS = Path(os.environ.get("TRIPQUEST_OUTPUTS_DIR") or REPO_ROOT / "your_solution" / "outputs").resolve()
EVIDENCE = REPO_ROOT / "your_solution" / "stage4-travel-agent" / "evidence"
VALIDATOR_PATH = REPO_ROOT / "instructions_and_data" / "selfValidationTool" / "validate.py"
SCENARIOS = tuple(os.environ.get("TRIPQUEST_SCENARIOS", "s1,s2,s3,s4").split(","))
SELECTED_RUNS = {"s1": "run13", "s2": "run19", "s3": "run18", "s4": "run18"}
DEFAULT_OUTPUTS = (REPO_ROOT / "your_solution" / "outputs").resolve()
ACTIONS = {"propose", "veto", "revise", "approve", "escalate"}
RELAX_KEYS = {"budget", "passport", "abroad_only", "everyone_travels"}


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _validator():
    spec = importlib.util.spec_from_file_location("official_validate_outputs", VALIDATOR_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = _validator()
WORLD = VALIDATOR.World(str(REPO_ROOT / "instructions_and_data" / "data"))


def _scenario(sid: str) -> dict:
    return _load(REPO_ROOT / "instructions_and_data" / "scenarios" / f"{sid}.json")


def test_all_official_files_exist():
    for sid in SCENARIOS:
        assert (OUTPUTS / f"trip_plan_{sid}.json").is_file(), sid
        assert (OUTPUTS / f"trace_{sid}.json").is_file(), sid


@pytest.mark.parametrize("sid", SCENARIOS)
def test_submitted_files_pass_the_official_validator(sid: str):
    scenario = _scenario(sid)
    plan = _load(OUTPUTS / f"trip_plan_{sid}.json")
    trace = _load(OUTPUTS / f"trace_{sid}.json")
    plan_failures, _ = VALIDATOR.check_trip_plan(WORLD, scenario, plan)
    trace_failures, _ = VALIDATOR.check_trace(trace, scenario, plan["status"])
    assert plan_failures == []
    assert trace_failures == []


@pytest.mark.parametrize("sid", SCENARIOS)
def test_submitted_files_are_unedited_copies_of_a_recorded_run(sid: str):
    plan = _load(OUTPUTS / f"trip_plan_{sid}.json")
    trace = _load(OUTPUTS / f"trace_{sid}.json")
    matches = [
        run.parent
        for run in EVIDENCE.glob(f"run*/{sid}/trip_plan_{sid}.json")
        if _load(run) == plan and _load(run.parent / f"trace_{sid}.json") == trace
    ]
    assert matches, f"no recorded run under stage4-travel-agent/evidence produced the submitted {sid} files"
    # The same run folder must also hold the full run log and the raw Gemini call records.
    assert (matches[0] / "run_log.json").is_file()
    assert (matches[0] / "gemini_calls.json").is_file()
    if OUTPUTS == DEFAULT_OUTPUTS:
        assert any(path.parent.name == SELECTED_RUNS[sid] for path in matches)


@pytest.mark.parametrize("sid", SCENARIOS)
def test_submitted_trace_is_chronological_and_uses_official_actions(sid: str):
    trace = _load(OUTPUTS / f"trace_{sid}.json")
    assert [event["step"] for event in trace] == list(range(1, len(trace) + 1))
    assert {event["action"] for event in trace} <= ACTIONS
    assert all(1 <= event["round"] <= 3 for event in trace)
    assert len({event["agent"] for event in trace}) >= 3


def test_every_plan_track_in_the_trace_stays_within_three_rounds():
    """A track restarts at round 1; rounds never go back inside it and never pass 3."""

    for sid in SCENARIOS:
        trace = _load(OUTPUTS / f"trace_{sid}.json")
        previous = 0
        for event in trace:
            if event["round"] < previous and event["round"] != 1:
                pytest.fail(f"{sid}: round went from {previous} to {event['round']} inside a track")
            previous = event["round"]
            assert event["round"] <= 3


@pytest.mark.skipif("s4" not in SCENARIOS, reason="s4 is not among TRIPQUEST_SCENARIOS")
def test_infeasible_submission_meets_the_human_escalation_contract():
    scenario = _scenario("s4")
    plan = _load(OUTPUTS / "trip_plan_s4.json")
    trace = _load(OUTPUTS / "trace_s4.json")
    assert plan["status"] == "infeasible"
    assert plan["violated_constraints"]
    assert plan["question_for_human"].strip().endswith("?")
    assert trace[-1]["action"] == "escalate"
    alternatives = plan["alternatives"]
    assert len(alternatives) >= 2
    for alternative in alternatives:
        assert alternative["relaxes"] and set(alternative["relaxes"]) <= RELAX_KEYS
        assert alternative["days"] and alternative["lodging"] and alternative["transport"]
        assert alternative["traveler_ids"]
        assert alternative["tradeoffs"], "a relaxed alternative must explain what it relaxes"
    assert scenario["abroad_only"] is True


@pytest.mark.parametrize("sid", tuple(sid for sid in ("s1", "s2", "s3") if sid in SCENARIOS))
def test_feasible_submission_ends_with_travel_agent_approval(sid: str):
    plan = _load(OUTPUTS / f"trip_plan_{sid}.json")
    trace = _load(OUTPUTS / f"trace_{sid}.json")
    assert plan["status"] == "feasible"
    assert trace[-1]["agent"] == "travel_agent" and trace[-1]["action"] == "approve"
    assert all(event["action"] != "escalate" for event in trace)
