# TripQuest: project code

Implementation of the Trip Quest multi-agent travel planner: a deterministic validation engine, three Gemini specialists (Logistics, Itinerary, Traveler Advocate), a LangGraph orchestrator (the Travel Agent), and a read-only bilingual React viewer. Python 3.13, LangGraph, Pydantic, `google-genai`, model `gemini-3.5-flash-lite`. The API key is read from `.env` (never committed; `.env.example` lists the key names only).

## Current implementation versus the submitted executions

This folder holds the **current code**. The files in `your_solution/outputs/` are **historical executions** produced by earlier code and kept exactly as recorded (never edited by hand):

| Output files | Recorded run | Code at run time |
|---|---|---|
| `s1` | `stage4-travel-agent/evidence/run13/` | `f5fd82f` |
| `s2`, `s3` | `stage4-travel-agent/evidence/run4/` | `d28c9a2` plus the changes of `183a9ec` |
| `s4` | `stage4-travel-agent/evidence/run5/` | `183a9ec` |
| not submitted | `stage4-travel-agent/evidence/run6/` (**experimental**, s4 only) | `f2cf71b` |
| not submitted | `stage4-travel-agent/evidence/run7/` … `run11/` (**experimental**, final improvement pass) | `970a0f6` (`run7`), `c70f157` (`run8`–`run11`) |
| not submitted, except `run13/s1` | `stage4-travel-agent/evidence/run12/` … `run17/` (shared-accommodation pass; `run15/s2` completed but was not promoted) | `f5fd82f` |

After `run4` and `run5` the code gained budget-overrun disclosure with a guard in final assembly, a non-blocking accommodation-split tradeoff, output protection for live runs, English templates in the viewer, deterministic candidate evaluation (`trip_quest/orchestrator/evaluation.py`: dominance guard, avoidable-isolation review, personal-cap relief under a relaxed budget) and the *shared accommodation first* policy (engine-verified shared-hotel scan, cohesion precedence, split disclosure); `run13/s1` was produced with all of these. After `run17` it gained, **verified with offline tests only** (no live run has used them): screening and owner routing of Advocate recommendations, longer bounded waits for overloaded providers, per-attempt records in `gemini_calls.json`, and a classified failure summary on the command line. `run6`–`run11` and `run15/s2` were valid but not better than the submitted files and were not promoted; `run13/s1` was promoted (reasons in `stage4-travel-agent/travel-agent.md`, "Live runs"). All evidence is kept unedited, and `tests/test_submitted_outputs.py` proves each submitted file is an unedited copy of a recorded run.

### Known limitations of the submitted executions
- **`run5` (submitted `s4`), London alternative:** the tradeoffs state the cost (26,060 ₪) and the group budget (17,000 ₪), but not the group excess (9,060 ₪), and they do **not** state Ran's personal overrun (4,940 ₪ against a cap of 4,500 ₪, excess 440 ₪). The overrun is real and verified; the plan's per-traveler table in the viewer marks Ran over the cap. In `tests/test_submitted_alternatives.py` this is the only exception (an `xfail` matched exactly to this run, alternative, amounts and missing statements); any other gap fails the test.
- **`run5` (submitted `s4`), Eilat alternative:** Itai sleeps alone at `H-ETH-3` while the other four share `H-ETH-1`. The current evaluation classifies this as avoidable (a verified arrangement keeps him with the group, keeps the quiet hotel for Noa and costs less); the submitted plan does not state it.
- **`s2`, `s3` and all three `s4` alternatives** put the group in two hotels on the same nights (`H-ETH-1`/`H-ETH-3`, `H-ATH-2`/`H-ATH-3`, `H-LON-2`/`H-LON-3`) and do not record that as a tradeoff. It is not a hard constraint and the plans pass the official validator, but the explanation is missing. The submitted `s1` (`run13`) keeps everyone in `H-ETH-1`.
- **`s1` (`run13`)** has 8 activities per traveler, against 15 in the earlier `run4/s1`; that was accepted for shared accommodation and a realistic daily pace (see `travel-agent.md`).
- `s1` and `s3` contain no `veto` because no candidate had a hard violation; the official validator prints a warning for that. Nothing was added to the traces to avoid it.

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

Then edit `your_solution/yourProjectCode/.env` locally and set `GEMINI_API_KEY`. `GEMINI_MODEL` is optional: when it is empty, the Stage 3 agents and the Stage 4 orchestrator use `gemini-3.5-flash-lite`, the model of every recorded run (the Stage 1 baseline script still requires it explicitly). Do not commit `.env`. Offline commands (screening, tests, validator, viewer) need no key.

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

## Model provider: reliability and portability

Every model call goes through `trip_quest/gemini_client.py` (`GeminiClient.generate_json(prompt, schema)`), and in Stage 4 through the gateway (`orchestrator/gateway.py`), which is the only channel to the model.

