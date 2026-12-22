import { t } from "../i18n/core";
import { entityName, wishLabel } from "../i18n/content";
import { formatDate, formatMoney } from "./analysis";
import { passportRestrictions, requiredValidThrough } from "./passport";
import type { Scenario, Traveler } from "./types";
import { destinationName, travelerLabel } from "./vocab";
import type { World } from "./world";

/**
 * What each traveler brings to a scenario, split into three clearly different kinds of limits:
 *  - mandatory: rules the plan may never break (walking limit, vegetarian food, personal budget);
 *  - destination-dependent: rules that only matter for some destinations (passport validity);
 *  - preferences: wishes that never block a plan; unmet ones become recorded trade-offs.
 * Everything is derived from the scenario file and rules.json.
 */

export type ProfileIcon = "steps" | "food" | "budget" | "passport" | "quiet" | "nature" | "nightlife" | "wish";

export interface ProfileItem {
  icon: ProfileIcon;
  text: string;
}

export interface TravelerProfile {
  mandatory: ProfileItem[];
  destination: ProfileItem[];
  preferences: ProfileItem[];
  /** One or two words for the traveler strip, plus the reason for the label. */
  focus: { label: string; reason: string };
  /** Destinations this traveler's passport rules out as things stand. */
  blockedDestinations: string[];
}

const WISH_ICON: Record<string, ProfileIcon> = { שקט: "quiet", טבע: "nature", "חיי לילה": "nightlife" };

const fullDate = { day: "numeric", month: "short", year: "numeric" } as const;

const wishText = (wish: string): string => t("profile.wish", { wish: wishLabel(wish) });

export function travelerProfile(traveler: Traveler, scenario: Scenario, world: World): TravelerProfile {
  const mandatory: ProfileItem[] = [];
  if (traveler.max_steps !== null) mandatory.push({ icon: "steps", text: t("profile.steps", { n: traveler.max_steps }) });
  if (traveler.dietary === "vegetarian") mandatory.push({ icon: "food", text: t("profile.vegetarian") });
  if (traveler.personal_budget_ils !== null) mandatory.push({ icon: "budget", text: t("profile.budget", { amount: formatMoney(traveler.personal_budget_ils) }) });

  const restrictions = passportRestrictions(traveler, scenario, world.destinations);
  const destination: ProfileItem[] = restrictions.map((r) => ({
    icon: "passport",
    text: t("profile.passportRestricts", {
      dest: destinationName(r.destination),
      required: formatDate(r.required, fullDate),
      expires: formatDate(r.expires, fullDate),
    }),
  }));

  const preferences: ProfileItem[] = traveler.wishes.map((wish) => ({ icon: WISH_ICON[wish] ?? "wish", text: wishText(wish) }));

  return {
    mandatory,
    destination,
    preferences,
    focus: focusOf(traveler, restrictions.length > 0),
    blockedDestinations: restrictions.map((r) => r.destination),
  };
}

function focusOf(traveler: Traveler, passportMatters: boolean): { label: string; reason: string } {
  if (passportMatters) return { label: t("focus.passport"), reason: t("profile.reason.passport", { date: formatDate(traveler.passport_expires, fullDate) }) };
  if (traveler.max_steps !== null) return { label: t("focus.accessibility"), reason: t("profile.reason.steps", { n: traveler.max_steps }) };
  if (traveler.personal_budget_ils !== null) return { label: t("focus.budget"), reason: t("profile.reason.budget", { amount: formatMoney(traveler.personal_budget_ils) }) };
  if (traveler.dietary === "vegetarian") return { label: t("focus.vegetarian"), reason: t("profile.reason.vegetarian") };
  if (traveler.wishes.length > 0) {
    const label = traveler.wishes.includes("טבע") ? t("focus.nature") : traveler.wishes.includes("שקט") ? t("focus.quiet") : t("focus.preferences");
    return { label, reason: t("profile.reason.wishes", { list: traveler.wishes.map((w) => wishLabel(w)).join(", ") }) };
  }
  return { label: t("focus.flexible"), reason: t("profile.reason.flexible") };
}

/** One short line for a compact traveler row: mandatory limits first, then destination limits, then preferences. */
export function travelerSummaryLine(traveler: Traveler, profile: TravelerProfile): string {
  const parts: string[] = [];
  if (traveler.max_steps !== null) parts.push(t("profile.reason.steps", { n: traveler.max_steps }));
  if (traveler.dietary === "vegetarian") parts.push(t("focus.vegetarian"));
  if (traveler.personal_budget_ils !== null) parts.push(t("profile.reason.budget", { amount: formatMoney(traveler.personal_budget_ils) }));
  for (const code of profile.blockedDestinations) parts.push(t("profile.summary.passport", { dest: destinationName(code) }));
  if (traveler.wishes.length > 0) parts.push(t("profile.reason.wishes", { list: traveler.wishes.map((w) => wishLabel(w)).join(", ") }));
  return parts.length > 0 ? parts.join(" · ") : t("profile.summary.noRules");
}

export interface ScenarioBrief {
  mandatory: string[];
  destination: string[];
  preferences: string[];
}

/** The rules of the whole scenario, grouped the same way as a traveler's profile. */
export function scenarioBrief(scenario: Scenario, world: World): ScenarioBrief {
  const mandatory: string[] = [t("brief.groupBudget", { amount: formatMoney(scenario.group_budget_ils) })];
  if (scenario.abroad_only) mandatory.push(t("brief.abroad"));
  mandatory.push(t("brief.everyone", { n: scenario.travelers.length }));
  for (const traveler of scenario.travelers) {
    const profile = travelerProfile(traveler, scenario, world);
    const name = travelerLabel(traveler.id);
    for (const item of profile.mandatory) mandatory.push(`${name}: ${item.text}`);
  }

  const destination: string[] = [];
  for (const code of scenario.destinations_allowed) {
    const rule = world.destinations[code];
    for (const docId of rule?.documents ?? []) {
      const doc = world.documents[docId];
      if (doc) destination.push(t("brief.doc", { doc: entityName(docId, doc.name), dest: destinationName(code), fee: formatMoney(doc.fee_pp_ils) }));
    }
    const required = requiredValidThrough(rule, scenario.trip.end_date);
    if (required) {
      for (const traveler of scenario.travelers) {
        if (traveler.passport_expires < required) {
          destination.push(
            t("brief.passportFor", {
              name: travelerLabel(traveler.id),
              dest: destinationName(code),
              required: formatDate(required, fullDate),
              expires: formatDate(traveler.passport_expires, fullDate),
            }),
          );
        }
      }
    }
  }

  const preferences = scenario.travelers.flatMap((traveler) => traveler.wishes.map((wish) => `${travelerLabel(traveler.id)}: ${wishLabel(wish)}`));
  return { mandatory, destination, preferences };
}
