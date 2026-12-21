# Team design: roles

This Stage 2 design uses four AI agents and one deterministic Python component. The Python component is not an agent and does not count toward the five-agent limit.

Stage 1 evidence used here is the original baseline for `s2` and `s3`. Those runs produced unsupported infeasibility conclusions and hard-constraint failures. This design does **not** claim that `s2` or `s3` has a proven feasible solution.

The agreed architecture is unchanged. The operating rules below are design choices based on the observed baseline failures. They are expected to reduce those risks; they are not proof that another architecture would fail.

## Roles table

| Name | Role (one sentence) | Input | Output | Tools or data | Guardrails | May veto? On what | Why it exists (which Stage 1 failure it addresses) |
|---|---|---|---|---|---|---|---|
| Travel Orchestrator | Coordinates the team, owns shared state, and decides whether the trip is feasible or must be escalated to Noa. | Scenario JSON; specialist proposals; Validation Engine reports; Advocate reviews; current round. | Routed tasks; revision requests; final `trip_plan`; execution trace; human-escalation package when required. | Scenario; filtered package facts supplied by the engine; official output-format rules. No direct specialist-to-specialist channel. | Does not invent IDs, prices, or rules. Does not declare `feasible` while a verified hard violation remains. Does not treat a failed search as proven infeasibility. Does not exceed three correction rounds. | No personal veto. It may reject a proposal that the engine has already marked invalid, and it may escalate. | Failure 1: the single agent mixed passport rules and declared both scenarios infeasible. The orchestrator must keep destination checks separate and must not accept an unsupported `infeasible` claim. |
| Logistics Agent | Evaluates eligible destinations and proposes grounded transport, lodging, rooms, and required documents. | Eligible destinations from the engine; traveler constraints; group and personal budgets; destination transport, hotels, and document rules. | Structured logistics proposal: destination, tickets, hotel, rooms, documents, and comparison notes. | Filtered `transport.json`, `hotels.json`, and destination rules. Engine cost and eligibility facts passed by the orchestrator. | Uses only real package IDs. Does not build the daily itinerary. Does not compute the official `budget.total`. Does not relax a hard constraint unless the orchestrator asked for a named relaxation. | No. It proposes and revises. It does not veto other agents. | Failure 1 and Failure 5: destination and passport reasoning were mixed, and transport or lodging costs were miscounted. Logistics owns the grounded destination package; Python later prices it. |
| Itinerary Agent | Builds the five-day activity and meal plan inside the locked logistics windows and remaining budget. | Locked destination, tickets, hotel, arrival and leave windows, remaining budget, destination activities, dietary and `max_steps` limits, and wishes. | Structured five-day itinerary with `activity_id`, times, and `traveler_ids`. | Filtered destination activities and the locked logistics context. Opening hours, weekdays, and duration come from the supplied data. | Does not change destination, tickets, hotel, or rooms. Does not invent activities. Does not schedule a closed day, an illegal hour, or a return-day item after the computed leave time. Does not treat wishes as hard constraints. | No. It proposes and revises. | Failures 2, 3, and 4: Saturday closure, return-day hours, and Dana's activity steps were missed. A dedicated itinerary pass, followed by deterministic checks, targets those failures. |
| Traveler Advocate Agent | Reviews meaningful participation for each traveler and separates verified personal hard violations from non-binding preference concerns. | Candidate plan; traveler profiles; wishes; Validation Engine report. | Per-traveler participation review; grounded improvement or compromise recommendations; recommended `tradeoffs`; optional binding veto for a verified personal hard-constraint violation. | Candidate plan, traveler constraints and wishes, and engine evidence. It does not receive a license to rebuild the trip. | Never turns a wish into a hard constraint. Soft preference concerns stay non-binding. Never vetoes an unverified suspicion. Never edits logistics or itinerary fields. Uses no scoring system. Justifies every recommendation with supplied evidence. | Yes. Only a verified personal hard-constraint violation: that traveler's passport, documents, `max_steps`, dietary rule, or personal budget. Soft preferences and participation concerns cannot be vetoed. | Failure 6: unmet wishes were left out of `tradeoffs`. Failures 4 and 5 also show that one traveler can be excluded or overcharged even when the rest of the group plan looks complete. The Advocate reviews participation after a candidate exists. |

