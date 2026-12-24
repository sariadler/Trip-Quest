# Evaluation: Stage 1 single agent versus the submitted multi-agent outputs

## Method
- **Compared:** the Stage 1 single-agent responses (`stage1-single-agent/baseline_evidence/s2|s3/raw_response.txt`, one generation each) and the submitted `outputs/trip_plan_s2.json` (`run19`) and `trip_plan_s3.json` (`run18`). Stage 1 covered only `s2` and `s3`, so `s1` has no baseline. `s4` (`run18`) is reported separately below.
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
| Destination and verified total | ETH 17,155 ₪; ATH 12,940 ₪ | ETH 15,375 ₪ | ETH 17,250 ₪; ATH 12,900 ₪ | LON 25,180 ₪ |
| Declared minus computed total | +645 ₪ and +5,260 ₪ | 0 | −3,330 ₪ and +1,000 ₪ | 0 |
| Unmet wishes (engine) / tradeoff entries | none / 2; nature and quiet / 2 | none / 0 | nightlife / 1; nightlife and quiet / 1 | quiet / 1 (the quiet wish, with its verified reason) |
| Logical generations | 1 | 5 | 1 | 5 |
| Provider attempts | not recorded | 8 | not recorded | 7 |
| Tokens | not recorded | 70,447 | not recorded | 64,274 |
| Model time | not recorded | 49.7 s | not recorded | 54.9 s |

Notes:
- The computed totals are the engine's. For `s2` alternative 1 the official validator computes 16,455 ₪ instead of 17,155 ₪, because it does not price an activity it has already rejected as scheduled on a closed day (`A-ETH-06`, 140 ₪ × 5). Either way the declared 17,800 ₪ is wrong.
- The Stage 1 tradeoff entries did not cover the unmet wishes (failure 6 in `stage1-single-agent/failure-log.md`); that matching was reviewed by hand, not computed.
- The multi-agent system used 5 times as many generations for these scenarios. Its cost per scenario cannot be compared with Stage 1 in tokens or time, because Stage 1 did not record them.

## Stage 1 failure categories and what addressed them

| Stage 1 failure (failure log) | Mitigation in the final system | Evidence |
|---|---|---|
| 1. Unsupported infeasibility (passport rules mixed up, both scenarios declared infeasible) | Feasibility is decided only by exhaustive deterministic search per destination (`feasibility.py`); no model answer can declare infeasibility | Screening `feasible` for `s2` and `s3`, submitted plans feasible; `s4` declared infeasible with every destination blocked by a verified reason; `tests/test_feasibility.py` |
| 2. Activity on its closed day | Engine check `ACTIVITY_CLOSED_DAY`; per-date closures computed in the Itinerary context | 0 time violations in the submitted plans |
| 3. Return-day hours and departure timing | Arrival and latest-leave times computed before itinerary generation; engine checks `ARRIVAL_WINDOW`, `DEPARTURE_WINDOW`, `ACTIVITY_HOURS` | Same; the Itinerary Agent still makes such errors (`run3`, `run9`), and the engine sends them back as feedback |
| 4. Dana assigned to a 14-step activity | Step eligibility filtered per traveler in the contexts; engine checks `ACTIVITY_STEPS` and `HOTEL_STEPS`; the Advocate can veto only on such a confirmed violation; recommendations for blocked items are screened out | 0 step violations in every submitted plan and alternative; the case study below shows a recommendation for a hotel Dana cannot use being adopted in `run17` (the engine then rejected the candidate) and being filtered before adoption in `run18` |
| 5. Wrong budget totals | The engine computes every total; final assembly writes only engine numbers | Declared minus computed = 0 for all six submitted plans and alternatives |
| 6. Unmet wishes not recorded as tradeoffs | Deterministic tradeoff templates for unmet wishes, with verified reasons | Every unmet wish in the submitted `s3` and `s4` is stated (Noa's quiet wish in `s3` and in two `s4` alternatives, Itai's nightlife in the `s4` Athens alternative); `s2` has none |

The improvement comes from several changes at once (deterministic engine and screening, filtered contexts, correction rounds, and the split into specialists). These results do not show which one caused which gain; no ablation was run.

