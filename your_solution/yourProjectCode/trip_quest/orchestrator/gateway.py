"""The only channel between the orchestrator, the specialists, and Gemini.

Every specialist message and every orchestrator decision is one logical
Gemini generation sent from here. The gateway enforces a hard generation
budget, records each call (attempts, infrastructure retries, tokens, raw
text), and separates two failure kinds:

- ``TechnicalFailure``: the API failed after its bounded retries, or the
  generation budget is spent. The run cannot reach a truthful decision.
- ``ContractFailure``: the model answered, but the answer broke its contract
  (including an empty or non-JSON answer). This is a planning failure and is
  handled inside the round limit.
"""

from __future__ import annotations

import json
import time
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from trip_quest.agent_runtime import AgentRunError, assemble_agent_prompt
from trip_quest.agents.advocate import verify_review
from trip_quest.agents.logistics import _reject_invented_budget_fields
from trip_quest.contracts import (
    ItineraryProposal,
    LogisticsProposal,
    TravelerReview,
)
from trip_quest.data_access import World
from trip_quest.feasibility import ScreeningResult
from trip_quest.gemini_client import GeminiError, GeminiResponseError, SupportsGenerateJson, generation_schema
from trip_quest.orchestrator import contexts
from trip_quest.orchestrator.decisions import load_orchestrator_prompt
from trip_quest.orchestrator.routing import personal_veto_supported

ModelT = TypeVar("ModelT", bound=BaseModel)


class TechnicalFailure(RuntimeError):
    def __init__(self, agent: str, message: str) -> None:
        super().__init__(message)
        self.agent = agent


class ContractFailure(RuntimeError):
    def __init__(self, agent: str, message: str) -> None:
        super().__init__(message)
        self.agent = agent


def _short(message: str, limit: int = 600) -> str:
    return message if len(message) <= limit else message[:limit] + " ..."