## Why this team and not a smaller one?

The single-agent baseline produced valid JSON and real IDs, then missed destination rules, calendars, costs, and some preference records in one pass. Splitting those jobs is a trade-off: more coordination cost, in exchange for a clearer owner for each observed failure type.

A smaller team remains a valid alternative. Three AI agents plus Python could still check hard constraints. The expected benefit of a fourth AI agent is a separate traveler review after a candidate exists, because Stage 1 skipped preference recording when the same pass also had to finish the itinerary. That benefit is expected, not yet measured.

A fifth AI agent for budget was not selected. Stage 1 totals were wrong, and arithmetic is a closer fit for Python on cost, repeatability, and testability.

The chosen team is four AI agents: one coordinator, two proposers with different jobs, and one independent traveler reviewer. The Validation Engine is the factual gate.

## Deterministic Validation Engine

This component is Python, not an AI agent. It will be implemented later in `your_solution/yourProjectCode/`. It must not import or wrap the official submission validator as its runtime implementation. The official validator remains a submission check only.

**Responsibility.** Verify factual constraints and compute costs, weekdays, and arrival or leave windows from the supplied data.

**Inputs.** Scenario JSON, the candidate plan or partial logistics proposal, and the supplied datasets and rules.

**Outputs.** Structured report with:
- pass or fail
- violation list, each with constraint name, affected IDs, and evidence
- computed `budget.total`, `by_category`, and per-traveler cost
- destination eligibility facts
- arrival-ready time and latest leave time
- remaining group and personal budget after a logistics lock
- when asked, a deterministic feasibility assessment: destination eligibility, remaining hard blocks, and whether the current candidate is fully verified

**Checks.** Allowed destination, `abroad_only`, everyone travels, destination-specific passport rules, required documents, transport existence and operating days, one outbound and one return ticket per traveler, lodging existence, one bed per traveler per night, room capacity, hotel and activity `steps`, vegetarian food, opening days, `hours_override`, opening hours, minimum duration, arrival transfer, departure buffer plus transfer, no overlapping activities for the same traveler, group budget, personal budgets, and grounding in real IDs.

**Authority.** A verified hard violation blocks acceptance. No AI agent may override it. The engine does not choose a destination, write `tradeoffs`, decide the human question, or emit an official `trip_plan` status.

**Must never.** Invent missing facts, treat a wish as a hard constraint, or declare a scenario feasible or infeasible by itself.

## Detailed agent contracts

### Travel Orchestrator

**Why this agent exists.** Stage 1 had no coordinator that could reject a plan and force a revision. Failure 1 also showed that one model can turn a single blocked destination into a blocked scenario.

**Inputs.** The scenario; destination eligibility from the engine; Logistics, Itinerary, and Advocate outputs; the current candidate; the round counter; locked decisions.

**Structured outputs.**
- Task messages to one specialist, with only the needed context
- Revision requests that name the broken fields
- Final `feasible` plan, or an `infeasible` package with Hebrew `violated_constraints`, one `question_for_human`, and at least two complete alternatives with allowed `relaxes` values
- Trace events: `propose`, `veto`, `revise`, `approve`, `escalate`

**Allowed data and tools.** Scenario, engine reports, specialist outputs, and the official output format. It may read supplied data only through filtered context or engine facts.

**Guardrails.**
- All specialist communication passes through this agent.
- It does not invent travel facts.
- It writes `budget.total` only from the engine result.
- It does not accept `feasible` if the engine reports a hard violation.
- It does not emit `infeasible` unless every allowed destination has been checked against the actual rules.
- When feasibility is still unclear, it asks the engine for a deterministic feasibility assessment.
- Search exhaustion is an internal workflow condition, not an official `trip_plan` status.
- It stops after three correction rounds and does not fabricate a conclusion.

