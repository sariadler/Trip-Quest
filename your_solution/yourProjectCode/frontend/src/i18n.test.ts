import { afterEach, describe, expect, it } from "vitest";
import { catalog, loadRecordedExecution, parsePlan, parseTrace } from "./data/adapter";
import { evidencePlanFiles, evidenceTraceFiles } from "./data/raw";
import { explainStep, type ExplainContext } from "./data/explain";
import { addMonths, passportRestrictions } from "./data/passport";
import { scenarioBrief, travelerProfile, travelerSummaryLine } from "./data/profile";
import { buildReplay } from "./data/replay";
import { scenarioFacts } from "./data/summary";
import { world } from "./data/world";
import { recordedText, scenarioText, entityName } from "./i18n/content";
import { getLang, setLang, translate } from "./i18n/core";
import { en } from "./i18n/messages.en";
import { he } from "./i18n/messages.he";

afterEach(() => setLang("en"));

const placeholders = (text: string): string[] => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
const RAW_ID = /\b(?:A|H|T)-[A-Z]{3}-[A-Z0-9]+\b|\bDOC-[A-Z-]+\b/;

describe("central translations", () => {
  it("has a non-empty Hebrew text with the same placeholders for every English text", () => {
    for (const key of Object.keys(en) as (keyof typeof en)[]) {
      expect(he[key], key).toBeTruthy();
      // A singular form may drop the count ("one activity" needs no number in Hebrew); nothing else may differ.
      if (key.endsWith(".one")) expect(placeholders(en[key]), key).toEqual(expect.arrayContaining(placeholders(he[key])));
      else expect(placeholders(he[key]), key).toEqual(placeholders(en[key]));
    }
  });

  it("switches language, picks plural forms and falls back to English for unknown keys", () => {
    expect(translate("en", "itin.dayTotal", { count: 1, total: "₪10" })).toContain("1 activity");
    expect(translate("en", "itin.dayTotal", { count: 3, total: "₪10" })).toContain("3 activities");
    expect(translate("he", "itin.dayTotal", { count: 1, total: "₪10" })).toContain("פעילות אחת");
    setLang("he");
    expect(getLang()).toBe("he");
    expect(scenarioFacts(catalog.bundles[0]).title).toBe("יוצאים לדרך");
    setLang("en");
    expect(scenarioFacts(catalog.bundles[0]).title).toBe("Setting off");
  });

  it("names catalog entries in English and keeps the original Hebrew name in Hebrew", () => {
    expect(entityName("A-ATH-01", "האקרופוליס", "en")).toBe("The Acropolis");
    expect(entityName("A-ATH-01", "האקרופוליס", "he")).toBe("האקרופוליס");
    for (const [id, activity] of world.activities) expect(entityName(id, activity.name, "en"), id).not.toMatch(/[\u0590-\u05FF]/);
    for (const [id, hotel] of world.hotels) expect(entityName(id, hotel.name, "en"), id).not.toMatch(/[\u0590-\u05FF]/);
    for (const [id, transport] of world.transport) expect(entityName(id, transport.name, "en"), id).not.toMatch(/[\u0590-\u05FF]/);
  });

  it("translates the recorded result texts and never mismatches an unknown text", () => {
    const s4 = catalog.bundles.find((b) => b.id === "s4");
    if (!s4 || s4.plan.status !== "infeasible") throw new Error("scenario 4 should be infeasible");
    for (const line of [...s4.plan.violated_constraints, s4.plan.question_for_human]) {
      const english = recordedText(line, "en");
      expect(english.original).toBe(false);
      expect(english.text).not.toMatch(/[\u0590-\u05FF]/);
      expect(recordedText(line, "he")).toEqual({ text: line, original: true });
    }
    expect(recordedText("טקסט חדש", "en")).toEqual({ text: "טקסט חדש", original: true });
    for (const alt of s4.plan.alternatives) {
      for (const item of alt.tradeoffs) for (const field of [item.issue, item.decision, item.reason]) expect(recordedText(field, "en").original).toBe(false);
    }
    expect(scenarioText("s9", { title: "x", story: "y" }, "en").translated).toBe(false);
  });
});

