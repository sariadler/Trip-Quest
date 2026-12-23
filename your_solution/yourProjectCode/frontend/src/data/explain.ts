import { TRAVELER_NAMES, entityName } from "../i18n/content";
import { getLang, t, translate } from "../i18n/core";
import type { MessageKey } from "../i18n/messages.en";
import { formatDate, formatMoney } from "./analysis";
import { passportRestrictions } from "./passport";
import type { Evidence, ReplayStep } from "./replay";
import type { EngineViolation, RelaxationName, Scenario, TripPlan } from "./types";
import { agentLabel, destinationName, recipientLabel, relaxLabel, travelerLabel } from "./vocab";
import type { World } from "./world";

/**
 * Plain-language explanation of a replay step.
 *
 * Every sentence is built from what was actually recorded: the structured fields of the run log
 * (violation codes, screening facts, decisions) and the IDs inside the recorded messages, which are
 * replaced by real names. Where the log does not say why something happened, no reason is given.
 * The original recorded messages stay available in the technical details of each step.
 */

export type PointTone = "ok" | "bad" | "note" | "info";

export interface Point {
  tone: PointTone;
  text: string;
}

export interface Explanation {
  /** What happened, in one sentence. */
  what: string;
  /** Why it happened, only when the recording says so. */
  why: string | null;
  /** Supporting facts: checks, violations, options. */
  points: Point[];
}

export interface ExplainContext {
  plan: TripPlan;
  scenario: Scenario;
  world: World;
}

const key = (value: string): MessageKey => value as MessageKey;
const day = (iso: string): string => formatDate(iso, { day: "numeric", month: "short" });
const fullDay = (iso: string): string => formatDate(iso, { day: "numeric", month: "short", year: "numeric" });
const when = (iso: string): string => day(iso);

function lower(text: string): string {
  return getLang() === "en" ? text.toLowerCase() : text;
}

function idsOf(text: string, pattern: RegExp): string[] {
  return [...text.matchAll(pattern)].map((m) => m[0]);
}

function hebrewNameToId(name: string): string | null {
  const found = Object.entries(TRAVELER_NAMES).find(([, names]) => names.he === name);
  return found ? found[0] : null;
}

// ---- Names ------------------------------------------------------------------------------------

function names(ctx: ExplainContext, ids: string[]): string[] {
  return ids.map((id) => {
    if (id.startsWith("A-")) return entityName(id, ctx.world.activities.get(id)?.name);
    if (id.startsWith("H-")) return entityName(id, ctx.world.hotels.get(id)?.name);
    if (id.startsWith("T-")) return entityName(id, ctx.world.transport.get(id)?.name);
    if (id.startsWith("DOC-")) return entityName(id, ctx.world.documents[id]?.name);
    return id;
  });
}

function peopleList(ctx: ExplainContext, ids: string[]): string {
  if (ids.length > 1 && ids.length === ctx.scenario.travelers.length) return t("x.list.all");
  return ids.map(travelerLabel).join(", ");
}

// ---- Screening (the scenario-level feasibility check) ---------------------------------------------

interface Blocker {
  code: string;
  traveler_ids?: string[];
  facts?: Record<string, unknown>;
}

interface ScreenedDestination {
  valid_package_exists?: boolean;
  cheapest_valid_package_total_ils?: number | null;
  min_logistics_total_ils?: number | null;
  blockers?: Blocker[];
}

function blockerText(code: string, destination: string, blocker: Blocker): string {
  const facts = blocker.facts ?? {};
  const who = (blocker.traveler_ids ?? []).map(travelerLabel).join(", ");
  switch (code) {
    case "ABROAD_ONLY":
      return t("x.block.abroad");
    case "PASSPORT_INVALID":
      return t("x.block.passport", {
        who,
        expires: fullDay(String(facts.passport_expires)),
        dest: destinationName(destination),
        required: fullDay(String(facts.required_valid_through)),
      });
    case "GROUP_BUDGET":
      return t("x.block.groupBudget", { cost: formatMoney(Number(facts.min_logistics_total_ils)), budget: formatMoney(Number(facts.group_budget_ils)) });
    case "PERSONAL_BUDGET":
      return t("x.block.personalBudget", { who, cost: formatMoney(Number(facts.min_personal_logistics_ils)), cap: formatMoney(Number(facts.personal_budget_ils)) });
    default:
      return t("x.block.other", { code });
  }
}