## `s4` (no Stage 1 baseline)
Screening verdict `infeasible` (Eilat is domestic, Yael's passport blocks Athens, the cheapest London package is 21,305 ₪ against 17,000 ₪). The submitted `run18` plan states exactly these three reasons and offers three alternatives. Each passes every hard check except its single declared relaxation, keeps all five travelers in one hotel, and has declared totals equal to the computed ones. 25 logical generations, 31 attempts, 350,357 tokens, 218.0 s of model time.

| Alternative | `run5` (previously submitted) | `run18` (submitted) |
|---|---|---|
| Eilat (`abroad_only`) | 16,855 ₪; Itai alone in `H-ETH-3` (not stated); 12 activities per traveler (Dana 11) | 15,380 ₪; all in `H-ETH-1`; 8 activities (Dana 7, stated) |
| Athens (`passport`) | 16,455 ₪; Dana alone in `H-ATH-2` (not stated); 11 activities for everyone | 14,735 ₪; all in `H-ATH-2`; **Dana joins 4 of 8**, 3 distinct activities, Itai's nightlife wish unmet; all stated |
| London (`budget`) | 26,060 ₪; Noa alone in `H-LON-2`; **Ran 4,940 ₪ against his 4,500 ₪ cap, not stated** | 22,850 ₪; all in `H-LON-3`; Ran exactly at his cap; group excess of 5,850 ₪ stated |

`run18` is the first submitted `s4` that states every group and personal overrun, so the exact `xfail` for the `run5` gap was removed; `tests/test_submitted_alternatives.py` now fails on any unstated overrun, and a separate regression test proves that the check still detects the `run5` gap. The cost of the change is a weaker Athens alternative: it is the only alternative abroad within the group budget, and Dana takes part in only half of it (the stated reason: a 14-step walking tour repeated on several days). The question for Noa names the three choices and the rule each one relaxes; prices and participation are in the alternatives.

## Final selection and rationale
| Scenario | Submitted run | Destination, verified total, accommodation | Why |
|---|---|---|---|
| `s1` | `run13` | Eilat, 15,700 ₪, all in `H-ETH-1` | Balanced pace (4–7 h per full day), 6 distinct activities, every wish met. `run18/s1` added activities but repeated snorkeling four times and had an 8-hour day: kept `run13` |
| `s2` | `run19` | Eilat, 15,375 ₪, all in `H-ETH-1` | Replaces the split `run4` plan. One quiet 4-star hotel, every traveler on all 7 items, every wish met, Ran 2,955 of 3,200 ₪, no activity in the product Shabbat window. Accepted costs: 2,380 ₪ more than `run4`, 7 activities per traveler against 10, jeep start at 09:00 rather than the catalog note's 08:00, and no `veto` in the trace. `run15/s2` had been kept back for less variety; `run18/s2` failed on a provider 503 |
| `s3` | `run18` | London, 25,180 ₪ of 30,000 ₪, all in `H-LON-3` | Replaces a split Eilat plan (`run4`, 12,220 ₪, 8 activities per traveler, 6 distinct, every wish met). One hotel, 7 activities per traveler, all 7 distinct with no repetition, every cap respected (Ran 4,940 of 6,000 ₪), ETA documents included. Accepted costs: double the price (within budget), one activity fewer per traveler, and Noa's quiet wish unmet, stated with the verified reason (the quiet hotel has 18 steps, Dana's limit is 10) |
| `s4` | `run18` | infeasible; Eilat 15,380 ₪, Athens 14,735 ₪, London 22,850 ₪, each in one hotel | Complete budget disclosure and shared accommodation in all three alternatives. Accepted costs: fewer activities per traveler in Eilat (8 against 12) and Athens (8, Dana 4, against 11); London has 8 against 7 |

`evaluation.compare` ranks `run18` above the replaced file in `s3` and in each `s4` alternative, in every case by the shared-accommodation precedence (`decided_by: shared_accommodation`), while the replaced files lead on activities per traveler (and in `s3` on wishes met). The `s4` promotion therefore does not meet the activity criterion of our promotion rule (`rules.md`); it was an explicit, user-approved judgement that complete disclosure and one shared hotel outweigh activity volume.

**Official requirements versus our own product policy.** The official requirements are the hard constraints, budget arithmetic, at least two alternatives with declared relaxations, a clear question, unmet wishes recorded as tradeoffs, and the trace and round limit. The following are our stricter policies, not official rules: keeping the group in one hotel when a verified one exists, disclosing every personal overrun of a relaxed budget, avoiding travelers alone in a hotel, and preferring a realistic daily pace and variety to the highest activity count. The selection above uses both, and states where they pull in different directions.

