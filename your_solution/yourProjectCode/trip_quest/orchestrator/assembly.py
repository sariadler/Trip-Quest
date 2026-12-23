"""Final assembly: the official trip plan, or the documented escalation package.

Every figure, ID, date, and schedule comes from the approved candidate and the
validation engine. Tradeoffs are rendered from deterministic templates whose
numbers are read from the exact field they describe (a hotel's price, an
activity's steps, a traveler's verified cost), so a number cannot be attached
to the wrong traveler or item. Gemini writes only the question for Noa in
infeasible scenarios; that text may not contain digits, must name every
alternative's destination, and otherwise falls back to a template.
"""

from __future__ import annotations

import re
from typing import Any

from trip_quest.data_access import World
from trip_quest.engine import validate_plan
from trip_quest.orchestrator import hebrew
from trip_quest.orchestrator.contexts import WISH_CODES, traveler_constraints
from trip_quest.orchestrator.decisions import HumanQuestion, constrained_schema
from trip_quest.orchestrator.evaluation import accommodation_review, max_hotels_per_night, shared_hotel_review
from trip_quest.orchestrator.events import agent_event, log_event
from trip_quest.orchestrator.gateway import ContractFailure, SpecialistGateway, TechnicalFailure
from trip_quest.orchestrator.quality import (
    exclusion_review,
    gap_suggestions,
    participation_facts,
    schedulable_options,
)
from trip_quest.orchestrator.state import Track, WorkflowState

MAX_QUESTION_CHARS = 400
DIGIT = re.compile(r"\d")


def _no_output(outcome: str, reason: str) -> dict[str, Any]:
    return {
        "outcome": outcome,
        "outcome_reason": reason,
        "events": [log_event("system", f"No official output written ({outcome}): {reason}", 1, track="scenario")],
    }


def _plan_body(track: Track) -> dict[str, Any]:
    candidate = track.approved
    logistics, itinerary, budget = candidate.logistics, candidate.itinerary, candidate.report.computed_budget
    return {
        "destination": logistics.destination,
        "traveler_ids": list(logistics.traveler_ids),
        "transport": [item.model_dump() for item in logistics.transport],
        "lodging": [item.model_dump() for item in logistics.lodging],
        "days": [item.model_dump() for item in sorted(itinerary.days, key=lambda day: day.date)],
        "documents": [item.model_dump() for item in logistics.documents],
        "tradeoffs": [],
        "budget": {"total": budget.total, "by_category": budget.by_category.model_dump()},
    }


def plan_tradeoffs(
    track: Track, scenario: dict[str, Any], world: World, screening: Any
) -> list[tuple[str, dict[str, str]]]:
    """Observation code and deterministic tradeoff for every meaningful compromise."""

    candidate = track.approved
    logistics, itinerary, report = candidate.logistics, candidate.itinerary, candidate.report
    options = schedulable_options(world, scenario, logistics)
    entries: list[tuple[str, dict[str, str]]] = []
    shared = shared_hotel_review(world, scenario, logistics, track.relax)
    together = max_hotels_per_night(scenario, logistics) == 1
    for violation in report.violations:
        if violation.blocking or violation.code not in WISH_CODES:
            continue
        draft = hebrew.wish_tradeoff(
            violation, scenario, world, logistics, options, report, track.relax, shared if together else None
        )
        if draft is not None and violation.code not in {code for code, _ in entries}:
            entries.append((violation.code, draft))

    facts = participation_facts(world, scenario, itinerary, logistics.traveler_ids)
    review = exclusion_review(world, scenario, logistics, itinerary, report, track.relax)
    gaps = gap_suggestions(world, scenario, logistics, itinerary, report, track.relax)
    for traveler_id in logistics.traveler_ids:
        draft = hebrew.participation_tradeoff(
            traveler_id,
            facts["per_traveler"][traveler_id],
            review["missed_shared_items"][traveler_id],
            [gap for gap in gaps if gap["traveler_id"] == traveler_id],
            scenario,
            review["shared_items"],
        )
        if draft is not None:
            entries.append((f"PARTICIPATION_{traveler_id.upper()}", draft))

    split = hebrew.accommodation_split_tradeoff(logistics, scenario, world)
    if split is not None:
        entries.append(("ACCOMMODATION_SPLIT", split))
        entries.append(("ACCOMMODATION_SHARED", hebrew.shared_accommodation_tradeoff(shared, scenario, world, logistics.destination)))
        lodging = accommodation_review(world, scenario, logistics, itinerary, report, track.relax)
        for alone in lodging["alone_in_hotel"]:
            entries.append(
                (f"ACCOMMODATION_ALONE_{alone['traveler_id'].upper()}", hebrew.isolation_tradeoff(alone, scenario, report))
            )

    if track.is_relaxed:
        option = next(item for item in screening.relaxed_options if item.key == track.key)
        entries.extend(hebrew.relaxation_tradeoffs(option, report, scenario, world, screening))
    _require_budget_disclosure(report, entries)
    return entries


