# Flow Diagram

The workflow is a LangGraph `StateGraph` (`trip_quest/orchestrator/graph.py`). Rectangles are graph nodes, diamonds are Python routing functions. Every specialist call passes through the orchestrator's gateway.

```mermaid
flowchart TD
    START([Scenario]) --> SCREEN[screen<br/>Python: exhaustive feasibility search]
    SCREEN --> V{Any destination<br/>with a valid package?}
    V -->|yes| BRIEF[plan_brief<br/>Gemini: destinations, priorities, guidance]
    V -->|no, 2+ minimal relaxations| SELECT[select_alternatives<br/>Gemini: choose 2-3 relaxed options]
    V -->|no, fewer than 2| FIN
    BRIEF --> DISPATCH
    SELECT --> DISPATCH
    DISPATCH{dispatch<br/>next active track?} -->|yes| LOG[logistics_agent<br/>Logistics Agent]
    DISPATCH -->|no| FIN[finalize<br/>re-validate, deterministic tradeoffs,<br/>question for Noa if infeasible]
    LOG --> LCHK[logistics_check<br/>engine]
    LCHK -->|passed, no itinerary| ITIN[itinerary_agent<br/>Itinerary Agent]
    LCHK -->|passed, itinerary kept| PCHK
    LCHK -->|violations: travel_agent veto| DECIDE
    ITIN --> PCHK[plan_check<br/>engine]
    PCHK -->|passed or personal violation| ADV[traveler_advocate<br/>Traveler Advocate]
    PCHK -->|other violations: travel_agent veto| DECIDE
    ADV --> DECIDE[decide<br/>Python legal actions + Gemini choice]
    DECIDE -->|approve / revert / escalate track| DISPATCH
    DECIDE -->|revise_logistics: round + 1| LOG
    DECIDE -->|revise_itinerary: round + 1| ITIN
    DECIDE -->|strip_flagged_items: round + 1| PCHK
    FIN --> OUT{Outcome}
    OUT -->|feasible| P[trip_plan feasible + trace]
    OUT -->|infeasible| H[trip_plan infeasible:<br/>violated_constraints, 2+ alternatives,<br/>question for Noa + escalate]
    OUT -->|unresolved or technical failure| N[No official output<br/>run log only]
```

## Round counting
```mermaid
flowchart LR
    R1[Round 1<br/>propose, check, review] -->|revise or strip| R2[Round 2<br/>correction, check, review]
    R2 -->|revise or strip| R3[Round 3<br/>last correction, check, review]
    R3 --> E{Verified candidate?}
    E -->|yes| A[approve, or revert to a<br/>better earlier one]
    E -->|no| X[escalate]
```

Every arrow between rounds is a material change. In round 3 the only exits are approve, revert or escalate; there is no correction after the loop.