| Requirement | Where it is implemented | Test |
|---|---|---|
| Model configurable by environment | `GEMINI_MODEL` from `.env`; `DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"` when empty; `GEMINI_API_KEY` is required | `test_gemini_retry.py::test_model_comes_from_the_environment_with_the_recorded_model_as_default` |
| Model name not hardcoded elsewhere | The name appears only in `gemini_client.py` in the Python package (documentation mentions it as the recorded model) | `test_model_name_is_defined_only_in_the_client` |
| Bounded retries | At most 4 attempts per logical generation; SDK retries disabled so the bound is ours. Overload responses (500/502/503/504/529) wait 5, 15 and 30 s (+ ≤ 1 s jitter each), so without a provider wait instruction one generation waits at most about 53 s; other transient errors use 1, 2, 4 s (capped at 20 s). The overload schedule was added after `run17` and is verified offline only; every recorded run used 1, 2, 4 s | `test_retries_stop_after_four_attempts`, `test_overload_waits_grow_and_stay_bounded_while_other_errors_back_off_briefly` |
| Rate limits and unavailability | 408/429/5xx/529, timeouts and connection errors are retried; a provider wait instruction (`Retry-After` header or `retryDelay` body, on 429 or 503) is honoured up to 60 s per wait; exhausted quota, authentication and invalid-request errors are not retried | `test_retryable_status_codes_and_permanent_failures`, `test_rate_limit_delay_in_the_error_body_is_honoured_up_to_a_bound`, `test_provider_wait_instruction_on_503_overrides_the_overload_schedule`, `test_exhausted_quota_is_not_retried`, `test_auth_failure_is_not_retried` |
| Technical retries separate from negotiation | Retries happen inside one logical generation; the gateway counts logical generations against the run's `--max-generations` budget; rounds (max 3 per track) are counted by the graph | `test_transient_503_is_retried_then_succeeds`, `test_generation_budget_is_a_hard_stop` |
| No fake success or false infeasibility | A provider error becomes `TechnicalFailure`; the run ends `technical_failure` and writes no plan or trace. Infeasibility comes only from the deterministic screening, never from a failed or missing model answer. A malformed answer (schema mismatch or non-JSON text) is a `ContractFailure`, handled inside the round limit and never retried as a provider error | `test_api_failure_stops_without_official_output`, `test_provider_failure_during_alternatives_is_not_reported_as_infeasible`, `test_non_json_model_output_is_invalid_output_not_a_provider_failure`, `test_non_json_answer_records_fresh_metadata_and_is_not_retried` |
| Observability | Each call record in `gemini_calls.json` has model, attempts, infrastructure retries, elapsed time and token usage; `run_summary.json` and the command output add `provider_usage` (totals per run). The current code also writes `attempt_log` (status code and wait per attempt); the recorded runs `run1`–`run17` predate it and hold only the per-call totals | `test_provider_usage_aggregates_attempts_retries_failures_and_tokens`, `test_retries_stop_after_four_attempts` |
| Actionable failure report | A run that ends without a plan prints `TRIPQUEST RUN FAILED: scenario … - <category>` to stderr (exit code 2): provider failure, quota exhausted, authentication, generation budget spent, or unresolved negotiation, with the agent, the redacted reason, generation and retry counts, the evidence folder and a next step. It states that this is not an infeasibility conclusion and prints no key | `test_failure_summary_is_actionable_classified_and_secret_free`, `test_unresolved_negotiation_is_classified_separately_from_technical_failures` |

**Current dependency on Gemini.** The specialists and the orchestrator depend on one model, through `google-genai`, with Gemini structured output (`response_json_schema`). `generation_schema` strips JSON-Schema keywords Gemini does not accept, the error classification reads Gemini status codes and messages, and all prompts were tuned and recorded with `gemini-3.5-flash-lite`. There is no second provider and no automatic model switching; a different model would be an untested configuration until it is re-run.

**Supporting another model or provider later.**
1. Another Gemini model: set `GEMINI_MODEL`; no code change. Re-run the offline tests (they use scripted answers, so they stay valid) and record new live evidence, because behaviour and quality are model-specific.
2. Another provider: write a client with the same interface (`generate_json(prompt, schema) -> dict`, plus `last_metadata` and `last_raw_text`, which the gateway records), a schema adapter for that provider's structured-output dialect, and an error mapping to the existing `GeminiError` subclasses (or rename them to a provider-neutral base class and update the three places that catch it: `agent_runtime.py`, `run_agent.py`/`run_trip.py`, `orchestrator/gateway.py`).
3. Choose the client in `run_trip.py` and `run_agent.py` (today both construct `GeminiClient()`), from an environment variable.
4. Keep the deterministic engine, contracts, routing and evaluation unchanged; they do not depend on the provider. Re-check the prompts, re-run `s1`–`s4` into new evidence folders and promote only through the documented promotion steps.

