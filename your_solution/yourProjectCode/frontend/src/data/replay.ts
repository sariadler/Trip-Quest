import type { RecordedExecution } from "./adapter";
import { t } from "../i18n/core";
import { actionLabel, actionPast, agentShort, destinationName, relaxLabel } from "./vocab";
import type { AgentId, EngineViolation, Recipient, RelaxationName, RunDecision, RunEvent, TraceAction, TripPlan } from "./types";

/**
 * Turns a recorded run log into replay steps.
 *
 * One step is one agent action from the official trace (propose, veto, revise,
 * approve, escalate). Engine checks and orchestrator decisions that were recorded
 * between two agent actions are attached to the next step as evidence. Nothing is
 * invented: every field below comes from the saved run log or decisions file.
 */

export interface Evidence {
  seq: number;
  kind: RunEvent["kind"];
  summary: string;
  passed: boolean | null;
  /** Every violation the engine reported, blocking or not (wishes and relaxed rules are non-blocking). */
  violations: EngineViolation[];
  /** The raw recorded details, for the explanations (screening facts, decision fields). */
  details: RunEvent["details"];
}

export interface ReplayStep {
  index: number;
  seq: number;
  agent: AgentId;
  action: TraceAction;
  recipient: Recipient | null;
  summary: string;
  round: number;
  track: string;
  /** Seconds since the first recorded event. */
  offsetSeconds: number;
  evidence: Evidence[];
  /** The model's stated reason for the orchestrator decision behind this step, when it is recorded. */
  rationale: string | null;
}

export interface Replay {
  runId: string;
  steps: ReplayStep[];
  durationSeconds: number;
  generations: number;
  tracks: string[];
}

export function trackLabel(track: string): string {
  if (track === "scenario") return t("track.scenario");
  if (track === "main") return t("track.main");
  const [destination, relax] = track.split(":");
  if (relax) return t("track.alt", { dest: destinationName(destination), rule: relaxLabel(relax as RelaxationName) });
  return track;
}

function passedFrom(event: RunEvent): boolean | null {
  if (typeof event.details?.passed === "boolean") return event.details.passed;
  if (/: passed$/.test(event.summary)) return true;
  if (/: failed$/.test(event.summary)) return false;
  return null;
}

/** Revision decisions are saved in decisions.json in the same order as the "Decision:" events. */
function rationaleQueue(events: RunEvent[], decisions: RunDecision[]): string[] | null {
  const decided = events.filter((e) => e.kind === "decision" && e.summary.startsWith("Decision:"));
  const recorded = decisions.filter((d) => d.decision_type === "revision_decision");
  if (decided.length !== recorded.length) return null;
  const sameAction = decided.every((event, i) => event.summary.includes(`Decision: ${recorded[i].action}`));
  return sameAction ? recorded.map((d) => d.rationale ?? "") : null;
}

export function buildReplay(execution: RecordedExecution): Replay {
  const { events, decisions } = execution;
  const queue = rationaleQueue(events, decisions);
  const first = events.length > 0 ? Date.parse(events[0].at) : 0;
  const steps: ReplayStep[] = [];
  let pending: Evidence[] = [];
  let pendingRationale: string | null = null;
  let decisionIndex = 0;

  for (const event of events) {
    if (event.kind !== "message") {
      if (event.kind === "decision" && event.summary.startsWith("Decision:")) {
        pendingRationale = queue?.[decisionIndex] || (typeof event.details?.rationale === "string" ? event.details.rationale : null);
        decisionIndex += 1;
      }
      pending.push({
        seq: event.seq,
        kind: event.kind,
        summary: event.summary,
        passed: passedFrom(event),
        violations: event.details?.violations ?? [],
        details: event.details,
      });
      continue;
    }
    if (!event.agent || !event.action) continue;
    steps.push({
      index: steps.length,
      seq: event.seq,
      agent: event.agent,
      action: event.action,
      recipient: event.recipient ?? null,
      summary: event.summary,
      round: event.round,
      track: event.track,
      offsetSeconds: Math.max(0, (Date.parse(event.at) - first) / 1000),
      evidence: pending,
      rationale: event.agent === "travel_agent" && event.action !== "propose" ? pendingRationale : null,
    });
    pending = [];
    if (event.agent === "travel_agent") pendingRationale = null;
  }

  const last = events.length > 0 ? Date.parse(events[events.length - 1].at) : first;
  return {
    runId: execution.runId,
    steps,
    durationSeconds: Math.max(0, (last - first) / 1000),
    generations: execution.summary.generations_used,
    tracks: [...new Set(steps.map((s) => s.track))],
  };
}

export function actionVerb(action: TraceAction): string {
  return actionLabel(action);
}

/** Very short chronological label for the compact player, for example "Logistics proposed". */
export function shortStepLabel(step: ReplayStep): string {
  return t("step.short", { agent: agentShort(step.agent), action: actionPast(step.action) });
}

/**
 * The destination a replay step is working on, taken from its track name
 * ("main" = the plan's destination, "ETH:abroad_only" = that alternative). Null at scenario level.
 */
export function trackDestination(track: string, plan: TripPlan): { code: string; alternative: boolean } | null {
  if (track === "main" && plan.status === "feasible") return { code: plan.destination, alternative: false };
  const code = track.split(":")[0];
  if (/^[A-Z]{3}$/.test(code)) return { code, alternative: plan.status === "infeasible" };
  return null;
}

