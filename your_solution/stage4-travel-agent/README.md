Stage 4: the Travel Agent (orchestrator) is defined in `travel-agent.md`, its flow in `flow.md`, and its stopping, veto and escalation rules in `rules.md`.
Agents never talk to each other: every message goes through the Travel Agent, and every agent action appears in the run trace (`trace`).
Live run evidence is stored under `evidence/`.
