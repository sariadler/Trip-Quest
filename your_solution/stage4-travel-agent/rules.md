# Stopping, Veto and Human Escalation Rules

All rules below are enforced in Python (`trip_quest/orchestrator/routing.py` and `graph.py`). Gemini chooses only among the actions these rules allow.

## Round limit
- Maximum **3 rounds per plan track**. Round 1 is the initial proposal and review; rounds 2 and 3 are corrections. A track is the main plan, or one relaxed alternative in an infeasible scenario.
- **Every material change opens a new round**: a specialist revision (`revise_itinerary`, `revise_logistics`) and also the orchestrator's own remove-only correction (`strip_flagged_items`). The corrected candidate is then fully revalidated by the engine and reviewed by the Traveler Advocate inside that new round. This is the conservative reading of "three correction rounds": no correction is free, and none happens outside the count.
- A malformed specialist answer (contract failure) is rejected with a `veto` and consumes the round like any other rejected proposal.
- Infrastructure retries inside one Gemini generation (up to 4 attempts) are not rounds. The whole run also has a hard limit on logical generations, shared by all scenarios of one command.
- In round 3 no further correction of any kind is offered. The orchestrator approves a verified candidate, reverts to the best earlier verified one, or escalates the track.
- Nothing is repaired after the loop. Final assembly re-validates the approved candidate and formats it; it never changes items, travelers, logistics or costs.

## Legal actions after each check
| State of the candidate | Allowed actions |
|---|---|
| Passed every hard check, no verified veto | `approve`; `revise_itinerary` or `revise_logistics` while rounds remain; `revert_to_verified` if an earlier verified candidate ranks higher on the quality key |
| Passed, but a full day or a traveler has no activity | `revise_itinerary` while rounds remain (forced); otherwise `approve`, or `revert_to_verified` if a different verified candidate exists |
| Itinerary-owned violation | `revise_itinerary` (with every violating date opened), `strip_flagged_items` — only while rounds remain |
| Logistics-owned violation | `revise_logistics` (with every violating field opened) — only while rounds remain |
| Budget violation | `revise_itinerary`, `revise_logistics`, `strip_flagged_items` — only while rounds remain |
| Budget violation in two consecutive checks, and a cheaper verified logistics package exists | `revise_itinerary` is removed: reopen logistics (`revise_logistics`) or strip |
| The same proposal or the same violations came back | the repeated revision is removed; `strip_flagged_items` remains |
| An earlier candidate passed every check | `revert_to_verified` is added |
| Nothing else is legal | `escalate` |

## Official basis and interpretation of the round limit

**What the official material says.** Only one sentence defines the limit: in `instructions_and_data/output-format/README.md` the trace field `round` is "the number of the correction round (up to 3)". The official validator (`validate.py`, `check_trace`) enforces exactly that and nothing more: every trace event must have `round <= 3`. The example trace uses round 1 for the first proposals and round 2 for the correction. The root README, the stage READMEs and the scenario files contain no other statement about rounds, and nothing about alternatives or repairs.

**What is not defined.** The documents do not say whether the limit applies to a whole scenario or to each plan, how the alternatives of an infeasible scenario are counted, or whether a deterministic repair counts. No stricter or looser rule is supported by the text, so none is added.

**Interpretation implemented (the conservative one for every case the text allows):**
1. `round` is a plan-track counter, and no event of any track has a round above 3. Round 1 is the first proposal and review, so a track has at most two corrections (rounds 2 and 3). This is the strictest reading of "up to 3" that matches the example trace.
2. A **track** is the main plan of a feasible scenario, or one alternative of an infeasible scenario. Each alternative is a different plan with its own relaxed constraint, proposed from scratch by the Logistics Agent, so its counter starts again at 1. In `trace_s4.json` this is visible as the round going from 3 back to 1 when the next alternative starts. The negotiation of one plan never exceeds three rounds. The alternatives are searched one after another and are separate from the (failed) attempt to satisfy the original constraints; that attempt is not a negotiation, because the exhaustive screening proved it impossible before any agent was called.
3. **Deterministic repairs count.** The remove-only correction (`strip_flagged_items`) opens a new round exactly like a specialist revision, is traced as a `revise` event with its traveler impact, and is fully revalidated and reviewed in that round. Nothing is changed after round 3, and final assembly never edits a plan.
4. At round 3 only `approve`, `revert_to_verified` (an earlier candidate that already passed every check, no change is made) or `escalate` remain.
5. Infrastructure retries of one Gemini call (at most 4 attempts) are not correction rounds; they never change a proposal.

