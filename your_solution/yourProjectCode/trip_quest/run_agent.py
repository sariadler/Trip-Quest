#!/usr/bin/env python3
"""Run one Stage 3 specialist independently."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from trip_quest.agent_context import (
    build_advocate_context,
    build_itinerary_context,
    build_logistics_context,
)
from trip_quest.agent_runtime import AgentRunError, assemble_agent_prompt, load_json
from trip_quest.agents import run_advocate, run_itinerary, run_logistics
from trip_quest.gemini_client import GeminiClient, GeminiError

RUNNERS = {
    "logistics": run_logistics,
    "itinerary": run_itinerary,
    "advocate": run_advocate,
}
CONTEXT_BUILDERS = {
    "logistics": build_logistics_context,
    "itinerary": build_itinerary_context,
    "advocate": build_advocate_context,
}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one Trip Quest specialist agent.")
    parser.add_argument("--agent", required=True, choices=sorted(RUNNERS))
    parser.add_argument("--input", required=True, help="Path to a specialist test_input.json")
    parser.add_argument(
        "--assemble-only",
        action="store_true",
        help="Build the filtered prompt without calling Gemini.",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Call Gemini. Omit this flag to stay offline.",
    )
    parser.add_argument(
        "--evidence-dir",
        help="Optional folder for the raw model text, result, and runtime metadata.",
    )
    return parser.parse_args(argv)


def _runtime_summary(client: GeminiClient) -> dict[str, Any]:
    meta = client.last_metadata
    return {
        "logical_generation": meta.get("logical_generation", 1),
        "infrastructure_retries": meta.get("infrastructure_retries", 0),
        "attempts": meta.get("attempts"),
        "elapsed_ms": meta.get("elapsed_ms"),
        "usage": meta.get("usage"),
        "model": meta.get("model"),
    }


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def save_evidence(
    evidence_dir: Path,
    client: GeminiClient,
    *,
    started_utc: str,
    result: dict[str, Any] | None = None,
    error: BaseException | None = None,
) -> None:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    metadata = dict(client.last_metadata)
    metadata["started_utc"] = started_utc
    _write_json(evidence_dir / "runtime_metadata.json", metadata)
    if client.last_raw_text:
        (evidence_dir / "raw_model_response.txt").write_text(
            client.last_raw_text, encoding="utf-8"
        )
    if result is not None:
        _write_json(evidence_dir / "cli_result.json", result)
    if error is not None:
        _write_json(
            evidence_dir / "error.json",
            {"type": type(error).__name__, "message": str(error)},
        )


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    payload = load_json(Path(args.input))
    context = CONTEXT_BUILDERS[args.agent](payload)
    prompt = assemble_agent_prompt(args.agent, context)

    if args.assemble_only or not args.live:
        print(f"agent={args.agent}")
        print(f"input={args.input}")
        print("gemini_called=false")
        print(f"prompt_chars={len(prompt)}")
        print(prompt)
        return 0

    client = GeminiClient()
    started_utc = datetime.now(timezone.utc).isoformat()
    evidence_dir = Path(args.evidence_dir) if args.evidence_dir else None
    try:
        result = RUNNERS[args.agent](payload, client)
    except (AgentRunError, GeminiError, ValueError) as exc:
        if evidence_dir is not None:
            save_evidence(evidence_dir, client, started_utc=started_utc, error=exc)
        raise
    if client.last_metadata:
        result["runtime"] = _runtime_summary(client)
    if evidence_dir is not None:
        save_evidence(evidence_dir, client, started_utc=started_utc, result=result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AgentRunError, GeminiError, ValueError) as exc:
        print(f"error={type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
