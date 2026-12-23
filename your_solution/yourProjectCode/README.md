# TripQuest: project code

Implementation of the Trip Quest multi-agent travel planner: a deterministic validation engine, three Gemini specialists (Logistics, Itinerary, Traveler Advocate), a LangGraph orchestrator (the Travel Agent), and a read-only bilingual React viewer. Python 3.13, LangGraph, Pydantic, `google-genai`, model `gemini-3.5-flash-lite`. The API key is read from `.env` (never committed; `.env.example` lists the key names only).

## Current implementation versus the submitted executions

This folder holds the **current code**. The files in `your_solution/outputs/` are **historical executions** produced by earlier code and kept exactly as recorded (never edited by hand):

| Output files | Recorded run | Code at run time |
|---|---|---|
| `s1`, `s2`, `s3` | `stage4-travel-agent/evidence/run4/` | `d28c9a2` plus the changes of `183a9ec` |
| `s4` | `stage4-travel-agent/evidence/run5/` | `183a9ec` |
| not submitted | `stage4-travel-agent/evidence/run6/` (**experimental**, s4 only) | `f2cf71b` |
| not submitted | `stage4-travel-agent/evidence/run7/` … `run11/` (**experimental**, final improvement pass) | `970a0f6` (`run7`), `c70f157` (`run8`–`run11`) |

The current code adds, after those executions: budget-overrun disclosure with a guard in final assembly, a non-blocking accommodation-split tradeoff, output protection for live runs, English templates in the viewer, and deterministic candidate evaluation (`trip_quest/orchestrator/evaluation.py`: dominance guard against regressions, avoidable-isolation review of hotels, personal-cap relief under a relaxed budget). `run6` passed every check but regressed the Athens alternative. `run7`–`run11` ran the current code: four of them ended in provider failures (429/503), and the completed candidates were valid but not better than the submitted files (fewer activities, equal quality at a higher cost, or, for `s4`, a lost Athens alternative). None was **promoted**; all evidence is kept unedited (details in `stage4-travel-agent/travel-agent.md`, "Live runs"). Offline tests and the validator run on the submitted files; `tests/test_submitted_outputs.py` proves each submitted file is an unedited copy of a recorded run.

### Known limitations of the submitted executions
- **`run5` (submitted `s4`), London alternative:** the tradeoffs state the cost (26,060 ₪) and the group budget (17,000 ₪), but not the group excess (9,060 ₪), and they do **not** state Ran's personal overrun (4,940 ₪ against a cap of 4,500 ₪, excess 440 ₪). The overrun is real and verified; the plan's per-traveler table in the viewer marks Ran over the cap. In `tests/test_submitted_alternatives.py` this is the only exception (an `xfail` matched exactly to this run, alternative, amounts and missing statements); any other gap fails the test.
- **`run5` (submitted `s4`), Eilat alternative:** Itai sleeps alone at `H-ETH-3` while the other four share `H-ETH-1`. The current evaluation classifies this as avoidable (a verified arrangement keeps him with the group, keeps the quiet hotel for Noa and costs less); the submitted plan does not state it.
- **All submitted plans** (`s1`–`s4`) put the group in two hotels on the same nights and do not record that as a tradeoff. It is not a hard constraint and the plans pass the official validator, but the explanation is missing.
- `s1` and `s3` contain no `veto` because their first candidates had no hard violation; the official validator prints a warning for that. Nothing was added to the traces to avoid it.

## Quick start (after the setup below; no API key, no model call)

```powershell
Set-Location your_solution\yourProjectCode
.\.venv\Scripts\python.exe -m trip_quest.run_trip --scenario s4      # deterministic feasibility screening
.\.venv\Scripts\python.exe -m pytest tests                           # offline test suite
Set-Location ..\..
your_solution\yourProjectCode\.venv\Scripts\python.exe instructions_and_data\selfValidationTool\validate.py   # official validator on outputs/
```

## Environment setup (Windows PowerShell)

Use Python 3.13. The Windows Store aliases `python` and `python3` may not point to a real interpreter. Prefer `py -3.13`, or call the virtual-environment interpreter directly.

From the repository root:

```powershell
py -3.13 -m venv your_solution\yourProjectCode\.venv
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pip install --upgrade pip
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pip install -r your_solution\yourProjectCode\requirements.txt
Copy-Item your_solution\yourProjectCode\.env.example your_solution\yourProjectCode\.env
```

Then edit `your_solution/yourProjectCode/.env` locally and set `GEMINI_API_KEY` and `GEMINI_MODEL` (`gemini-3.5-flash-lite` is the model used by every recorded run). Do not commit `.env`. Offline commands (screening, tests, validator, viewer) need no key.

If PowerShell activation is restricted, skip `Activate.ps1` and keep using:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe
```

## How to run

Stage 1 uses one Gemini agent and one generation request per scenario.

Assemble the prompt without calling Gemini:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s2 --assemble-only
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s3 --assemble-only
```

Run the Stage 1 baseline for the required scenarios:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s2
your_solution\yourProjectCode\.venv\Scripts\python.exe your_solution\yourProjectCode\stage1_baseline.py --scenario s3
```

Original responses are saved under `your_solution/stage1-single-agent/baseline_evidence/<scenario_id>/`. They are not written to `your_solution/outputs/`.

Local tests that do not call Gemini:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pytest your_solution\yourProjectCode\tests
```

Stage 3 currently adds shared Pydantic contracts in `trip_quest/contracts.py`, a deterministic validation engine in `trip_quest/engine.py`, and three specialist agents. The engine reads the supplied datasets, checks hard constraints, and computes costs. The agents use Gemini only on an explicit live run. Transient Gemini failures such as 503 or retryable 429 responses are retried with bounded exponential backoff. Those infrastructure retries are separate from later orchestrator correction rounds.

