"""Final assembly: the official trip plan, or the documented escalation package.

Every figure, ID, date, and schedule comes from the approved candidate and the
validation engine. Gemini only writes the explanatory Hebrew text (tradeoffs
and the question for Noa), and only text that passes the grounding checks is
used. Each required observation (unmet wish, applied relaxation, excluded
traveler) gets a deterministic tradeoff when no grounded model text covers it.
"""

from __future__ import annotations

from typing import Any

from trip_quest.data_access import World, get_hotel, get_transport
from trip_quest.engine import validate_plan
from trip_quest.orchestrator import hebrew
from trip_quest.orchestrator.contexts import WISH_CODES, destination_facts, traveler_constraints
from trip_quest.orchestrator.decisions import FinalNarrative, constrained_schema
from trip_quest.orchestrator.events import agent_event, log_event
from trip_quest.orchestrator.gateway import ContractFailure, SpecialistGateway, TechnicalFailure
from trip_quest.orchestrator.grounding import check_texts, is_hebrew, verified_claims
from trip_quest.orchestrator.quality import participation_facts
from trip_quest.orchestrator.state import Track, WorkflowState

MAX_TRADEOFFS = 6
MAX_QUESTION_CHARS = 400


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


def _required_tradeoffs(
    track: Track, scenario: dict[str, Any], world: World, screening: Any
) -> list[tuple[str, dict[str, str]]]:
    candidate = track.approved
    facts = destination_facts(world, candidate.logistics.destination, scenario)
    required: list[tuple[str, dict[str, str]]] = []
    for violation in candidate.report.violations:
        if violation.blocking or violation.code not in WISH_CODES:
            continue
        draft = hebrew.wish_tradeoff(violation.code, scenario, world, candidate.logistics, facts)
        if draft is not None and violation.code not in {code for code, _ in required}:
            required.append((violation.code, draft))
    participation = participation_facts(world, scenario, candidate.itinerary, candidate.logistics.traveler_ids)
    for traveler_id, item in participation["per_traveler"].items():
        draft = hebrew.participation_tradeoff(traveler_id, item, scenario, candidate.report)
        if draft is not None:
            required.append((f"PARTICIPATION_{traveler_id.upper()}", draft))
    if track.is_relaxed:
        option = next(item for item in screening.relaxed_options if item.key == track.key)
        required.extend(hebrew.relaxation_tradeoffs(option, candidate.report, scenario, world, screening))
    return required


def _fact_sheet(
    track: Track, scenario: dict[str, Any], world: World, screening: Any,
    required: list[tuple[str, dict[str, str]]],
) -> dict[str, Any]:
    candidate = track.approved
    logistics, report = candidate.logistics, candidate.report
    lodging = []
    for stay in logistics.lodging:
        hotel = get_hotel(world, stay.hotel_id) or {}
        lodging.append(
            {
                "hotel_id": stay.hotel_id,
                "name": hotel.get("name"),
                "quiet": hotel.get("quiet"),
                "steps": hotel.get("steps"),
                "travelers": [t for room in stay.rooms for t in room.traveler_ids],
            }
        )
    transport = []
    for ticket in logistics.transport:
        record = get_transport(world, ticket.transport_id) or {}
        transport.append(
            {key: record.get(key) for key in ("id", "mode", "direction", "depart", "arrive")}
            | {"date": ticket.date}
        )
    excluded = [t["id"] for t in scenario["travelers"] if t["id"] not in logistics.traveler_ids]
    return {
        "plan_key": track.key,
        "destination": hebrew.city(world, logistics.destination),
        "relaxes": list(track.relax),
        "traveler_ids": list(logistics.traveler_ids),
        "excluded_traveler_ids": excluded,
        "travelers": traveler_constraints(scenario),
        "group_budget_ils": scenario["group_budget_ils"],
        "verified_budget": report.computed_budget.model_dump(),
        "lodging": lodging,
        "transport": transport,
        "participation": participation_facts(world, scenario, candidate.itinerary, logistics.traveler_ids),
        "destination_facts": destination_facts(world, logistics.destination, scenario),
        "observations_to_cover": {code: draft for code, draft in required},
        "screening_blockers": [
            hebrew.blocker_text(blocker, scenario, world)
            for result in screening.destinations.values()
            for blocker in result.blockers
        ],
    }


def _accepted_tradeoffs(
    narrative: Any, track: Track, required: list[tuple[str, dict[str, str]]],
    allowed: set[str], world: World,
) -> tuple[list[dict[str, str]], list[str], list[str]]:
    """Return grounded model tradeoffs, the codes they cover, and rejection notes."""

    codes = {code for code, _ in required}
    accepted, covered, notes = [], [], []
    for item in narrative.tradeoffs if narrative else []:
        texts = [item.issue, item.decision, item.reason]
        problems = check_texts(texts, allowed, world)
        if not all(is_hebrew(text) for text in texts):
            problems.append("not Hebrew")
        unknown_codes = [code for code in item.covers if code not in codes]
        if unknown_codes:
            problems.append("unknown observation codes: " + ", ".join(unknown_codes))
        if problems:
            notes.append(f"{track.key}/{item.traveler_id}: " + "; ".join(problems))
            continue
        entry = {"traveler_id": item.traveler_id, "issue": item.issue, "decision": item.decision, "reason": item.reason}
        if entry in accepted or len(accepted) >= MAX_TRADEOFFS:
            continue
        accepted.append(entry)
        covered.extend(item.covers)
    return accepted, covered, notes


