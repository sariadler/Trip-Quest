import {
  EVIDENCE_PREFIX,
  decisionFiles,
  evidencePlanFiles,
  evidenceTraceFiles,
  planFiles,
  runLogFiles,
  runSummaryFiles,
  scenarioFiles,
  traceFiles,
} from "./raw";
import type {
  RunDecision,
  RunEvent,
  RunSummary,
  Scenario,
  TraceStep,
  TripPlan,
} from "./types";

/** Thrown when a real project file does not have the expected shape. */
export class DataError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DataError";
  }
}

type Obj = Record<string, unknown>;

function obj(value: unknown, where: string): Obj {
  if (typeof value !== "object" || value === null || Array.isArray(value)) throw new DataError(`${where}: expected an object`);
  return value as Obj;
}

function list(value: unknown, where: string): unknown[] {
  if (!Array.isArray(value)) throw new DataError(`${where}: expected a list`);
  return value;
}

function text(value: unknown, where: string): string {
  if (typeof value !== "string" || value === "") throw new DataError(`${where}: expected text`);
  return value;
}

function num(value: unknown, where: string): number {
  if (typeof value !== "number" || Number.isNaN(value)) throw new DataError(`${where}: expected a number`);
  return value;
}

const AGENTS = ["travel_agent", "logistics", "itinerary", "traveler_advocate"];
const ACTIONS = ["propose", "veto", "revise", "approve", "escalate"];

export function parseScenario(raw: unknown, source: string): Scenario {
  const s = obj(raw, source);
  text(s.scenario_id, `${source}.scenario_id`);
  obj(s.trip, `${source}.trip`);
  num(s.group_budget_ils, `${source}.group_budget_ils`);
  const travelers = list(s.travelers, `${source}.travelers`);
  if (travelers.length === 0) throw new DataError(`${source}: no travelers`);
  travelers.forEach((t, i) => text(obj(t, `${source}.travelers[${i}]`).id, `${source}.travelers[${i}].id`));
  list(s.destinations_allowed, `${source}.destinations_allowed`);
  return s as unknown as Scenario;
}

function parseBody(raw: Obj, where: string): void {
  text(raw.destination, `${where}.destination`);
  list(raw.transport, `${where}.transport`);
  list(raw.lodging, `${where}.lodging`);
  list(raw.days, `${where}.days`);
  list(raw.tradeoffs, `${where}.tradeoffs`);
  const budget = obj(raw.budget, `${where}.budget`);
  num(budget.total, `${where}.budget.total`);
  obj(budget.by_category, `${where}.budget.by_category`);
}

export function parsePlan(raw: unknown, source: string): TripPlan {
  const p = obj(raw, source);
  text(p.scenario_id, `${source}.scenario_id`);
  if (p.status === "feasible") {
    parseBody(p, source);
    return p as unknown as TripPlan;
  }
  if (p.status === "infeasible") {
    list(p.violated_constraints, `${source}.violated_constraints`);
    text(p.question_for_human, `${source}.question_for_human`);
    const alternatives = list(p.alternatives, `${source}.alternatives`);
    alternatives.forEach((a, i) => {
      const alt = obj(a, `${source}.alternatives[${i}]`);
      parseBody(alt, `${source}.alternatives[${i}]`);
      list(alt.relaxes, `${source}.alternatives[${i}].relaxes`);
    });
    return p as unknown as TripPlan;
  }
  throw new DataError(`${source}: unknown status ${String(p.status)}`);
}

export function parseTrace(raw: unknown, source: string): TraceStep[] {
  return list(raw, source).map((entry, i) => {
    const e = obj(entry, `${source}[${i}]`);
    if (!AGENTS.includes(String(e.agent))) throw new DataError(`${source}[${i}]: unknown agent ${String(e.agent)}`);
    if (!ACTIONS.includes(String(e.action))) throw new DataError(`${source}[${i}]: unknown action ${String(e.action)}`);
    text(e.summary, `${source}[${i}].summary`);
    num(e.round, `${source}[${i}].round`);
    return e as unknown as TraceStep;
  });
}

export function isFeasible(plan: TripPlan): plan is Extract<TripPlan, { status: "feasible" }> {
  return plan.status === "feasible";
}

// ---- Catalog ------------------------------------------------------------------------------

export interface RecordedRun {
  /** Folder name of the evidence run, for example "run4". */
  runId: string;
  scenarioId: string;
}

export interface ScenarioBundle {
  id: string;
  scenario: Scenario;
  plan: TripPlan;
  trace: TraceStep[];
  /** The recorded run whose saved plan and trace are identical to the submitted files. */
  recordedRun: RecordedRun | null;
}

export interface Catalog {
  bundles: ScenarioBundle[];
  problems: string[];
}