**Evidence.**
- Tests: `tests/test_round_compliance.py` reads every recorded `run_log.json` and checks that no track passes round 3, that rounds never go backwards, and that corrections only open rounds 2 and 3. `tests/test_submitted_outputs.py` checks the same on the submitted traces. `tests/test_orchestrator.py` covers the round limit, the last round offering no correction and a repeated strip opening a new round.
- Recorded runs: all runs from `run3` on follow rule 3. `run1` and `run2` (first orchestrator version, commits `107e035` and `84eca1c`) applied the remove-only repair inside the same round as a revision, so one round shows two corrections; the round number still never exceeded 3, and neither run produced a submitted file. The round-counted corrections were introduced in commit `d28c9a2`.
- Submitted `trace_s4.json`: each of the three tracks has rounds that stay between 1 and 3.

**Risk, stated plainly.** A reviewer could read "maximum three correction rounds" as one budget for the whole `s4` negotiation. The documents do not say that, and a global budget would make it impossible to prepare the two complete alternatives that the official instructions require (each needs its own proposal and checks). If such a reading is ever required, the change is local (`MAX_ROUNDS` shared across tracks in `graph.py`), but it would be a stricter requirement than the text supports.

### Recorded example: proposal, veto, feedback, correction (`run4/s2`, previously submitted)
Quoted from `evidence/run4/s2/` (`trace_s2.json`, `decisions.json`, and the Itinerary prompt in `gemini_calls.json`):
1. Round 1, `itinerary` `propose`: 11 activities in 5 days. On 2027-03-12 everyone is booked for `A-ETH-02` (jeep tour, 08:00–13:00) and `A-ETH-08`, which overlap.
2. Round 1, `travel_agent` `veto`: the engine reports `ACTIVITY_OVERLAP` for all five travelers on that date. Python merges the five into one feedback entry, with `conflict_free_starts` stating that neither item has a free start while the other stays ("move the other item or drop one").
3. Round 2, `travel_agent` `revise`: Gemini chooses `revise_itinerary` from the legal actions `revise_itinerary` and `strip_flagged_items`, sends only 2027-03-12 back, and preserves the other four dates.
4. Round 2, `itinerary` `revise`: the day now has `A-ETH-02` and the vegetarian restaurant `A-ETH-06` (13:30–15:00) without the overlap; 10 activities per traveler in total. The engine finds no violation, the Advocate approves (one non-binding recommendation), and the orchestrator approves at a verified 12,995 ₪.

The model chose the action and rewrote the day; Python found the violation, limited the change to one date and verified the result.

## Quality comparison between verified candidates
Candidates are compared in `orchestrator/evaluation.py` on twelve soft criteria, in this order: travelers with no activity; traveler-days without activity on full days; personal-cap overrun (relaxed budget only); avoidable hotel split (the group is split although an engine-verified shared hotel exists); avoidable misses of shared items; activities of the least served traveler; total participations; hotels per night; travelers alone in a hotel although a verified arrangement avoids it; unmet wishes; variety of the least varied traveler; group overrun (relaxed budget only). The comparison is Pareto dominance without weights. One precedence rule applies: when two candidates differ on avoidable hotel split and neither is better on the first three criteria, keeping the group together decides (team-building policy). A dominated candidate cannot be approved; on a real tradeoff the orchestrator chooses; total cost only breaks ties. It is a soft comparison: it never blocks a valid plan, never adds a hard constraint and never changes feasibility. The best verified candidate is kept, not just the latest one. `orchestrator/quality.py` supplies the participation review (who misses which shared item and why).

