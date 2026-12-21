# Stopping, Veto and Human Escalation Rules

All rules below are enforced in Python (`trip_quest/orchestrator/routing.py` and `graph.py`). Gemini chooses only among the actions these rules allow.

## Round limit
- Maximum **3 rounds per plan track**. Round 1 is the initial proposal and review; rounds 2 and 3 are corrections. A track is the main plan, or one relaxed alternative in an infeasible scenario.
- A round advances only when the orchestrator sends work back to a specialist (`revise`). The remove-only repair happens inside the current round, at most once per round.
- A malformed specialist answer (contract failure) is rejected with a `veto` and consumes the round like any other rejected proposal.
- Infrastructure retries inside one Gemini generation (up to 4 attempts) are not rounds. The whole run also has a hard limit on logical generations (default 25 per command).
- In round 3 no further revision is offered. The orchestrator approves a verified candidate, reverts to the last verified one, or escalates.

## Legal actions after each check
| State of the candidate | Allowed actions |
|---|---|
| Passed every hard check, no verified veto | `approve`; `revise_itinerary` or `revise_logistics` while rounds remain |
| Passed, but a full day or a traveler has no activity | `revise_itinerary` while rounds remain (forced); otherwise `approve` or `revert_to_verified` |
| Itinerary-owned violation | `revise_itinerary` (with every violating date opened), `strip_flagged_items` |
| Logistics-owned violation | `revise_logistics` (with every violating field opened) |
| Budget violation | `revise_itinerary`, `revise_logistics`, `strip_flagged_items` |
| The same proposal or the same violations came back | the repeated revision is removed; `strip_flagged_items` remains |
| An earlier candidate passed every check | `revert_to_verified` is added |
| Nothing else is legal | `escalate` |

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

## When no official output is written
- **Technical failure**: the API failed after its bounded retries, or the generation budget ran out.
- **Unresolved**: the main track (or enough alternatives) ended without an approved candidate after 3 rounds.
In both cases the run log and decisions are saved as evidence, but no `trip_plan` or `trace` is fabricated.

## What it does not do
- Does not compromise silently: every unmet wish, relaxation and excluded traveler appears in `tradeoffs`.
- Does not invent a solution, a number or an ID; model text that cites unverified numbers is replaced by deterministic text.
- Does not approve a relaxed alternative as the main plan.
- Does not let specialists talk to each other or see each other's raw output.
