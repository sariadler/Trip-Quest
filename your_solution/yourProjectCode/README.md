# Trip Quest project code

This folder contains the implementation for The Trip Quest.

## Template requirements

Keep this folder free of a real `.env`, `node_modules`, and `venv`.
Required: this `README.md` with a short "How to run" section, and `.env.example` with key names and no values.

## Environment setup (Windows PowerShell)

Use Python 3.13. The Windows Store aliases `python` and `python3` may not point to a real interpreter. Prefer `py -3.13`, or call the virtual-environment interpreter directly.

From the repository root:

```powershell
py -3.13 -m venv your_solution\yourProjectCode\.venv
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pip install --upgrade pip
your_solution\yourProjectCode\.venv\Scripts\python.exe -m pip install -r your_solution\yourProjectCode\requirements.txt
Copy-Item your_solution\yourProjectCode\.env.example your_solution\yourProjectCode\.env
```

Then edit `your_solution/yourProjectCode/.env` locally and set `GEMINI_API_KEY` and `GEMINI_MODEL`. Do not commit `.env`.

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

Live run of one scenario, or of all four, with a shared generation budget:

```powershell
.\.venv\Scripts\python.exe -m trip_quest.run_trip --scenario s2 --live --max-generations 25 --evidence-dir ..\stage4-travel-agent\evidence\live
.\.venv\Scripts\python.exe -m trip_quest.run_trip --all --live --max-generations 80 --evidence-dir ..\stage4-travel-agent\evidence\live
```

Official files are written to `your_solution/outputs/` only for a `feasible` or `infeasible` outcome. A technical failure or an unresolved negotiation writes no official file; the evidence folder still records what happened.

Official output validation, from the repository root:

```powershell
py -3.13 instructions_and_data\selfValidationTool\validate.py
```