function screeningPoints(evidence: Evidence[]): Point[] {
  const screening = evidence.find((e) => e.kind === "engine_check" && e.details && typeof e.details.destinations === "object");
  const destinations = screening?.details?.destinations as Record<string, ScreenedDestination> | undefined;
  if (!destinations) return [];
  return Object.entries(destinations).map(([code, info]): Point => {
    if (info.valid_package_exists) {
      const cost = info.cheapest_valid_package_total_ils ?? info.min_logistics_total_ils ?? 0;
      return { tone: "ok", text: t("x.screen.ok", { dest: destinationName(code), cost: formatMoney(cost) }) };
    }
    const reasons = (info.blockers ?? []).map((blocker) => blockerText(blocker.code, code, blocker));
    return { tone: "bad", text: [t("x.screen.blocked", { dest: destinationName(code) }), ...reasons].join(" ") };
  });
}

// ---- Violations --------------------------------------------------------------------------------

function violationPoints(violations: EngineViolation[], ctx: ExplainContext): Point[] {
  const points: Point[] = [];
  const seen = new Set<string>();
  const add = (tone: PointTone, text: string) => {
    if (seen.has(text)) return;
    seen.add(text);
    points.push({ tone, text });
  };

  // Repeated findings (one overlap per traveler) are merged into a single line.
  const overlaps = new Map<string, { items: string[]; date: string; travelers: string[]; blocking: boolean }>();

  for (const v of violations) {
    const tone: PointTone = v.blocking ? "bad" : "note";
    const ev = v.evidence ?? "";
    switch (v.code) {
      case "ACTIVITY_OVERLAP": {
        const date = /(\d{4}-\d{2}-\d{2})/.exec(ev)?.[1] ?? "";
        const groupKey = `${v.item_ids.join("+")}|${date}`;
        const entry = overlaps.get(groupKey) ?? { items: v.item_ids, date, travelers: [], blocking: v.blocking };
        entry.travelers.push(...v.traveler_ids.filter((id) => !entry.travelers.includes(id)));
        overlaps.set(groupKey, entry);
        break;
      }
      case "GROUP_BUDGET": {
        const m = /plan total (\d+) > group budget (\d+) by (\d+)/.exec(ev);
        if (m) add(tone, t("x.v.groupBudget", { total: formatMoney(+m[1]), budget: formatMoney(+m[2]), by: formatMoney(+m[3]) }));
        else add(tone, t("x.v.other", { text: v.message }));
        break;
      }
      case "PERSONAL_BUDGET": {
        const m = /^(\w+) cost (\d+) > personal budget (\d+) by (\d+)/.exec(ev);
        if (m) add(tone, t("x.v.personalBudget", { who: travelerLabel(m[1]), cost: formatMoney(+m[2]), cap: formatMoney(+m[3]), by: formatMoney(+m[4]) }));
        else add(tone, t("x.v.other", { text: v.message }));
        break;
      }
      case "ACTIVITY_HOURS": {
        const m = /on (\d{4}-\d{2}-\d{2}) is open (\S+), plan is (\S+?)\.?$/.exec(ev);
        const [activity] = names(ctx, v.item_ids);
        if (m) add(tone, t("x.v.hours", { a: activity, date: when(m[1]), open: m[2], plan: m[3] }));
        else add(tone, t("x.v.other", { text: v.message }));
        break;
      }
      case "PASSPORT_INVALID": {
        const m = /^(\w+) passport expires (\S+), .* requires validity through (\S+) /.exec(ev);
        const destination = v.item_ids[0] ?? "";
        if (m) add(tone, t("x.v.passport", { who: travelerLabel(m[1]), expires: fullDay(m[2]), dest: destinationName(destination), required: fullDay(m[3]) }));
        else add(tone, t("x.v.other", { text: v.message }));
        break;
      }
      case "ABROAD_ONLY":
        add(tone, t("x.v.abroad", { dest: destinationName(v.item_ids[0] ?? "") }));
        break;
      case "WISH_QUIET_UNMET":
        add(tone, t("x.v.wishQuiet", { who: peopleList(ctx, v.traveler_ids), hotel: names(ctx, v.item_ids)[0] ?? "" }));
        break;
      case "WISH_NIGHTLIFE_UNMET":
        add(tone, t("x.v.wishNightlife", { who: peopleList(ctx, v.traveler_ids) }));
        break;
      default:
        add(tone, t("x.v.other", { text: v.message }));
    }
  }

  for (const entry of overlaps.values()) {
    const [a, b] = names(ctx, entry.items);
    add(entry.blocking ? "bad" : "note", t("x.v.overlap", { date: when(entry.date), a: a ?? "", b: b ?? "", who: peopleList(ctx, entry.travelers) }));
  }
  return points;
}

// ---- Evidence recorded before a step -------------------------------------------------------------------

