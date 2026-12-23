# Travel Agent (Orchestrator)

> **Current implementation versus submitted executions.** This document describes the current code. The files in `your_solution/outputs/` were produced by earlier code and are kept exactly as recorded: `s1`–`s3` by `run4`, `s4` by `run5` (table in "Live runs"). Two guardrails below, *Budget transparency* and *Accommodation split*, were added after those executions, so the submitted plans predate them, and so does the candidate evaluation of the final improvement pass. `run6` (commit `f2cf71b`) and `run7`–`run11` (commits `970a0f6` and `c70f157`, the current code) are experimental evidence; none of them was promoted to `outputs/` (reasons under "Live runs").

## Role
The Travel Agent runs the whole planning workflow: it decides feasibility from verified evidence, briefs and routes the three specialists, enforces vetoes and the round limit, and assembles either an approved `feasible` plan or a documented `infeasible` escalation to Noa.

## Inputs
- One scenario JSON (`instructions_and_data/scenarios/sX.json`) and the supplied datasets.
- Deterministic evidence from Python: the exhaustive feasibility screening (`trip_quest/feasibility.py`) and every validation report from the engine (`trip_quest/engine.py`).
- Structured specialist outputs: `LogisticsProposal`, `ItineraryProposal`, `TravelerReview` (contracts in `trip_quest/contracts.py`).

## Outputs
- `your_solution/outputs/trip_plan_<sid>.json` and `trace_<sid>.json` in the official format, written only for a truthful `feasible` or `infeasible` outcome.
- An extended run record (run log, decisions, Gemini call metadata) when `--evidence-dir` is given.

## Allowed tools and data
| Tool | Used for | Owner |
|---|---|---|
| Feasibility screening | Exhaustive logistics search per destination, minimal relaxations | Python |
| Validation engine | Every hard check, every cost, remaining budgets, schedule windows | Python |
| Reference packages | Verified cheapest package, and cheapest package with a quiet hotel for travelers who wish for quiet, with what each leaves for activities | Python (`feasibility.reference_packages`) |
| Participation review | Who misses which shared item and why (steps, diet, arrival, departure, overlap, personal cap, group budget, or a planning choice); affordable options for empty full days | Python (`orchestrator/quality.py`) |
| Candidate evaluation | Soft quality profile of every verified candidate, Pareto comparison with the earlier verified candidate, accommodation review (who sleeps alone in a hotel, why, and the cheapest engine-checked arrangement that avoids it), cohesive lodging packages, relief options for personal overruns under a relaxed budget, fairness facts for the Advocate | Python (`orchestrator/evaluation.py`) |
| Remove-only correction (`strip_flagged_items`) | Delete only items or participants the engine flagged. Opens the next round, then full revalidation and Advocate review | Python, chosen by the orchestrator |
| Specialist gateway | The only channel to Logistics, Itinerary and Traveler Advocate | Python |
| Gemini decisions | Planning brief, revision decision, alternative selection, question for Noa | Gemini, inside schemas narrowed by Python |

