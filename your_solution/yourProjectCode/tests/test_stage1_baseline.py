import json
from pathlib import Path

import pytest

import stage1_baseline as baseline


def test_prompt_is_loaded_from_prompt_md():
    prompt = baseline.load_agent_prompt()
    source = baseline.PROMPT_PATH.read_text(encoding="utf-8")
    assert prompt in source
    assert "Plan a complete five-day trip" in prompt
    assert "BEGIN_AGENT_PROMPT" not in prompt
    assert "s2" not in prompt
    assert "s3" not in prompt


def test_assemble_prompt_injects_scenario_datasets_and_format():
    assembled = baseline.assemble_prompt("s2")
    scenario = json.loads((baseline.SCENARIO_DIR / "s2.json").read_text(encoding="utf-8"))

    assert assembled.startswith(baseline.load_agent_prompt())
    assert "=== SCENARIO JSON ===" in assembled
    assert '"scenario_id": "s2"' in assembled
    assert scenario["title"] in assembled
    assert "=== RULES JSON ===" in assembled
    assert "=== TRANSPORT JSON ===" in assembled
    assert "T-ETH-B1" in assembled
    assert "=== HOTELS JSON ===" in assembled
    assert "H-ATH-2" in assembled
    assert "=== ACTIVITIES JSON ===" in assembled
    assert "A-LON-05" in assembled
    assert "=== OUTPUT FORMAT README ===" in assembled
    assert "=== TRIP PLAN SCHEMA ===" in assembled
    assert "=== EXAMPLE TRIP PLAN (FORMAT ONLY, SCENARIO s0) ===" in assembled
    assert '"scenario_id": "s0"' in assembled


def test_unknown_scenario_is_rejected():
    with pytest.raises(ValueError, match="Unknown scenario_id"):
        baseline.load_scenario("s9")


def test_assemble_only_does_not_require_credentials(capsys, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    exit_code = baseline.main(["--scenario", "s3", "--assemble-only"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "scenario_id=s3" in captured.out
    assert "gemini_called=false" in captured.out


def test_evidence_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setattr(baseline, "EVIDENCE_ROOT", tmp_path)
    baseline.save_evidence("s2", "prompt-one", "raw-one", "test-model")
    with pytest.raises(FileExistsError, match="never overwritten"):
        baseline.save_evidence("s2", "prompt-two", "raw-two", "test-model")
    raw_path = tmp_path / "s2" / "raw_response.txt"
    assert raw_path.read_text(encoding="utf-8") == "raw-one"


def test_cli_requires_scenario():
    with pytest.raises(SystemExit):
        baseline.parse_args([])