class SpecialistGateway:
    def __init__(
        self,
        client: SupportsGenerateJson,
        world: World,
        *,
        max_generations: int,
        keep_prompts: bool = False,
    ) -> None:
        self.client = client
        self.world = world
        self.max_generations = max_generations
        self.keep_prompts = keep_prompts
        self.calls: list[dict[str, Any]] = []
        self._orchestrator_prompt: str | None = None

    @property
    def generations_used(self) -> int:
        return len(self.calls)

    # ------------------------------------------------------------------
    def _generate(
        self,
        agent: str,
        purpose: str,
        prompt: str,
        model: type[ModelT],
        schema: dict[str, Any],
        *,
        track: str,
        round_number: int,
    ) -> ModelT:
        if len(self.calls) >= self.max_generations:
            raise TechnicalFailure(
                agent,
                f"Generation budget of {self.max_generations} logical generations is spent.",
            )
        record: dict[str, Any] = {
            "seq": len(self.calls) + 1,
            "agent": agent,
            "purpose": purpose,
            "track": track,
            "round": round_number,
            "prompt_chars": len(prompt),
            "ok": False,
        }
        if self.keep_prompts:
            record["prompt"] = prompt
        self.calls.append(record)
        started = time.perf_counter()
        try:
            payload = self.client.generate_json(prompt, schema)
        except GeminiResponseError as exc:
            record.update(self._runtime(started))
            record["error"] = {"kind": "contract", "type": type(exc).__name__, "message": _short(str(exc))}
            raise ContractFailure(agent, str(exc)) from exc
        except GeminiError as exc:
            record.update(self._runtime(started))
            record["error"] = {"kind": "technical", "type": type(exc).__name__, "message": _short(str(exc))}
            raise TechnicalFailure(agent, str(exc)) from exc
        record.update(self._runtime(started))
        try:
            result = model.model_validate(payload)
        except ValidationError as exc:
            record["error"] = {"kind": "contract", "type": "ValidationError", "message": _short(str(exc))}
            raise ContractFailure(agent, f"{model.__name__} contract: {_short(str(exc), 400)}") from exc
        record["ok"] = True
        return result

    def _runtime(self, started: float) -> dict[str, Any]:
        meta = dict(getattr(self.client, "last_metadata", {}) or {})
        return {
            "elapsed_ms": meta.get("elapsed_ms", int((time.perf_counter() - started) * 1000)),
            "attempts": meta.get("attempts"),
            "infrastructure_retries": meta.get("infrastructure_retries", 0),
            "usage": meta.get("usage"),
            "model": meta.get("model"),
            "attempt_log": [
                {key: item.get(key) for key in ("attempt", "ok", "retryable", "status_code", "sleep_seconds")}
                for item in meta.get("attempt_log") or []
            ],
            "raw_response": getattr(self.client, "last_raw_text", None),
        }

    def _fail_contract(self, agent: str, message: str) -> None:
        self.calls[-1]["ok"] = False
        self.calls[-1]["error"] = {"kind": "contract", "type": "ContractCheck", "message": _short(message)}
        raise ContractFailure(agent, message)

    # ------------------------------------------------------------------
    def logistics(
        self,
        scenario: dict[str, Any],
        track: Any,
        screening: ScreeningResult,
        brief: dict[str, Any],
        bounds: dict[str, Any],
    ) -> LogisticsProposal:
        context = contexts.logistics_context(scenario, self.world, track, screening, brief, bounds)
        prompt = assemble_agent_prompt("logistics", context)
        proposal = self._generate(
            "logistics", "propose" if track.pending is None else "revise", prompt,
            LogisticsProposal, generation_schema(LogisticsProposal),
            track=track.key, round_number=track.round,
        )
        try:
            _reject_invented_budget_fields(proposal)
        except AgentRunError as exc:
            self._fail_contract("logistics", str(exc))
        if proposal.destination not in track.destinations:
            self._fail_contract(
                "logistics",
                f"Destination {proposal.destination} was not offered; allowed: {list(track.destinations)}.",
            )
        if set(proposal.traveler_ids) != set(track.traveler_ids):
            self._fail_contract(
                "logistics",
                f"traveler_ids {proposal.traveler_ids} must equal {list(track.traveler_ids)}.",
            )
        return proposal

    def itinerary(self, scenario: dict[str, Any], track: Any, brief: dict[str, Any]) -> ItineraryProposal:
        context = contexts.itinerary_context(scenario, self.world, track, brief)
        prompt = assemble_agent_prompt("itinerary", context)
        revising = (track.pending or {}).get("target") == "itinerary" and track.itinerary is not None
        proposal = self._generate(
            "itinerary", "revise" if revising else "propose", prompt,
            ItineraryProposal, generation_schema(ItineraryProposal),
            track=track.key, round_number=track.round,
        )
        if proposal.destination != track.logistics.destination:
            self._fail_contract(
                "itinerary",
                "Itinerary destination must match the locked logistics destination.",
            )
        return proposal

    def advocate(self, scenario: dict[str, Any], track: Any) -> tuple[TravelerReview, str, str | None]:
        """Return the review, the veto status, and a note about a rejected veto."""

        context = contexts.advocate_context(scenario, self.world, track)
        prompt = assemble_agent_prompt("advocate", context)
        review = self._generate(
            "traveler_advocate", "review", prompt, TravelerReview, generation_schema(TravelerReview),
            track=track.key, round_number=track.round,
        )
        status, note = "none", None
        if review.veto is not None:
            if personal_veto_supported(review.veto, track.plan_report):
                status = "verified"
            else:
                status = "rejected"
                note = (
                    f"Veto {review.veto.violation_code} for {review.veto.traveler_id} has no matching "
                    "blocking personal violation in the engine report."
                )
        try:
            verify_review(review.model_copy(update={"veto": None}), scenario, track.plan_report)
        except AgentRunError as exc:
            self._fail_contract("traveler_advocate", str(exc))
        return review, status, note

    def decide(
        self,
        decision_type: str,
        context: dict[str, Any],
        model: type[ModelT],
        schema: dict[str, Any],
        *,
        track: str,
        round_number: int,
    ) -> ModelT:
        if self._orchestrator_prompt is None:
            self._orchestrator_prompt = load_orchestrator_prompt()
        prompt = (
            self._orchestrator_prompt
            + f"\n\n=== DECISION TYPE: {decision_type} ===\n"
            + "=== ORCHESTRATOR CONTEXT JSON ===\n"
            + json.dumps(context, ensure_ascii=False, indent=1, default=str)
            + "\n"
        )
        return self._generate(
            "travel_agent", decision_type, prompt, model, schema,
            track=track, round_number=round_number,
        )
