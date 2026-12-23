# Evaluation: Stage 1 single agent versus the submitted multi-agent outputs

## Method
- **Compared:** the Stage 1 single-agent responses (`stage1-single-agent/baseline_evidence/s2|s3/raw_response.txt`, one generation each) and the submitted `outputs/trip_plan_s2.json` and `trip_plan_s3.json` (both from `run4`). Stage 1 covered only `s2` and `s3`, so `s1` has no baseline. `s4` is reported separately below.
- **Reproduce:** `python -m trip_quest.stage_comparison` (from `your_solution/yourProjectCode`, offline, no model call). It re-checks every plan and alternative with the same validation engine and feasibility screening the orchestrator uses, under the relaxations each plan declares, and reads generations, attempts, tokens and model time from the recorded call files. `tests/test_stage_comparison.py` pins its conclusions.
- **Cross-check:** the unchanged official validator was also run on the raw Stage 1 plans, copied into a temporary folder outside the repository. It reports the same classes of errors (closed day, opening hours, departure timing, Dana's steps, wrong totals), plus missing traces, because Stage 1 produced none.
- **Missing versus zero:** the Stage 1 run recorded the number of generation requests but not attempts, tokens or elapsed time. Those cells say *not recorded*; they are not zero.

## Results for `s2` and `s3`
The feasibility screening finds a valid package for both scenarios (verdict `feasible`).

| Metric | `s2` Stage 1 | `s2` submitted | `s3` Stage 1 | `s3` submitted |
|---|---|---|---|---|
| Declared status | infeasible (wrong) | feasible (correct) | infeasible (wrong) | feasible (correct) |
| Plans returned | 2 alternatives | 1 plan | 2 alternatives | 1 plan |
| Plans that pass every hard check | 0 of 2 | 1 of 1 | 0 of 2 | 1 of 1 |
| Blocking violations (engine) | 7 and 9 | 0 | 5 and 4 | 0 |
| of which steps (accessibility) | 0 and 4 | 0 | 0 and 0 | 0 |
| of which days, hours or departure time | 7 and 5 | 0 | 5 and 4 | 0 |
| Travelers included | 5 and 4 | 5 | 5 and 4 | 5 |
| Declared minus computed total | +645 ₪ and +5,260 ₪ | 0 | −3,330 ₪ and +1,000 ₪ | 0 |
| Unmet wishes (engine) / tradeoff entries | none / 2; nature and quiet / 2 | none / 0 | nightlife / 1; nightlife and quiet / 1 | none / 0 |
| Logical generations | 1 | 7 | 1 | 5 |
| Provider attempts | not recorded | 9 | not recorded | 7 |
| Tokens | not recorded | 81,743 | not recorded | 57,796 |
| Model time | not recorded | 30.6 s | not recorded | 34.7 s |

Notes:
- The computed totals are the engine's. For `s2` alternative 1 the official validator computes 16,455 ₪ instead of 17,155 ₪, because it does not price an activity it has already rejected as scheduled on a closed day (`A-ETH-06`, 140 ₪ × 5). Either way the declared 17,800 ₪ is wrong.
- The Stage 1 tradeoff entries did not cover the unmet wishes (failure 6 in `stage1-single-agent/failure-log.md`); that matching was reviewed by hand, not computed.
- The multi-agent system used 5–7 times as many generations for these scenarios. Its cost per scenario cannot be compared with Stage 1 in tokens or time, because Stage 1 did not record them.

## Stage 1 failure categories and what addressed them

| Stage 1 failure (failure log) | Mitigation in the final system | Evidence |
|---|---|---|
| 1. Unsupported infeasibility (passport rules mixed up, both scenarios declared infeasible) | Feasibility is decided only by exhaustive deterministic search per destination (`feasibility.py`); no model answer can declare infeasibility | Screening `feasible` for `s2` and `s3`, submitted plans feasible; `s4` declared infeasible with every destination blocked by a verified reason; `tests/test_feasibility.py` |
| 2. Activity on its closed day | Engine check `ACTIVITY_CLOSED_DAY`; per-date closures computed in the Itinerary context | 0 time violations in the submitted plans |
| 3. Return-day hours and departure timing | Arrival and latest-leave times computed before itinerary generation; engine checks `ARRIVAL_WINDOW`, `DEPARTURE_WINDOW`, `ACTIVITY_HOURS` | Same; the Itinerary Agent still makes such errors (`run3`, `run9`), and the engine sends them back as feedback |
| 4. Dana assigned to a 14-step activity | Step eligibility filtered per traveler in the contexts; engine checks `ACTIVITY_STEPS` and `HOTEL_STEPS`; the Advocate can veto only on such a confirmed violation | 0 step violations in every submitted plan and alternative; `run17` caught a hotel Dana cannot use before it reached a plan |
| 5. Wrong budget totals | The engine computes every total; final assembly writes only engine numbers | Declared minus computed = 0 for all six submitted plans and alternatives |
| 6. Unmet wishes not recorded as tradeoffs | Deterministic tradeoff templates for unmet wishes, with verified reasons | Submitted `s2`/`s3` have no unmet wish; the `s4` Athens alternative states Noa's unmet quiet wish. Remaining gaps are listed below |

The improvement comes from several changes at once (deterministic engine and screening, filtered contexts, correction rounds, and the split into specialists). These results do not show which one caused which gain; no ablation was run.

## `s4` (no Stage 1 baseline)
Screening verdict `infeasible`. The submitted `run5` plan is classified correctly and offers three alternatives, each passing every hard check under its single declared relaxation, with declared totals equal to the computed ones: Eilat (`abroad_only`, 16,855 ₪), Athens (`passport`, 16,455 ₪, Noa's quiet wish unmet and stated) and London (`budget`, 26,060 ₪). 26 logical generations, 35 attempts, 343,232 tokens, 172.6 s of model time. Known gaps: the London alternative does not state Ran's personal overrun (4,940 ₪ against a 4,500 ₪ cap) and no alternative states its hotel split (`tests/test_submitted_alternatives.py` keeps one exact `xfail` for the first).

## Context: all recorded Stage 4 executions
Across 28 executions (`run1`–`run17`, several code versions), 14 completed with a valid plan or escalation, 1 ended unresolved (`run3`) and 13 ended as technical failures (provider errors, or one generation cap set too low). No execution produced a plan with a hard violation, and no technical failure was reported as infeasible. These are historical observations, not a reliability rate of the current code.

## Limitations
- Two scenarios, one Stage 1 response each: no statistical generalization is possible.
- Different code versions: the Stage 1 prompt and the multi-agent code changed between runs; the submitted plans come from `run4`, `run5` and `run13`, and the current code is newer than all of them.
- The model is not deterministic; re-running either system would give different plans.
- The submitted outputs were selected from several recorded runs by a documented promotion rule; the Stage 1 responses were not selected (one run each). The comparison therefore favors the multi-agent side.
- The engine encodes our reading of ambiguous rules (`stage2-team-design/roles.md`); the official validator agrees on these plans, but neither is an independent human judgement.
- No claim is made that the architecture alone caused every improvement.

## Human review rubric (not yet applied)
No human evaluation has been carried out; the score column is intentionally empty. A reviewer would score each submitted plan from 1 (poor) to 4 (good):

| Criterion | 1 | 4 | Score |
|---|---|---|---|
| Realistic daily pace | Days overloaded or empty | Every full day has a sensible amount of activity with rest | not rated |
| Group experience | Group split or travelers often apart without reason | The group is together for shared items and nights, or the reason is stated | not rated |
| Fairness | One traveler clearly gets less (activities, money, access) | Participation and costs are balanced, and limits are respected without exclusion | not rated |
| Explanations (Hebrew) | Tradeoffs missing, vague or wrong | Every compromise is stated with a correct, understandable reason | not rated |
| Escalation usefulness (`s4`) | Noa cannot decide from the package | The question and alternatives let Noa decide in one step | not rated |
| Trace readability | Negotiation cannot be followed | Each proposal, veto, revision and approval is clear | not rated |