**Decision and veto authority.** It decides execution order, which proposal is locked, whether a revision is targeted or a full reconsideration, and whether the run ends as `feasible` or escalates. It has no separate personal veto. A verified engine violation is already blocking.

**Information received.** Full workflow state. Specialists do not see this full state.

**Revision or escalation.** A specialist veto, an engine violation, or an Advocate hard veto starts a targeted revision. If the current destination cannot support a legal itinerary, the orchestrator reopens destination choice. After three correction rounds, it escalates.

**Must never.** Talk as if specialists had spoken to each other. Hide a broken constraint. Fabricate feasibility or infeasibility. Continue arguing after the round limit.

### Logistics Agent

**Why this agent exists.** Failure 1 mixed Athens, London, and Eilat rules. Failure 5 miscounted tickets and rooms. Destination, transport, lodging, and documents need one owner.

**Inputs.** Engine eligibility for each allowed destination; traveler passport, `max_steps`, and personal-budget facts; filtered transport and hotels; document rules; group budget; any named relaxation requested by the orchestrator.

**Structured outputs.** `destination`, `transport`, `lodging` with rooms, `documents`, traveler set, comparison of rejected logistical alternatives, and open risks for the itinerary stage.

**Allowed data and tools.** Filtered transport, hotels, and destination rules. Engine eligibility and cost facts. No activity-by-activity planning.

**Guardrails.** Real IDs only. One outbound and one return ticket per traveling person. One bed per traveler per night. Room capacity respected. Hotel `steps` must fit every assigned traveler. Documents must match the destination. No itinerary construction. No official budget total.

**Decision and veto authority.** It may recommend a destination. The orchestrator locks the destination. Logistics has no veto.

**Information received from the orchestrator.** Eligible destinations, traveler constraints, budgets, filtered logistics data, remaining issues from the last engine report, and whether this is a first proposal or a named revision.

**Revision or escalation.** Revise when the engine rejects tickets, hotel, rooms, documents, or destination eligibility, or when the orchestrator asks for a cheaper or more accessible logistics package. If no legal logistics package exists for the current destination, report that fact to the orchestrator. Do not declare the whole scenario infeasible.

**Must never.** Schedule activities. Override a verified violation. Drop a traveler unless `everyone_travels` was explicitly relaxed. Treat Eilat as a passport problem.

### Itinerary Agent

**Why this agent exists.** Failures 2, 3, and 4 were itinerary failures: a Saturday meal, return-day hours, and Dana on `A-ATH-03`.

**Inputs.** Locked logistics; engine windows and remaining budget; destination activities; traveler dietary and `max_steps` limits; wishes as soft preferences.

**Structured outputs.** Five dated days with activity items: `activity_id`, `start`, `end`, `traveler_ids`. Notes on split participation when a hard limit blocks one traveler from one activity.

**Allowed data and tools.** Destination activities and the locked logistics context only.

**Guardrails.** Do not change logistics IDs. Stay inside opening hours and duration. Respect weekday closures and `hours_override`. Keep arrival and return windows. Do not assign a traveler to a place whose `steps` exceed `max_steps`. Vegetarian travelers may join only vegetarian-ok food activities. Wishes are optional.

**Decision and veto authority.** It chooses activities and times inside the locked frame. It has no veto.

**Information received from the orchestrator.** Locked destination package, computed windows, remaining budget, filtered activities, traveler constraints, wishes, and the exact itinerary fields that must be revised.

**Revision or escalation.** Revise the affected days or items when the engine or Advocate returns a verified itinerary problem. If no legal itinerary exists for the locked logistics, report that to the orchestrator so destination or logistics can be reopened.

**Must never.** Reprice the trip. Change hotel or flights. Mark a wish as mandatory. Copy the `s0` example itinerary.

