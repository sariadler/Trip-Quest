/**
 * Raw access to the project's real files. Nothing here is copied: Vite reads the
 * original JSON files from the repository at build time (and serves them in dev).
 *
 * Paths are relative to this file (frontend/src/data):
 *   ../../../../..  -> repository root
 *   ../../../..     -> your_solution/
 */

type Loaded = Record<string, unknown>;
type Lazy = Record<string, () => Promise<unknown>>;

export const scenarioFiles = import.meta.glob("../../../../../instructions_and_data/scenarios/s[0-9].json", {
  eager: true,
  import: "default",
}) as Loaded;

export const planFiles = import.meta.glob("../../../../outputs/trip_plan_s[0-9].json", {
  eager: true,
  import: "default",
}) as Loaded;

export const traceFiles = import.meta.glob("../../../../outputs/trace_s[0-9].json", {
  eager: true,
  import: "default",
}) as Loaded;

/** Small evidence files used only to find which recorded run produced each submitted output. */
export const evidencePlanFiles = import.meta.glob("../../../../stage4-travel-agent/evidence/run*/s[0-9]/trip_plan_s[0-9].json", {
  eager: true,
  import: "default",
}) as Loaded;

export const evidenceTraceFiles = import.meta.glob("../../../../stage4-travel-agent/evidence/run*/s[0-9]/trace_s[0-9].json", {
  eager: true,
  import: "default",
}) as Loaded;

/** Large recorded files load on demand. */
export const runLogFiles = import.meta.glob("../../../../stage4-travel-agent/evidence/run*/s[0-9]/run_log.json", {
  import: "default",
}) as Lazy;

export const decisionFiles = import.meta.glob("../../../../stage4-travel-agent/evidence/run*/s[0-9]/decisions.json", {
  import: "default",
}) as Lazy;

export const runSummaryFiles = import.meta.glob("../../../../stage4-travel-agent/evidence/run*/s[0-9]/run_summary.json", {
  import: "default",
}) as Lazy;

export const worldFiles = {
  transport: import.meta.glob("../../../../../instructions_and_data/data/transport.json", { eager: true, import: "default" }) as Loaded,
  hotels: import.meta.glob("../../../../../instructions_and_data/data/hotels.json", { eager: true, import: "default" }) as Loaded,
  activities: import.meta.glob("../../../../../instructions_and_data/data/activities.json", { eager: true, import: "default" }) as Loaded,
  rules: import.meta.glob("../../../../../instructions_and_data/data/rules.json", { eager: true, import: "default" }) as Loaded,
};

export const EVIDENCE_PREFIX = "../../../../stage4-travel-agent/evidence";

export function only(files: Loaded, label: string): unknown {
  const values = Object.values(files);
  if (values.length !== 1) throw new Error(`Expected exactly one ${label} file, found ${values.length}`);
  return values[0];
}
