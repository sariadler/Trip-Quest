"""Traveler Advocate specialist: review participation and verified personal violations."""

from __future__ import annotations

import json
import re
from typing import Any

from trip_quest.agent_context import build_advocate_context
from trip_quest.agent_runtime import AgentRunError, assemble_agent_prompt, generate_structured
from trip_quest.budget_overruns import verified_budget_overruns
from trip_quest.contracts import TravelerReview, ValidationReport
from trip_quest.data_access import load_scenario, load_world
from trip_quest.gemini_client import SupportsGenerateJson

GROUNDED_ID = re.compile(r"\b(?:T-[A-Z]+-[A-Z0-9]+|H-[A-Z]+-\d+|A-[A-Z]+-\d+|DOC-[A-Z0-9-]+)\b")

AGENT = "advocate"
PERSONAL_VETO_CODES = {
    "PASSPORT_INVALID",
    "DOCUMENT_MISSING",
    "HOTEL_STEPS",
    "ACTIVITY_STEPS",
    "DIETARY_VEGETARIAN",
    "PERSONAL_BUDGET",
}


def run_advocate(
    payload: dict[str, Any],
    client: SupportsGenerateJson,
) -> dict[str, Any]:
    context = build_advocate_context(payload)
    prompt = assemble_agent_prompt(AGENT, context)
    review = generate_structured(AGENT, client, prompt, TravelerReview)
    scenario = load_scenario(payload["scenario_id"])
    report = ValidationReport.model_validate(context["validation_report"])
    verify_review(review, scenario, report)
    return {
        "ok": True,
        "agent": AGENT,
        "review": review.model_dump(),
        "validation_report": report.model_dump(),
        "error": None,
    }


def verify_review(
    review: TravelerReview,
    scenario: dict[str, Any],
    report: ValidationReport,
) -> None:
    original_ids = [traveler["id"] for traveler in scenario["travelers"]]
    covered = {finding.traveler_id for finding in review.findings}
    missing = [traveler_id for traveler_id in original_ids if traveler_id not in covered]
    if missing:
        raise AgentRunError(
            AGENT,
            "Advocate review is missing travelers: " + ", ".join(missing),
        )

    for recommendation in review.recommendations:
        if recommendation.binding:
            raise AgentRunError(AGENT, "Preference recommendations must stay non-binding.")

    _reject_invented_ids(review)
    _require_budget_findings(review, scenario, report)

    if review.veto is None:
        return
    if review.veto.violation_code not in PERSONAL_VETO_CODES:
        raise AgentRunError(
            AGENT,
            f"Unsupported veto code: {review.veto.violation_code}",
        )
    matched = any(
        violation.blocking
        and violation.code == review.veto.violation_code
        and review.veto.traveler_id in violation.traveler_ids
        for violation in report.violations
    )
    if not matched:
        raise AgentRunError(
            AGENT,
            "Advocate veto does not match a blocking personal violation from the validation engine.",
        )


def _require_budget_findings(
    review: TravelerReview,
    scenario: dict[str, Any],
    report: ValidationReport,
) -> None:
    """A relaxed budget must not hide a verified overrun from the review.

    When the engine reports a non-blocking GROUP_BUDGET or PERSONAL_BUDGET
    violation, the review needs a finding for the affected traveler (any
    traveler for the group budget) that names the violation code or states the
    verified excess in ILS.
    """

    if not any(
        not violation.blocking and violation.code in {"GROUP_BUDGET", "PERSONAL_BUDGET"}
        for violation in report.violations
    ):
        return
    overruns = verified_budget_overruns(report, scenario)

    def mentions(text: str, code: str, excess: int) -> bool:
        return code in text or str(excess) in text.replace(",", "")

    group = overruns["group"]
    if group is not None:
        everything = " ".join(f"{item.summary} {item.evidence}" for item in review.findings)
        if not mentions(everything, "GROUP_BUDGET", group["excess"]):
            raise AgentRunError(
                AGENT,
                f"Advocate review omits the verified group budget overrun of {group['excess']} ILS "
                "(cite GROUP_BUDGET and the excess in a finding).",
            )
    for item in overruns["personal"]:
        own = " ".join(
            f"{finding.summary} {finding.evidence}"
            for finding in review.findings
            if finding.traveler_id == item["traveler_id"]
        )
        if not mentions(own, "PERSONAL_BUDGET", item["excess"]):
            raise AgentRunError(
                AGENT,
                f"Advocate review omits the verified personal budget overrun of {item['traveler_id']} "
                f"({item['excess']} ILS; cite PERSONAL_BUDGET and the excess in a finding for that traveler).",
            )


def _reject_invented_ids(review: TravelerReview) -> None:
    world = load_world()
    known = (
        set(world.transport)
        | set(world.hotels)
        | set(world.activities)
        | set(world.documents)
    )
    cited = set(GROUNDED_ID.findall(json.dumps(review.model_dump(), ensure_ascii=False)))
    unknown = sorted(cited - known)
    if unknown:
        raise AgentRunError(
            AGENT,
            "Advocate review cited IDs that are not in the supplied package: "
            + ", ".join(unknown),
        )
