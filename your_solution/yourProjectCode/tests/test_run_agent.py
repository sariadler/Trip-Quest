import json
from types import SimpleNamespace

from trip_quest.run_agent import save_evidence


def test_save_evidence_writes_raw_result_and_metadata(tmp_path):
    client = SimpleNamespace(
        last_raw_text='{"destination": "ETH"}',
        last_metadata={"attempts": 2, "infrastructure_retries": 1},
    )
    save_evidence(
        tmp_path / "run",
        client,
        started_utc="2027-01-01T00:00:00+00:00",
        result={"ok": True},
    )

    run = tmp_path / "run"
    assert (run / "raw_model_response.txt").read_text(encoding="utf-8") == '{"destination": "ETH"}'
    assert json.loads((run / "cli_result.json").read_text(encoding="utf-8")) == {"ok": True}
    metadata = json.loads((run / "runtime_metadata.json").read_text(encoding="utf-8"))
    assert metadata["infrastructure_retries"] == 1
    assert metadata["started_utc"] == "2027-01-01T00:00:00+00:00"
    assert not (run / "error.json").exists()


def test_save_evidence_records_error_without_raw_text(tmp_path):
    client = SimpleNamespace(last_raw_text=None, last_metadata={"attempts": 4, "success": False})
    save_evidence(
        tmp_path / "run",
        client,
        started_utc="2027-01-01T00:00:00+00:00",
        error=RuntimeError("503 UNAVAILABLE"),
    )

    run = tmp_path / "run"
    assert not (run / "raw_model_response.txt").exists()
    assert not (run / "cli_result.json").exists()
    error = json.loads((run / "error.json").read_text(encoding="utf-8"))
    assert error == {"type": "RuntimeError", "message": "503 UNAVAILABLE"}
