import { afterEach, describe, expect, it } from "vitest";
import { comparisonPoints } from "./data/explain";
import { setLang } from "./i18n/core";

afterEach(() => setLang("en"));

/** Sentences as written by `hebrew.comparison_note` (tests/test_candidate_evaluation.py pins the format). */
const TRADEOFF = "אושר; בהשוואה למועמד מסבב 2: טוב יותר במדדים: סך ההשתתפויות; פחות טוב במדדים: רצונות שלא נענו, חריגה מתקציב הקבוצה";
const WORSE = "חוזר למועמד שאומת בסבב 1: אושר; בהשוואה למועמד מסבב 3: טוב יותר במדדים: ימים מלאים בלי פעילות, ולא פחות טוב באף מדד";

describe("candidate comparison in an approve step", () => {
  it("is explained with the recorded criteria only", () => {
    setLang("en");
    expect(comparisonPoints(TRADEOFF)).toEqual([
      { tone: "note", text: "Compared with the round 2 candidate: better on total participations; worse on unmet wishes, group budget overrun." },
    ]);
    expect(comparisonPoints(WORSE)[0].text).toBe(
      "Compared with the round 3 candidate: better on full days without an activity, and worse on nothing.",
    );
  });

  it("keeps the Hebrew labels in Hebrew and ignores unknown wording", () => {
    setLang("he");
    expect(comparisonPoints(TRADEOFF)[0].text).toContain("סך ההשתתפויות");
    expect(comparisonPoints("בהשוואה למועמד מסבב 2: טוב יותר במדדים: משהו אחר, ולא פחות טוב באף מדד")).toEqual([]);
    expect(comparisonPoints("אושר בלי השוואה")).toEqual([]);
  });
});
