#!/usr/bin/env python3
"""Stage 1 single-agent baseline runner.

Assembles one prompt from prompt.md plus the official scenario, datasets,
and output-format files, then sends exactly one Gemini generation request.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

CODE_DIR = Path(__file__).resolve().parent
REPO_ROOT = CODE_DIR.parents[1]
PROMPT_PATH = REPO_ROOT / "your_solution" / "stage1-single-agent" / "prompt.md"
EVIDENCE_ROOT = REPO_ROOT / "your_solution" / "stage1-single-agent" / "baseline_evidence"
SCENARIO_DIR = REPO_ROOT / "instructions_and_data" / "scenarios"
DATA_DIR = REPO_ROOT / "instructions_and_data" / "data"
FORMAT_DIR = REPO_ROOT / "instructions_and_data" / "output-format"

PROMPT_START = "<!-- BEGIN_AGENT_PROMPT -->"
PROMPT_END = "<!-- END_AGENT_PROMPT -->"
ALLOWED_SCENARIOS = ("s1", "s2", "s3", "s4")


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def load_agent_prompt(prompt_path: Path = PROMPT_PATH) -> str:
    text = read_text(prompt_path)
    start = text.find(PROMPT_START)
    end = text.find(PROMPT_END)
    if start < 0 or end < 0 or end <= start:
        raise ValueError(f"Prompt markers were not found in {prompt_path}")
    prompt = text[start + len(PROMPT_START) : end].strip()
    if not prompt:
        raise ValueError(f"Agent prompt is empty in {prompt_path}")
    return prompt


def load_scenario(scenario_id: str) -> dict:
    if scenario_id not in ALLOWED_SCENARIOS:
        raise ValueError(f"Unknown scenario_id: {scenario_id}")
    path = SCENARIO_DIR / f"{scenario_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Scenario file not found: {path}")
    scenario = json.loads(read_text(path))
    if scenario.get("scenario_id") != scenario_id:
        raise ValueError(f"Scenario file {path} does not match {scenario_id}")
    return scenario


def load_runtime_payloads(scenario_id: str) -> dict[str, str]:
    scenario = load_scenario(scenario_id)
    return {
        "scenario": json.dumps(scenario, ensure_ascii=False, indent=2),
        "rules": read_text(DATA_DIR / "rules.json"),
        "transport": read_text(DATA_DIR / "transport.json"),
        "hotels": read_text(DATA_DIR / "hotels.json"),
        "activities": read_text(DATA_DIR / "activities.json"),
        "output_format_readme": read_text(FORMAT_DIR / "README.md"),
        "trip_plan_schema": read_text(FORMAT_DIR / "trip_plan.schema.json"),
        "example_trip_plan": read_text(FORMAT_DIR / "example_trip_plan.json"),
    }


def assemble_prompt(scenario_id: str) -> str:
    payloads = load_runtime_payloads(scenario_id)
    sections = [
        load_agent_prompt(),
        "",
        "=== SCENARIO JSON ===",
        payloads["scenario"],
        "",
        "=== RULES JSON ===",
        payloads["rules"],
        "",
        "=== TRANSPORT JSON ===",
        payloads["transport"],
        "",
        "=== HOTELS JSON ===",
        payloads["hotels"],
        "",
        "=== ACTIVITIES JSON ===",
        payloads["activities"],
        "",
        "=== OUTPUT FORMAT README ===",
        payloads["output_format_readme"],
        "",
        "=== TRIP PLAN SCHEMA ===",
        payloads["trip_plan_schema"],
        "",
        "=== EXAMPLE TRIP PLAN (FORMAT ONLY, SCENARIO s0) ===",
        payloads["example_trip_plan"],
    ]
    return "\n".join(sections).strip() + "\n"


def evidence_dir_for(scenario_id: str) -> Path:
    return EVIDENCE_ROOT / scenario_id


def evidence_files(scenario_id: str) -> dict[str, Path]:
    directory = evidence_dir_for(scenario_id)
    return {
        "prompt": directory / "assembled_prompt.txt",
        "raw": directory / "raw_response.txt",
        "metadata": directory / "run_metadata.json",
    }


def assert_evidence_writable(scenario_id: str) -> None:
    existing = [path for path in evidence_files(scenario_id).values() if path.exists()]
    if existing:
        names = ", ".join(path.name for path in existing)
        raise FileExistsError(
            f"Baseline evidence for {scenario_id} already exists ({names}). "
            "Original responses are never overwritten."
        )


def save_evidence(
    scenario_id: str,
    assembled_prompt: str,
    raw_response: str,
    model: str,
) -> Path:
    assert_evidence_writable(scenario_id)
    directory = evidence_dir_for(scenario_id)
    directory.mkdir(parents=True, exist_ok=True)
    files = evidence_files(scenario_id)
    files["prompt"].write_text(assembled_prompt, encoding="utf-8")
    files["raw"].write_text(raw_response, encoding="utf-8")
    metadata = {
        "scenario_id": scenario_id,
        "model": model,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "generation_requests": 1,
        "raw_response_file": files["raw"].name,
        "assembled_prompt_file": files["prompt"].name,
    }
    files["metadata"].write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return directory


def load_credentials() -> tuple[str, str]:
    load_dotenv(CODE_DIR / ".env")
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    model = os.getenv("GEMINI_MODEL", "").strip()
    if not api_key or not model:
        raise RuntimeError("GEMINI_API_KEY and GEMINI_MODEL must be set in yourProjectCode/.env")
    return api_key, model


def generate_once(assembled_prompt: str, api_key: str, model: str) -> str:
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=model,
        contents=assembled_prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            temperature=0.2,
        ),
    )
    text = getattr(response, "text", None)
    if text is None:
        return ""
    return text


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the Stage 1 single-agent baseline.")
    parser.add_argument("--scenario", required=True, choices=ALLOWED_SCENARIOS)
    parser.add_argument(
        "--assemble-only",
        action="store_true",
        help="Assemble and summarize the prompt without calling Gemini.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    assembled_prompt = assemble_prompt(args.scenario)

    if args.assemble_only:
        print(f"scenario_id={args.scenario}")
        print(f"assembled_prompt_chars={len(assembled_prompt)}")
        print("gemini_called=false")
        print("sections=prompt,scenario,rules,transport,hotels,activities,output_format,schema,example")
        return 0

    api_key, model = load_credentials()
    assert_evidence_writable(args.scenario)
    raw_response = generate_once(assembled_prompt, api_key, model)
    directory = save_evidence(args.scenario, assembled_prompt, raw_response, model)
    print(f"scenario_id={args.scenario}")
    print(f"model={model}")
    print(f"evidence_dir={directory}")
    print("gemini_called=true")
    print("generation_requests=1")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        message = str(exc)
        api_key = os.getenv("GEMINI_API_KEY", "")
        if api_key:
            message = message.replace(api_key, "[REDACTED]")
        print(f"error={type(exc).__name__}: {message}", file=sys.stderr)
        raise SystemExit(1)
