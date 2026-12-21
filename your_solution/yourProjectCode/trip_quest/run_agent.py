#!/usr/bin/env python3
"""Run one Stage 3 specialist independently."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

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
    return parser.parse_args(argv)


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
    result = RUNNERS[args.agent](payload, client)
    if client.last_metadata:
        result["runtime"] = {
            "logical_generation": client.last_metadata.get("logical_generation", 1),
            "infrastructure_retries": client.last_metadata.get(
                "infrastructure_retries", 0
            ),
            "attempts": client.last_metadata.get("attempts"),
            "elapsed_ms": client.last_metadata.get("elapsed_ms"),
            "usage": client.last_metadata.get("usage"),
            "model": client.last_metadata.get("model"),
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AgentRunError, GeminiError, ValueError) as exc:
        print(f"error={type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
