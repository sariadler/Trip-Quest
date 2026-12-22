"""Correction-round limit, checked against every recorded run (not only the submitted ones).

Official basis (``instructions_and_data/output-format/README.md``): the trace field
``round`` is "the number of the correction round (up to 3)", and the official
validator rejects any trace event whose ``round`` is above 3. The documents do not
define the limit per scenario or per plan track; the interpretation used here, and
the reasons for it, are in ``stage4-travel-agent/rules.md`` ("Official basis and
interpretation of the round limit").
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

import pytest

from trip_quest.orchestrator.state import MAX_ROUNDS

EVIDENCE = Path(__file__).resolve().parents[2] / "stage4-travel-agent" / "evidence"
RUN_LOGS = sorted(EVIDENCE.glob("run*/s*/run_log.json"))
# run1 and run2 were produced by the first orchestrator version (commits 107e035 and 84eca1c). Its
# remove-only repair was applied inside the last round instead of opening a new one, so one round can show
# both a specialist revision and a remove-only strip. Commit d28c9a2 made every correction open a round; those two runs are kept as history,
# neither produced a submitted file, and they are the only recorded runs that predate the fix.
PREDATES_ROUND_COUNTED_CORRECTIONS = {"run1", "run2"}


def test_the_limit_is_the_official_three():
    assert MAX_ROUNDS == 3


def test_there_are_recorded_runs_to_check():
    assert RUN_LOGS


@pytest.mark.parametrize("path", RUN_LOGS, ids=lambda p: f"{p.parent.parent.name}/{p.parent.name}")
def test_every_track_stays_inside_three_rounds_and_each_correction_opens_one_round(path: Path):
    legacy = path.parent.parent.name in PREDATES_ROUND_COUNTED_CORRECTIONS
    events = json.loads(path.read_text(encoding="utf-8"))
    rounds: dict[str, list[int]] = defaultdict(list)
    corrections: dict[str, list[int]] = defaultdict(list)
    for event in events:
        track = event.get("track", "scenario")
        if track == "scenario":
            continue
        rounds[track].append(event["round"])
        if event.get("kind") == "message" and event.get("agent") == "travel_agent" and event.get("action") == "revise":
            corrections[track].append(event["round"])
    for track, seen in rounds.items():
        assert max(seen) <= MAX_ROUNDS, f"{track} reached round {max(seen)}"
        assert seen == sorted(seen), f"{track}: rounds went backwards"
        # Round 1 is the first proposal, so at most two corrections exist (opening rounds 2 and 3),
        # and every orchestrator correction (specialist revision or remove-only strip) is in this list.
        if legacy:
            continue  # the round number itself (checked above) never passed 3 even in the first version
        assert corrections[track] == sorted(set(corrections[track]))
        assert set(corrections[track]) <= {2, 3}
