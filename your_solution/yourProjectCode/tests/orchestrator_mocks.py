"""Scripted Gemini double for orchestrator tests.

Answers are chosen by the response schema title (one queue per contract), so
a test states exactly what each agent or decision returns, in order. A queue
item may be a dict, an exception, or a callable that receives the parsed
context JSON of the prompt.
"""

from __future__ import annotations

import json
from typing import Any, Callable

from trip_quest.costs import clock_to_minutes, minutes_to_clock

CONTEXT_MARKERS = ("=== FILTERED CONTEXT JSON ===", "=== ORCHESTRATOR CONTEXT JSON ===")


def prompt_context(prompt: str) -> dict[str, Any]:
    for marker in CONTEXT_MARKERS:
        if marker in prompt:
            return json.loads(prompt.split(marker, 1)[1])
    raise AssertionError("prompt has no context marker")


class ScriptedClient:
    def __init__(self, script: dict[str, list[Any]]) -> None:
        self.script = {key: list(items) for key, items in script.items()}
        self.calls: list[dict[str, Any]] = []
        self.last_metadata: dict[str, Any] = {}
        self.last_raw_text: str | None = None

    def generate_json(self, prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
        title = schema.get("title")
        context = prompt_context(prompt)
        self.calls.append({"title": title, "context": context, "schema": schema, "prompt": prompt})
        queue = self.script.get(title)
        if not queue:
            raise AssertionError(f"Unexpected call for {title}")
        item = queue.pop(0)
        if isinstance(item, Exception):
            self.last_metadata = {"attempts": 4, "infrastructure_retries": 3, "model": "mock"}
            raise item
        payload = item(context) if callable(item) else item
        self.last_metadata = {"attempts": 1, "infrastructure_retries": 0, "model": "mock", "elapsed_ms": 1}
        self.last_raw_text = json.dumps(payload, ensure_ascii=False)
        return payload

    def titles(self) -> list[str]:
        return [call["title"] for call in self.calls]


# --------------------------------------------------------------------------
# Payload builders driven only by the context the orchestrator sent
# --------------------------------------------------------------------------


def logistics_from_bounds(witness: dict[str, Any]) -> Callable[[dict[str, Any]], dict[str, Any]]:
    return lambda context: witness


def greedy_itinerary(
    *,
    per_day: int = 2,
    prefer: Callable[[dict[str, Any]], Any] | None = None,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Build an itinerary from schedulable_options_by_date within spend limits."""

    def build(context: dict[str, Any]) -> dict[str, Any]:
        options = context["schedulable_options_by_date"]
        limits = context["spend_limits"]
        relaxed = limits["rule"].startswith("Budget is relaxed")
        personal = {} if relaxed else dict(limits["remaining_personal_budget_ils"] or {})
        group = None if relaxed else limits["remaining_group_budget_ils"]
        previous = {day["date"]: day for day in (context.get("previous_itinerary") or {}).get("days", [])}
        open_dates = context.get("dates_to_change")
        days = []
        for date, day_options in options.items():
            if open_dates is not None and date not in open_dates and date in previous:
                days.append(previous[date])
                continue
            items, cursor = [], 0
            ordered = sorted(day_options, key=prefer or (lambda o: (o["price_pp"], o["activity_id"])))
            for option in ordered:
                if len(items) >= per_day:
                    break
                start = max(clock_to_minutes(option["earliest_start"]), cursor)
                if start > clock_to_minutes(option["latest_start"]):
                    continue
                who = [
                    t for t in option["allowed_travelers"]
                    if personal.get(t) is None or personal[t] >= option["price_pp"]
                ]
                cost = option["price_pp"] * len(who)
                if not who or (group is not None and cost > group):
                    continue
                for t in who:
                    if personal.get(t) is not None:
                        personal[t] -= option["price_pp"]
                if group is not None:
                    group -= cost
                end = start + option["duration_min"]
                items.append({
                    "activity_id": option["activity_id"],
                    "start": minutes_to_clock(start),
                    "end": minutes_to_clock(end),
                    "traveler_ids": who,
                })
                cursor = end + 30
            days.append({"date": date, "items": items})
        return {"destination": context["locked_logistics"]["destination"], "days": days, "participation_notes": []}

    return build


def review(
    *,
    veto: dict[str, Any] | None = None,
    recommendations: list[dict] | None = None,
    cite_overruns: bool = True,
):
    """A compliant review. With ``cite_overruns`` it copies every relaxed-budget overrun from the context."""

    def build(context: dict[str, Any]) -> dict[str, Any]:
        travelers = [t["id"] for t in context["original_travelers"]]
        findings = [
            {"traveler_id": t, "kind": "participation", "summary": "reviewed", "evidence": "engine report"}
            for t in travelers
        ]
        overruns = context.get("relaxed_budget_overruns")
        if cite_overruns and overruns:
            if overruns["group"]:
                findings.append({
                    "traveler_id": travelers[0], "kind": "verified_hard_constraint",
                    "summary": f"GROUP_BUDGET exceeded by {overruns['group']['excess']} ILS",
                    "evidence": "relaxed_budget_overruns.group",
                })
            for item in overruns["personal"]:
                findings.append({
                    "traveler_id": item["traveler_id"], "kind": "verified_hard_constraint",
                    "summary": f"PERSONAL_BUDGET exceeded by {item['excess']} ILS",
                    "evidence": "relaxed_budget_overruns.personal",
                })
        return {
            "findings": findings,
            "recommendations": recommendations or [],
            "tradeoffs": [],
            "veto": veto,
        }

    return build


def decision(action: str, **fields: Any) -> dict[str, Any]:
    return {"action": action, "rationale": f"scripted {action}", **fields}


def brief(destinations: list[str] | None = None):
    def build(context: dict[str, Any]) -> dict[str, Any]:
        return {
            "destinations_to_consider": destinations or context["allowed_destinations"],
            "priorities": ["stay within budgets"],
            "logistics_guidance": "keep lodging cheap",
            "itinerary_guidance": "variety for everyone",
            "rationale": "scripted brief",
        }

    return build


def human_question(question: str | None = None):
    def build(context: dict[str, Any]) -> dict[str, Any]:
        names = [alt["destination_name_he"] for alt in context["alternatives"]]
        text = question or "נועה, איזו חלופה את מעדיפה: " + " או ".join(names) + "?"
        return {"question_for_human": text, "rationale": "scripted question"}

    return build
