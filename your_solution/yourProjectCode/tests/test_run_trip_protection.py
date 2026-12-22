"""Live runs must not overwrite the submission or earlier evidence by accident."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from trip_quest.orchestrator.runner import CANDIDATES_DIR, OUTPUTS_DIR
from trip_quest.run_trip import OutputProtectionError, main, parse_args, resolve_destinations

NOW = datetime(2026, 12, 22, 20, 0, 0, tzinfo=timezone.utc)


def _args(*extra: str):
    return parse_args(["--scenario", "s4", "--live", *extra])


def test_live_run_defaults_to_a_timestamped_candidate_folder_not_the_submission():
    out_dir, evidence = resolve_destinations(_args(), ["s4"], now=NOW)
    assert out_dir == CANDIDATES_DIR / "20261222T200000Z"
    assert out_dir.resolve() != OUTPUTS_DIR.resolve()
    assert evidence is None


def test_writing_into_the_submission_folder_requires_the_explicit_flag():
    with pytest.raises(OutputProtectionError, match="--overwrite-official"):
        resolve_destinations(_args("--out-dir", str(OUTPUTS_DIR)), ["s4"])
    out_dir, _ = resolve_destinations(_args("--out-dir", str(OUTPUTS_DIR), "--overwrite-official"), ["s4"])
    assert out_dir.resolve() == OUTPUTS_DIR.resolve()


def test_a_path_that_resolves_to_the_submission_folder_is_also_refused():
    sneaky = OUTPUTS_DIR / ".." / "outputs"
    with pytest.raises(OutputProtectionError):
        resolve_destinations(_args("--out-dir", str(sneaky)), ["s4"])


def test_existing_candidate_files_are_not_replaced(tmp_path: Path):
    (tmp_path / "trip_plan_s4.json").write_text("{}", encoding="utf-8")
    with pytest.raises(OutputProtectionError, match="already exist"):
        resolve_destinations(_args("--out-dir", str(tmp_path)), ["s4"])
    other, _ = resolve_destinations(_args("--out-dir", str(tmp_path)), ["s2"])
    assert other == tmp_path


def test_existing_evidence_is_never_overwritten(tmp_path: Path):
    (tmp_path / "s4").mkdir()
    with pytest.raises(OutputProtectionError, match="Evidence is never overwritten"):
        resolve_destinations(_args("--evidence-dir", str(tmp_path), "--no-outputs"), ["s4"])
    out_dir, evidence = resolve_destinations(_args("--evidence-dir", str(tmp_path), "--no-outputs"), ["s2"])
    assert out_dir is None and evidence == tmp_path


def test_overwrite_flag_without_outputs_is_rejected():
    with pytest.raises(OutputProtectionError):
        resolve_destinations(_args("--no-outputs", "--overwrite-official"), ["s4"])


def test_main_refuses_before_any_model_call(monkeypatch, capsys):
    """The guard runs before the Gemini client is created, so a refused run costs nothing."""

    def boom(*_args, **_kwargs):
        raise AssertionError("the model client must not be created")

    monkeypatch.setattr("trip_quest.run_trip.GeminiClient", boom)
    code = main(["--scenario", "s4", "--live", "--out-dir", str(OUTPUTS_DIR)])
    assert code == 2
    assert "OutputProtectionError" in capsys.readouterr().err


def test_offline_screening_writes_nothing(tmp_path, capsys):
    before = sorted(path.name for path in OUTPUTS_DIR.iterdir())
    assert main(["--scenario", "s4"]) == 0
    assert sorted(path.name for path in OUTPUTS_DIR.iterdir()) == before
    assert "gemini_called=false" in capsys.readouterr().out
