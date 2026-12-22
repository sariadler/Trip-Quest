import { describe, expect, it } from "vitest";
import { recordedText } from "./content";
import { RECORDED_EN } from "./recorded.en";
import samples from "./template_samples.json";
import { translateTemplate } from "./templates";

/** Samples are written by the real Python template functions (tests/test_frontend_template_fixture.py). */
const HEBREW = /[\u0590-\u05FF]/;
const numbers = (text: string): string[] => (text.replace(/(\d),(\d{3})/g, "$1$2").match(/\d+/g) ?? []).sort();

describe("English versions of the templated Hebrew sentences", () => {
  it("has samples for every group of templates", () => {
    const labels = (samples as { label: string }[]).map((s) => s.label).join(" ");
    for (const part of ["RELAXED_BUDGET", "RELAXED_PERSONAL_BUDGET_RAN", "SPLIT_NO_NOTE", "SPLIT_WITH_NOTE", "WISH_QUIET", "PARTICIPATION", "CLAUSE_", "BLOCKER_"]) {
      expect(labels).toContain(part);
    }
  });

  it.each((samples as { label: string; hebrew: string }[]).map((s) => [s.label, s.hebrew]))("%s is translated exactly", (_label, hebrew) => {
    const english = translateTemplate(hebrew);
    expect(english, hebrew).not.toBeNull();
    // Every number in the Hebrew sentence reaches the English one, and nothing else is invented.
    expect(numbers(english!), hebrew).toEqual(numbers(hebrew));
    // Names, cities and fixed phrases are translated; only a quoted agent note keeps its original wording.
    const withoutQuote = english!.replace(/“[^”]*”/g, "");
    expect(HEBREW.test(withoutQuote), english!).toBe(false);
    // The shared entry point returns the translation, flagged as not original.
    expect(recordedText(hebrew, "en")).toEqual({ text: RECORDED_EN[hebrew] ?? english, original: false });
    expect(recordedText(hebrew, "he")).toEqual({ text: hebrew, original: true });
  });

  it("states every group and personal overrun with its amounts", () => {
    const issue = (samples as { label: string; hebrew: string }[]).find((s) => s.label === "RELAXED_PERSONAL_BUDGET_RAN.issue")!;
    const text = translateTemplate(issue.hebrew)!;
    expect(text).toMatch(/^Ran’s personal cost is ₪[\d,]+, above the personal cap of ₪500 \(excess: ₪[\d,]+\)$/);
    const group = (samples as { label: string; hebrew: string }[]).find((s) => s.label === "RELAXED_BUDGET.decision")!;
    expect(translateTemplate(group.hebrew)).toMatch(/Noa’s approval to exceed the group budget, and to exceed the personal cap of: Ran \(₪[\d,]+\)/);
  });

  it("quotes an agent note without translating it and labels it as unverified", () => {
    const sample = (samples as { label: string; hebrew: string }[]).find((s) => s.label === "SPLIT_WITH_NOTE.reason")!;
    const text = translateTemplate(sample.hebrew)!;
    expect(text).toContain("“Dana needs a hotel with at most 10 steps.”");
    expect(text).toContain("not verified separately");
  });

  it("does not translate sentences that are not known templates", () => {
    expect(translateTemplate("הקבוצה נשארת יחד כי כולם אוהבים חופים")).toBeNull();
    expect(translateTemplate("החלופה עולה הרבה מאוד ₪")).toBeNull();
    expect(recordedText("נועה, מה נבחר?", "en")).toEqual({ text: "נועה, מה נבחר?", original: true });
  });

  it("refuses a partly known sentence instead of mixing languages", () => {
    expect(translateTemplate("דנה לא משתתף/ת ב-1 מתוך 12 הפעילויות; ועוד משהו לא מוכר")).toBeNull();
  });
});