## Case study: an inaccessible hotel recommendation (`run17` versus `run18`)
- **`run17/s3`** (before the fix): the group shared `H-LON-3`. The Advocate recommended moving to the quiet `H-LON-2` for Noa, and the recommendation was passed on with the wrong owner (`itinerary`). The orchestrator adopted it ("a verified quiet hotel that can accommodate the group"), although `H-LON-2` has 18 steps and Dana's limit is 10. The engine rejected the next candidate (`HOTEL_STEPS`), so no violation reached a plan, but the correction rounds and the 8-generation cap were spent and the run produced nothing.
- **Fix** (`orchestrator/recommendations.py`, verified with offline tests first): each recommendation is routed to its owner and screened against the verified data before the orchestrator may adopt it.
- **`run18`** (live, current code): the Advocate made the same recommendation in `s3` and in the `s4` London alternative. Both times it was classified as a Logistics item and rejected with `HOTEL_CANNOT_HOST_WHOLE_GROUP` (Dana: 18 steps > 10), and the rejection was kept in `decisions.json`. The orchestrator approved the shared hotel in `s3` in round 1, and `s3` finished in 5 generations. Recommendations for activities Dana cannot join (`A-ETH-03`, `A-LON-08`) were rejected the same way.
- **Lesson:** a fluent recommendation from one model can mislead another. The safeguard is not more prompt wording; it is a deterministic check between the two models, with the model still free to choose among the eligible options.

## Context: all recorded Stage 4 executions
Across 36 executions (`run1`–`run19`, several code versions), 21 completed with a valid plan or escalation, 1 ended unresolved (`run3`) and 14 ended as technical failures (ten 503 responses, three 429 responses and one generation cap set too low). In total there were 358 logical generations, 547 provider attempts (189 transient retries) and 4,716,641 tokens. A feasible run took a median of 8 generations, 109,481 tokens and 54.9 s of model time, and an infeasible `s4` run took a median of 25.5 generations, 346,795 tokens and 162.2 s. No execution produced a plan with a hard violation, and no technical failure was reported as infeasible. These are historical observations from a small, non-random set of executions; the 3 of 4 completions in `run18` and the 4 of 4 completions in `run19` do not demonstrate a statistically higher provider reliability.

## Limitations
- Two scenarios, one Stage 1 response each: no statistical generalization is possible.
- Different code versions: the Stage 1 prompt and the multi-agent code changed between runs; the submitted plans come from `run13` (`s1`), `run19` (`s2`, the post-review code) and `run18` (`s3`, `s4`).
- The model is not deterministic; re-running either system would give different plans.
- The submitted outputs were selected from several recorded runs by a documented promotion rule; the Stage 1 responses were not selected (one run each). The comparison therefore favors the multi-agent side.
- The engine encodes our reading of ambiguous rules (`stage2-team-design/roles.md`); the official validator agrees on these plans, but neither is an independent human judgement.
- No claim is made that the architecture alone caused every improvement.

## Human review
The project developer reviewed the submitted plans in the user interface. This was a qualitative review, not an independent panel, and no numerical ratings were assigned.

The hard checks had already passed. The review still found product-quality gaps: long Eilat bus rides, the earlier `s2` split between a 4-star hotel and a 2-star hotel, unexplained daytime gaps, repeated activities, and no default rest window for Shabbat. Those findings, the product policy that followed, and the measured `run19` comparison are in `HUMAN_EVALUATION.md`. After that review, `run19/s2` was promoted because it keeps the group in one hotel, meets the Shabbat product policy, and passes every official and independent check. `run19/s1`, `run19/s3` and `run19/s4` were not promoted. The submitted files are `run13` (`s1`), `run19` (`s2`) and `run18` (`s3`, `s4`).

The earlier rubric below was not scored.

| Criterion | 1 | 4 | Score |
|---|---|---|---|
| Realistic daily pace | Days overloaded or empty | Every full day has a sensible amount of activity with rest | not rated |
| Group experience | Group split or travelers often apart without reason | The group is together for shared items and nights, or the reason is stated | not rated |
| Fairness | One traveler clearly gets less (activities, money, access) | Participation and costs are balanced, and limits are respected without exclusion | not rated |
| Explanations (Hebrew) | Tradeoffs missing, vague or wrong | Every compromise is stated with a correct, understandable reason | not rated |
| Escalation usefulness (`s4`) | Noa cannot decide from the package | The question and alternatives let Noa decide in one step | not rated |
| Trace readability | Negotiation cannot be followed | Each proposal, veto, revision and approval is clear | not rated |
