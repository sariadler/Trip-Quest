"""Run the orchestrator workflow and write truthful outputs."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from trip_quest.agent_runtime import REPO_ROOT
from trip_quest.data_access import World, load_scenario, load_world
from trip_quest.gemini_client import SupportsGenerateJson
from trip_quest.orchestrator.events import official_trace, run_log
from trip_quest.orchestrator.gateway import SpecialistGateway
from trip_quest.orchestrator.graph import Runtime, build_graph
from trip_quest.orchestrator.state import MAX_ROUNDS

OUTPUTS_DIR = REPO_ROOT / "your_solution" / "outputs"
# Experimental and candidate runs go here (git-ignored), never into the submission folder.
CANDIDATES_DIR = REPO_ROOT / "your_solution" / "yourProjectCode" / "candidate_outputs"
DEFAULT_MAX_GENERATIONS = 25
RECURSION_LIMIT = 400


def _track_summary(track: Any) -> dict[str, Any]:
    approved = track.approved
    return {
        "key": track.key,
        "relax": list(track.relax),
        "traveler_ids": list(track.traveler_ids),
        "status": track.status,
        "final_round": track.round,
        "approved_round": approved.round if approved else None,
        "approved_total_ils": approved.report.computed_budget.total if approved else None,
        "advocate_veto_status": track.veto_status,
    }


def run_workflow(
    scenario_id: str,
    client: SupportsGenerateJson,
    *,
    world: World | None = None,
    max_generations: int = DEFAULT_MAX_GENERATIONS,
    max_rounds: int = MAX_ROUNDS,
    keep_prompts: bool = False,
) -> dict[str, Any]:
    world = world or load_world()
    scenario = load_scenario(scenario_id)
    gateway = SpecialistGateway(client, world, max_generations=max_generations, keep_prompts=keep_prompts)
    app = build_graph(Runtime(world=world, gateway=gateway, max_rounds=max_rounds))
    final = app.invoke(
        {"scenario_id": scenario_id, "scenario": scenario, "events": [], "decisions": []},
        config={"recursion_limit": RECURSION_LIMIT},
    )
    events = final.get("events", [])
    outcome = final.get("outcome")
    official = outcome in {"feasible", "infeasible"}
    return {
        "scenario_id": scenario_id,
        "outcome": outcome,
        "outcome_reason": final.get("outcome_reason"),
        "trip_plan": final.get("trip_plan") if official else None,
        "trace": official_trace(events) if official else None,
        "run_log": run_log(events),
        "decisions": final.get("decisions", []),
        "tracks": [_track_summary(track) for track in final.get("tracks", {}).values()],
        "screening": final["screening"].summary() if final.get("screening") else None,
        "calls": gateway.calls,
        "generations_used": gateway.generations_used,
        "error": final.get("error"),
    }


def _write(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_outputs(result: dict[str, Any], out_dir: Path) -> list[Path]:
    """Write the official files only for a truthful feasible or infeasible outcome."""

    if result["trip_plan"] is None:
        return []
    sid = result["scenario_id"]
    plan_path = out_dir / f"trip_plan_{sid}.json"
    trace_path = out_dir / f"trace_{sid}.json"
    _write(plan_path, result["trip_plan"])
    _write(trace_path, result["trace"])
    return [plan_path, trace_path]


def write_evidence(result: dict[str, Any], evidence_dir: Path) -> list[Path]:
    """Write the full run record: run log, decisions, Gemini calls, and outputs."""

    written = []
    summary = {key: result[key] for key in ("scenario_id", "outcome", "outcome_reason", "generations_used", "tracks", "error")}
    for name, payload in [
        ("run_summary.json", summary),
        ("run_log.json", result["run_log"]),
        ("decisions.json", result["decisions"]),
        ("gemini_calls.json", result["calls"]),
        ("screening.json", result["screening"]),
    ]:
        _write(evidence_dir / name, payload)
        written.append(evidence_dir / name)
    if result["trip_plan"] is not None:
        _write(evidence_dir / f"trip_plan_{result['scenario_id']}.json", result["trip_plan"])
        _write(evidence_dir / f"trace_{result['scenario_id']}.json", result["trace"])
        written += [evidence_dir / f"trip_plan_{result['scenario_id']}.json", evidence_dir / f"trace_{result['scenario_id']}.json"]
    return written