## Guardrails
- Never approves a candidate with a blocking violation; never overrides the engine.
- Never invents IDs, prices, dates, times or rules. Tradeoffs are deterministic templates that read every number from the exact field they describe (a hotel's price, an activity's steps, a traveler's verified cost and cap), so a number cannot be attached to the wrong traveler, item or category. The only model-written output text is the question for Noa; it may not contain digits, must name every alternative's destination, and otherwise falls back to a template.
- No hidden repairs. Every change to a candidate (specialist revision or orchestrator removal) opens a new round, is traced with its traveler impact, and is fully revalidated. Nothing changes a plan after the loop; final assembly only re-validates and formats.
- Never approves a relaxed alternative as the main plan. The main plan must pass with no relaxation (`unrestricted_passed`).
- Never treats a failed AI proposal as proof of infeasibility. Infeasibility comes only from the exhaustive screening.
- Never writes official outputs after a technical failure or an unresolved negotiation.
- Preferences (wishes) stay non-binding. Unmet wishes are reported in `tradeoffs`.
- Budget transparency (added after `run4` and `run5`). When an alternative relaxes `budget`, final assembly states, from the engine's verified numbers only, the group cost and its excess and, for every traveler over a personal cap, that traveler's cost, cap and excess, together with the decision this puts to Noa. Assembly raises an error instead of omitting one (`_require_budget_disclosure`), and the Traveler Advocate's review is rejected, visibly in the trace as a `travel_agent` `veto`, if it leaves a verified overrun out. The overrun lines are written by Python, so they do not depend on the model.
- Accommodation split (added after `run4` and `run5`). When the group sleeps in more than one hotel on the same night, a non-blocking tradeoff lists the affected travelers and the verified hotel assignments. A reason is quoted only when the Logistics Agent recorded one (labelled as not verified separately); otherwise the tradeoff says none was recorded and gives the verified hotel facts. Sharing a hotel is not a hard constraint and does not change feasibility. Since the final improvement pass (commit `970a0f6`), every traveler alone in a hotel also gets a tradeoff with the verified reason class and the cost of the cheapest arrangement that avoids it.
- Quality concerns never become vetoes. The Advocate receives verified fairness facts (isolation, participation at most half of the group median, personal overruns with relief options, unmet wishes) and raises them as recommendations; a veto still needs a matching blocking violation from the engine. The orchestrator's quality guard removes `approve` for a dominated candidate but records no `veto`, because no hard rule is broken.

## Order of work and dependencies
1. **Screen feasibility (Python).** Exhaustive search over the supplied logistics. Activities are optional and non-negative, so a valid plan exists if and only if a valid logistics package exists.
2. **Feasible:** Gemini writes a planning brief (destinations to consider, priorities, guidance). **Infeasible:** Gemini selects 2–3 of the minimal relaxed options Python found; each becomes its own track.
3. **Logistics first**, because the itinerary depends on arrival and departure times, the hotel and the remaining budget. The Logistics Agent sees verified reference packages and each traveler's lodging share per hotel, so it knows what a costlier choice takes away from activities. The engine validates and locks the logistics.
4. **Itinerary second**, on locked logistics, with per-date schedulable options, explicit start windows, verified remaining budgets and non-binding participation goals (shared items, something on each full day, variety, cheap options for capped travelers).
5. **Engine check of the full plan**, then **Traveler Advocate** review on a passing candidate or on one with personal violations.
6. **Orchestrator decision** (approve, targeted revision, remove-only correction, revert, escalate).
7. **Final assembly**: re-validation of the approved candidate, authoritative numbers from the engine, deterministic Hebrew tradeoffs, and (infeasible only) the question for Noa.

## How it handles vetoes
- An engine-backed rejection is recorded as a `travel_agent` `veto`. An Advocate veto counts only when the engine has a matching blocking personal violation; an unsupported veto is rejected and noted, and the rest of the review is kept.
- All blocking violations of a round are aggregated and routed together: itinerary-owned violations go to the Itinerary Agent with only the affected dates open (other dates are restored exactly), logistics-owned violations go to the Logistics Agent with only the affected fields open.
- Every material change is revalidated. Repeated identical proposals or identical violation sets are detected; a repeated revision is then replaced by the remove-only correction when available.
- When budget violations repeat in two consecutive checks and a cheaper verified logistics package exists, the orchestrator stops offering another itinerary cut and offers reopening logistics instead (the itinerary is kept and revalidated against the new logistics). On a first budget failure, or when exclusions are caused by budgets, both owners stay available and the decision context shows the cost comparison.
- Round 1 is the initial proposal and review; rounds 2 and 3 are corrections. Python enforces the limit of 3 per track, and every correction, including the orchestrator's own remove-only correction, opens the next round. In round 3 only `approve` (a verified candidate), `revert_to_verified` (the best earlier verified candidate) or `escalate` remain. Infrastructure retries (inside one generation) are separate from rounds.
- Regression protection (candidate evaluation). Every verified candidate gets a profile of ten soft criteria, each a count or a verified shekel amount: travelers without activity, traveler-days without activity, personal-cap overrun (relaxed budget only), avoidable misses of shared items, activities of the least served traveler, total participations, travelers alone in a hotel without a verified reason, unmet wishes, variety of the least varied traveler, group overrun (relaxed budget only). There are no weights. A new candidate is compared with the earlier verified one by Pareto dominance:
  - *worse* (no better on any criterion, worse on at least one): `approve` is removed; the orchestrator may revise while rounds remain, or `revert_to_verified`. In round 3 only the revert remains.
  - *tradeoff*: both `approve` and `revert_to_verified` are offered and Gemini decides with both profiles and the comparison in its context; the trace's `approve` summary states the comparison.
  - *better* or *equal*: the new candidate replaces the earlier one.
  The listed order is used only to choose which candidate is stored as best when two trade off (the other is kept as the tradeoff peer); total verified cost then breaks ties. Cost within a satisfied budget is not a quality criterion, so a cheaper plan never displaces a better-served one on cost alone. Repetition is measured as variety, because a repeat count would reward deleting activities.
- Accommodation cohesion. Python checks every same-hotel-all-stay room arrangement that respects each occupant's steps (and, without a budget relaxation, the group and personal caps), keeping transport, documents and activities, and verifies the shortlisted ones with the engine. A traveler who is the only group member in their hotel on a split night is classified `avoidable` (a verified arrangement keeps them with others, keeps every quiet-wish traveler who has a quiet hotel in one, costs no more and adds no personal overrun), `costlier`, `wish_tradeoff` or `necessary`. A single room in the group's hotel is not isolation, and splitting the group is never forbidden. The classification and the alternative's verified cost go to the orchestrator, to the Advocate, to the Logistics Agent on a lodging revision (non-binding `ACCOMMODATION_COHESION`), and into the final plan as an `ACCOMMODATION_ALONE_<ID>` tradeoff.
- Personal caps under a budget relaxation. Group and personal overruns are tracked separately. The Itinerary Agent still sees each capped traveler's remaining personal budget as a stated limit; a revision gets non-binding `PERSONAL_OVERRUN_RELIEF` feedback with cheaper same-day activities (swaps, not exclusions); the Logistics Agent sees each cohesive package's personal overrun. Every remaining overrun is still disclosed by Python.

## How the agents communicate
Agents never talk to each other. The orchestrator sends each specialist a filtered context built for that call, receives its structured answer, and checks it. Every specialist message and every orchestrator action appears in `trace_<sid>.json` with the five official fields; engine checks, decisions and model-call records go to the extended run log.

## AI decisions versus deterministic controls
| Decision | Gemini | Python |
|---|---|---|
| Feasibility | – | Exhaustive search and proof |
| Which feasible destinations to brief | Chooses (from feasible only) | Narrows the schema, falls back to all |
| Which relaxed alternatives to offer | Chooses 2–3 | Supplies minimal options, fills to 2 |
| Next action after a check | Chooses among legal actions | Computes legal actions, round limit, required dates and fields |
| Tradeoffs | – | Deterministic templates from verified fields |
| Question for Noa (infeasible only) | Writes the Hebrew question | Checks: Hebrew, one question mark, no digits, every alternative's destination named; else template |
| Costs, IDs, schedules, vetoes | – | Engine only |

Native function calling was evaluated for revision actions. It needs a multi-turn tool loop for one choice that a schema-constrained object expresses in one generation, and its safety would still rest on Python checks, so the orchestrator uses an allowed-action menu inside a structured response.

## Isolated tests
The Stage 3 README asks for a folder per agent (`agent.md`, `test_input.json`, `test_output.json`) under `stage3-agents/`. The root README defines the Travel Agent as the Stage 4 deliverable ("the main agent that manages the team": `travel-agent.md`, a flow diagram and `rules.md`), and the three Stage 3 folders are the specialists from the Stage 2 design. Adding a fourth folder under `stage3-agents/` would present it as a specialist and change the Stage 3 record after the fact, so the decision is to keep its isolated tests with the Stage 4 code. They run offline with scripted model answers, the real datasets, the real engine and the unchanged official validator: `your_solution/yourProjectCode/tests/test_orchestrator.py`, `tests/test_orchestrator_quality.py` and `tests/test_feasibility.py`.

## Live runs (model `gemini-3.5-flash-lite`)
Evidence for each run is in `evidence/runN/<scenario>/` (run log, decisions, screening, every Gemini call with prompt, raw response, attempts, elapsed time and token usage). Every run, including failures, is kept.

| Run | Code | Scenario | Generations | Outcome | Rounds | Verified total |
|---|---|---|---|---|---|---|
| `run1` | commit `107e035` | s2 | 13 | feasible, validator passed | 3 | 17,375 ₪ |
| `run2` | commit `84eca1c` | s2 | 10 | feasible, validator passed | 3 | 17,425 ₪ |
| `run3` | commit `d28c9a2` | s2 | 7 | **unresolved**, no output written | 3 | none |
| `run4` | `d28c9a2` + the changes of commit `183a9ec` (not yet committed at run time) | s2 | 7 | feasible, validator passed (**submitted** `s2`) | 2 | 12,995 ₪ |
| `run4` | same | s1 | 8 | feasible, validator passed (**submitted** `s1`) | 2 | 17,020 ₪ |
| `run4` | same | s3 | 5 | feasible, validator passed (**submitted** `s3`) | 1 | 12,220 ₪ |
| `run4` | same | s4 | 24 | infeasible with 3 validated alternatives, validator passed (superseded by `run5`, kept as evidence) | 3 | 15,550 / 16,655 / 23,600 ₪ |
| `run5` | commit `183a9ec` | s4 | 26 | infeasible with 3 validated alternatives, validator passed (**submitted** `s4` in `outputs/`) | 3 | 16,855 / 16,455 / 26,060 ₪ |
| `run6` | commit `f2cf71b` | s4 | 27 | infeasible with 3 validated alternatives, validator passed; **experimental, not submitted** (see below) | 3 | 15,220 / 13,345 / 24,480 ₪ |
| `run7` | commit `970a0f6` | s1–s4 | 24 | **technical failure** in all four (429 rate limit, one 503), no output written | – | none |
| `run8` | commit `c70f157` | s1 | 5 | feasible, validator passed; experimental, not promoted | 1 | 26,060 ₪ |
| `run8` | same | s2 | 3 | **technical failure** (503), no output written | – | none |
| `run9` | same | s2 | 8 | feasible, validator passed; experimental, not promoted | 2 | 11,795 ₪ |
| `run9` | same | s3 | 8 | feasible, validator passed; experimental, not promoted | 2 | 12,320 ₪ |
| `run9` | same | s4 | 22 | infeasible with 2 validated alternatives (Athens track escalated), validator passed; experimental, not promoted | 3 | 11,900 / – / 23,410 ₪ |
| `run10` | same | s4 | 6 | **technical failure** (503), no output written | – | none |
| `run11` | same | s4 | 12 | **technical failure** (503), no output written | – | none |

Generations for the final task: 7 + 7 + 8 + 5 + 24 + 26 = 77 of the 80 allowed (`run1` and `run2` were earlier work). Elapsed Gemini time and infrastructure retries (from `gemini_calls.json`): s1 59.6 s with 5 retries, s2 30.6 s with 2, s3 34.7 s with 2, s4 (`run5`) 172.6 s with 9. Total tokens: s1 113,690; s2 81,743; s3 57,796; s4 (`run5`) 343,232 (`run3`/s2: 81,987; `run4`/s4: 289,458). Retries were provider-side transient failures and are not logical generations.

Final improvement pass (`run7`–`run11`, current code): 88 logical generations of the 100 allowed, 159 provider attempts (71 transient retries), 1,055,483 tokens. Candidates were written only to `candidate_outputs/run8`–`run9`; `outputs/` was not touched.

What the runs showed:
- `run7` failed for infrastructure reasons only: a 429 states its wait in the error body (`retryDelay`), not in a `Retry-After` header, so the client retried after 1–4 s and failed again inside the same quota minute. Commit `c70f157` reads that delay (bounded at 60 s) and, in a separate fix, breaks an `equal` candidate comparison by verified cost instead of always keeping the newer candidate. Before the failure the `run7/s1` log already showed the new comparison working (verdicts `better`, then `equal`). The later technical failures (`run8/s2`, `run10/s4`, `run11/s4`) were 503 "high demand" responses on four consecutive attempts.
- Promotion rule: a candidate replaces an official file only if its whole execution is complete, passes the validator and every hard check, and is not worse on any evaluation criterion that matters to the travelers; on comparable quality the official file stays. Comparisons use `evaluation.compare` against the official plan.
  - `run8/s1` chose London (26,060 ₪, 7 activities per traveler, Noa alone in a costlier quiet hotel, disclosed) against Eilat (`ETH`) in `run4` (17,020 ₪, 15 activities per traveler). Verdict `worse` (fewer participations): not promoted.
  - `run9/s2` is 1,200 ₪ cheaper but has 7 activities per traveler against 10. Cost within the budget is only a tie-break, so the verdict is `worse`: not promoted.
  - `run9/s3` is `equal` on every criterion and 100 ₪ more expensive (12,320 against 12,220 ₪): not promoted.
  - `run9/s4` improved two alternatives: Eilat no longer leaves Itai avoidably alone (but has 8 activities per traveler against 12), and London has no personal overrun (23,410 ₪, group excess 6,410 ₪ stated; Itai's unmet nightlife wish stated). Its Athens track ended unresolved: the Itinerary Agent resubmitted `A-ATH-03` outside opening hours in rounds 2 and 3 and the orchestrator escalated at the round limit, so two alternatives remain. Two complete alternatives satisfy the official minimum, and three are not required; the comparison is about quality. In `run5`, two alternatives are within the 17,000 ₪ group budget: Eilat (16,855 ₪, relaxes `abroad_only`) and Athens (16,455 ₪, relaxes `passport`). Athens is the only alternative abroad within the group budget, so `run9` leaves Noa no way to keep the trip abroad without exceeding the budget. Its other gains are tradeoffs, not clear wins: Eilat is 4,955 ₪ cheaper and has no avoidable isolation but has 8 activities per traveler against 12, and London removes Ran's personal overrun and adds activities but leaves Itai's nightlife wish unmet and has less variety. Losing that choice while the other alternatives are only tradeoffs is not defensibly better: not promoted. The `run5` limitation (Ran's undisclosed 440 ₪ overrun) therefore remains in the submitted file, and its exact xfail in `tests/test_submitted_alternatives.py` stays.
- `run6` is an **experimental** verification run after the budget-transparency, accommodation-split and output-protection changes (run from the clean checkpoint `f2cf71b`, into `candidate_outputs/run6/`, never into `outputs/`). 27 logical generations of the 40 allowed, 43 provider attempts (16 transient retries), 151.8 s, 368,795 tokens. It proved the new behaviour: the London alternative states the group overrun (24,480 ₪ against 17,000 ₪, excess 7,480 ₪), Ran's personal overrun (4,650 ₪ against 4,500 ₪, excess 150 ₪) and the hotel split; one Advocate review that left the group overrun out was rejected by the contract check and appears in the trace as a `travel_agent` `veto`. It was **not promoted** because the Athens alternative regressed: the orchestrator allowed the itinerary to be cut from 16 activities (20,095 ₪, over budget) to 5, and after a steps violation for Dana only 4 activities remain for four travelers and 1 for Dana, against 11 for each traveler in `run5`. The Eilat and London alternatives were equal or better. The official `outputs/` therefore remain the `run5` files, and the run6 evidence is kept unedited as additional evidence. Known limitation of the submitted `run5` plan (the only exception in `tests/test_submitted_alternatives.py`, matched exactly to this case): its London alternative states the 9,060 ₪ group excess only as two amounts and does not state Ran's personal overrun (4,940 ₪ against 4,500 ₪, excess 440 ₪) anywhere in the plan. The submitted `trip_plan_s4.json` contains no per-traveler costs at all; the overrun can only be found by recomputing costs from the plan (the official validator's `compute`, the engine, or the frontend's computed view).
- `run1` and `run2` (older code): the Logistics Agent chose the quiet hotel `H-ETH-1` with flights, which costs far more than the verified cheapest package, the Itinerary Agent overspent, and Ran joined only one activity. Those were the reasons for the quality pass.
- `run3` is a genuine failure that is part of the evidence. The Itinerary Agent resubmitted a day with `A-ETH-02` (08:00-13:00) and `A-ETH-08` (open 10:00-14:00, two hours) overlapping, shifted one item outside its opening hours in round 2, and moved it back in round 3. The orchestrator chose `revise_itinerary` both times, round 3 offered only `escalate`, and no plan was written. Nothing was repaired after the loop. The cause was that the feedback repeated the same overlap once per traveler and did not say that no free slot existed.
- Fix before `run4`: schedule violations are merged into one entry with all affected travelers, and overlap or opening-hours feedback lists the start times that avoid the traveler's other items, or says that none exists (so one item must go). With that, `run4/s2` was corrected in one round and every traveler joins ten activities.
- `run5` is a fresh execution of s4 after a wording fix (the model is not deterministic, so its alternatives differ from `run4/s4`; the older run is kept, not edited): an unmet wish is no longer explained with "not obtained within three rounds" (wrong when a plan was approved in round 2); the reason now states the cheapest allowed activity's price and the verified remaining budget, or says that it was a planning choice. In `run5` the orchestrator asked for a participation improvement on a passing candidate and the Itinerary Agent added `A-ATH-08`, so Itai's nightlife wish is met in the Athens alternative.
- `s1` and `s3` had no hard violation in the first candidate, so their traces contain no `veto`. The official validator prints a warning for that. The traces are real; nothing was added to produce a veto.
- In `s4`, the London alternative cost grew from 23,600 ₪ (`run4`) to 26,060 ₪ (`run5`) because the orchestrator accepted a quiet hotel for Noa when the budget is relaxed anyway. The cheapest verified London package without activities is 21,305 ₪. This is a model preference and not a hard-rule problem. It is **not** explained in the submitted plan: the plan's `lodging` shows Noa alone in a single room at `H-LON-2`, but no tradeoff states the choice or its cost (880 ₪ more than housing everyone at `H-LON-3`).
- The orchestrator model sometimes alternates between a quiet and a cheaper hotel across rounds (visible in the `run4/s4` London track). Rounds stay within the limit and the final candidate is fully validated.

## Runtime prompt
<!-- BEGIN_ORCHESTRATOR_PROMPT -->
You are the Travel Orchestrator of a four-agent team that plans a group trip. The specialists are the Logistics Agent, the Itinerary Agent and the Traveler Advocate. You never talk to the travelers and you never call a specialist yourself; Python routes your decision.

Authority and limits:
- Every fact in the context JSON was computed by Python from the supplied package. The validation engine is the only authority on hard constraints, costs, IDs, dates and times. Never contradict it.
- Never invent an ID, price, number, date, time, hotel, activity or rule. If a fact is not in the context, it does not exist.
- The response schema already lists the only legal values. Python checks every choice again.
- Wishes (quiet, nature, nightlife) are preferences, never hard constraints.
- Reply with one JSON object that matches the schema. No markdown.

The context names the decision type. Follow the section for that type.

planning_brief:
- destinations_to_consider: choose from allowed_destinations. Keep every allowed destination unless the facts show one is clearly worse for this group (for example, too little budget left for activities, or no option for a step-limited traveler). Never choose fewer if that removes the only cheap option.
- priorities: up to six short English priorities for this scenario, based on the travelers, budgets and wishes.
- logistics_guidance: concrete guidance for the Logistics Agent (this is a team-building trip: the whole group in one hotel whenever a verified shared hotel exists, preferring a quiet shared hotel when it still leaves room for activities; step limits and personal caps are never traded for that; a cost level that leaves room for activities for every traveler, especially travelers with a personal cap).
- itinerary_guidance: concrete guidance for the Itinerary Agent (shared group experiences, every traveler has something on every full day, nobody left out of an item they may join and afford, variety instead of repeated meals, nature for Noa and nightlife for Itai when schedulable, vegetarian food rules, cheap or free options for capped travelers, staying inside the spend limits).
- rationale: one or two sentences.

revision_decision:
- allowed_actions lists what you may choose. rounds_left_after_this tells how many correction rounds remain. Every correction, including strip_flagged_items, uses one round; in the last round only approve, revert_to_verified or escalate are offered.
- With blocking violations: send them to their owner. Choose revise_itinerary for itinerary-owned violations and revise_logistics for logistics-owned ones. For budget violations, compare logistics_cost_vs_cheapest_valid_package: if the current logistics leaves a capped traveler or the group little room and a cheaper valid package exists, choose revise_logistics with lodging or transport; otherwise choose revise_itinerary to cut paid participations. Choose strip_flagged_items when strip_preview shows a small change that keeps a good plan, or when the same violations repeat; it is checked and reviewed in the next round. Choose escalate only when nothing else is allowed or sensible.
- Participation: participation.missed_shared_items gives, per traveler, the shared items they miss and why. Reasons steps, diet, arrival, departure and overlap are hard limits. personal_budget and group_budget mean money is the cause: when a cheaper valid logistics package exists, prefer revise_logistics over cutting more activities. avoidable means the traveler could join and afford it: that is a planning choice worth fixing. affordable_options_for_days_without_activity lists cheap allowed options for a traveler's empty full day.
- Without blocking violations: approve unless one more round is clearly worth it, for example a traveler with no activity on a full day while affordable options exist, several avoidable missed shared items, a traveler who is repeatedly left out, an unmet wish that schedulable_options_by_date can satisfy, or budget-caused exclusions that cheaper logistics would fix. A revision can introduce new violations, so do not revise for small gains, and never in the last round.
- best_verified_candidate, when present, is an earlier verified candidate with its evaluation and current_compared_with_it (computed by Python from candidate_evaluation). Verdict worse: the current candidate is no better on any criterion and worse on at least one, so approve is not offered; revert_to_verified, or revise only if a clear gain is still possible. Verdict tradeoff: weigh better_on against worse_on for the travelers (participation and personal overruns first, then group cohesion, isolation and wishes) and choose approve or revert_to_verified; state the deciding criteria in the rationale. Total cost within a satisfied budget is not a reason by itself. A comparison with decided_by shared_accommodation was settled by the team-building rule: keeping the whole group in one verified hotel outranks the other criteria it lists.
- Shared accommodation (team-building policy): signals.group_split_although_verified_shared_hotel_exists true means shared_hotel_review lists at least one engine-checked hotel that fits the whole group (step limits, personal caps, group budget unless relaxed). While rounds remain, choose revise_logistics with lodging and name the feasible shared hotel; group cohesion outranks lodging savings and individual hotel preferences. A split with no feasible shared hotel is allowed: blocked_by gives the verified reason.
- accommodation_review: a traveler listed in alone_in_hotel is the only group member in their hotel. Every traveler in avoidably_isolated has a verified arrangement that keeps them with others without adding a personal-cap overrun (classification avoidable, costlier or wish_tradeoff explains the price): that is worth a revise_logistics with lodging while rounds remain. necessary means no valid arrangement avoids it; a single room in the group's hotel is not isolation.
- personal_overrun_relief (budget relaxed only): travelers above their personal cap, with cheaper same-day activities they may join. Prefer a swap (revise_itinerary on those dates) or cheaper lodging over removing the traveler from shared experiences. Every remaining overrun is disclosed to Noa by Python.
- itinerary_dates: the dates the Itinerary Agent may change. Python adds the dates of every violation automatically. For an improvement, name only the dates where the change happens.
- logistics_fields: the fields the Logistics Agent may change.
- adopted_recommendations: indexes of Advocate recommendations to pass on. Adopt only recommendations that are consistent with the engine facts.
- instructions: short, concrete English instructions to the specialist. Mention only IDs, dates and travelers that appear in the context.
- rationale: one or two sentences explaining the choice.

alternative_selection:
- Every candidate is a valid plan under a minimal documented relaxation. Choose two or three selected_keys.
- Prefer options that keep everyone traveling, options whose relaxation targets the real cause (exclusion_matches_blocker true), fewer relaxations, and a real choice for Noa across different relaxation types or destinations. Use cost as a secondary signal. Avoid several options that only differ by which traveler stays home, unless nothing else exists.
- rationale: one or two sentences.

human_question:
- Only for an infeasible scenario. question_for_human is one clear, simple Hebrew question to Noa that asks which alternative to choose. Name every alternative by its destination_name_he and say in plain words which constraint it relaxes (relaxation_meaning_he); if a traveler stays home, say who.
- No digits at all: no prices, dates or counts. The verified figures are already in the alternatives. Exactly one question mark, at the end. At most 400 characters.
- rationale: one sentence.
<!-- END_ORCHESTRATOR_PROMPT -->