## Engineering & Product Decisions

Each decision lists the observed problem, the chosen approach, the alternatives considered and the remaining limitations. Numbers come from the recorded evidence (`stage1-single-agent/failure-log.md`, `stage4-travel-agent/evidence/run*/`). The Stage 1 versus multi-agent comparison is in `stage4-travel-agent/EVALUATION.md` (reproduce with `python -m trip_quest.stage_comparison`).

**1. Deterministic Python validation.**
- *Problem:* the Stage 1 single agent returned valid JSON with real IDs, but declared `s2` and `s3` infeasible from a mixed-up passport rule, scheduled a restaurant on its closed day, broke return-day hours, sent Dana to a 14-step activity and misreported every total (for example 18,200 ₪ against a recalculated 12,940 ₪).
- *Approach:* the engine (`engine.py`) computes weekdays, windows, steps, diets, documents, rooms and every cost from the supplied data, and the feasibility screening (`feasibility.py`) proves feasibility by exhaustive logistics search. The model proposes; Python decides what is true. Final assembly re-validates and takes numbers only from the engine.
- *Alternatives:* a budget/validation LLM agent (rejected in Stage 2: arithmetic and lookups are cheaper, repeatable and testable in code); using the official validator at runtime (rejected: the project needs its own checks, and the validator is a submission check). Tests run both and compare.
- *Limitations:* the engine encodes our reading of ambiguous rules (passport "departure date", elevator versus steps; see `stage2-team-design/roles.md`). It has to be kept in step with the rules by hand.

**2. Four AI agents.**
- *Problem:* Stage 1 failures fell into separate jobs: destination and logistics, calendar and activities, per-traveler fairness and wishes, and an overall feasibility judgement.
- *Approach:* an orchestrator and three specialists (Logistics, Itinerary, Traveler Advocate), all communication through the orchestrator, a narrow Advocate veto that counts only when the engine confirms the violation.
- *Alternatives:* three agents plus Python (valid; loses the separate traveler review); a fifth budget agent (rejected, see decision 1).
- *Limitations:* more model calls per run: a completed feasible run used 5–13 logical generations (median 8), an infeasible `s4` run 22–27. Each call is a point where a provider error can end the run. The Advocate's added value was argued in Stage 2 and is visible in recorded reviews, but no ablation run without it was made.

**3. Shared accommodation as a product priority.**
- *Problem:* the plans of `run4` and `run5` pass every hard check, yet split the group between two hotels on the same nights (for example in `s1`–`s3` Noa and Dana in `H-ETH-1`, the other three in `H-ETH-3`), although the shared-hotel scan finds an engine-verified hotel that fits all five (in `s4` London, `H-LON-3` would even be 880 ₪ cheaper). For a team-building trip that is technically valid but socially undesirable.
- *Approach:* a soft policy, not a new hard rule. Python scans which hotels fit the whole group (step limits, personal caps, group budget unless relaxed), verifies them with the engine and prices them; the Logistics Agent receives them; candidate comparison gives an avoidable split precedence over volume criteria, but never over travelers without activity or personal-cap overruns; every remaining split is explained in the plan with the verified blocker.
- *Alternatives:* a hard constraint (rejected: not an official rule, it would change feasibility and forbid necessary splits); a weighted score (rejected: arbitrary weights, hard to explain); prompt wording only (rejected: earlier runs show the model alternating between a quiet single room and a cheaper shared hotel across rounds).
- *Limitations:* cohesion can win against participation volume. The two completed candidates keep everyone together but have 8 activities per traveler against 15 (`s1`) and 10 (`s2`) in the `run4` plans. Promotion was a judgement: `run13/s1` was promoted (more realistic pace, lower cost), `run15/s2` was not (less variety, higher cost), so `s2`, `s3` and `s4` still contain splits. The data has no room inventory, so "available" assumes rooms are unlimited. In `run17/s3` the orchestrator adopted an Advocate recommendation for a hotel Dana cannot use (caught by the engine); recommendations are now screened in Python before they can be adopted, verified offline only.

**4. Candidate comparison and regression protection.**
- *Problem:* revisions can make a valid plan worse. In `run6` the Athens alternative was cut from 16 activities to 4 for four travelers and 1 for Dana, and in `run1`/`run2` an expensive quiet hotel left Ran with one activity. The model accepted these because nothing compared candidates.
- *Approach:* each verified candidate gets a profile of twelve counts or verified shekel amounts; a new candidate is compared with the best earlier one by Pareto dominance (no weights), `approve` is removed for a dominated candidate, cost only breaks ties, and the shared-accommodation precedence above applies. The same comparison is used, by hand, before promoting a candidate over a submitted file.
- *Alternatives:* a weighted score (arbitrary); always keeping the latest candidate (allowed regressions); letting the model judge (not reproducible).
- *Limitations:* on a real tradeoff Gemini still chooses, with both profiles in context. The comparison runs within one execution; replacing a submitted file stays a manual, documented step.

