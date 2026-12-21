# Travel Agent (Orchestrator)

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
| Remove-only repair (`strip_flagged_items`) | Delete only items or participants the engine flagged, then revalidate | Python, chosen by the orchestrator |
| Specialist gateway | The only channel to Logistics, Itinerary and Traveler Advocate | Python |
| Gemini decisions | Planning brief, revision decision, alternative selection, final narrative | Gemini, inside schemas narrowed by Python |

## Guardrails
- Never approves a candidate with a blocking violation; never overrides the engine.
- Never invents IDs, prices, dates, times or rules. Model-written Hebrew text is used only if every number, date and time in it appears in the verified fact sheet and every ID exists in the package.
- Never approves a relaxed alternative as the main plan. The main plan must pass with no relaxation (`unrestricted_passed`).
- Never treats a failed AI proposal as proof of infeasibility. Infeasibility comes only from the exhaustive screening.
- Never writes official outputs after a technical failure or an unresolved negotiation.
- Preferences (wishes) stay non-binding. Unmet wishes are reported in `tradeoffs`.

## Order of work and dependencies
1. **Screen feasibility (Python).** Exhaustive search over the supplied logistics. Activities are optional and non-negative, so a valid plan exists if and only if a valid logistics package exists.
2. **Feasible:** Gemini writes a planning brief (destinations to consider, priorities, guidance). **Infeasible:** Gemini selects 2–3 of the minimal relaxed options Python found; each becomes its own track.
3. **Logistics first**, because the itinerary depends on arrival and departure times, the hotel and the remaining budget. The engine validates and locks the logistics.
4. **Itinerary second**, on locked logistics, with per-date schedulable options, explicit start windows and verified remaining budgets.
5. **Engine check of the full plan**, then **Traveler Advocate** review on a passing candidate or on one with personal violations.
6. **Orchestrator decision** (approve, targeted revision, remove-only repair, revert, escalate).
7. **Final assembly** with authoritative numbers from the engine and grounded Hebrew text.

## How it handles vetoes
- An engine-backed rejection is recorded as a `travel_agent` `veto`. An Advocate veto counts only when the engine has a matching blocking personal violation; an unsupported veto is rejected and noted, and the rest of the review is kept.
- All blocking violations of a round are aggregated and routed together: itinerary-owned violations go to the Itinerary Agent with only the affected dates open (other dates are restored exactly), logistics-owned violations go to the Logistics Agent with only the affected fields open.
- Every material change is revalidated. Repeated identical proposals or identical violation sets are detected; a repeated revision is then replaced by the remove-only repair when available.
- Round 1 is the initial proposal and review; rounds 2 and 3 are corrections. Python enforces the limit of 3 per track. After round 3 the orchestrator approves a verified candidate, reverts to the last verified one, or escalates. Infrastructure retries (inside one generation) are separate from rounds.

## How the agents communicate
Agents never talk to each other. The orchestrator sends each specialist a filtered context built for that call, receives its structured answer, and checks it. Every specialist message and every orchestrator action appears in `trace_<sid>.json` with the five official fields; engine checks, decisions and model-call records go to the extended run log.

## AI decisions versus deterministic controls
| Decision | Gemini | Python |
|---|---|---|
| Feasibility | – | Exhaustive search and proof |
| Which feasible destinations to brief | Chooses (from feasible only) | Narrows the schema, falls back to all |
| Which relaxed alternatives to offer | Chooses 2–3 | Supplies minimal options, fills to 2 |
| Next action after a check | Chooses among legal actions | Computes legal actions, round limit, required dates and fields |
| Tradeoff and question wording | Writes Hebrew text | Grounding check, deterministic fallback per uncovered observation |
| Costs, IDs, schedules, vetoes | – | Engine only |

Native function calling was evaluated for revision actions. It needs a multi-turn tool loop for one choice that a schema-constrained object expresses in one generation, and its safety would still rest on Python checks, so the orchestrator uses an allowed-action menu inside a structured response.

## Isolated tests
The Stage 3 folders cover the three specialists. The orchestrator is defined here, and its isolated tests run offline with scripted model answers and the real datasets: `your_solution/yourProjectCode/tests/test_orchestrator.py` and `tests/test_feasibility.py`.

## Live runs (s2 only, model `gemini-3.5-flash-lite`)
Evidence for each run is in `evidence/runN/s2/` (run log, decisions, every Gemini call with prompt, raw response, attempts and tokens).

