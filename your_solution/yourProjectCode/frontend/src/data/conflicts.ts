import { formatDate, formatMoney } from "./analysis";
import { passportRestrictions } from "./passport";
import type { Replay } from "./replay";
import type { InfeasiblePlan, Scenario } from "./types";
import { destinationName, travelerLabel } from "./vocab";
import { world } from "./world";
import { t } from "../i18n/core";

/**
 * One card per destination that cannot be planned as requested.
 *
 * The reason of each destination comes from structured facts, not from parsing prose:
 *  - the rules and the scenario (passport validity, abroad-only),
 *  - the recorded screening facts of the run, when they are available (budget figures),
 *  - the `relaxes` of the alternative that was prepared for that destination (fallback).
 * The recorded Hebrew sentence is only used to tell which destination a sentence is about and as the full text.
 */

export type ConflictKind = "abroad_only" | "passport" | "group_budget" | "personal_budget" | "other";

export interface ConflictFigure {
  label: string;
  value: string;
  /** Draws the figure in the warning colour. */
  emphasis?: boolean;
}

export interface DestinationConflict {
  code: string | null;
  kinds: ConflictKind[];
  title: string;
  text: string;
  figures: ConflictFigure[];
  /** The original recorded sentence, shown in the full explanation. */
  recorded: string;
}

interface Blocker {
  code: string;
  traveler_ids?: string[];
  facts?: Record<string, unknown>;
}

interface Screened {
  blockers?: Blocker[];
}

const DAY = { day: "numeric", month: "short", year: "numeric" } as const;
const day = (iso: string) => formatDate(iso, DAY);

/** The destination code a recorded sentence is about, taken from its "(CODE)" marker. */
function codeOf(line: string): string | null {
  const match = /\(([A-Z]{3})\)/.exec(line);
  return match && world.destinations[match[1]] ? match[1] : null;
}

/** The recorded screening facts by destination, when the run is loaded. */
function screeningOf(replay: Replay | undefined): Record<string, Screened> {
  if (!replay) return {};
  for (const step of replay.steps) {
    for (const evidence of step.evidence) {
      const destinations = evidence.details?.destinations;
      if (destinations && typeof destinations === "object") return destinations as Record<string, Screened>;
    }
  }
  return {};
}

const KIND_OF_CODE: Record<string, ConflictKind> = {
  ABROAD_ONLY: "abroad_only",
  PASSPORT_INVALID: "passport",
  GROUP_BUDGET: "group_budget",
  PERSONAL_BUDGET: "personal_budget",
};

const KIND_OF_RELAX: Record<string, ConflictKind> = {
  abroad_only: "abroad_only",
  passport: "passport",
  budget: "group_budget",
};

function uniq<T>(values: T[]): T[] {
  return [...new Set(values)];
}

export function destinationConflicts(plan: InfeasiblePlan, scenario: Scenario, replay?: Replay): DestinationConflict[] {
  const screening = screeningOf(replay);

  return plan.violated_constraints.map((line): DestinationConflict => {
    const code = codeOf(line);
    const alternative = code ? plan.alternatives.find((alt) => alt.destination === code) : undefined;
    const blockers = code ? (screening[code]?.blockers ?? []) : [];

    const kinds: ConflictKind[] = uniq(
      blockers.length > 0
        ? blockers.map((b) => KIND_OF_CODE[b.code] ?? "other")
        : (alternative?.relaxes.map((r) => KIND_OF_RELAX[r]).filter(Boolean) ?? []),
    );
    if (kinds.length === 0) kinds.push("other");

    const figures: ConflictFigure[] = [];
    const reasons: string[] = [];
    const dest = code ? destinationName(code) : "";
    let title = t("inf.card.other.title");

    if (kinds.includes("abroad_only")) {
      title = t("inf.card.abroad.title");
      reasons.push(t("inf.card.abroad.text", { dest }));
      figures.push({ label: t("inf.fig.destination"), value: t("inf.fig.domestic"), emphasis: true }, { label: t("inf.fig.requirement"), value: t("inf.fig.abroadOnly") });
    }

    if (kinds.includes("passport") && code) {
      title = t("inf.card.passport.title");
      const affected = scenario.travelers
        .map((traveler) => ({ traveler, rule: passportRestrictions(traveler, scenario, world.destinations).find((r) => r.destination === code) }))
        .filter((entry) => entry.rule);
      const names = affected.map((entry) => travelerLabel(entry.traveler.id)).join(", ");
      reasons.push(t("inf.card.passport.text", { dest, names }));
      for (const { traveler, rule } of affected) {
        if (!rule) continue;
        figures.push({ label: t("inf.fig.passportOf", { name: travelerLabel(traveler.id) }), value: t("inf.fig.passportValue", { expires: day(rule.expires) }), emphasis: true });
        figures.push({ label: t("inf.fig.requiredUntil"), value: day(rule.required) });
      }
    }

    if (kinds.includes("group_budget")) {
      title = t("inf.card.budget.title");
      const facts = blockers.find((b) => b.code === "GROUP_BUDGET")?.facts;
      const cost = Number(facts?.min_logistics_total_ils);
      const budget = Number(facts?.group_budget_ils ?? scenario.group_budget_ils);
      if (Number.isFinite(cost)) {
        reasons.push(t("inf.card.budget.text", { dest, cost: formatMoney(cost), budget: formatMoney(budget) }));
        figures.push(
          { label: t("inf.fig.cheapest"), value: formatMoney(cost), emphasis: true },
          { label: t("inf.fig.budget"), value: formatMoney(budget) },
          { label: t("inf.fig.over"), value: formatMoney(cost - budget) },
        );
      } else {
        reasons.push(t("inf.card.budget.textShort", { dest, budget: formatMoney(scenario.group_budget_ils) }));
        figures.push({ label: t("inf.fig.budget"), value: formatMoney(scenario.group_budget_ils) });
        if (alternative) figures.push({ label: t("inf.fig.planCost"), value: formatMoney(alternative.budget.total), emphasis: true });
      }
    }

    if (kinds.includes("personal_budget")) {
      title = kinds.length > 1 ? t("inf.card.several.title") : t("inf.card.personal.title");
      for (const blocker of blockers.filter((b) => b.code === "PERSONAL_BUDGET")) {
        const who = (blocker.traveler_ids ?? []).map(travelerLabel).join(", ");
        const cost = Number(blocker.facts?.min_personal_logistics_ils);
        const cap = Number(blocker.facts?.personal_budget_ils);
        reasons.push(t("inf.card.personal.text", { dest, names: who }));
        if (Number.isFinite(cost) && Number.isFinite(cap)) {
          figures.push({ label: t("inf.fig.personalOf", { name: who }), value: formatMoney(cost), emphasis: true }, { label: t("inf.fig.cap"), value: formatMoney(cap) });
        }
      }
    }

    if (kinds.length > 1 && !kinds.includes("personal_budget")) title = t("inf.card.several.title");
    if (kinds.includes("other") && reasons.length === 0) reasons.push(t("inf.card.other.text"));

    return { code, kinds, title, text: reasons.join(" "), figures, recorded: line };
  });
}
