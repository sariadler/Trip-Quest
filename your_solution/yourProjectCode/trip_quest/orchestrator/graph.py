"""LangGraph workflow of the Travel Orchestrator.

Nodes are either orchestrator steps (Python controls plus constrained Gemini
decisions) or specialist calls that go through ``SpecialistGateway``. All
routing functions are plain Python over the workflow state: the model picks
among legal actions, but it never chooses an edge directly.

    START -> screen --feasible--> plan_brief ----+
                    --infeasible-> select_alternatives
                    --no options-> finalize      |
    dispatch -> logistics_agent -> logistics_check -> itinerary_agent -> plan_check
              -> traveler_advocate -> decide -> (specialist | plan_check | dispatch)
    dispatch --no active track--> finalize -> END
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, START, StateGraph

from trip_quest.contracts import RevisionRequest
from trip_quest.costs import trip_dates
from trip_quest.data_access import World
from trip_quest.engine import validate_logistics, validate_plan
from trip_quest.feasibility import reference_packages, screen_scenario
from trip_quest.orchestrator import hebrew
from trip_quest.orchestrator.contexts import (
    brief_context,
    logistics_cost_comparison,
    participation_feedback,
    revision_context,
    revision_feedback,
    selection_context,
)
from trip_quest.orchestrator import evaluation
from trip_quest.orchestrator.quality import exclusion_review, schedulable_options
from trip_quest.orchestrator.recommendations import adoptable_indexes, screen_recommendations
from trip_quest.orchestrator.decisions import (
    AlternativeSelection,
    PlanningBrief,
    RevisionDecision,
    constrained_schema,
)
from trip_quest.orchestrator.events import agent_event, log_event
from trip_quest.orchestrator.gateway import ContractFailure, SpecialistGateway, TechnicalFailure
from trip_quest.orchestrator.routing import (
    BUDGET_CODES,
    allowed_actions,
    blocking,
    fingerprint,
    is_meaningful,
    logistics_fields,
    needs_advocate,
    owner,
    signature,
    strip_flagged_items,
    violation_dates,
)
from trip_quest.orchestrator.state import MAX_ROUNDS, Track, VerifiedCandidate, WorkflowState

MAX_ALTERNATIVES = 3
LOGISTICS_FIELD_NAMES = ("destination", "transport", "lodging", "documents")


@dataclass
class Runtime:
    world: World
    gateway: SpecialistGateway
    max_rounds: int = MAX_ROUNDS


def _short(text: str, limit: int = 160) -> str:
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _active(state: WorkflowState) -> Track:
    return copy.deepcopy(state["tracks"][state["active_track"]])


def _technical(exc: TechnicalFailure, track: str, round_number: int) -> dict[str, Any]:
    return {
        "outcome": "technical_failure",
        "outcome_reason": f"{exc.agent}: {exc}",
        "error": {"agent": exc.agent, "message": str(exc)},
        "events": [
            log_event(
                "system",
                f"Technical failure in {exc.agent}: {_short(str(exc), 300)}",
                round_number,
                track=track,
            )
        ],
    }


def _decision(
    track: Track | None, decision_type: str, *, round_number: int | None = None, **fields: Any
) -> dict[str, Any]:
    record = {
        "track": track.key if track else "scenario",
        "round": round_number or (track.round if track else 1),
        "decision_type": decision_type,
    }
    record.update(fields)
    return record


def build_graph(rt: Runtime):
    world = rt.world
    gateway = rt.gateway

    # ------------------------------------------------------------------
    # Scenario-level steps
    # ------------------------------------------------------------------
    def screen(state: WorkflowState) -> dict[str, Any]:
        scenario = state["scenario"]
        screening = screen_scenario(scenario, world=world)
        update: dict[str, Any] = {
            "screening": screening,
            "events": [
                log_event(
                    "engine_check",
                    "Exhaustive feasibility screening: " + hebrew.screening_summary(screening, world),
                    1,
                    track="scenario",
                    details=screening.summary(),
                )
            ],
        }
        if screening.verdict != "feasible" and len(screening.relaxed_options) < 2:
            update["outcome"] = "unresolved"
            update["outcome_reason"] = (
                "No destination meets every hard constraint, and fewer than two "
                "documented relaxations produce a valid plan."
            )
        return update

    def plan_brief(state: WorkflowState) -> dict[str, Any]:
        scenario, screening = state["scenario"], state["screening"]
        feasible = screening.feasible_destinations
        schema = constrained_schema(
            "planning_brief", {("PlanningBrief", "destinations_to_consider"): feasible}
        )
        try:
            brief = gateway.decide(
                "planning_brief", brief_context(scenario, world, screening),
                PlanningBrief, schema, track="main", round_number=1,
            )
            chosen = [item for item in dict.fromkeys(brief.destinations_to_consider) if item in feasible]
            brief_data = brief.model_dump()
            decided_by = "gemini"
        except ContractFailure as exc:
            chosen, brief_data, decided_by = [], {"rationale": str(exc)}, "python_fallback"
        except TechnicalFailure as exc:
            return _technical(exc, "main", 1)
        if not chosen:
            chosen = list(feasible)
            decided_by = "python_fallback" if decided_by == "gemini" else decided_by
        brief_data["destinations_to_consider"] = chosen
        track = Track(
            key="main",
            relax=(),
            traveler_ids=tuple(item["id"] for item in scenario["travelers"]),
            destinations=tuple(chosen),
            label="main plan",
        )
        summary = (
            "פותח משימה: " + hebrew.screening_summary(screening, world)
            + f". מבקש מסוכן הלוגיסטיקה הצעה ב-{', '.join(chosen)}"
        )
        return {
            "brief": brief_data,
            "mode": "plan",
            "tracks": {"main": track},
            "pending_options": [],
            "decisions": [
                _decision(track, "planning_brief", decided_by=decided_by,
                          destinations=chosen, rationale=brief_data.get("rationale"))
            ],
            "events": [agent_event("travel_agent", "propose", summary, 1, track="main", recipient="logistics")],
        }

    def select_alternatives(state: WorkflowState) -> dict[str, Any]:
        scenario, screening = state["scenario"], state["screening"]
        options = screening.relaxed_options
        keys = [item.key for item in options]
        schema = constrained_schema(
            "alternative_selection", {("AlternativeSelection", "selected_keys"): keys}
        )
        node = schema["properties"]["selected_keys"]
        node["maxItems"] = min(MAX_ALTERNATIVES, len(keys))
        try:
            selection = gateway.decide(
                "alternative_selection", selection_context(scenario, world, screening),
                AlternativeSelection, schema, track="scenario", round_number=1,
            )
            chosen = [item for item in dict.fromkeys(selection.selected_keys) if item in keys]
            rationale, decided_by = selection.rationale, "gemini"
        except ContractFailure as exc:
            chosen, rationale, decided_by = [], str(exc), "python_fallback"
        except TechnicalFailure as exc:
            return _technical(exc, "scenario", 1)
        chosen = chosen[:MAX_ALTERNATIVES]
        for key in keys:
            if len(chosen) >= 2:
                break
            if key not in chosen:
                chosen.append(key)
                decided_by = "gemini+python_fill" if decided_by == "gemini" else decided_by
        tracks = {key: _relaxed_track(screening, key) for key in chosen}
        summary = (
            "אין תוכנית שעומדת בכל האילוצים (חיפוש ממצה במנוע): "
            + "; ".join(hebrew.violated_constraints(screening, scenario, world)[:3])
            + f". בודק {len(chosen)} חלופות: {', '.join(chosen)}"
        )
        return {
            "mode": "alternatives",
            "tracks": tracks,
            "pending_options": [key for key in keys if key not in chosen],
            "selection": {"selected_keys": chosen, "rationale": rationale, "decided_by": decided_by},
            "decisions": [
                _decision(None, "alternative_selection", decided_by=decided_by,
                          selected=chosen, rationale=rationale)
            ],
            "events": [agent_event("travel_agent", "propose", summary, 1, track="scenario", recipient="logistics")],
        }

    def _relaxed_track(screening: Any, key: str) -> Track:
        option = next(item for item in screening.relaxed_options if item.key == key)
        return Track(
            key=key,
            relax=tuple(option.relax),
            traveler_ids=tuple(option.traveler_ids),
            destinations=(option.destination,),
            label=f"alternative {key}",
        )

    def dispatch(state: WorkflowState) -> dict[str, Any]:
        tracks = state.get("tracks", {})
        update: dict[str, Any] = {}
        active = [key for key, track in tracks.items() if track.status == "active"]
        if state.get("mode") == "alternatives" and not active:
            approved = [key for key, track in tracks.items() if track.status == "approved"]
            pending = list(state.get("pending_options", []))
            if len(approved) < 2 and pending:
                key = pending.pop(0)
                update["tracks"] = {key: _relaxed_track(state["screening"], key)}
                update["pending_options"] = pending
                update["events"] = [
                    log_event("decision", f"Replacement alternative {key} opened because fewer than two alternatives are approved.", 1, track=key)
                ]
                active = [key]
        update["active_track"] = active[0] if active else None
        return update

    # ------------------------------------------------------------------
    # Specialist steps
    # ------------------------------------------------------------------
    bounds_cache: dict[tuple, dict[str, Any]] = {}

    def _bounds(state: WorkflowState, track: Track) -> dict[str, Any]:
        cache_key = (state["scenario"]["scenario_id"], track.key, track.destinations)
        if cache_key in bounds_cache:
            return bounds_cache[cache_key]
        screening = state["screening"]
        if track.is_relaxed:
            option = next(item for item in screening.relaxed_options if item.key == track.key)
            searches = {option.destination: option.search}
        else:
            searches = {key: screening.destinations[key] for key in track.destinations}
        bounds_cache[cache_key] = {
            key: {
                "min_logistics_total_ils": search.min_total,
                "cheapest_package_total_ils": search.witness_total,
                "cheapest_package_per_traveler_ils": search.witness_per_traveler,
                "reference_packages": reference_packages(
                    state["scenario"], key, traveler_ids=track.traveler_ids, relax=track.relax, world=world
                ),
            }
            for key, search in searches.items()
        }
        return bounds_cache[cache_key]

    def _profile(scenario: dict[str, Any], track: Track, candidate: Any) -> dict[str, Any]:
        return evaluation.candidate_profile(
            world, scenario, candidate.logistics, candidate.itinerary, candidate.report, track.relax
        )

    def _peer(scenario: dict[str, Any], track: Track, current: VerifiedCandidate) -> tuple[Any, dict[str, Any] | None]:
        """The earlier verified candidate to weigh against ``current``, with the comparison."""

        best, peer = track.best_verified, track.tradeoff_peer
        if best is not None and not _same_candidate(best, current):
            other = best
        elif peer is not None and not _same_candidate(peer, current):
            other = peer
        else:
            return None, None
        return other, evaluation.compare(_profile(scenario, track, current), _profile(scenario, track, other))

    def _same_candidate(left: Any, right: Any) -> bool:
        return left.logistics == right.logistics and left.itinerary == right.itinerary

    def logistics_agent(state: WorkflowState) -> dict[str, Any]:
        scenario = state["scenario"]
        track = _active(state)
        pending = track.pending or {}
        revising = pending.get("target") == "logistics"
        try:
            proposal = gateway.logistics(scenario, track, state["screening"], state.get("brief", {}), _bounds(state, track))
        except TechnicalFailure as exc:
            return _technical(exc, track.key, track.round)
        except ContractFailure as exc:
            track.contract_error = {"agent": "logistics", "message": str(exc)}
            track.phase = "decide"
            return {
                "tracks": {track.key: track},
                "events": [
                    agent_event("travel_agent", "veto", f"תשובת סוכן הלוגיסטיקה נדחתה כי לא עמדה בחוזה: {_short(str(exc), 120)}",
                                track.round, track=track.key, recipient="logistics")
                ],
            }
        events = [
            agent_event("logistics", "revise" if revising else "propose",
                        hebrew.logistics_summary(proposal, world), track.round, track=track.key, recipient="travel_agent")
        ]
        previous = track.logistics
        if revising and previous is not None and proposal.destination == previous.destination:
            kept = [name for name in pending.get("preserve_fields", []) if name in ("transport", "lodging", "documents")]
            restored = [name for name in kept if getattr(proposal, name) != getattr(previous, name)]
            if restored:
                proposal = proposal.model_copy(update={name: getattr(previous, name) for name in restored})
                events.append(log_event("decision", f"Orchestrator restored preserved logistics fields: {', '.join(restored)}",
                                        track.round, track=track.key))
        if previous is None or proposal.destination != previous.destination:
            track.itinerary = None
        track.logistics = proposal
        track.logistics_fingerprints = track.logistics_fingerprints + [fingerprint(proposal)]
        track.contract_error = None
        track.plan_report = None
        track.review = None
        track.veto_status, track.veto_note = "none", None
        track.pending = None
        track.phase = "check_logistics"
        return {"tracks": {track.key: track}, "events": events}

    def logistics_check(state: WorkflowState) -> dict[str, Any]:
        scenario = state["scenario"]
        track = _active(state)
        report = validate_logistics(scenario, track.logistics, world=world, relax=list(track.relax))
        track.logistics_report = report
        events = [
            log_event("engine_check", "Logistics validation: " + ("passed" if report.passed else "failed"),
                      track.round, track=track.key, details=report.model_dump())
        ]
        if not report.passed:
            track.blocking_signatures = track.blocking_signatures + [signature(report.violations)]
            track.phase = "decide"
            events.append(
                agent_event("travel_agent", "veto", hebrew.veto_summary(report.violations, scenario, report),
                            track.round, track=track.key, recipient="logistics")
            )
        else:
            events.append(log_event("decision", hebrew.logistics_locked_summary(report), track.round, track=track.key))
            track.phase = "check_plan" if track.itinerary is not None else "itinerary"
        return {"tracks": {track.key: track}, "events": events}

    def itinerary_agent(state: WorkflowState) -> dict[str, Any]:
        scenario = state["scenario"]
        track = _active(state)
        pending = track.pending or {}
        revising = pending.get("target") == "itinerary" and track.itinerary is not None
        try:
            proposal = gateway.itinerary(scenario, track, state.get("brief", {}))
        except TechnicalFailure as exc:
            return _technical(exc, track.key, track.round)
        except ContractFailure as exc:
            track.contract_error = {"agent": "itinerary", "message": str(exc)}
            track.phase = "decide"
            return {
                "tracks": {track.key: track},
                "events": [
                    agent_event("travel_agent", "veto", f"תשובת סוכן המסלול נדחתה כי לא עמדה בחוזה: {_short(str(exc), 120)}",
                                track.round, track=track.key, recipient="itinerary")
                ],
            }
        events = [
            agent_event("itinerary", "revise" if revising else "propose",
                        hebrew.itinerary_summary(proposal), track.round, track=track.key, recipient="travel_agent")
        ]
        if revising:
            proposal, restored = _restore_preserved_days(track.itinerary, proposal, pending.get("preserve_dates", []))
            if restored:
                events.append(log_event("decision", f"Orchestrator kept the approved days unchanged: {', '.join(restored)}",
                                        track.round, track=track.key))
            track.restored_preserved = restored
        track.itinerary = proposal
        track.itinerary_fingerprints = track.itinerary_fingerprints + [fingerprint(proposal)]
        track.contract_error = None
        track.pending = None
        track.phase = "check_plan"
        return {"tracks": {track.key: track}, "events": events}

    def plan_check(state: WorkflowState) -> dict[str, Any]:
        scenario = state["scenario"]
        track = _active(state)
        report = validate_plan(scenario, track.logistics, track.itinerary, world=world, relax=list(track.relax))
        track.plan_report = report
        track.veto_status, track.veto_note = "none", None
        events = [
            log_event("engine_check", "Full plan validation: " + ("passed" if report.passed else "failed"),
                      track.round, track=track.key, details=report.model_dump())
        ]
        if report.passed:
            if is_meaningful(track.itinerary, scenario, track.traveler_ids):
                candidate = VerifiedCandidate(track.round, track.logistics, track.itinerary, report)
                best = track.best_verified
                if best is None or _same_candidate(best, candidate):
                    track.best_verified = candidate
                else:
                    current_profile, best_profile = _profile(scenario, track, candidate), _profile(scenario, track, best)
                    result = evaluation.compare(current_profile, best_profile)
                    verdict = result["verdict"]
                    keep_new = verdict == "better" or (
                        verdict in ("tradeoff", "equal") and current_profile["priority_key"] <= best_profile["priority_key"]
                    )
                    if verdict == "tradeoff":
                        track.tradeoff_peer = best if keep_new else candidate
                    elif verdict in ("better", "equal"):
                        track.tradeoff_peer = None
                    if keep_new:
                        track.best_verified = candidate
                    events.append(
                        log_event(
                            "decision",
                            f"Candidate comparison with round {best.round}: {verdict}; stored best is round "
                            f"{track.best_verified.round}.",
                            track.round, track=track.key,
                            details={"comparison": result, "current": current_profile, "previous_best": best_profile},
                        )
                    )
        else:
            track.blocking_signatures = track.blocking_signatures + [signature(report.violations)]
            events.append(
                agent_event("travel_agent", "veto", hebrew.veto_summary(report.violations, scenario, report),
                            track.round, track=track.key, recipient="itinerary")
            )
        if needs_advocate(report) and track.advocate_round != track.round:
            track.phase = "review"
        else:
            track.phase = "decide"
        return {"tracks": {track.key: track}, "events": events}

    def traveler_advocate(state: WorkflowState) -> dict[str, Any]:
        scenario = state["scenario"]
        track = _active(state)
        track.advocate_round = track.round
        track.phase = "decide"
        try:
            review, status, note = gateway.advocate(scenario, track)
        except TechnicalFailure as exc:
            return _technical(exc, track.key, track.round)
        except ContractFailure as exc:
            track.review, track.veto_status, track.veto_note = None, "none", None
            # The review is advisory, so the flow continues, but the rejection is part of the
            # official trace: nothing about the Advocate's missing review may stay invisible.
            return {
                "tracks": {track.key: track},
                "events": [
                    log_event("decision", f"Advocate review rejected (contract): {_short(str(exc), 200)}",
                              track.round, track=track.key),
                    agent_event("travel_agent", "veto",
                                f"סקירת סוכן המטיילים נדחתה כי היא לא עומדת בחוזה: {_short(str(exc), 160)}",
                                track.round, track=track.key, recipient="traveler_advocate"),
                ],
            }
        track.review, track.veto_status, track.veto_note = review, status, note
        summary = hebrew.advocate_summary(review, status, scenario)
        if review.veto is not None:
            events = [agent_event("traveler_advocate", "veto", summary, track.round, track=track.key, recipient="travel_agent")]
            if status == "rejected":
                events.append(log_event("decision", f"Unsupported advocate veto rejected: {note}", track.round, track=track.key))
        elif track.plan_report.passed:
            events = [agent_event("traveler_advocate", "approve", summary, track.round, track=track.key, recipient="travel_agent")]
        else:
            events = [log_event("review", "Advocate review without veto: " + summary, track.round, track=track.key)]
        return {"tracks": {track.key: track}, "events": events}

    # ------------------------------------------------------------------
    # Orchestrator decision after every check
    # ------------------------------------------------------------------
    def decide(state: WorkflowState) -> dict[str, Any]:
        scenario = state["scenario"]
        track = _active(state)
        decided_round = track.round
        bounds = _bounds(state, track)
        report = track.plan_report
        strip_result = None
        if (
            report is not None
            and not report.passed
            and track.contract_error is None
            and track.itinerary is not None
            and track.round < rt.max_rounds
        ):
            result = strip_flagged_items(world, scenario, track.logistics, track.itinerary, report.violations, track.relax)
            if result is not None and is_meaningful(result[0], scenario, track.traveler_ids):
                strip_result = result
        comparison = logistics_cost_comparison(track, bounds)
        cheaper_logistics = bool(
            comparison
            and comparison["cheapest_valid_logistics_total_ils"] is not None
            and comparison["current_logistics_total_ils"] > comparison["cheapest_valid_logistics_total_ils"]
        )
        best = track.best_verified
        current = (
            VerifiedCandidate(track.round, track.logistics, track.itinerary, report)
            if report is not None and report.passed and track.itinerary is not None
            else None
        )
        avoidable_split = False
        if current is not None:
            if evaluation.max_hotels_per_night(scenario, track.logistics) == 1:
                shared = evaluation.shared_hotel_review(world, scenario, track.logistics, track.relax)
                cheaper_logistics = any(
                    h["feasible"] and h["delta_vs_current_logistics_ils"] < 0 for h in shared["hotels"]
                )
            else:
                avoidable_split = evaluation.shared_hotel_review(world, scenario, track.logistics, track.relax)["available"]
        thin = current is not None and not is_meaningful(track.itinerary, scenario, track.traveler_ids)
        comparison_result = None
        if current is not None and not thin:
            target, comparison_result = _peer(scenario, track, current)
        else:
            target = best
        verdict = comparison_result["verdict"] if comparison_result else None
        best_dominates = verdict == "worse"
        best_is_better = verdict in ("worse", "tradeoff")
        allowed = allowed_actions(
            track, max_rounds=rt.max_rounds, strip_available=strip_result is not None,
            cheaper_logistics=cheaper_logistics, best_is_better=best_is_better, best_dominates=best_dominates,
        )
        if thin:
            if "revise_itinerary" in allowed:
                allowed = ["revise_itinerary"]
            elif best is not None and not _same_candidate(best, current):
                allowed = ["revert_to_verified", "approve"]

        recommendations = track.review.recommendations if track.review is not None else []
        screened = screen_recommendations(
            world, scenario, recommendations,
            destination=track.logistics.destination if track.logistics is not None else None,
            traveler_ids=list(track.traveler_ids),
            group_shares_one_hotel=track.logistics is not None and evaluation.max_hotels_per_night(scenario, track.logistics) == 1,
        )
        adoptable = adoptable_indexes(screened)
        decision_fields: dict[str, Any] = {
            "allowed": allowed,
            "signals": {
                "cheaper_verified_logistics_exists": cheaper_logistics,
                "group_split_although_verified_shared_hotel_exists": avoidable_split,
                "best_verified_round": target.round if target is not None else None,
                "best_verified_ranks_higher": best_is_better,
                "comparison_with_verified_candidate": comparison_result,
            },
        }
        rejected = [entry for entry in screened if entry["rejected"]]
        if rejected:
            decision_fields["rejected_recommendations"] = [
                {**entry, "recommendation": recommendations[entry["index"]].model_dump(exclude={"binding"})}
                for entry in rejected
            ]
        if len(allowed) == 1:
            choice = RevisionDecision(action=allowed[0], rationale="Only one action is allowed by the orchestrator rules.")
            decided_by = "python_rule"
        else:
            limits: dict[tuple[str, str], list[Any]] = {
                ("RevisionDecision", "action"): allowed,
                ("RevisionDecision", "itinerary_dates"): trip_dates(scenario),
                ("RevisionDecision", "logistics_fields"): [
                    name for name in LOGISTICS_FIELD_NAMES if name != "destination" or len(track.destinations) > 1
                ],
            }
            limits[("RevisionDecision", "adopted_recommendations")] = adoptable
            context = revision_context(
                scenario, world, track, allowed, state.get("decisions", []), rt.max_rounds,
                strip_result[1] if strip_result else None, bounds,
                peer=target, comparison=comparison_result, screened_recommendations=screened,
            )
            context["advocate_review_is_for_current_candidate"] = track.advocate_round == track.round and track.review is not None
            try:
                choice = gateway.decide(
                    "revision_decision", context, RevisionDecision,
                    constrained_schema("revision_decision", limits),
                    track=track.key, round_number=track.round,
                )
                decided_by = "gemini"
            except TechnicalFailure as exc:
                return _technical(exc, track.key, track.round)
            except ContractFailure as exc:
                choice = RevisionDecision(action=allowed[0], rationale=f"Fallback after invalid decision: {_short(str(exc), 200)}")
                decided_by = "python_fallback"
            if choice.action not in allowed:
                choice = RevisionDecision(action=allowed[0], rationale="Model chose an action outside the allowed set.")
                decided_by = "python_fallback"
        decision_fields.update(action=choice.action, decided_by=decided_by, rationale=choice.rationale)

        events: list[dict[str, Any]] = []
        action = choice.action
        if action == "approve":
            track.approved = VerifiedCandidate(track.round, track.logistics, track.itinerary, report)
            track.status, track.phase = "approved", "done"
            summary = hebrew.approve_summary(report, track.relax)
            if track.veto_status == "rejected":
                summary += "; הווטו של סוכן המטיילים נדחה כי המנוע לא מצא הפרה תואמת"
            if comparison_result is not None:
                summary += "; " + hebrew.comparison_note(comparison_result, target.round)
            events.append(agent_event("travel_agent", "approve", summary, track.round, track=track.key))
        elif action == "revert_to_verified":
            chosen = target or track.best_verified
            track.logistics, track.itinerary, track.plan_report = chosen.logistics, chosen.itinerary, chosen.report
            track.approved = chosen
            track.status, track.phase = "approved", "done"
            summary = f"חוזר למועמד שאומת בסבב {chosen.round}: " + hebrew.approve_summary(chosen.report, track.relax)
            if comparison_result is not None and current is not None:
                summary += "; " + hebrew.comparison_note(
                    evaluation.compare(_profile(scenario, track, chosen), _profile(scenario, track, current)),
                    current.round,
                )
            events.append(agent_event("travel_agent", "approve", summary, track.round, track=track.key))
        elif action == "escalate":
            track.status, track.phase = "unresolved", "done"
            reason = (
                hebrew.veto_summary(report.violations, scenario, report)
                if report is not None and not report.passed
                else (track.contract_error or {}).get("message", "אין מועמד מאומת")
            )
            events.append(
                agent_event("travel_agent", "escalate",
                            f"עוצר את המסלול '{track.key}' אחרי {track.round} סבבים בלי מועמד מאומת: {_short(reason, 140)}",
                            track.round, track=track.key)
            )
        elif action == "strip_flagged_items":
            repaired, changes = strip_result
            impact = _removed_participations(track.itinerary, repaired)
            track.itinerary = repaired
            track.itinerary_fingerprints = track.itinerary_fingerprints + [fingerprint(repaired)]
            track.round += 1
            track.phase = "check_plan"
            decision_fields.update(changes=changes, removed_participations=impact)
            events.append(
                agent_event("travel_agent", "revise", hebrew.strip_summary(impact, scenario),
                            track.round, track=track.key, details={"changes": changes, "removed_participations": impact})
            )
        elif action == "revise_itinerary":
            events.append(_route_itinerary_revision(scenario, track, choice, recommendations, decision_fields, screened))
        elif action == "revise_logistics":
            events.append(_route_logistics_revision(scenario, track, choice, recommendations, decision_fields, bounds, screened))
        events.insert(0, log_event("decision", f"Decision: {action} ({decided_by})", decided_round, track=track.key,
                                   details=decision_fields))
        return {
            "tracks": {track.key: track},
            "decisions": [_decision(track, "revision_decision", round_number=decided_round, **decision_fields)],
            "events": events,
        }

    def _adopted(
        recommendations: list[Any], indexes: list[int], screened: list[dict[str, Any]], target: str,
        fields: dict[str, Any],
    ) -> list[dict[str, Any]]:
        allowed = set(adoptable_indexes(screened))
        owners = {entry["index"]: entry["owner"] for entry in screened}
        chosen = [index for index in dict.fromkeys(indexes) if index in allowed]
        valid = [index for index in chosen if owners[index] == target]
        if len(valid) < len(chosen):
            fields["adopted_recommendations_not_routed"] = [
                {"index": index, "owner": owners[index]} for index in chosen if index not in valid
            ]
        return [
            {
                "code": "ADVOCATE_RECOMMENDATION",
                "owner": target,
                "message": recommendations[index].issue,
                "suggestion": recommendations[index].suggestion,
                "evidence": recommendations[index].evidence,
                "traveler_ids": [recommendations[index].traveler_id] if recommendations[index].traveler_id else [],
            }
            for index in valid
        ]

    def _feedback(scenario: dict[str, Any], track: Track) -> list[dict[str, Any]]:
        if track.contract_error is not None:
            return [{"code": "CONTRACT_ERROR", "owner": track.contract_error["agent"],
                     "message": track.contract_error["message"]}]
        if track.plan_report is not None:
            options = schedulable_options(world, scenario, track.logistics)
            return revision_feedback(scenario, track.plan_report, track.itinerary, options, world)
        if track.logistics_report is not None:
            return revision_feedback(scenario, track.logistics_report, None)
        return []

    def _passed(track: Track) -> bool:
        return (
            track.plan_report is not None and track.plan_report.passed
            and track.itinerary is not None and track.contract_error is None
        )

    def _cohesion_feedback(scenario: dict[str, Any], track: Track) -> list[dict[str, Any]]:
        if not _passed(track):
            return []
        feedback = []
        if evaluation.max_hotels_per_night(scenario, track.logistics) > 1:
            shared = evaluation.shared_hotel_review(world, scenario, track.logistics, track.relax)
            if shared["available"]:
                feedback.append({
                    "code": "SHARED_HOTEL_AVAILABLE",
                    "owner": "logistics",
                    "binding": False,
                    "traveler_ids": list(track.traveler_ids),
                    "message": "The group is split, but these hotels fit the whole group for the whole stay with the "
                    "same transport and documents (engine-checked: step limits, personal caps, group budget unless "
                    "relaxed). Team-building policy: group cohesion outranks lodging savings and individual hotel "
                    "preferences. Move everyone into one feasible hotel.",
                    "feasible_shared_hotels": [h for h in shared["hotels"] if h["feasible"]],
                    "blocked_hotels": [
                        {"hotel_id": h["hotel_id"], "blocked_by": h["blocked_by"]} for h in shared["hotels"] if not h["feasible"]
                    ],
                })
        review = evaluation.accommodation_review(
            world, scenario, track.logistics, track.itinerary, track.plan_report, track.relax
        )
        alone = [item for item in review["alone_in_hotel"] if item["best_alternative"] is not None]
        if not alone:
            return feedback
        return feedback + [{
            "code": "ACCOMMODATION_COHESION",
            "owner": "logistics",
            "binding": False,
            "traveler_ids": [item["traveler_id"] for item in alone],
            "message": "These travelers are the only group member in their hotel. Each entry has the verified "
            "classification and the cheapest engine-checked lodging that avoids it (transport, documents and "
            "activities unchanged).",
            "alone_in_hotel": alone,
        }]

    def _relief_feedback(scenario: dict[str, Any], track: Track) -> list[dict[str, Any]]:
        if not _passed(track) or "budget" not in track.relax:
            return []
        relief = evaluation.personal_overrun_relief(
            world, scenario, track.logistics, track.itinerary, track.plan_report, track.relax
        )
        if not relief:
            return []
        return [{
            "code": "PERSONAL_OVERRUN_RELIEF",
            "owner": "itinerary",
            "binding": False,
            "traveler_ids": [item["traveler_id"] for item in relief],
            "message": "These travelers are above their personal cap (disclosed to Noa). Cheaper activities they "
            "may join on the same date are listed; swap rather than remove them from shared experiences.",
            "travelers": relief,
        }]

    def _route_itinerary_revision(
        scenario: dict[str, Any], track: Track, choice: RevisionDecision,
        recommendations: list[Any], fields: dict[str, Any], screened: list[dict[str, Any]],
    ) -> dict[str, Any]:
        all_dates = trip_dates(scenario)
        report = track.plan_report
        required: set[str] = set()
        codes: list[str] = []
        if report is not None and track.itinerary is not None:
            for violation in blocking(report.violations):
                if owner(violation) in {"itinerary", "budget"}:
                    required.update(violation_dates(violation, track.itinerary, scenario))
                    codes.append(violation.code)
            if any(item.code in BUDGET_CODES for item in blocking(report.violations)) and not required:
                required.update(all_dates)
        chosen = {date for date in choice.itinerary_dates if date in all_dates}
        dates = sorted(required | chosen)
        if track.itinerary is None or track.contract_error is not None or not dates:
            dates = list(all_dates)
        preserve = [date for date in all_dates if date not in dates]
        new_round = track.round + 1
        reason = (
            "hard violations: " + ", ".join(dict.fromkeys(codes)) if codes
            else "contract error" if track.contract_error is not None
            else "orchestrator improvement request"
        )
        request = RevisionRequest(
            target="itinerary",
            requested_by="orchestrator",
            reason=reason,
            affected_fields=["days"],
            violation_codes=list(dict.fromkeys(codes)),
            round=new_round,
        )
        feedback = (
            _feedback(scenario, track)
            + _adopted(recommendations, choice.adopted_recommendations, screened, "itinerary", fields)
            + participation_feedback(world, scenario, track)
            + _relief_feedback(scenario, track)
        )
        track.pending = {
            "target": "itinerary",
            "revision_request": request.model_dump(),
            "feedback": feedback,
            "instructions": choice.instructions,
            "dates": dates,
            "preserve_dates": preserve,
        }
        track.round = new_round
        track.phase = "itinerary"
        fields.update(dates=dates, preserve_dates=preserve, feedback_items=len(feedback))
        reason_he = (
            "הפרות קשיחות" if codes
            else "תשובה לא תקינה" if track.contract_error
            else "שיפור ההשתתפות והתוכן, התוכנית הקודמת עברה את כל הבדיקות"
        )
        return agent_event("travel_agent", "revise", hebrew.revise_summary("itinerary", dates, reason_he),
                           new_round, track=track.key, recipient="itinerary")

    def _route_logistics_revision(
        scenario: dict[str, Any], track: Track, choice: RevisionDecision,
        recommendations: list[Any], fields: dict[str, Any], bounds: dict[str, Any],
        screened: list[dict[str, Any]],
    ) -> dict[str, Any]:
        source = track.plan_report or track.logistics_report
        violations = blocking(source.violations) if source is not None else []
        required = [name for name in logistics_fields(violations) if name in LOGISTICS_FIELD_NAMES]
        chosen = [name for name in choice.logistics_fields if name in LOGISTICS_FIELD_NAMES]
        if len(track.destinations) < 2:
            chosen = [name for name in chosen if name != "destination"]
        affected = list(dict.fromkeys(required + chosen)) or ["lodging"]
        preserve = [name for name in LOGISTICS_FIELD_NAMES if name not in affected]
        codes = list(dict.fromkeys(item.code for item in violations))
        new_round = track.round + 1
        request = RevisionRequest(
            target="logistics",
            requested_by="orchestrator",
            reason="hard violations: " + ", ".join(codes) if codes else "orchestrator improvement request",
            affected_fields=affected,
            violation_codes=codes,
            round=new_round,
            preserve_fields=preserve,
        )
        feedback = (
            _feedback(scenario, track)
            + _adopted(recommendations, choice.adopted_recommendations, screened, "logistics", fields)
            + _cohesion_feedback(scenario, track)
        )
        comparison = logistics_cost_comparison(track, bounds)
        limited: dict[str, int] = {}
        if track.itinerary is not None and track.plan_report is not None:
            misses = exclusion_review(world, scenario, track.logistics, track.itinerary, track.plan_report, track.relax)
            for traveler_id, items in misses["missed_shared_items"].items():
                count = sum(1 for item in items if item["reason"] in {"personal_budget", "group_budget"})
                if count:
                    limited[traveler_id] = count
        if comparison and (any(code in BUDGET_CODES for code in codes) or limited):
            feedback.append(
                {
                    "code": "LOGISTICS_COST_SHARE",
                    "owner": "logistics",
                    **comparison,
                    "shared_items_missed_for_budget_reasons": limited,
                    "note": "Lower logistics cost leaves more for activities; see verified_reference_packages.",
                }
            )
        track.pending = {
            "target": "logistics",
            "revision_request": request.model_dump(),
            "feedback": feedback,
            "instructions": choice.instructions,
            "preserve_fields": preserve,
        }
        track.round = new_round
        track.phase = "logistics"
        fields.update(logistics_fields=affected, preserve_fields=preserve, feedback_items=len(feedback))
        reason_he = "הפרות קשיחות" if codes else "שיפור לפי המלצות"
        return agent_event("travel_agent", "revise", hebrew.revise_summary("logistics", affected, reason_he),
                           new_round, track=track.key, recipient="logistics")

    def finalize(state: WorkflowState) -> dict[str, Any]:
        from trip_quest.orchestrator.assembly import finalize_outputs

        return finalize_outputs(state, world, gateway)

    # ------------------------------------------------------------------
    # Routing (pure Python)
    # ------------------------------------------------------------------
    def failed(state: WorkflowState) -> bool:
        return state.get("outcome") == "technical_failure"

    def after_screen(state: WorkflowState) -> str:
        if state.get("outcome"):
            return "finalize"
        return "plan_brief" if state["screening"].verdict == "feasible" else "select_alternatives"

    def after_setup(state: WorkflowState) -> str:
        return "finalize" if failed(state) else "dispatch"

    def after_dispatch(state: WorkflowState) -> str:
        return "logistics_agent" if state.get("active_track") else "finalize"

    def by_phase(state: WorkflowState) -> str:
        if failed(state):
            return "finalize"
        phase = state["tracks"][state["active_track"]].phase
        return {
            "logistics": "logistics_agent",
            "check_logistics": "logistics_check",
            "itinerary": "itinerary_agent",
            "check_plan": "plan_check",
            "review": "traveler_advocate",
            "decide": "decide",
            "done": "dispatch",
        }[phase]

    graph = StateGraph(WorkflowState)
    for name, fn in [
        ("screen", screen),
        ("plan_brief", plan_brief),
        ("select_alternatives", select_alternatives),
        ("dispatch", dispatch),
        ("logistics_agent", logistics_agent),
        ("logistics_check", logistics_check),
        ("itinerary_agent", itinerary_agent),
        ("plan_check", plan_check),
        ("traveler_advocate", traveler_advocate),
        ("decide", decide),
        ("finalize", finalize),
    ]:
        graph.add_node(name, fn)
    graph.add_edge(START, "screen")
    graph.add_conditional_edges("screen", after_screen, ["plan_brief", "select_alternatives", "finalize"])
    graph.add_conditional_edges("plan_brief", after_setup, ["dispatch", "finalize"])
    graph.add_conditional_edges("select_alternatives", after_setup, ["dispatch", "finalize"])
    graph.add_conditional_edges("dispatch", after_dispatch, ["logistics_agent", "finalize"])
    phase_targets = ["logistics_agent", "logistics_check", "itinerary_agent", "plan_check",
                     "traveler_advocate", "decide", "dispatch", "finalize"]
    for name in ["logistics_agent", "logistics_check", "itinerary_agent", "plan_check", "traveler_advocate", "decide"]:
        graph.add_conditional_edges(name, by_phase, phase_targets)
    graph.add_edge("finalize", END)
    return graph.compile()


def _removed_participations(before: Any, after: Any) -> dict[str, list[str]]:
    """Per traveler: '<date> <activity_id>' participations present before and gone after."""

    def joined(itinerary: Any) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}
        for day in itinerary.days:
            for item in day.items:
                for traveler_id in item.traveler_ids:
                    found.setdefault(traveler_id, []).append(f"{day.date} {item.activity_id}")
        return found

    old, new = joined(before), joined(after)
    removed: dict[str, list[str]] = {}
    for traveler_id, entries in old.items():
        remaining = list(new.get(traveler_id, []))
        for entry in entries:
            if entry in remaining:
                remaining.remove(entry)
            else:
                removed.setdefault(traveler_id, []).append(entry)
    return removed


def _restore_preserved_days(previous: Any, proposal: Any, preserve_dates: list[str]) -> tuple[Any, list[str]]:
    """Keep preserved dates exactly as they were approved for revision."""

    keep = set(preserve_dates)
    before = {day.date: day for day in previous.days}
    days, restored = [], []
    for day in proposal.days:
        if day.date in keep and day.date in before:
            if day != before[day.date]:
                restored.append(day.date)
            days.append(before[day.date])
        else:
            days.append(day)
    present = {day.date for day in days}
    for date in sorted(keep - present):
        if date in before:
            days.append(before[date])
            restored.append(date)
    days.sort(key=lambda day: day.date)
    return proposal.model_copy(update={"days": days}), sorted(restored)