describe("traveler facts and passport rules", () => {
  it("adds calendar months like the engine does", () => {
    expect(addMonths("2027-03-11", 3)).toBe("2027-06-11");
    expect(addMonths("2027-03-31", 3)).toBe("2027-06-30");
  });

  it("never shows Yael as having no limits: her passport rules out Athens in every scenario", () => {
    for (const bundle of catalog.bundles) {
      const yael = bundle.scenario.travelers.find((t) => t.id === "yael");
      if (!yael) throw new Error("Yael is missing");
      const restrictions = passportRestrictions(yael, bundle.scenario, world.destinations);
      expect(restrictions.map((r) => r.destination)).toEqual(["ATH"]);
      for (const lang of ["en", "he"] as const) {
        setLang(lang);
        const profile = travelerProfile(yael, bundle.scenario, world);
        expect(profile.destination).toHaveLength(1);
        expect(profile.mandatory).toHaveLength(0);
        expect(profile.focus.label).toBe(lang === "en" ? "Passport" : "דרכון");
        expect(travelerSummaryLine(yael, profile)).not.toMatch(/No special rules|ללא כללים מיוחדים/);
      }
    }
  });

  it("agrees with the rules engine: the required date matches the recorded screening", async () => {
    const s4 = catalog.bundles.find((b) => b.id === "s4");
    if (!s4) throw new Error("missing s4");
    const yael = s4.scenario.travelers.find((t) => t.id === "yael");
    expect(yael && passportRestrictions(yael, s4.scenario, world.destinations)[0].required).toBe("2027-06-11");
    const replay = buildReplay(await loadRecordedExecution(s4));
    const screening = replay.steps[0].evidence.find((e) => e.details?.destinations);
    const blocker = (screening?.details?.destinations as Record<string, { blockers: { facts: Record<string, string> }[] }>).ATH.blockers[0];
    expect(blocker.facts.required_valid_through).toBe("2027-06-11");
  });

  it("keeps mandatory rules, destination restrictions and preferences apart", () => {
    const s2 = catalog.bundles.find((b) => b.id === "s2");
    if (!s2) throw new Error("missing s2");
    const byId = (id: string) => {
      const traveler = s2.scenario.travelers.find((t) => t.id === id);
      if (!traveler) throw new Error(id);
      return travelerProfile(traveler, s2.scenario, world);
    };
    expect(byId("dana").mandatory[0].icon).toBe("steps");
    expect(byId("itai").mandatory[0].icon).toBe("food");
    expect(byId("itai").preferences[0].icon).toBe("nightlife");
    expect(byId("noa").mandatory).toHaveLength(0);
    expect(byId("noa").preferences.map((p) => p.icon)).toEqual(["quiet", "nature"]);
    const brief = scenarioBrief(s2.scenario, world);
    expect(brief.destination.some((line) => line.includes("Yael"))).toBe(true);
    expect(brief.preferences.some((line) => line.includes("Noa"))).toBe(true);
  });
});

describe("replay explanations", () => {
  const contextOf = (bundle: (typeof catalog.bundles)[number]): ExplainContext => ({ plan: bundle.plan, scenario: bundle.scenario, world });

  it("explains every step of every scenario in both languages without raw IDs", async () => {
    for (const bundle of catalog.bundles) {
      const replay = buildReplay(await loadRecordedExecution(bundle));
      for (const lang of ["en", "he"] as const) {
        setLang(lang);
        for (const step of replay.steps) {
          const explanation = explainStep(step, contextOf(bundle));
          const text = [explanation.what, explanation.why ?? "", ...explanation.points.map((p) => p.text)].join("\n");
          expect(explanation.what.length, `${bundle.id} step ${step.index} ${lang}`).toBeGreaterThan(10);
          expect(text, `${bundle.id} step ${step.index} ${lang}`).not.toMatch(RAW_ID);
          expect(text).not.toMatch(/\{\w+\}/);
          if (lang === "en") expect(explanation.what).not.toMatch(/[\u0590-\u05FF]/);
        }
      }
    }
  });

  it("groups repeated violations and keeps the real event order", async () => {
    const s2 = catalog.bundles.find((b) => b.id === "s2");
    if (!s2) throw new Error("missing s2");
    const planPath = Object.keys(evidencePlanFiles).find((path) => path.replaceAll("\\", "/").endsWith("evidence/run4/s2/trip_plan_s2.json"));
    const tracePath = Object.keys(evidenceTraceFiles).find((path) => path.replaceAll("\\", "/").endsWith("evidence/run4/s2/trace_s2.json"));
    if (!planPath || !tracePath) throw new Error("missing historical run4/s2 evidence");
    const historical = {
      ...s2,
      plan: parsePlan(evidencePlanFiles[planPath], planPath),
      trace: parseTrace(evidenceTraceFiles[tracePath], tracePath),
      recordedRun: { runId: "run4", scenarioId: "s2" },
    };
    const replay = buildReplay(await loadRecordedExecution(historical));
    const veto = replay.steps.find((s) => s.action === "veto");
    if (!veto) throw new Error("expected a veto");
    const recorded = veto.evidence.flatMap((e) => e.violations).filter((v) => v.code === "ACTIVITY_OVERLAP");
    expect(recorded.length).toBeGreaterThan(1);
    const overlapLines = explainStep(veto, contextOf(historical)).points.filter((p) => p.tone === "bad" && /overlap/.test(p.text));
    expect(overlapLines).toHaveLength(1);
    expect(overlapLines[0].text).toContain("everyone");
    expect(replay.steps.map((s) => s.seq)).toEqual([...replay.steps.map((s) => s.seq)].sort((a, b) => a - b));
  });

  it("explains the screening of scenario 4 from recorded facts and the escalation to Noa", async () => {
    const s4 = catalog.bundles.find((b) => b.id === "s4");
    if (!s4 || s4.plan.status !== "infeasible") throw new Error("missing s4");
    const replay = buildReplay(await loadRecordedExecution(s4));
    const first = explainStep(replay.steps[0], contextOf(s4));
    const joined = first.points.map((p) => p.text).join("\n");
    expect(joined).toContain("Yael");
    expect(joined).toContain("11 Jun 2027");
    expect(joined).toContain("₪21,305");
    const last = explainStep(replay.steps[replay.steps.length - 1], contextOf(s4));
    expect(last.what).toContain("Noa");
    expect(last.points).toHaveLength(s4.plan.alternatives.length);
    const passportApproval = replay.steps.find((s) => s.action === "approve" && s.track === "ATH:passport");
    if (!passportApproval) throw new Error("expected the passport alternative approval");
    expect(explainStep(passportApproval, contextOf(s4)).points.some((p) => /passport requirement has to be met/.test(p.text))).toBe(true);
  });
});