function evidencePoints(evidence: Evidence[], ctx: ExplainContext): Point[] {
  const points: Point[] = [];
  for (const e of evidence) {
    if (e.kind === "engine_check" && e.details && typeof e.details.destinations === "object") continue; // shown as screening
    if (e.kind === "engine_check") {
      const logistics = /^Logistics validation/.test(e.summary);
      const key2 = logistics ? (e.passed ? "x.ev.logisticsPassed" : "x.ev.logisticsFailed") : e.passed ? "x.ev.planPassed" : "x.ev.planFailed";
      if (e.passed !== null) points.push({ tone: e.passed ? "ok" : "bad", text: t(key(key2)) });
    } else if (e.kind === "decision") {
      const locked = /נעולה: עלות (-?\d+) ₪, נשארו (-?\d+) ₪/.exec(e.summary);
      if (locked) {
        const left = Number(locked[2]);
        points.push({
          tone: left < 0 ? "bad" : "info",
          text: left < 0 ? t("x.ev.lockedOver", { cost: formatMoney(+locked[1]), over: formatMoney(-left) }) : t("x.ev.locked", { cost: formatMoney(+locked[1]), left: formatMoney(left) }),
        });
        continue;
      }
      const decided = /^Decision: (\w+) \((\w+)\)/.exec(e.summary);
      if (decided) {
        points.push({ tone: "info", text: t("x.ev.decision", { action: t(key(`x.decision.${decided[1]}`)), by: t(key(`x.by.${decided[2]}`)) }) });
      }
    }
  }
  points.push(...violationPoints(evidence.flatMap((e) => (e.details && typeof e.details.destinations === "object" ? [] : e.violations)), ctx));
  return points;
}

// ---- Step by step -------------------------------------------------------------------------------------

function logisticsPoints(summary: string, ctx: ExplainContext): Point[] {
  const points: Point[] = [];
  const transport = idsOf(summary, /T-[A-Z]{3}-[A-Z0-9]+/g);
  if (transport.length > 0) points.push({ tone: "info", text: t("x.pt.transport", { items: names(ctx, transport).join(", ") }) });
  const hotels = [...summary.matchAll(/(H-[A-Z]{3}-\d) \((\d+) זוגיים, (\d+) יחידים\)/g)].map((m) => {
    const rooms = [Number(m[2]) > 0 ? t("x.room.double", { count: Number(m[2]) }) : null, Number(m[3]) > 0 ? t("x.room.single", { count: Number(m[3]) }) : null].filter(Boolean).join(", ");
    return t("x.room", { name: names(ctx, [m[1]])[0], rooms });
  });
  if (hotels.length > 0) points.push({ tone: "info", text: t("x.pt.stays", { items: hotels.join("; ") }) });
  const docs = idsOf(summary, /DOC-[A-Z-]+/g);
  points.push({ tone: "info", text: docs.length > 0 ? t("x.pt.docs", { items: names(ctx, docs).join(", ") }) : t("x.pt.noDocs") });
  const count = /(\d+) מטיילים/.exec(summary);
  if (count) points.push({ tone: "info", text: t("x.pt.travelers", { count: Number(count[1]) }) });
  return points;
}

function reasonFromRevision(summary: string): string | null {
  const reason = /לתיקון \(([^)]*)\)/.exec(summary)?.[1] ?? "";
  if (reason.includes("שיפור ההשתתפות והתוכן")) return t("x.why.improve");
  if (reason.includes("הפרות קשיחות")) return t("x.why.violations");
  if (reason.includes("שיפור לפי המלצות")) return t("x.why.advice");
  return null;
}

function alternativeNotes(step: ReplayStep, rule: string, ctx: ExplainContext, cost: number | null): Point[] {
  const destination = step.track.split(":")[0];
  if (rule === "passport") {
    const points: Point[] = [];
    for (const traveler of ctx.scenario.travelers) {
      for (const r of passportRestrictions(traveler, ctx.scenario, ctx.world.destinations)) {
        if (r.destination === destination) {
          points.push({ tone: "note", text: t("x.v.passport", { who: travelerLabel(traveler.id), expires: fullDay(r.expires), dest: destinationName(destination), required: fullDay(r.required) }) });
        }
      }
    }
    return points;
  }
  if (rule === "abroad_only") return [{ tone: "note", text: t("x.v.abroad", { dest: destinationName(destination) }) }];
  if (rule === "budget" && cost !== null) {
    const budget = ctx.scenario.group_budget_ils;
    return [{ tone: "note", text: t("x.v.groupBudget", { total: formatMoney(cost), budget: formatMoney(budget), by: formatMoney(cost - budget) }) }];
  }
  return [];
}

