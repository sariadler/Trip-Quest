import { describe, expect, it } from "vitest";
import { catalog, loadRecordedExecution } from "./data/adapter";
import { buildReplay } from "./data/replay";
import { outcomeOf, scenarioFacts } from "./data/summary";
import { parseRoute } from "./router";

describe("router", () => {
  it("maps hash paths to routes", () => {
    expect(parseRoute("")).toEqual({ name: "home", section: null });
    expect(parseRoute("#/scenarios")).toEqual({ name: "home", section: "scenarios" });
    expect(parseRoute("#/scenario/s3")).toEqual({ name: "scenario", id: "s3" });
    expect(parseRoute("#/replay/s4/")).toEqual({ name: "replay", id: "s4" });
    expect(parseRoute("#/unknown").name).toBe("notfound");
  });
});

describe("scenario summaries", () => {
  it("describes every real scenario without inventing data", () => {
    expect(catalog.problems).toEqual([]);
    for (const bundle of catalog.bundles) {
      const facts = scenarioFacts(bundle);
      expect(facts.title.length).toBeGreaterThan(3);
      expect(facts.constraints.some((c) => c.startsWith("All "))).toBe(true);
      const outcome = outcomeOf(bundle);
      expect(outcome.kind).toBe(bundle.plan.status);
    }
  });
});

describe("replay of recorded runs", () => {
  it("replays every scenario and ends the infeasible one with the escalation to Noa", async () => {
    for (const bundle of catalog.bundles) {
      const replay = buildReplay(await loadRecordedExecution(bundle));
      expect(replay.steps.length).toBe(bundle.trace.length);
    }
    const infeasible = catalog.bundles.find((b) => b.plan.status === "infeasible");
    if (infeasible) {
      const replay = buildReplay(await loadRecordedExecution(infeasible));
      const last = replay.steps[replay.steps.length - 1];
      expect(last.action).toBe("escalate");
      expect(last.recipient).toBe("noa");
    }
  });
});
