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

## Quality comparison between verified candidates
Lower is better, compared in this order (`orchestrator/quality.py`): travelers with no activity; traveler-days without activity on full days; avoidable misses of shared items (the traveler was allowed, the time fits, and they could afford it); then more activities for the least served traveler; more distinct activities; more shared items. It is a soft comparison: it never blocks a valid plan and never adds a hard constraint. The best verified candidate is kept by this key, not just the latest one.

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