export function explainStep(step: ReplayStep, ctx: ExplainContext): Explanation {
  const summary = step.summary;
  const own = evidencePoints(step.evidence, ctx);
  const actor = agentLabel(step.agent);

  switch (step.agent) {
    case "travel_agent":
      return explainTravelAgent(step, ctx, own);
    case "logistics": {
      const dest = destinationName(/^([A-Z]{3}):/.exec(summary)?.[1] ?? (ctx.plan.status === "feasible" ? ctx.plan.destination : step.track.split(":")[0]));
      const what = t(step.action === "revise" ? "x.log.revise" : "x.log.propose", { dest });
      return { what, why: null, points: [...own, ...logisticsPoints(summary, ctx)] };
    }
    case "itinerary": {
      const m = /(\d+) פעילויות ב-(\d+) ימים: (.*)/.exec(summary);
      const count = m ? Number(m[1]) : 0;
      const what = m ? t(step.action === "revise" ? "x.it.revise" : "x.it.propose", { count, days: m[2] }) : t("x.generic", { agent: actor, action: t(key(`action.${step.action}`)) });
      const points = [...own];
      if (m) {
        const ids = idsOf(m[3], /A-[A-Z]{3}-\d+/g);
        const more = /ועוד\s*$/.test(m[3]);
        if (ids.length > 0) points.push({ tone: "info", text: t(more ? "x.pt.activitiesMore" : "x.pt.activities", { items: names(ctx, ids).join(", ") }) });
      }
      return { what, why: null, points };
    }
    case "traveler_advocate": {
      const counts = /בדק (\d+) מטיילים: (\d+) המלצות לא מחייבות, (\d+) פשרות מוצעות/.exec(summary);
      const veto = /וטו עבור (\S+) \((\w+)\)/.exec(summary);
      const points = [...own];
      if (counts) points.push({ tone: "info", text: t("x.adv.counts", { advice: Number(counts[2]), tradeoffs: Number(counts[3]) }) });
      if (step.action === "veto" && veto) {
        const id = hebrewNameToId(veto[1]);
        const who = id ? travelerLabel(id) : veto[1];
        return { what: t("x.adv.veto", { who }), why: veto[2] === "PERSONAL_BUDGET" ? t("x.adv.vetoBudget", { who }) : null, points };
      }
      return { what: counts ? t("x.adv.approve", { count: Number(counts[1]) }) : t("x.generic", { agent: actor, action: t(key(`action.${step.action}`)) }), why: null, points };
    }
  }
}

const CRITERIA = [
  "travelers_without_activity",
  "traveler_days_without_activity",
  "personal_overrun_ils",
  "avoidable_hotel_split",
  "avoidable_missed_shared_items",
  "min_activities_per_traveler",
  "total_participations",
  "max_hotels_per_night",
  "avoidably_isolated_travelers",
  "unmet_wishes",
  "min_distinct_activities_per_traveler",
  "group_overrun_ils",
] as const;

/** The recorded comparison with another verified candidate (written by Python from fixed criterion labels). */
export function comparisonPoints(summary: string): Point[] {
  const found = /בהשוואה למועמד מסבב (\d+): (.+)$/.exec(summary);
  if (!found) return [];
  const round = Number(found[1]);
  const labels = (list: string): string | null => {
    const keys = list.split(", ").map((label) => CRITERIA.find((name) => translate("he", key(`x.crit.${name}`)) === label));
    return keys.every(Boolean) ? keys.map((name) => t(key(`x.crit.${name}`))).join(", ") : null;
  };
  const body = found[2];
  let m = /^טוב יותר במדדים: (.+); פחות טוב במדדים: (.+); לינה משותפת של כל הקבוצה קודמת למדדים האלה$/.exec(body);
  if (m) {
    const better = labels(m[1]);
    const worse = labels(m[2]);
    return better && worse ? [{ tone: "note", text: t("x.ta.compare.cohesion", { round, better, worse }) }] : [];
  }
  m = /^טוב יותר במדדים: (.+); פחות טוב במדדים: (.+)$/.exec(body);
  if (m) {
    const better = labels(m[1]);
    const worse = labels(m[2]);
    return better && worse ? [{ tone: "note", text: t("x.ta.compare.tradeoff", { round, better, worse }) }] : [];
  }
  m = /^טוב יותר במדדים: (.+), ולא פחות טוב באף מדד$/.exec(body);
  if (m) {
    const better = labels(m[1]);
    return better ? [{ tone: "ok", text: t("x.ta.compare.better", { round, better }) }] : [];
  }
  m = /^פחות טוב במדדים: (.+), ולא טוב יותר באף מדד$/.exec(body);
  if (m) {
    const worse = labels(m[1]);
    return worse ? [{ tone: "bad", text: t("x.ta.compare.worse", { round, worse }) }] : [];
  }
  return body === "שקול בכל המדדים" ? [{ tone: "info", text: t("x.ta.compare.equal", { round }) }] : [];
}