### Traveler Advocate Agent

**Why this agent exists.** Failure 6 left Noa's quiet and nature wishes and Itai's nightlife wish undocumented. Failures 4 and 5 also show that one traveler can be silently excluded or overcharged. The engine can confirm that hard constraints pass; it does not judge whether participation is meaningful or whether one traveler is repeatedly left out.

**Inputs.** Candidate plan; traveler profiles and wishes; engine report.

**Structured outputs.** Per-traveler participation findings; grounded improvement or fair-compromise recommendations; recommended `tradeoffs` with `traveler_id`, `issue`, `decision`, and `reason`; optional binding veto that cites a verified personal hard violation.

**Allowed data and tools.** The candidate plan, traveler data, and engine evidence. It may compare wishes, exclusions, and participation with the chosen hotel and activities.

**Guardrails.** Soft preferences stay soft and non-binding. A recommendation needs evidence from the plan or the package. It does not rewrite the plan. It does not invent a hard constraint. It uses no scoring system and adds no extra ranking machinery.

**Decision and veto authority.** Binding veto only for a verified personal hard-constraint violation. Participation concerns, fair-compromise suggestions, and wish recommendations are not vetoes. The orchestrator records accepted tradeoffs.

**Information received from the orchestrator.** The current candidate, the engine report, and the traveler list. It does not receive another specialist's private draft.

**Revision or escalation.** A hard veto returns to the orchestrator for targeted revision. Repeated or avoidable exclusion of one traveler, even when hard constraints technically pass, is reported as a grounded recommendation. Unmet wishes become non-binding tradeoff recommendations. If a preference or participation conflict cannot be improved without breaking a hard constraint, the Advocate records the tradeoff instead of blocking the plan.

**Must never.** Veto quiet lodging, nature, nightlife, or a participation concern. Invent a score or ranking. Duplicate the engine's full factual checklist as a second validator. Speak directly to Logistics or Itinerary.

## State, context, and trace

| Kind | Owner | Contents |
|---|---|---|
| State | Travel Orchestrator | Scenario, eligibility report, locked logistics, current itinerary, engine report, Advocate review, round number, locked fields, and final status. |
| Context | Built by the orchestrator for one call | Only the filtered facts that specialist needs for the current task. |
| Trace | Travel Orchestrator | Append-only record of real actions: `propose`, `veto`, `revise`, `approve`, `escalate`. Each event names the acting agent, a summary, and the round. |

The Validation Engine does not own state. It returns a report. The orchestrator stores that report in state and may mention it in a trace summary.

## Planned workflow

1. The orchestrator loads the scenario and asks the engine for destination eligibility, passport results, required documents, and available transport days.
2. Logistics proposes a destination package from the still-eligible destinations.
3. The engine checks that package and returns costs, remaining budget, and arrival or leave windows.
4. Itinerary builds the five-day plan inside those windows and the remaining budget.
5. The engine verifies the full candidate and writes the official cost figures.
6. The Advocate reviews each traveler.
7. If a verified hard violation or a binding personal veto remains, the orchestrator requests a targeted revision. Valid locked fields stay in place.
8. A legal, engine-checked plan may be approved as a verified feasible plan. Unmet wishes are written in `tradeoffs`.
9. If every allowed destination is blocked by verified hard constraints, the orchestrator may escalate with evidence-supported infeasibility and the official infeasible package.
10. If the round limit is reached without a verified plan and without that proof, the internal condition is search exhaustion. The orchestrator asks for a deterministic feasibility assessment if one is still missing, then stops. It does not invent either official status.

Round 1 is the first planning cycle. Each later correction cycle increases the round. The maximum round is 3. A feasibility assessment is a local engine check, not an extra correction round.

## Feasibility outcomes

