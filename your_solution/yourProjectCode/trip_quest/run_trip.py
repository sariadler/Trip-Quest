#!/usr/bin/env python3
"""Run the Stage 4 Travel Orchestrator on one scenario or on all four.

Offline by default: without ``--live`` the command prints the deterministic
feasibility screening and calls no model.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from trip_quest.data_access import load_scenario, load_world
from trip_quest.feasibility import screen_scenario
from trip_quest.gemini_client import GeminiClient, GeminiError
from trip_quest.orchestrator.runner import (
    DEFAULT_MAX_GENERATIONS,
    OUTPUTS_DIR,
    run_workflow,
    write_evidence,
    write_outputs,
)

SCENARIOS = ("s1", "s2", "s3", "s4")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Trip Quest travel orchestrator.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--scenario", choices=SCENARIOS)
    target.add_argument("--all", action="store_true", help="Run s1, s2, s3 and s4 in order.")
    parser.add_argument("--live", action="store_true", help="Call Gemini. Omit to stay offline.")
    parser.add_argument(
        "--max-generations",
        type=int,
        default=DEFAULT_MAX_GENERATIONS,
        help="Logical Gemini generations allowed for the whole command (shared across scenarios).",
    )
    parser.add_argument("--out-dir", default=str(OUTPUTS_DIR), help="Folder for trip_plan_<sid>.json and trace_<sid>.json.")
    parser.add_argument("--no-outputs", action="store_true", help="Do not write official output files.")
    parser.add_argument("--evidence-dir", help="Folder for the run log, decisions and Gemini call records.")
    parser.add_argument("--keep-prompts", action="store_true", help="Store full prompts in the evidence.")
    return parser.parse_args(argv)


def _screen(scenario_ids: list[str]) -> int:
    world = load_world()
    for sid in scenario_ids:
        result = screen_scenario(load_scenario(sid), world=world)
        print(json.dumps(result.summary(), ensure_ascii=False, indent=2))
    print("gemini_called=false (add --live to run the agents)")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    scenario_ids = list(SCENARIOS) if args.all else [args.scenario]
    if not args.live:
        return _screen(scenario_ids)

    client = GeminiClient()
    world = load_world()
    budget = args.max_generations
    exit_code = 0
    for sid in scenario_ids:
        started = datetime.now(timezone.utc).isoformat()
        result = run_workflow(sid, client, world=world, max_generations=budget, keep_prompts=args.keep_prompts)
        budget -= result["generations_used"]
        written = [] if args.no_outputs else write_outputs(result, Path(args.out_dir))
        if args.evidence_dir:
            evidence = Path(args.evidence_dir) / sid
            write_evidence(result, evidence)
            (evidence / "started_utc.txt").write_text(started + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "scenario_id": sid,
                    "outcome": result["outcome"],
                    "reason": result["outcome_reason"],
                    "generations_used": result["generations_used"],
                    "tracks": result["tracks"],
                    "outputs": [str(path) for path in written],
                    "trace": result["trace"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        if result["outcome"] not in {"feasible", "infeasible"}:
            exit_code = 2
    return exit_code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GeminiError as exc:
        print(f"error={type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