function explainTravelAgent(step: ReplayStep, ctx: ExplainContext, own: Point[]): Explanation {
  const summary = step.summary;
  const actor = agentLabel("travel_agent");
  const screening = screeningPoints(step.evidence);

  switch (step.action) {
    case "propose": {
      if (screening.length > 0) {
        if (step.track === "scenario") return { what: t("x.screen.scenario"), why: null, points: [...screening, ...own] };
        const dest = /ב-([A-Z]{3})\s*$/.exec(summary)?.[1] ?? (ctx.plan.status === "feasible" ? ctx.plan.destination : null);
        if (dest) return { what: t("x.screen.main", { dest: destinationName(dest) }), why: null, points: [...screening, ...own] };
      }
      const target = step.recipient ? recipientLabel(step.recipient) : null;
      return { what: target ? t("x.ta.routed", { agent: target }) : t("x.ta.propose"), why: null, points: own };
    }
    case "veto": {
      const blocking = step.evidence.flatMap((e) => e.violations).filter((v) => v.blocking);
      const count = blocking.length || Number(/מצא (\d+) הפרות/.exec(summary)?.[1] ?? 1);
      return { what: t("x.ta.veto", { count }), why: t("x.ta.vetoWhy"), points: own };
    }
    case "revise": {
      const field = /לסוכן הלוגיסטיקה את (\w+) לתיקון/.exec(summary)?.[1];
      const dates = /לסוכן המסלול את ([\d\-, ]+?) לתיקון/.exec(summary)?.[1];
      const strip = /\((\d+) שינויים\)/.exec(summary)?.[1];
      let what: string;
      if (summary.startsWith("תיקון בהסרה בלבד") && strip) what = t("x.ta.strip", { count: Number(strip) });
      else if (field) what = field === "lodging" ? t("x.ta.reviseLodging") : t("x.ta.reviseField", { field });
      else if (dates) {
        const list = dates.split(",").map((d) => d.trim()).filter(Boolean);
        const tripDays = Math.round((Date.parse(ctx.scenario.trip.end_date) - Date.parse(ctx.scenario.trip.start_date)) / 86_400_000) + 1;
        what = list.length >= tripDays ? t("x.ta.reviseAllDays") : t("x.ta.reviseDays", { days: list.map(day).join(", ") });
      } else what = t("x.ta.revise");
      return { what, why: reasonFromRevision(summary), points: own };
    }
    case "approve": {
      const cost = Number(/עלות מאומתת (\d+)/.exec(summary)?.[1] ?? NaN);
      const costText = Number.isNaN(cost) ? "" : formatMoney(cost);
      const rule = /חוץ מ-(\w+)/.exec(summary)?.[1];
      const compared = comparisonPoints(summary);
      if (rule) {
        const label = lower(relaxLabel(rule as RelaxationName));
        return { what: t("x.ta.approveAlt", { rule: label, cost: costText }), why: null, points: [...own, ...compared, ...alternativeNotes(step, rule, ctx, Number.isNaN(cost) ? null : cost)] };
      }
      return { what: t("x.ta.approve", { cost: costText }), why: null, points: [...own, ...compared] };
    }
    case "escalate": {
      const rounds = /אחרי (\d+) סבבים/.exec(summary)?.[1];
      if (summary.startsWith("עוצר את המסלול") && rounds) return { what: t("x.ta.stop", { rounds: Number(rounds) }), why: null, points: own };
      if (ctx.plan.status === "infeasible") {
        const alternatives = ctx.plan.alternatives.map(
          (alt): Point => ({
            tone: "info",
            text: t("x.alt.line", { dest: destinationName(alt.destination), rule: alt.relaxes.map((r) => lower(relaxLabel(r))).join(", "), cost: formatMoney(alt.budget.total) }),
          }),
        );
        return { what: t("x.ta.escalate", { who: recipientLabel("noa"), count: ctx.plan.alternatives.length }), why: null, points: [...own, ...alternatives] };
      }
      return { what: t("x.ta.escalateGeneric"), why: null, points: own };
    }
  }
  return { what: t("x.generic", { agent: actor, action: summary }), why: null, points: own };
}
