import { describe, expect, it } from "vitest";
import { analyzePlan } from "./analysis";
import { DataError, buildCatalog, catalog, isFeasible, loadRecordedExecution, parsePlan, parseTrace } from "./adapter";
import { buildReplay } from "./replay";
import { recordedText } from "../i18n/content";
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

  it("matches the selected recorded run for each submitted scenario", () => {
    expect(catalog.bundles.map((bundle) => [bundle.id, bundle.recordedRun?.runId])).toEqual([
      ["s1", "run13"],
      ["s2", "run19"],
      ["s3", "run18"],
      ["s4", "run18"],
    ]);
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
    const s4 = catalog.bundles.find((b) => b.id === "s4")!;
    const replay = buildReplay(await loadRecordedExecution(s4));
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

/**
 * Outputs recorded before the final-assembly guard for budget overruns and accommodation splits existed.
 * Their plans pass the official validator, but their tradeoffs do not state every overrun or split
 * (for example the personal overrun of the London alternative). Any newer run must.
 */
const BEFORE_DISCLOSURE_GUARD = new Set(["run1", "run2", "run3", "run4", "run5"]);

function allBodies() {
  return catalog.bundles.flatMap((bundle) =>
    (isFeasible(bundle.plan) ? [bundle.plan] : bundle.plan.alternatives).map((body, i) => ({ bundle, body, label: `${bundle.id} #${i + 1}` })),
  );
}

describe("budget overruns and accommodation splits are visible in both languages", () => {
  it("states every group and personal overrun of every submitted plan, in Hebrew and in English", () => {
    for (const { bundle, body, label } of allBodies()) {
      if (!bundle.recordedRun || BEFORE_DISCLOSURE_GUARD.has(bundle.recordedRun.runId)) continue;
      const analysis = analyzePlan(body, bundle.scenario, world);
      const texts = body.tradeoffs.flatMap((item) => [item.issue, item.decision, item.reason]);
      const both = (hebrew: string) => [hebrew, recordedText(hebrew, "en").text].join(" | ");
      const he = texts.join(" | ");
      const en = texts.map((text) => recordedText(text, "en").text).join(" | ");
      const money = (value: number) => `₪${value.toLocaleString("en-US")}`;

      const groupLimit = bundle.scenario.group_budget_ils;
      if (body.budget.total > groupLimit) {
        expect(he, `${label} group overrun (he)`).toContain(`חריגה של ${body.budget.total - groupLimit} ₪`);
        expect(en, `${label} group overrun (en)`).toContain(`excess: ${money(body.budget.total - groupLimit)}`);
      }
      for (const row of analysis.travelers) {
        const cap = row.traveler.personal_budget_ils;
        if (cap === null || row.costs.total <= cap) continue;
        expect(he, `${label} personal overrun of ${row.traveler.id} (he)`).toContain(`חריגה של ${row.costs.total - cap} ₪`);
        expect(en, `${label} personal overrun of ${row.traveler.id} (en)`).toContain(`excess: ${money(row.costs.total - cap)}`);
        expect(both(he)).toBeTruthy();
      }
    }
  });

  it("records a group split between hotels as a tradeoff with the verified assignments (runs after the guard)", () => {
    for (const { bundle, body, label } of allBodies()) {
      if (!bundle.recordedRun || BEFORE_DISCLOSURE_GUARD.has(bundle.recordedRun.runId)) continue;
      const hotels = new Set(body.lodging.map((stay) => stay.hotel_id));
      if (hotels.size < 2) continue;
      const split = body.tradeoffs.find((item) => item.issue.startsWith("הקבוצה לא ישנה באותו מלון"));
      expect(split, `${label} split tradeoff`).toBeDefined();
      for (const stay of body.lodging) expect(split!.issue, label).toContain(stay.hotel_id);
      expect(recordedText(split!.issue, "en").original, `${label} split translated`).toBe(false);
    }
  });
});
