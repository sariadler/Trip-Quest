"""Verified group and personal budget overruns of a plan whose budget was relaxed.

Shared by the Traveler Advocate context and final assembly so that both see the
same engine-verified numbers and neither can omit an overrun.
"""

from __future__ import annotations

from typing import Any

from trip_quest.contracts import ValidationReport


def verified_budget_overruns(report: ValidationReport, scenario: dict[str, Any]) -> dict[str, Any]:
    """Every group and personal budget overrun the engine reported for a relaxed-budget plan.

    Numbers come from the engine's computed budget. The non-blocking
    GROUP_BUDGET and PERSONAL_BUDGET violations the engine emitted under the
    budget relaxation are the cross-check: if the two ever disagree, final
    assembly stops instead of reporting a partial picture.
    """

    budget = report.computed_budget
    if budget is None:
        raise RuntimeError("A relaxed-budget plan needs a computed budget.")
    group = None
    if budget.total > scenario["group_budget_ils"]:
        group = {
            "cost": budget.total,
            "limit": scenario["group_budget_ils"],
            "excess": budget.total - scenario["group_budget_ils"],
        }
    personal = []
    for traveler in scenario["travelers"]:
        cap = traveler["personal_budget_ils"]
        cost = budget.per_traveler.get(traveler["id"])
        if cap is not None and cost is not None and cost > cap:
            personal.append({"traveler_id": traveler["id"], "cost": cost, "limit": cap, "excess": cost - cap})
    reported_group = any(item.code == "GROUP_BUDGET" for item in report.violations)
    reported_personal = sorted(
        traveler for item in report.violations if item.code == "PERSONAL_BUDGET" for traveler in item.traveler_ids
    )
    if reported_group != (group is not None) or reported_personal != sorted(item["traveler_id"] for item in personal):
        raise RuntimeError("Budget overruns computed from the budget do not match the engine's violations.")
    return {"group": group, "personal": personal}
