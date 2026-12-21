# Team diagram

The team has four AI agents and one deterministic Python component. Specialists never talk to each other. Every request, proposal, veto, revision, and approval passes through the Travel Orchestrator.

The official submission validator in `instructions_and_data/selfValidationTool/validate.py` is **not** part of this runtime design. The Validation Engine is a separate project component that will be implemented later.

```mermaid
flowchart TB
    IN[Scenario and travel data]
    OUT[trip_plan and trace]
    ORCH[Travel Orchestrator<br/>AI]
    LOG[Logistics Agent<br/>AI]
    ITIN[Itinerary Agent<br/>AI]
    ADV[Traveler Advocate<br/>AI]
    VAL[Validation Engine<br/>Python]

    IN --> ORCH
    ORCH -->|logistics context| LOG
    LOG -->|logistics proposal| ORCH
    ORCH -->|locked plan context| ITIN
    ITIN -->|itinerary| ORCH
    ORCH -->|candidate and evidence| ADV
    ADV -->|review or veto| ORCH
    ORCH -->|facts to check| VAL
    VAL -->|violations and costs| ORCH
    ORCH -->|revise logistics| LOG
    ORCH -->|revise itinerary| ITIN
    ORCH --> OUT

    classDef ai fill:#dbeafe,stroke:#1d4ed8,stroke-width:2px,color:#1e3a8a
    classDef py fill:#fef3c7,stroke:#b45309,stroke-width:2px,color:#78350f
    classDef io fill:#f3f4f6,stroke:#4b5563,stroke-width:1px,color:#111827

    class ORCH,LOG,ITIN,ADV ai
    class VAL py
    class IN,OUT io
```

## Legend

| Visual | Meaning |
|---|---|
| Blue nodes | AI agents. They reason, propose, review, and explain. |
| Amber node | Deterministic Python. It calculates and verifies facts. It is not an agent. |
| Gray nodes | External input and final output. |
| Arrows | Communication direction. Specialists exchange information only with the orchestrator. |

## Responsibility on the diagram

| Component | Kind | Responsibility |
|---|---|---|
| Travel Orchestrator | AI agent | Owns workflow state, routes all messages, manages vetoes and revisions, enforces the three-round limit, decides feasibility, escalates to Noa, and assembles the final plan and trace. |
| Logistics Agent | AI agent | Evaluates eligible destinations and proposes transport, lodging, room assignments, and required documents. |
| Itinerary Agent | AI agent | Builds and revises the five-day activity and meal plan inside the locked logistics windows and remaining budget. |
| Traveler Advocate Agent | AI agent | Reviews meaningful participation for each traveler, flags repeated or avoidable exclusion, and recommends grounded improvements. Soft preference concerns stay non-binding. It may veto only a verified personal hard-constraint violation. |
| Deterministic Validation Engine | Python component | Checks factual constraints, computes costs and time windows, and returns structured evidence. No AI agent may override a verified hard violation. |

## Communication rules

1. The orchestrator is the only component that calls a specialist or the Validation Engine.
2. A specialist receives only the context needed for its current task.
3. A veto or a verified hard violation returns to the orchestrator. The orchestrator then requests a targeted revision from the owner of the broken part.
4. Valid locked decisions stay in place unless the revision cannot succeed without reopening them.
5. After three correction rounds, unresolved conflict stops. Search exhaustion is an internal condition, not a third official status. The orchestrator does not fabricate `feasible` or `infeasible`.

## What this diagram does not lock

Stage 2 does not choose a framework, a model, or an implementation library. Those decisions belong to later stages.
