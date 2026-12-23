"""Run the orchestrator workflow and write truthful outputs."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from trip_quest.agent_runtime import REPO_ROOT
from trip_quest.data_access import World, load_scenario, load_world
from trip_quest.gemini_client import SupportsGenerateJson, is_quota_exhausted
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


def provider_usage(calls: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate the per-call records: model, attempts, retries, failures, tokens and latency."""

    tokens = {"prompt_token_count": 0, "candidates_token_count": 0, "total_token_count": 0}
    for call in calls:
        for key, value in (call.get("usage") or {}).items():
            if key in tokens:
                tokens[key] += value
    return {
        "models": sorted({call["model"] for call in calls if call.get("model")}),
        "logical_generations": len(calls),
        "attempts": sum(call.get("attempts") or 0 for call in calls),
        "infrastructure_retries": sum(call.get("infrastructure_retries") or 0 for call in calls),
        "technical_failures": sum((call.get("error") or {}).get("kind") == "technical" for call in calls),
        "contract_failures": sum((call.get("error") or {}).get("kind") == "contract" for call in calls),
        "tokens": tokens,
        "elapsed_ms": sum(call.get("elapsed_ms") or 0 for call in calls),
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
        "provider_usage": provider_usage(gateway.calls),
        "error": final.get("error"),
    }


SECRET_PATTERN = re.compile(r"AIza[0-9A-Za-z_\-]{20,}|(?i:api[_-]?key)\s*[=:]\s*\S+")


def failure_category(result: dict[str, Any]) -> str | None:
    """Classify a run that wrote no official output; None for feasible or infeasible."""

    outcome = result["outcome"]
    if outcome in {"feasible", "infeasible"}:
        return None
    if outcome == "unresolved":
        return "NEGOTIATION_UNRESOLVED"
    message = (result.get("error") or {}).get("message") or result.get("outcome_reason") or ""
    if "Generation budget" in message:
        return "GENERATION_BUDGET_EXHAUSTED"
    if "authentication failed" in message:
        return "PROVIDER_AUTH_FAILURE"
    if is_quota_exhausted(message):
        return "PROVIDER_QUOTA_EXHAUSTED"
    return "PROVIDER_FAILURE"


NEXT_STEP = {
    "PROVIDER_AUTH_FAILURE": "The provider rejected the credentials. Check GEMINI_API_KEY in yourProjectCode/.env.",
    "PROVIDER_QUOTA_EXHAUSTED": "The provider quota is exhausted. Wait for the quota to reset; retrying sooner will fail again.",
    "PROVIDER_FAILURE": "The model provider failed after bounded retries. Rerun later into a new evidence folder.",
    "GENERATION_BUDGET_EXHAUSTED": "The --max-generations budget of this command was spent. Rerun with a larger budget into a new evidence folder.",
    "NEGOTIATION_UNRESOLVED": "The agents found no approvable plan within three rounds. Inspect decisions.json and run_log.json.",
}


def failure_summary(result: dict[str, Any], evidence_dir: Path | None) -> str | None:
    """One actionable, secret-free summary for a run that wrote no plan or trace."""

    category = failure_category(result)
    if category is None:
        return None
    error = result.get("error") or {}
    reason = SECRET_PATTERN.sub("[REDACTED]", str(error.get("message") or result.get("outcome_reason") or ""))
    usage = result.get("provider_usage") or {}
    lines = [
        f"TRIPQUEST RUN FAILED: scenario {result['scenario_id']} - {category}",
        f"  outcome: {result['outcome']} (no trip_plan or trace written; this is not an infeasibility conclusion)",
        f"  agent: {error.get('agent', '-')}",
        f"  reason: {reason[:300]}",
        f"  generations used: {result['generations_used']}; provider attempts: {usage.get('attempts', '-')}; "
        f"infrastructure retries: {usage.get('infrastructure_retries', '-')}",
        f"  evidence: {evidence_dir if evidence_dir is not None else 'not saved (add --evidence-dir)'}",
        f"  next step: {NEXT_STEP[category]}",
    ]
    return "\n".join(lines)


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
    summary = {key: result[key] for key in ("scenario_id", "outcome", "outcome_reason", "generations_used", "provider_usage", "tracks", "error")}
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