### Promoting a new execution to `outputs/`
A live run is written to a candidate folder first. It replaces the submitted files only when the official validator passes and the independent checks pass (`tests/test_submitted_outputs.py` and `tests/test_submitted_alternatives.py`, run with `TRIPQUEST_OUTPUTS_DIR` pointing at the candidate), and `evaluation.compare` against the current file is not `worse` (for an infeasible scenario: no alternative has fewer activities per traveler, more empty full days or a weaker declared relaxation). Because of the shared-accommodation precedence above, a feasible candidate that keeps the group together can be `better` with fewer activities; promoting it is then a stated judgement on pacing, variety and cost, not an automatic step. `run13/s1` was promoted on that basis (one hotel for all five, 15,700 against 17,020 ₪, 4–7 scheduled hours per full day against up to 11.5); `run15/s2` was not (fewer activities, 3 distinct activities against 6, higher cost, no veto in the conflict scenario). `run6` passed every check but regressed the Athens alternative (4 activities per traveler and 1 for Dana, against 11), so it was kept as evidence and not promoted. The same rule kept the submitted files after `run8`–`run9`: every completed candidate was compared with `evaluation.compare`, and none was better without a regression (s1 and s2 had fewer activities, s3 was equal at a higher cost, and s4 lost its Athens alternative, the only one abroad within the group budget; details in `travel-agent.md`, "Live runs"). After `run18`, `run18/s3` was promoted on the same judgement basis as `run13/s1` (one hotel instead of a split, 7 activities per traveler with no repetition against 8, 25,180 ₪ within the 30,000 ₪ budget, Noa's quiet wish unmet and stated). `run18/s4` was promoted although it does **not** meet the activity criterion above (Eilat 8 per traveler against 12, Athens 8 against 11, Dana 4): the user explicitly approved weighing its complete overrun disclosure and one shared hotel in every alternative above activity volume. Both promotions are byte-for-byte copies of the recorded run (`EVALUATION.md`, "Final selection and rationale"). After the human review, `run19/s2` was promoted on the same judgement basis: one shared hotel, the Shabbat product window, every official and independent check passed, and the jeep catalog note treated as non-binding text. That promotion is also a byte-for-byte copy.

## Revision feedback
A veto sends the specialist exact feedback from the engine. Schedule violations (ACTIVITY_OVERLAP, ACTIVITY_HOURS, closed day, duration) that the engine reports once per traveler are merged into one entry listing all affected travelers. Overlap and opening-hours entries also list conflict_free_starts: the start times (30-minute grid inside the legal window) that avoid the travelers' other items, or a note that none exists and one item must move or go. These are computed by Python from the data and the current itinerary.

## Vetoes
- The engine is the authority. An engine-backed rejection is a `travel_agent` `veto` in the trace.
- An Advocate veto is accepted only if the engine reports a matching blocking personal violation (same code, same traveler). An unsupported veto is rejected; the review's other content is kept. Recommendations are never binding.
- A verified hard violation is never overridden.

## When the plan is ready (`feasible`)
- The exhaustive screening found at least one destination with a valid package, and
- the main track has an approved candidate that passes every hard check with no relaxation (`unrestricted_passed`), and
- the final re-validation of that candidate passes.

## When to stop and ask Noa (`infeasible`)
- Only when the exhaustive screening proves that no destination admits a valid package. A failed AI proposal is never treated as infeasibility.
- The orchestrator then selects 2–3 minimal relaxed options (each relaxes only what is necessary), negotiates each one as its own track, and validates each with its own relaxation only. If a track fails, the next minimal option replaces it.
- The output contains `violated_constraints` (Hebrew, from the screening evidence), at least two complete alternatives with `relaxes`, and one Hebrew `question_for_human`. The trace ends with `escalate`. The orchestrator then stops and waits for Noa.

## Why the feasibility screening is complete
The screening decides feasibility from logistics alone, and every assumption was checked against the README, `rules.json`, the datasets and the official validator:
- **Activities are optional.** Neither the README nor the validator requires an activity on any day, and every activity price is non-negative, so adding activities can only increase cost. A valid plan exists if and only if a valid logistics package exists.
- **Transport.** Each traveler needs exactly one outbound and one return ticket on the trip dates. The data has no seat limits, and a ticket's cost does not depend on other travelers, so the cheapest operating ticket per direction is the cheapest choice for everyone. All operating tickets are still examined for the non-budget checks.
- **Rooms.** `rules.json` defines only `single` (1 person) and `double` (2 people). Hotels have no room-count limit in the data. The search enumerates every partition of the group into rooms of one or two, every accessible hotel per room, and a separate choice per night (the validator allows changing hotels). A single person in a double room is also examined.
- **Personal budgets.** Lodging is split equally between occupants (the validator divides the room price by the number of occupants). Local transport is charged per traveler per trip day (nights + 1), and document fees per traveler. The search keeps the Pareto front over the group cost and every capped traveler's cost, so no package that is better for any capped traveler is discarded.
- **Relaxations.** For an infeasible scenario, every combination of the four documented relaxations is searched, only minimal sets are kept, and for `everyone_travels` only the largest working groups. Each relaxed option has a witness package that the engine validated with that relaxation only.

- **Cross-check with the official validator.** 	ests/test_feasibility_official.py builds random logistics packages (1,500 per destination per scenario) and judges them with the unchanged official compute: every witness and relaxed witness passes it, no random package is cheaper than the claimed minimum, and none passes where the screening says a destination is blocked. This is a sampling check of the proof above, not a replacement for it.

## When no official output is written
- **Technical failure**: the API failed after its bounded retries, or the generation budget ran out.
- **Unresolved**: the main track (or enough alternatives) ended without an approved candidate after 3 rounds.
In both cases the run log and decisions are saved as evidence, but no `trip_plan` or `trace` is fabricated.

## What it does not do
- Does not compromise silently: unmet wishes, relaxations, excluded travelers, missed shared items and full days without activity appear in `tradeoffs`, with the reason taken from data fields. Ordinary repeated meals are not reported.
- Does not invent a solution, a number or an ID. Tradeoffs are deterministic templates; the question for Noa is the only model-written output text and may not contain digits.
- Does not approve a relaxed alternative as the main plan.
- Does not let specialists talk to each other or see each other's raw output.