**5. Recorded execution replay in the viewer.**
- *Problem:* reviewers need to see how the agents negotiated, but a live demo needs an API key, costs tokens, is not reproducible and fails when the provider is overloaded.
- *Approach:* the React viewer reads the recorded evidence (`run_log.json`, `decisions.json`) and the submitted outputs directly, finds the run that produced each submitted file by content match, and explains each step from recorded fields only. It calls no model and holds no secret.
- *Alternatives:* a live backend calling Gemini (key management, cost, 503s, a different result every time); a scripted animation (would show events that never happened).
- *Limitations:* it shows only what was recorded; the replay pace is for reading, not real time; new runs appear only after their evidence is in the repository.

**6. Model choice, reliability, latency, tokens and cost.**
- *Problem:* a multi-agent run makes many calls, so per-call latency and provider availability decide whether a run completes.
- *Approach:* `gemini-3.5-flash-lite` (fast, free tier) with filtered contexts, schema-constrained outputs and a hard generation budget per command. Measured over the 28 recorded Stage 4 executions (`run1`–`run17`): 263 logical generations, 423 attempts (160 transient retries), 3,210,935 tokens. A completed feasible run took a median of about 105,000 tokens and 49 s of model time; an infeasible `s4` run about 330,000 tokens and 160 s. All runs used the free tier, so no charge was incurred; the repository contains no price list, so cost is reported in tokens.
- *Reliability, as observed:* 14 executions completed, 1 ended unresolved (`run3`, a planning failure) and 13 ended as technical failures: nine 503 "high demand" responses, three 429 rate limits (before the `retryDelay` fix), and one generation cap set too low for the command. With four attempts and the 1–4 s backoff of those runs, a demand spike longer than about ten seconds ended the run; it never produced a false plan. By period: `run1`–`run6` completed 8 of 9 executions, `run7`–`run11` 4 of 11, `run12`–`run17` 2 of 8. Calls with prompts above about 40,000 characters needed more retries (0.85 per call against 0.34–0.45) and failed more often (6.5% against about 3%). These are observations from a small, non-random set of executions, not a measured reliability rate of the current code.
- *Alternatives:* a larger model (stronger reasoning, more latency and tighter free quotas; not tried); longer or unbounded retries (would hide outages and stretch runs; the bound is deliberate); automatic fallback to another model (out of scope; would mix models within one recorded execution).
- *Limitations:* availability of one free-tier model is the main operational risk. The current code waits 5, 15 and 30 s on overload responses (same four-attempt bound) and prints a classified failure summary, but no live run has used either, so their effect on completion is not measured. A paid tier or a second provider is not implemented.

## What the AI agents decide and what Python decides

Based on `decisions.json` and the call records of the recorded runs. The current code keeps this division and adds two limits that the `run4`/`run5` executions did not have: the dominance guard and recommendation screening.

| Agent (Gemini) | What it actually decides | Observed limitations |
|---|---|---|
| Travel Agent (orchestrator) | Planning brief (destinations to consider, priorities, guidance to the specialists); each revision decision with more than one legal action (approve, which track to revise, which dates or fields, which eligible recommendations to adopt); which alternatives to keep in `s4`; the `question_for_human` | Chooses only from actions Python marks legal; cannot approve a dominated candidate; misread hotel facts in `run17/s3` (caught by the engine) |
| Logistics Agent | Transport, hotels, room assignment and documents from the eligible options it receives | Chose costly quiet hotels in `run1`/`run2`; never sets a price |
| Itinerary Agent | Which activities, when, and who joins each item | Hardest task: overlaps and opening hours (`run3`, `run9`), repetitive schedules (`run15/s2`); its own sums are ignored |
| Traveler Advocate | Per-traveler findings, recommendations and tradeoff proposals | Veto counts only for an engine-confirmed personal violation; two answers failed its contract (`run6`, `run9`); its recommendations are now screened before adoption |

**Python only (no model):** weekdays, opening hours, steps, diets, documents, rooms and every cost (`engine.py`); whether a destination is feasible and the minimal relaxations when none is (`feasibility.py`), so a scenario is declared infeasible only by exhaustive search; which actions are legal and the three-round limit (`routing.py`, `graph.py`); the decision when only one action is legal (`python_rule` in `decisions.json`); candidate comparison (`evaluation.py`); recommendation screening (`recommendations.py`); budget totals, `violated_constraints` and the tradeoff texts in the final plan (`assembly.py`, `hebrew.py`); and the final re-validation before anything is written.