def _require_budget_disclosure(report: Any, entries: list[tuple[str, dict[str, str]]]) -> None:
    """Stop final assembly if a verified budget overrun is not in the tradeoffs.

    The engine marks a relaxed budget violation as non-blocking. That must
    never turn into silence: every such group or personal overrun needs its own
    tradeoff entry.
    """

    codes = {code for code, _ in entries}
    for violation in report.violations:
        if violation.blocking:
            continue
        if violation.code == "GROUP_BUDGET" and "RELAXED_BUDGET" not in codes:
            raise RuntimeError("A verified group budget overrun is missing from the tradeoffs.")
        if violation.code == "PERSONAL_BUDGET":
            for traveler_id in violation.traveler_ids:
                if f"RELAXED_PERSONAL_BUDGET_{traveler_id.upper()}" not in codes:
                    raise RuntimeError(f"A verified personal budget overrun of {traveler_id} is missing from the tradeoffs.")


def question_problems(text: str | None, destinations: list[str], world: World) -> list[str]:
    if not text or not text.strip():
        return ["missing"]
    problems = []
    if not hebrew.is_hebrew(text):
        problems.append("not Hebrew")
    if text.count("?") != 1 or not text.strip().endswith("?"):
        problems.append("must be exactly one question ending with '?'")
    if len(text) > MAX_QUESTION_CHARS:
        problems.append("too long")
    if DIGIT.search(text):
        problems.append("contains digits; figures belong to the verified alternatives, not the question")
    for destination in destinations:
        name = world.destinations[destination]["name"]
        if name not in text:
            problems.append(f"does not name alternative destination {name}")
    return problems


def _question_context(
    scenario: dict[str, Any], world: World, screening: Any, plans: list[Track], bodies: list[dict[str, Any]]
) -> dict[str, Any]:
    return {
        "task": "Write question_for_human: one clear Hebrew question to Noa asking which alternative to choose.",
        "rules": [
            "Hebrew only, exactly one question mark at the end, at most 400 characters.",
            "No digits at all: prices and dates are already in the alternatives.",
            "Name every alternative's destination (Hebrew name) and the constraint it relaxes, in plain words.",
        ],
        "travelers": traveler_constraints(scenario),
        "violated_constraints": hebrew.violated_constraints(screening, scenario, world),
        "alternatives": [
            {
                "key": track.key,
                "destination_name_he": world.destinations[body["destination"]]["name"],
                "relaxes": list(track.relax),
                "relaxation_meaning_he": [hebrew.RELAX_HE[item] for item in track.relax],
                "traveler_ids": body["traveler_ids"],
                "tradeoffs": body["tradeoffs"],
            }
            for track, body in zip(plans, bodies)
        ],
    }


