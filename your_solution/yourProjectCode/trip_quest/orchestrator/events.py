"""Execution events: one log for replay, projected to the official trace.

Every node appends events to the workflow state. An event with an official
``action`` (propose, veto, revise, approve, escalate) is a real agent action
and appears in ``trace_<sid>.json`` with exactly the five official fields.
Other events (engine checks, Gemini call records, orchestrator decisions)
stay in the extended run log, which a later visual replay can read without
changing the official output format.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

OFFICIAL_ACTIONS = ("propose", "veto", "revise", "approve", "escalate")
AGENT_NAMES = ("travel_agent", "logistics", "itinerary", "traveler_advocate")
LOG_KINDS = ("message", "engine_check", "decision", "review", "gemini_call", "system")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def agent_event(
    agent: str,
    action: str,
    summary: str,
    round_number: int,
    *,
    track: str = "main",
    recipient: str | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """A real agent action that belongs in the official trace."""

    if agent not in AGENT_NAMES:
        raise ValueError(f"Unknown trace agent: {agent}")
    if action not in OFFICIAL_ACTIONS:
        raise ValueError(f"Unknown trace action: {action}")
    return {
        "kind": "message",
        "agent": agent,
        "action": action,
        "summary": summary,
        "round": round_number,
        "track": track,
        "recipient": recipient,
        "details": details or {},
        "at": _now(),
    }


def log_event(
    kind: str,
    summary: str,
    round_number: int,
    *,
    track: str = "main",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """An internal record (engine check, decision, call) for the run log only."""

    if kind not in LOG_KINDS or kind == "message":
        raise ValueError(f"Unknown log kind: {kind}")
    return {
        "kind": kind,
        "agent": None,
        "action": None,
        "summary": summary,
        "round": round_number,
        "track": track,
        "details": details or {},
        "at": _now(),
    }


def official_trace(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Project agent actions to the official trace format, numbered in order."""

    trace = []
    for event in events:
        if event.get("kind") != "message":
            continue
        trace.append(
            {
                "step": len(trace) + 1,
                "agent": event["agent"],
                "action": event["action"],
                "summary": event["summary"],
                "round": event["round"],
            }
        )
    return trace


def run_log(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Full ordered log with sequence numbers and the official step, if any."""

    entries = []
    step = 0
    for seq, event in enumerate(events, start=1):
        entry = dict(event)
        entry["seq"] = seq
        if event.get("kind") == "message":
            step += 1
            entry["official_step"] = step
        entries.append(entry)
    return entries