Assemble a specialist prompt without calling Gemini:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe -m trip_quest.run_agent --agent logistics --input your_solution\stage3-agents\logistics-agent\test_input.json --assemble-only
your_solution\yourProjectCode\.venv\Scripts\python.exe -m trip_quest.run_agent --agent itinerary --input your_solution\stage3-agents\itinerary-agent\test_input.json --assemble-only
your_solution\yourProjectCode\.venv\Scripts\python.exe -m trip_quest.run_agent --agent advocate --input your_solution\stage3-agents\traveler-advocate-agent\test_input.json --assemble-only
```

Approved live runs, one specialist at a time:

```powershell
your_solution\yourProjectCode\.venv\Scripts\python.exe -m trip_quest.run_agent --agent logistics --input your_solution\stage3-agents\logistics-agent\test_input.json --live
your_solution\yourProjectCode\.venv\Scripts\python.exe -m trip_quest.run_agent --agent itinerary --input your_solution\stage3-agents\itinerary-agent\test_input.json --live
your_solution\yourProjectCode\.venv\Scripts\python.exe -m trip_quest.run_agent --agent advocate --input your_solution\stage3-agents\traveler-advocate-agent\test_input.json --live
```

Add `--evidence-dir <folder>` to a live run to save the raw model response, the validated result, and runtime metadata (attempts, infrastructure retries, token usage). Each agent's live runs are stored under `your_solution/stage3-agents/<agent>/evidence/`.

Run the assemble-only commands from `your_solution/yourProjectCode` if the module path is not found from the repository root:

```powershell
Set-Location your_solution\yourProjectCode
.\.venv\Scripts\python.exe -m trip_quest.run_agent --agent logistics --input ..\stage3-agents\logistics-agent\test_input.json --assemble-only
```

## Stage 4: Travel Orchestrator

Stage 4 adds a LangGraph workflow (`trip_quest/orchestrator/`) that integrates the three specialists:

| Module | Purpose |
|---|---|
| `feasibility.py` | Exhaustive, deterministic search for a valid logistics package per destination, and minimal relaxations when none exists |
| `orchestrator/graph.py` | LangGraph `StateGraph`: nodes, conditional routing, bounded revision rounds, terminal states |
| `orchestrator/gateway.py` | The only channel to the specialists and Gemini; hard generation budget; call records |
| `orchestrator/routing.py` | Legal actions per state, violation ownership, remove-only repair, repetition detection |
| `orchestrator/contexts.py` | Filtered contexts for each specialist and each orchestrator decision |
| `orchestrator/decisions.py` | Constrained Gemini decision contracts; the prompt lives in `stage4-travel-agent/travel-agent.md` |
| `orchestrator/assembly.py` | Official plan or escalation package, grounded Hebrew text with deterministic fallbacks |
| `orchestrator/runner.py`, `run_trip.py` | Run a scenario, write outputs and evidence |

Offline screening only (no Gemini call):

```powershell
Set-Location your_solution\yourProjectCode
.\.venv\Scripts\python.exe -m trip_quest.run_trip --scenario s2
```

Live run of one scenario, or of all four, with a shared generation budget (these call Gemini; `<new-run-folder>` must not exist yet, for example `run7`):

```powershell
.\.venv\Scripts\python.exe -m trip_quest.run_trip --scenario s4 --live --max-generations 40 --evidence-dir ..\stage4-travel-agent\evidence\<new-run-folder>
.\.venv\Scripts\python.exe -m trip_quest.run_trip --all --live --max-generations 80 --evidence-dir ..\stage4-travel-agent\evidence\<new-run-folder>
```

**Output protection.** A live run never writes into `your_solution/outputs/` (the submission) by default.

- Without `--out-dir` it writes a candidate to `candidate_outputs/<UTC timestamp>/` (git-ignored).
- `--out-dir <folder>` chooses another folder. Pointing it at `your_solution/outputs/` is refused unless `--overwrite-official` is also given.
- It refuses to replace existing candidate files, and it refuses to reuse an evidence folder that already exists (`<evidence-dir>/<scenario>`), so earlier evidence is never overwritten. These checks run before any model call.

**Promoting a candidate.** A candidate becomes official only after it is checked, deliberately and by hand:

1. Run the official validator on the candidate folder: `py -3.13 instructions_and_data\selfValidationTool\validate.py <candidate folder>`.
2. Run the independent checks against the candidate (`$env:TRIPQUEST_OUTPUTS_DIR='<candidate folder>'; $env:TRIPQUEST_SCENARIOS='s4'; pytest tests/test_submitted_outputs.py tests/test_submitted_alternatives.py`) and compare with the current outputs: authentic infeasibility evidence, at least two complete alternatives, only declared relaxations, every group and personal overrun stated, accurate trace and rounds, and no drop in traveler participation.
3. Copy the verified `trip_plan_<sid>.json` and `trace_<sid>.json` into `your_solution/outputs/` and update the evidence references. Generated files are never edited by hand.

An outcome that is not `feasible` or `infeasible` (a technical failure or an unresolved negotiation) writes no output file; the evidence folder still records what happened.

Official output validation, from the repository root:

```powershell
py -3.13 instructions_and_data\selfValidationTool\validate.py
```

## Frontend (read-only viewer of the recorded results)

`frontend/` is a React + TypeScript + Vite app that shows the saved plans, traces and agent replays in English and Hebrew. It calls no model and holds no secrets. It reads the repository's own JSON files (scenarios, `outputs/`, `stage4-travel-agent/evidence/`, `data/`), so build it from a full checkout of the repository. See `frontend/README.md`.

```powershell
Set-Location your_solution\yourProjectCode\frontend
npm ci
npm run typecheck; npm test; npm run build
```