| Outcome | Meaning | Official output |
|---|---|---|
| Verified feasible plan | A complete candidate passed the engine's hard-constraint checks, and no verified hard violation remains. | `status: "feasible"` |
| Evidence-supported infeasibility | Every allowed destination was checked against the actual rules, and the remaining hard constraints cannot all be satisfied. | `status: "infeasible"` with the official escalation package |
| Search exhaustion without sufficient evidence | The team stopped searching, usually because the round limit was reached, but it does not yet have a verified plan or destination-by-destination proof. | Internal workflow condition only. It is not a third `trip_plan` status. |

When feasibility is still unclear, the orchestrator must request a deterministic feasibility assessment from the Validation Engine. That assessment may confirm a verified plan, support an infeasibility claim, or show that the evidence is still incomplete. It must stay inside the official three-round limit. The team must not fabricate `feasible` or `infeasible`.

Stage 4 will define the exact runtime handling and final output path after search exhaustion. Stage 2 only requires the distinction, the engine assessment, the round limit, and the ban on fabricated conclusions.

## Targeted revision and full reconsideration

Use a targeted revision when the destination and logistics lock can stay, and only some itinerary items, rooms, or documents are illegal.

Reopen logistics, and possibly the destination, when:
- the locked destination has no legal itinerary
- remaining budget cannot support any legal activity set
- a verified passport, document, or `abroad_only` block appears
- the Advocate's verified personal veto cannot be fixed inside the current destination package

Preserve valid decisions during corrections. Do not regenerate the whole trip after a single closed-day meal or one inaccessible activity.

## Human escalation

`status: infeasible` is allowed only after the team has actually analyzed the hard constraints. The package must include:
- Hebrew `violated_constraints`
- one clear `question_for_human` for Noa
- at least two complete alternative plans
- `relaxes` values only from `budget`, `passport`, `abroad_only`, `everyone_travels`

An alternative may break only the constraints named in its `relaxes` field. The engine still checks every remaining hard constraint. Stage 1 alternatives that were labeled `feasible` still broke hours, steps, or costs; later stages should check alternatives with the same engine.

Failure to find a plan is not the same as evidence-supported infeasibility. Search exhaustion stays internal. The official output format has only `feasible` and `infeasible`. Stage 4 will define the exact fallback if the round limit is reached without proof. Stage 2 already forbids fabricating either claim.

## Design rationale and trade-offs

### Why four agents

Four AI agents match the failure split from Stage 1:
- coordination and feasibility judgment
- destination logistics
- daily itinerary
- per-traveler review

This stays inside the five-agent limit. A smaller team is still possible; the expected cost is weaker separation of the jobs that failed in Stage 1. A larger team would add cost and hand-offs without a new observed failure to justify it.

### Why Python calculates budget and checks facts

Stage 1 totals were internally neat and factually wrong. Ticket direction, room-nights, activity participants, documents, and local transport are arithmetic. Dates, weekdays, opening hours, and `steps` are factual lookups. Python is expected to be cheaper, repeatable, and easier to test than a budget LLM. That is a cost and reliability trade-off, not a claim that a budget agent must fail.

The engine is independent of the official submission validator so the project can test its own checks without treating the course script as the planner.

### Why the Traveler Advocate adds value

The Itinerary Agent tries to satisfy wishes while building a legal schedule. The Validation Engine checks hard facts and does not judge meaningful participation, repeated exclusion, or undocumented wishes. The Advocate is the separate review that Stage 1 skipped. Its veto stays narrow, and soft preference concerns stay non-binding, so a wish or a fairness note cannot become a hidden hard constraint. No scoring system is added.

### Why centralized orchestration

The official rules require every message to pass through the travel agent. Central control is also the simpler way to keep the three-round limit, locked state, and trace in one place. Direct specialist chat is not used, because it would make disagreements and the trace harder to audit.

### Reliability, complexity, latency, and cost

The expected reliability gain is that facts and arithmetic leave the language model. The cost is extra complexity: four prompts, structured contracts, and a Python checker must stay consistent. Latency and token cost are expected to rise because one scenario now needs several model calls instead of one. The design limits that cost by sending filtered context, using targeted revisions, and keeping the engine local and deterministic. These are expected trade-offs, not measured results.

