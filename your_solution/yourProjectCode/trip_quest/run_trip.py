#!/usr/bin/env python3
"""Run the Stage 4 Travel Orchestrator on one scenario or on all four.

Offline by default: without ``--live`` the command prints the deterministic
feasibility screening and calls no model.

Output protection: a live run never writes into ``your_solution/outputs/``
(the submission) unless ``--overwrite-official`` is given. By default a live run
writes its candidate files to ``candidate_outputs/<UTC timestamp>/`` next to this
package, and it refuses to reuse an existing evidence folder, so earlier
evidence is never overwritten. Check a candidate, then promote it deliberately.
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
    CANDIDATES_DIR,
    DEFAULT_MAX_GENERATIONS,
    OUTPUTS_DIR,
    failure_summary,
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
    parser.add_argument(
        "--out-dir",
        help="Folder for trip_plan_<sid>.json and trace_<sid>.json. Default for a live run: "
        "candidate_outputs/<UTC timestamp>/ (never the submission folder).",
    )
    parser.add_argument(
        "--overwrite-official",
        action="store_true",
        help="Allow a live run to write into your_solution/outputs/ (the submission). Off by default.",
    )
    parser.add_argument("--no-outputs", action="store_true", help="Do not write output files.")
    parser.add_argument("--evidence-dir", help="Folder for the run log, decisions and Gemini call records.")
    parser.add_argument("--keep-prompts", action="store_true", help="Store full prompts in the evidence.")
    return parser.parse_args(argv)


class OutputProtectionError(Exception):
    """A live run would overwrite the submission or earlier evidence."""


def resolve_destinations(
    args: argparse.Namespace, scenario_ids: list[str], *, now: datetime | None = None
) -> tuple[Path | None, Path | None]:
    """Decide where a live run writes, and refuse anything that would overwrite protected files.

    Returns ``(out_dir, evidence_dir)``. ``out_dir`` is ``None`` with ``--no-outputs``.
    """

    official = OUTPUTS_DIR.resolve()
    out_dir: Path | None = None
    if not args.no_outputs:
        if args.out_dir:
            out_dir = Path(args.out_dir)
        else:
            stamp = (now or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
            out_dir = CANDIDATES_DIR / stamp
        if out_dir.resolve() == official and not args.overwrite_official:
            raise OutputProtectionError(
                f"{official} is the submission folder. Live runs do not write there unless "
                "--overwrite-official is given. Omit --out-dir to write a candidate, or point "
                "--out-dir at another folder."
            )
        if out_dir.resolve() != official:
            existing = [
                out_dir / f"{prefix}_{sid}.json"
                for sid in scenario_ids
                for prefix in ("trip_plan", "trace")
                if (out_dir / f"{prefix}_{sid}.json").exists()
            ]
            if existing:
                raise OutputProtectionError(
                    "Candidate files already exist and would be replaced: "
                    + ", ".join(str(path) for path in existing)
                )
    elif args.overwrite_official:
        raise OutputProtectionError("--overwrite-official has no effect with --no-outputs.")

    evidence_dir = Path(args.evidence_dir) if args.evidence_dir else None
    if evidence_dir is not None:
        taken = [evidence_dir / sid for sid in scenario_ids if (evidence_dir / sid).exists()]
        if taken:
            raise OutputProtectionError(
                "Evidence is never overwritten. These folders already exist: "
                + ", ".join(str(path) for path in taken)
            )
    return out_dir, evidence_dir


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

    try:
        out_dir, evidence_dir = resolve_destinations(args, scenario_ids)
    except OutputProtectionError as exc:
        print(f"error=OutputProtectionError: {exc}", file=sys.stderr)
        return 2

    client = GeminiClient()
    world = load_world()
    budget = args.max_generations
    exit_code = 0
    for sid in scenario_ids:
        started = datetime.now(timezone.utc).isoformat()
        result = run_workflow(sid, client, world=world, max_generations=budget, keep_prompts=args.keep_prompts)
        budget -= result["generations_used"]
        written = [] if out_dir is None else write_outputs(result, out_dir)
        if evidence_dir is not None:
            evidence = evidence_dir / sid
            write_evidence(result, evidence)
            (evidence / "started_utc.txt").write_text(started + "\n", encoding="utf-8")
        print(
            json.dumps(
                {
                    "scenario_id": sid,
                    "outcome": result["outcome"],
                    "reason": result["outcome_reason"],
                    "generations_used": result["generations_used"],
                    "provider_usage": result["provider_usage"],
                    "tracks": result["tracks"],
                    "outputs": [str(path) for path in written],
                    "trace": result["trace"],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        summary = failure_summary(result, evidence_dir / sid if evidence_dir is not None else None)
        if summary is not None:
            print(summary, file=sys.stderr)
            exit_code = 2
    return exit_code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except GeminiError as exc:
        print(f"TRIPQUEST RUN FAILED before planning: {type(exc).__name__}: {exc}", file=sys.stderr)
        print("  next step: check GEMINI_API_KEY (and GEMINI_MODEL, if set) in yourProjectCode/.env", file=sys.stderr)
        raise SystemExit(1)