def _question_ok(text: str | None, allowed: set[str], world: World) -> list[str]:
    if not text or not text.strip():
        return ["missing"]
    problems = check_texts([text], allowed, world)
    if not is_hebrew(text):
        problems.append("not Hebrew")
    if text.count("?") != 1 or not text.strip().endswith("?"):
        problems.append("must be exactly one question ending with '?'")
    if len(text) > MAX_QUESTION_CHARS:
        problems.append("too long")
    return problems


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

    required = {track.key: _required_tradeoffs(track, scenario, world, screening) for track in plans}
    sheets = {track.key: _fact_sheet(track, scenario, world, screening, required[track.key]) for track in plans}
    allowed = verified_claims(list(sheets.values()))
    codes = sorted({code for items in required.values() for code, _ in items}) or ["NONE"]
    context = {
        "status": "infeasible" if infeasible else "feasible",
        "question_required": infeasible,
        "plans": list(sheets.values()),
        "advocate_tradeoff_suggestions_unverified": [
            item.model_dump()
            for track in plans
            if track.review is not None
            for item in track.review.tradeoffs
        ],
    }
    schema = constrained_schema(
        "final_narrative",
        {
            ("PlanNarrative", "plan_key"): [track.key for track in plans],
            ("NarrativeTradeoff", "covers"): codes,
        },
    )
    narrative, decided_by, rejection = None, "gemini", None
    try:
        narrative = gateway.decide("final_narrative", context, FinalNarrative, schema,
                                   track="scenario", round_number=max(track.round for track in plans))
    except (ContractFailure, TechnicalFailure) as exc:
        decided_by = "python_fallback"
        rejection = f"{type(exc).__name__}: {str(exc)[:300]}"

    by_key = {item.plan_key: item for item in (narrative.plans if narrative else [])}
    notes: list[str] = [rejection] if rejection else []
    bodies = []
    for track in plans:
        accepted, covered, rejected = _accepted_tradeoffs(by_key.get(track.key), track, required[track.key], allowed, world)
        notes.extend(rejected)
        fallback = [draft for code, draft in required[track.key] if code not in covered]
        body = _plan_body(track)
        body["tradeoffs"] = accepted + [item for item in fallback if item not in accepted]
        if track.is_relaxed:
            body["relaxes"] = list(track.relax)
        bodies.append((track, body, len(accepted), len(fallback)))

    events: list[dict[str, Any]] = []
    if not infeasible:
        plan = {"scenario_id": scenario["scenario_id"], "status": "feasible", **bodies[0][1]}
        outcome, reason = "feasible", "Main plan approved and re-validated without relaxations."
    else:
        options = [next(item for item in screening.relaxed_options if item.key == track.key) for track in plans]
        question = narrative.question_for_human if narrative else None
        question_problems = _question_ok(question, allowed, world)
        if question_problems:
            notes.append("question_for_human: " + "; ".join(question_problems))
            question = hebrew.fallback_question(options, world)
        plan = {
            "scenario_id": scenario["scenario_id"],
            "status": "infeasible",
            "violated_constraints": hebrew.violated_constraints(screening, scenario, world),
            "question_for_human": question,
            "alternatives": [body for _, body, _, _ in bodies],
        }
        outcome, reason = "infeasible", "No plan meets every hard constraint; validated alternatives escalated to Noa."
        listed = "; ".join(
            f"{track.key} ({', '.join(track.relax)}, {body['budget']['total']} ₪)" for track, body, _, _ in bodies
        )
        events.append(
            agent_event("travel_agent", "escalate",
                        f"אין תוכנית בלי לשחרר אילוץ. מעביר לנועה {len(bodies)} חלופות מאומתות: {listed}",
                        max(track.round for track in plans), track="scenario", recipient="noa")
        )
    decision = {
        "track": "scenario",
        "round": max(track.round for track in plans),
        "decision_type": "final_narrative",
        "decided_by": decided_by,
        "tradeoffs_from_model": {track.key: accepted for track, _, accepted, _ in bodies},
        "tradeoffs_from_fallback": {track.key: fallback for track, _, _, fallback in bodies},
        "rejected_text": notes,
    }
    events.insert(0, log_event("decision", f"Final narrative ({decided_by}); rejected items: {len(notes)}",
                               decision["round"], track="scenario", details=decision))
    return {"outcome": outcome, "outcome_reason": reason, "trip_plan": plan, "events": events, "decisions": [decision]}