def finalize_outputs(state: WorkflowState, world: World, gateway: SpecialistGateway) -> dict[str, Any]:
    scenario = state["scenario"]
    screening = state.get("screening")
    if state.get("outcome") == "technical_failure":
        return _no_output("technical_failure", state.get("outcome_reason", "technical failure"))
    if state.get("outcome") == "unresolved":
        return _no_output("unresolved", state.get("outcome_reason", "unresolved"))

    tracks = state.get("tracks", {})
    infeasible = state.get("mode") == "alternatives"
    if not infeasible:
        main = tracks.get("main")
        if main is None or main.status != "approved":
            return _no_output("unresolved", "The main plan was not approved within the round limit.")
        plans = [main]
    else:
        plans = [track for track in tracks.values() if track.status == "approved"]
        if len(plans) < 2:
            return _no_output("unresolved", "Fewer than two relaxed alternatives were approved.")

    for track in plans:
        check = validate_plan(
            scenario, track.approved.logistics, track.approved.itinerary,
            world=world, relax=list(track.relax),
        )
        if not check.passed or check.unrestricted_passed == track.is_relaxed:
            raise RuntimeError(f"Approved candidate {track.key} failed final re-validation.")

    bodies, tradeoff_codes = [], {}
    for track in plans:
        entries = plan_tradeoffs(track, scenario, world, screening)
        body = _plan_body(track)
        body["tradeoffs"] = [draft for _, draft in entries]
        if track.is_relaxed:
            body["relaxes"] = list(track.relax)
        bodies.append(body)
        tradeoff_codes[track.key] = [code for code, _ in entries]

    round_number = max(track.round for track in plans)
    decision: dict[str, Any] = {
        "track": "scenario",
        "round": round_number,
        "decision_type": "final_assembly",
        "tradeoffs": "deterministic templates",
        "tradeoff_codes": tradeoff_codes,
    }
    events: list[dict[str, Any]] = []
    if not infeasible:
        plan = {"scenario_id": scenario["scenario_id"], "status": "feasible", **bodies[0]}
        outcome, reason = "feasible", "Main plan approved and re-validated without relaxations."
        decision["decided_by"] = "python_rule"
    else:
        destinations = [body["destination"] for body in bodies]
        options = [next(item for item in screening.relaxed_options if item.key == track.key) for track in plans]
        question, decided_by, problems = None, "gemini", []
        try:
            answer = gateway.decide(
                "human_question", _question_context(scenario, world, screening, plans, bodies),
                HumanQuestion, constrained_schema("human_question", {}),
                track="scenario", round_number=round_number,
            )
            question = answer.question_for_human.strip()
            problems = question_problems(question, destinations, world)
        except (ContractFailure, TechnicalFailure) as exc:
            problems = [f"{type(exc).__name__}: {str(exc)[:300]}"]
        if problems:
            question, decided_by = hebrew.fallback_question(options, world), "python_fallback"
        decision.update(decided_by=decided_by, question_rejections=problems)
        plan = {
            "scenario_id": scenario["scenario_id"],
            "status": "infeasible",
            "violated_constraints": hebrew.violated_constraints(screening, scenario, world),
            "question_for_human": question,
            "alternatives": bodies,
        }
        outcome, reason = "infeasible", "No plan meets every hard constraint; validated alternatives escalated to Noa."
        listed = "; ".join(
            f"{track.key} ({', '.join(track.relax)}, {body['budget']['total']} ₪)" for track, body in zip(plans, bodies)
        )
        events.append(
            agent_event("travel_agent", "escalate",
                        f"אין תוכנית בלי לשחרר אילוץ. מעביר לנועה {len(bodies)} חלופות מאומתות: {listed}",
                        round_number, track="scenario", recipient="noa")
        )
    events.insert(0, log_event("decision", f"Final assembly ({decision['decided_by']})", round_number,
                               track="scenario", details=decision))
    return {"outcome": outcome, "outcome_reason": reason, "trip_plan": plan, "events": events, "decisions": [decision]}
