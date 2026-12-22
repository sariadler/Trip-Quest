import { describe, expect, it } from "vitest";
import { analyzePlan } from "./analysis";
import { DataError, buildCatalog, catalog, isFeasible, loadRecordedExecution, parsePlan, parseTrace } from "./adapter";
import { buildReplay } from "./replay";
import { world } from "./world";
import type { PlanBody } from "./types";

describe("catalog built from the real project files", () => {
  it("loads all four official scenarios without problems", () => {
    expect(catalog.problems).toEqual([]);
    expect(catalog.bundles.map((b) => b.id)).toEqual(["s1", "s2", "s3", "s4"]);
  });

  it("links every submitted output to the recorded run that produced it", () => {
    for (const bundle of catalog.bundles) expect(bundle.recordedRun, bundle.id).not.toBeNull();
  });

  it("reports missing outputs instead of inventing them", () => {
    const result = buildCatalog({ scenarios: { "s1.json": catalog.bundles[0].scenario }, plans: {}, traces: {}, evidencePlans: {}, evidenceTraces: {} });
    expect(result.bundles).toEqual([]);
    expect(result.problems[0]).toMatch(/missing trip plan/);
  });

  it("rejects malformed files with a clear error", () => {
    expect(() => parsePlan({ scenario_id: "x", status: "maybe" }, "plan.json")).toThrow(DataError);
    expect(() => parseTrace([{ step: 1, agent: "robot", action: "propose", summary: "x", round: 1 }], "trace.json")).toThrow(/unknown agent/);
  });
});

describe("recorded replay", () => {
  for (const bundle of catalog.bundles) {
    it(`${bundle.id}: replay steps are exactly the official trace`, async () => {
      const replay = buildReplay(await loadRecordedExecution(bundle));
      expect(replay.steps.length).toBe(bundle.trace.length);
      replay.steps.forEach((step, i) => {
        const official = bundle.trace[i];
        expect([step.agent, step.action, step.round, step.summary]).toEqual([official.agent, official.action, official.round, official.summary]);
      });
      expect(replay.steps.every((s, i) => i === 0 || s.offsetSeconds >= replay.steps[i - 1].offsetSeconds)).toBe(true);
    });
  }

  it("attaches recorded engine violations to vetoes", async () => {
    const s2 = catalog.bundles.find((b) => b.id === "s2")!;
    const replay = buildReplay(await loadRecordedExecution(s2));
    const veto = replay.steps.find((s) => s.action === "veto")!;
    expect(veto.evidence.some((e) => e.violations.length > 0)).toBe(true);
  });

  it("attaches the recorded model rationale to orchestrator decisions", async () => {
    const s2 = catalog.bundles.find((b) => b.id === "s2")!;
    const replay = buildReplay(await loadRecordedExecution(s2));
    const withRationale = replay.steps.filter((s) => s.rationale);
    expect(withRationale.length).toBeGreaterThan(0);
    expect(withRationale.every((s) => s.agent === "travel_agent")).toBe(true);
  });
});

describe("plan analysis", () => {
  for (const bundle of catalog.bundles) {
    const bodies: [string, PlanBody][] = isFeasible(bundle.plan)
      ? [["plan", bundle.plan]]
      : bundle.plan.alternatives.map((alt, i): [string, PlanBody] => [`alternative ${i + 1}`, alt]);
    for (const [label, body] of bodies) {
      it(`${bundle.id} ${label}: per-traveler costs add up to the verified budget`, () => {
        const analysis = analyzePlan(body, bundle.scenario, world);
        expect(analysis.reconciles).toBe(true);
        expect(analysis.computedTotal).toBe(body.budget.total);
      });
    }
  }
});
