import { afterEach, describe, expect, it } from "vitest";
import { catalog, isFeasible, loadRecordedExecution } from "./data/adapter";
import { destinationConflicts } from "./data/conflicts";
import { humanizeIds } from "./data/humanize";
import { buildReplay } from "./data/replay";
import { setLang } from "./i18n/core";

afterEach(() => setLang("en"));

const infeasible = catalog.bundles.filter((b) => !isFeasible(b.plan));

describe("destination conflict cards", () => {
  it("has at least one infeasible scenario to describe", () => {
    expect(infeasible.length).toBeGreaterThan(0);
  });

  it("makes one card per recorded violation, each tied to a destination and a rule", () => {
    for (const bundle of infeasible) {
      if (isFeasible(bundle.plan)) continue;
      const cards = destinationConflicts(bundle.plan, bundle.scenario);
      expect(cards).toHaveLength(bundle.plan.violated_constraints.length);
      for (const card of cards) {
        expect(card.code, card.recorded).not.toBeNull();
        expect(card.kinds).not.toContain("other");
        expect(card.text.length).toBeGreaterThan(10);
      }
    }
  });

  it("derives the passport figures from the rules and the traveler's passport", () => {
    for (const bundle of infeasible) {
      if (isFeasible(bundle.plan)) continue;
      const passport = destinationConflicts(bundle.plan, bundle.scenario).find((card) => card.kinds.includes("passport"));
      if (!passport) continue;
      expect(passport.text).toContain("Yael");
      expect(passport.figures.map((f) => f.value).join(" ")).toContain("20 May 2027");
      expect(passport.figures.map((f) => f.value).join(" ")).toContain("11 Jun 2027");
    }
  });

  it("adds the recorded budget facts once the run is loaded, and stays valid without it", async () => {
    for (const bundle of infeasible) {
      if (isFeasible(bundle.plan) || !bundle.recordedRun) continue;
      const without = destinationConflicts(bundle.plan, bundle.scenario).find((card) => card.kinds.includes("group_budget"));
      const replay = buildReplay(await loadRecordedExecution(bundle));
      const withRun = destinationConflicts(bundle.plan, bundle.scenario, replay).find((card) => card.kinds.includes("group_budget"));
      expect(without?.figures.length).toBeGreaterThan(0);
      expect(withRun?.figures.map((f) => f.value).join(" ")).toContain("₪21,305");
    }
  });
});

describe("catalog IDs in recorded text", () => {
  it("are replaced by item names and unknown IDs are left alone", () => {
    expect(humanizeIds("ב-A-ETH-03 (40 מדרגות) יש יותר מדרגות", "en")).toBe("«Underwater Observatory» (40 מדרגות) יש יותר מדרגות");
    expect(humanizeIds("המלון (H-ATH-3) לא שקט", "en")).toBe("המלון (Hostel Monastiraki) לא שקט");
    expect(humanizeIds("X-ZZZ-99", "en")).toBe("X-ZZZ-99");
  });
});