### When targeted revision is useful

Targeted revision is useful for a closed activity, a late return-day meal, one inaccessible stop, a missing document, or an undocumented wish. Full reconsideration is necessary when the destination itself is blocked, when logistics leave no legal itinerary, or when a personal hard limit cannot be met inside the current package.

## Critical evaluation of the agreed architecture

The architecture is kept as proposed. The following weaknesses were found and are handled by operating rules, not by adding or removing agents.

1. **Advocate veto could duplicate the engine.**  
   If the Advocate vetoes unverified suspicions, the team gets a second unreliable validator.  
   **Rule:** a binding Advocate veto is allowed only after the engine has verified that personal hard violation.

2. **An AI orchestrator can repeat Failure 1.**  
   Stage 1 showed that a model can declare `infeasible` with mixed passport rules.  
   **Rule:** `feasible` and `infeasible` are gated by engine evidence. The orchestrator explains and assembles; it does not overrule a verified hard violation.

3. **Document ownership was missing from the first sketch.**  
   London requires `DOC-UK-ETA`.  
   **Rule:** Logistics proposes documents as part of the destination package. The engine checks them.

4. **Itinerary depends on leftover budget and time windows.**  
   If Itinerary estimates those numbers, Failure 3 and Failure 5 return.  
   **Rule:** the engine computes windows and remaining budget after the logistics lock, and the orchestrator passes those facts to Itinerary.

5. **Three rounds may be too few for a blind destination search.**  
   If every failed itinerary consumes a round, the team may never inspect the remaining destinations.  
   **Rule:** destination eligibility is screened before the correction loop. A destination switch is a full reconsideration and counts as a correction round.

6. **The official format has no status for search exhaustion.**  
   After three rounds, the team may have neither a verified plan nor proof that every destination is blocked.  
   **Rule:** treat search exhaustion as an internal condition, request a deterministic feasibility assessment when evidence is still incomplete, stay inside the round limit, and do not fabricate `feasible` or `infeasible`. Stage 4 will define the detailed fallback.

These rules keep the four-agent hybrid design. They do not silently replace it.

## Assumptions and ambiguities

- Passport checks use each destination's own rule. Athens is blocked for a passport that lacks three months of validity after the trip end date. London requires validity through the stay. Eilat has no passport rule.
- The official validator treats the trip `end_date` as the Schengen departure date. This design follows that reading and records it as an assumption.
- Scenario field `today` is unused unless a supplied rule later requires it.
- Accessibility uses `steps` against `max_steps`. Hotel `elevator` is recorded in the data, but the official step rule does not replace `steps` with elevator access.
- Meals count only when they appear as `food` activities. Breakfast is included in lodging.
- Personal lodging cost splits a room price among the travelers in that room.
- Wishes remain `noa`: quiet and nature; `itai`: nightlife. Other notes are constraints or background, not extra wishes.
- This Stage 2 document does not choose LangGraph, another framework, or a model.

## Stage 2 checklist

| Requirement | Where it is covered |
|---|---|
| At most five agents, including the orchestrator | Four AI agents. The Python engine is not an agent. |
| No direct agent-to-agent communication | Diagram and communication rules. |
| Name, role, input, output, tools or data, guardrails, veto, and Stage 1 reason for each agent | Roles table and detailed contracts. |
| Diagram of the team | `team-diagram.md` |
| Why this team and not a smaller one | Section above. |
| Hard constraints separated from wishes | Advocate contract, itinerary guardrails, and engine scope. |
| Feasible, infeasible, and search exhaustion kept distinct | Feasibility outcomes section. |
| Three-round limit and human escalation | Workflow and human-escalation sections. |
| Grounding in supplied IDs and data | Guardrails for every proposer. |
| No implementation in this stage | Design only. No new Python, no Gemini calls, no Stage 3 or Stage 4 files. |