export interface CatalogInput {
  scenarios: Record<string, unknown>;
  plans: Record<string, unknown>;
  traces: Record<string, unknown>;
  evidencePlans: Record<string, unknown>;
  evidenceTraces: Record<string, unknown>;
}

const EVIDENCE_KEY = /evidence\/(run\d+)\/(s\d+)\//;
const TRACE_KEY = /trace_(s\d+)\.json$/;

function sameJson(a: unknown, b: unknown): boolean {
  return JSON.stringify(a) === JSON.stringify(b);
}

export function buildCatalog(input: CatalogInput): Catalog {
  const problems: string[] = [];
  const scenarios = new Map<string, Scenario>();
  for (const [path, raw] of Object.entries(input.scenarios)) {
    try {
      const scenario = parseScenario(raw, path);
      scenarios.set(scenario.scenario_id, scenario);
    } catch (error) {
      problems.push(String(error));
    }
  }
  const plans = new Map<string, TripPlan>();
  for (const [path, raw] of Object.entries(input.plans)) {
    try {
      const plan = parsePlan(raw, path);
      plans.set(plan.scenario_id, plan);
    } catch (error) {
      problems.push(String(error));
    }
  }
  const traces = new Map<string, TraceStep[]>();
  for (const [path, raw] of Object.entries(input.traces)) {
    const id = TRACE_KEY.exec(path)?.[1];
    if (!id) continue;
    try {
      traces.set(id, parseTrace(raw, path));
    } catch (error) {
      problems.push(String(error));
    }
  }

  const bundles: ScenarioBundle[] = [];
  for (const [id, scenario] of [...scenarios].sort(([a], [b]) => a.localeCompare(b))) {
    const plan = plans.get(id);
    const trace = traces.get(id);
    if (!plan || !trace) {
      problems.push(`${id}: missing ${!plan ? "trip plan" : "trace"} output`);
      continue;
    }
    bundles.push({ id, scenario, plan, trace, recordedRun: findRecordedRun(id, plan, trace, input) });
  }
  return { bundles, problems };
}

function findRecordedRun(id: string, plan: TripPlan, trace: TraceStep[], input: CatalogInput): RecordedRun | null {
  const matches: string[] = [];
  for (const [path, evidencePlan] of Object.entries(input.evidencePlans)) {
    const match = EVIDENCE_KEY.exec(path);
    if (!match || match[2] !== id || !sameJson(evidencePlan, plan)) continue;
    const traceEntry = Object.entries(input.evidenceTraces).find(([key]) => EVIDENCE_KEY.exec(key)?.[1] === match[1] && EVIDENCE_KEY.exec(key)?.[2] === id);
    if (traceEntry && sameJson(traceEntry[1], trace)) matches.push(match[1]);
  }
  if (matches.length === 0) return null;
  matches.sort((a, b) => Number(a.slice(3)) - Number(b.slice(3)));
  return { runId: matches[matches.length - 1], scenarioId: id };
}

export const catalog: Catalog = buildCatalog({
  scenarios: scenarioFiles,
  plans: planFiles,
  traces: traceFiles,
  evidencePlans: evidencePlanFiles,
  evidenceTraces: evidenceTraceFiles,
});

export function getBundle(id: string): ScenarioBundle | undefined {
  return catalog.bundles.find((bundle) => bundle.id === id);
}

// ---- Recorded execution ----------------------------------------------------------------------

export interface RecordedExecution {
  runId: string;
  events: RunEvent[];
  decisions: RunDecision[];
  summary: RunSummary;
}

async function loadLazy(files: Record<string, () => Promise<unknown>>, run: RecordedRun, name: string): Promise<unknown> {
  const key = `${EVIDENCE_PREFIX}/${run.runId}/${run.scenarioId}/${name}`;
  const loader = files[key];
  if (!loader) throw new DataError(`Recorded file not found: ${run.runId}/${run.scenarioId}/${name}`);
  return loader();
}

export async function loadRecordedExecution(bundle: ScenarioBundle): Promise<RecordedExecution> {
  const run = bundle.recordedRun;
  if (!run) throw new DataError(`No recorded run matches the submitted output of ${bundle.id}`);
  const [events, decisions, summary] = await Promise.all([
    loadLazy(runLogFiles, run, "run_log.json"),
    loadLazy(decisionFiles, run, "decisions.json"),
    loadLazy(runSummaryFiles, run, "run_summary.json"),
  ]);
  const eventList = list(events, "run_log").map((entry, i) => {
    const e = obj(entry, `run_log[${i}]`);
    text(e.kind, `run_log[${i}].kind`);
    text(e.summary, `run_log[${i}].summary`);
    text(e.at, `run_log[${i}].at`);
    return e as unknown as RunEvent;
  });
  return {
    runId: run.runId,
    events: eventList,
    decisions: list(decisions, "decisions") as RunDecision[],
    summary: obj(summary, "run_summary") as unknown as RunSummary,
  };
}