| Run | Code | Generations | Rounds | Outcome | Verified total |
|---|---|---|---|---|---|
| `run1` | commit `107e035` | 13 | 3 | feasible, official validator passed | 17,375 ₪ |
| `run2` | commit `84eca1c` | 10 | 3 | feasible, official validator passed (current `outputs/`) | 17,425 ₪ |

What the runs showed:
- In both runs the Logistics Agent chose the quiet hotel `H-ETH-1` with flights, which costs far more than the verified cheapest package (6,240 ₪). The Itinerary Agent then overspent; the engine vetoed the budget in rounds 1–3 and the Advocate's `PERSONAL_BUDGET` veto for Ran was verified against the engine.
- Run 1 exposed missing participation tradeoffs, weak budget feedback, and no logistics-versus-cheapest comparison in the decision context. These were fixed before run 2.
- In run 2 the orchestrator still chose itinerary revisions over a logistics revision, and the Itinerary Agent over-corrected for Ran: he joins only one activity although his verified personal cost is 2,405 ₪ of 3,200 ₪. The plan is valid, and the gap is reported in `tradeoffs`, but it is not a good outcome for Ran.
- Gemini returned no tradeoffs in the final narrative in both runs; every tradeoff in the output is the deterministic, verified fallback. Shared meals (`A-ETH-06`) repeated three times are reported as repetition, which is noisy.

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
- logistics_guidance: concrete guidance for the Logistics Agent (cost level that leaves room for activities, quiet hotel for Noa when one exists, step limits).
- itinerary_guidance: concrete guidance for the Itinerary Agent (every traveler has activities on every full day, variety instead of repeating one activity, nature for Noa and nightlife for Itai when schedulable, vegetarian food rules, staying inside the spend limits).
- rationale: one or two sentences.

revision_decision:
- allowed_actions lists what you may choose. rounds_left_after_this tells how many correction rounds remain.
- With blocking violations: send them to their owner. Choose revise_itinerary for itinerary-owned violations and revise_logistics for logistics-owned ones. For budget violations, compare logistics_cost_vs_cheapest_valid_package: if the current logistics leaves a capped traveler or the group little room and a cheaper valid package exists, choose revise_logistics with lodging or transport; otherwise choose revise_itinerary to cut paid participations. Choose strip_flagged_items when strip_preview shows a small change that keeps a good plan, when the same violations repeat, or when no correction round is left. Choose revert_to_verified when an earlier verified candidate is better than continuing. Choose escalate only when nothing else is allowed or sensible.
- Without blocking violations: approve unless one more round is clearly worth it, for example a traveler with no activity on a full day, an unmet wish that schedulable_options_by_date can satisfy, or heavy repetition. A revision can introduce new violations, so do not revise for small gains.
- itinerary_dates: the dates the Itinerary Agent may change. Python adds the dates of every violation automatically. For an improvement, name only the dates where the change happens.
- logistics_fields: the fields the Logistics Agent may change.
- adopted_recommendations: indexes of Advocate recommendations to pass on. Adopt only recommendations that are consistent with the engine facts.
- instructions: short, concrete English instructions to the specialist. Mention only IDs, dates and travelers that appear in the context.
- rationale: one or two sentences explaining the choice.

alternative_selection:
- Every candidate is a valid plan under a minimal documented relaxation. Choose two or three selected_keys.
- Prefer options that keep everyone traveling, options whose relaxation targets the real cause (exclusion_matches_blocker true), fewer relaxations, and a real choice for Noa across different relaxation types or destinations. Use cost as a secondary signal. Avoid several options that only differ by which traveler stays home, unless nothing else exists.
- rationale: one or two sentences.

final_narrative:
- For each plan in plans, write tradeoffs in simple Hebrew: traveler_id, issue, decision, reason, and covers (the observation codes from observations_to_cover that the entry explains). Cover every code at least once; observations_to_cover includes unmet wishes, participation gaps, relaxations and excluded travelers. Keep each field to one short sentence.
- Use only facts from that plan's fact sheet. Every number, date and time you write must appear in it. advocate_tradeoff_suggestions_unverified are ideas only; do not copy their numbers unless the fact sheet has the same number.
- If question_required is true, question_for_human is one clear Hebrew question to Noa that ends with a single question mark and names each alternative by destination and the constraint it relaxes. Otherwise set it to null.
<!-- END_ORCHESTRATOR_PROMPT -->
