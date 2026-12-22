import { scenarioText } from "../i18n/content";
import { t } from "../i18n/core";
import type { ScenarioBundle } from "./adapter";
import { isFeasible } from "./adapter";
import { formatDate, formatMoney, nightsOf } from "./analysis";
import { destinationName, relaxLabel, travelerLabel } from "./vocab";

/** One-line facts about a scenario and what the agents decided, all derived from the files. */
export interface ScenarioFacts {
  number: string;
  title: string;
  story: string;
  /** True when title and story are an English translation of the original Hebrew. */
  translated: boolean;
  dates: string;
  nights: number;
  groupBudget: string;
  constraints: string[];
}

/** "תרחיש 4: דרישות ההנהלה" -> "דרישות ההנהלה". The number is already shown as the "Scenario 4" label. */
export function titleWithoutNumber(title: string): string {
  return title.replace(/^\s*תרחיש\s*\d+\s*[:：\-–]\s*/, "").trim() || title;
}

export function scenarioFacts(bundle: ScenarioBundle): ScenarioFacts {
  const { scenario } = bundle;
  const constraints: string[] = [];
  if (scenario.abroad_only) constraints.push(t("sc.rule.abroad"));
  constraints.push(t("sc.rule.everyone", { n: scenario.travelers.length }));
  for (const traveler of scenario.travelers) {
    if (traveler.personal_budget_ils !== null) constraints.push(t("sc.rule.cap", { name: travelerLabel(traveler.id), amount: formatMoney(traveler.personal_budget_ils) }));
  }
  const start = formatDate(scenario.trip.start_date, { day: "numeric", month: "short" });
  const end = formatDate(scenario.trip.end_date, { day: "numeric", month: "short", year: "numeric" });
  const text = scenarioText(bundle.id, { title: titleWithoutNumber(scenario.title), story: scenario.story });
  return {
    number: bundle.id.slice(1),
    title: text.title,
    story: text.story,
    translated: text.translated,
    dates: `${start} – ${end}`,
    nights: nightsOf(scenario),
    groupBudget: formatMoney(scenario.group_budget_ils),
    constraints,
  };
}

export interface Outcome {
  kind: "feasible" | "infeasible";
  destinationCode: string | null;
  /** Names of the rules the alternatives relax, for example "Group budget". */
  relaxed: string[];
  destination: string | null;
  total: number | null;
}

export function outcomeOf(bundle: ScenarioBundle): Outcome {
  const plan = bundle.plan;
  if (isFeasible(plan)) {
    return { kind: "feasible", destinationCode: plan.destination, destination: destinationName(plan.destination), total: plan.budget.total, relaxed: [] };
  }
  const relaxed = [...new Set(plan.alternatives.flatMap((a) => a.relaxes))].map(relaxLabel);
  return { kind: "infeasible", destinationCode: null, destination: null, total: null, relaxed };
}
