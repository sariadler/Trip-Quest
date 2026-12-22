import { describe, expect, it } from "vitest";
import { catalog, getBundle, loadRecordedExecution } from "./data/adapter";
import { isolateTokens } from "./components/HebrewText";
import { windowStart } from "./components/replay/ReplayPanel";
import { buildReplay, shortStepLabel, trackDestination } from "./data/replay";
import { buildItinerary, formatSpan, minutesBetween } from "./data/itinerary";
import { scenarioFacts, titleWithoutNumber } from "./data/summary";
import { travelerProfile } from "./data/profile";
import { world } from "./data/world";

describe("Hebrew isolation", () => {
  it("keeps amounts, dates and ID lists as left-to-right tokens", () => {
    const parts = isolateTokens("התקציב 17,000 ₪ והמלון H-ETH-1, H-ETH-2 ביום 2027-03-11.");
    const ltr = parts.filter((p) => p.ltr).map((p) => p.text);
    expect(ltr).toEqual(["17,000", "₪", "H-ETH-1, H-ETH-2", "2027-03-11"]);
    expect(parts.map((p) => p.text).join("")).toBe("התקציב 17,000 ₪ והמלון H-ETH-1, H-ETH-2 ביום 2027-03-11.");
  });
});

describe("compact replay window", () => {
  it("always keeps the current step inside three consecutive steps", () => {
    for (const total of [1, 2, 3, 4, 8, 29]) {
      for (let index = 0; index < total; index++) {
        const start = windowStart(index, total);
        expect(start).toBeGreaterThanOrEqual(0);
        expect(start + Math.min(3, total)).toBeLessThanOrEqual(total);
        expect(index).toBeGreaterThanOrEqual(start);
        expect(index).toBeLessThan(start + Math.min(3, total));
      }
    }
  });
});

describe("hero preview follows the recorded plan", () => {
  it("maps replay tracks to destinations and flags alternatives of an infeasible plan", async () => {
    const feasible = catalog.bundles.find((b) => b.plan.status === "feasible");
    const infeasible = catalog.bundles.find((b) => b.plan.status === "infeasible");
    expect(feasible && infeasible).toBeTruthy();
    if (!feasible || !infeasible) return;
    expect(trackDestination("scenario", feasible.plan)).toBeNull();
    expect(trackDestination("ATH:passport", infeasible.plan)).toEqual({ code: "ATH", alternative: true });
    const main = trackDestination("main", feasible.plan);
    expect(main?.alternative).toBe(false);

    const replay = buildReplay(await loadRecordedExecution(infeasible));
    for (const step of replay.steps) {
      const target = trackDestination(step.track, infeasible.plan);
      // A destination of an infeasible plan is never presented as the approved one.
      if (target) expect(target.alternative).toBe(true);
      expect(shortStepLabel(step).length).toBeGreaterThan(5);
    }
  });
});

describe("traveler labels come from the scenario file", () => {
  it("derives a label and reason for every traveler of every scenario", () => {
    for (const bundle of catalog.bundles) {
      for (const traveler of bundle.scenario.travelers) {
        const { focus } = travelerProfile(traveler, bundle.scenario, world);
        expect(focus.label.length).toBeGreaterThan(2);
        expect(focus.reason.length).toBeGreaterThan(2);
      }
    }
    const s4 = getBundle("s4");
    const ran = s4?.scenario.travelers.find((t) => t.id === "ran");
    expect(s4 && ran && travelerProfile(ran, s4.scenario, world).focus.label).toBe("Budget");
  });

  it("has a short title without a scenario number for every scenario", () => {
    for (const bundle of catalog.bundles) expect(scenarioFacts(bundle).title).not.toMatch(/^Scenario |^תרחיש /);
  });
});

describe("itinerary", () => {
  it("keeps every day, sorts by start time and adds up to the verified activity budget", () => {
    for (const bundle of catalog.bundles) {
      const plans = bundle.plan.status === "feasible" ? [bundle.plan] : bundle.plan.alternatives;
      for (const plan of plans) {
        const days = buildItinerary(plan, world);
        expect(days).toHaveLength(plan.days.length);
        for (const day of days) {
          const starts = day.items.map((i) => i.start);
          expect([...starts].sort()).toEqual(starts);
          for (const item of day.items) expect(item.minutes).toBeGreaterThan(0);
        }
        expect(days.reduce((sum, d) => sum + d.total, 0)).toBe(plan.budget.by_category.activities);
      }
    }
  });

  it("formats spans and strips the scenario number from Hebrew titles", () => {
    expect(minutesBetween("13:30", "16:30")).toBe(180);
    expect(formatSpan(90)).toBe("1 h 30 min");
    expect(formatSpan(180)).toBe("3 h");
    expect(titleWithoutNumber("תרחיש 4: דרישות ההנהלה")).toBe("דרישות ההנהלה");
    expect(titleWithoutNumber("בלי מספר")).toBe("בלי מספר");
  });
});
