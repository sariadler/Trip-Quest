"""The Stage 1 versus multi-agent comparison is reproducible from the recorded files."""

from __future__ import annotations

import pytest

from trip_quest import stage_comparison


@pytest.fixture(scope="module")
def comparison():
    return stage_comparison.compare()


@pytest.mark.parametrize("scenario_id", ["s2", "s3"])
def test_stage1_baseline_misclassified_and_every_alternative_fails_the_engine(comparison, scenario_id):
    stage1 = comparison[scenario_id]["stage1"]
    assert comparison[scenario_id]["screening_verdict"] == "feasible"
    assert stage1["classification_correct"] is False
    assert stage1["plans"]
    for plan in stage1["plans"]:
        assert plan["passes_engine"] is False
        assert plan["blocking_violations"] > 0
        assert plan["budget_error_ils"] != 0


@pytest.mark.parametrize("scenario_id", ["s2", "s3", "s4"])
def test_submitted_outputs_are_classified_correctly_and_pass_with_exact_totals(comparison, scenario_id):
    final = comparison[scenario_id]["final"]
    assert final["recorded_run"] is not None
    assert final["classification_correct"] is True
    for plan in final["plans"]:
        assert plan["passes_engine"] is True
        assert plan["blocking_violations"] == 0
        assert plan["budget_error_ils"] == 0
    if final["declared_status"] == "infeasible":
        assert len(final["plans"]) >= 2


def test_unrecorded_stage1_measurements_are_missing_not_zero(comparison):
    for scenario_id in ("s2", "s3"):
        stage1 = comparison[scenario_id]["stage1"]
        assert stage1["generations"] == 1
        assert stage1["attempts"] is None and stage1["tokens"] is None and stage1["model_seconds"] is None
