import { entityName } from "../i18n/content";
import { getLang, localeOf, t } from "../i18n/core";
import type { MessageKey } from "../i18n/messages.en";
import type { World } from "./world";
import type { PlanBody, Scenario, Traveler } from "./types";

/**
 * Presentation analysis of a saved plan: who pays what, who joins what, which wishes are met.
 *
 * Costs follow the package's published rules (rules.json): a room's price is split between
 * its occupants, activities are charged per participant, local transport per traveler per
 * trip day, and entry documents per traveler. The result is reconciled with the verified
 * budget stored in the plan, and the UI only claims a match when the numbers are equal.
 */

const DAY_MS = 86_400_000;

function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / DAY_MS);
}

export interface TravelerCosts {
  transport: number;
  lodging: number;
  activities: number;
  documents: number;
  local_transport: number;
  total: number;
}

export interface Participation {
  date: string;
  activityId: string;
}

export interface WishStatus {
  wish: string;
  met: boolean | null;
  /** What the status is based on, so the text can be written in the active language. */
  basis: { kind: "quiet"; hotels: string[] } | { kind: "category"; category: string; ids: string[] } | { kind: "unmapped" };
}

export interface TravelerAnalysis {
  traveler: Traveler;
  costs: TravelerCosts;
  participations: Participation[];
  /** Items on the schedule (any traveler). */
  scheduledItems: number;
  withinPersonalCap: boolean | null;
  wishes: WishStatus[];
}

export interface PlanAnalysis {
  travelers: TravelerAnalysis[];
  nights: number;
  tripDays: number;
  reconciles: boolean;
  computedTotal: number;
}

const emptyCosts = (): TravelerCosts => ({ transport: 0, lodging: 0, activities: 0, documents: 0, local_transport: 0, total: 0 });

export function analyzePlan(plan: PlanBody, scenario: Scenario, world: World): PlanAnalysis {
  const costs = new Map<string, TravelerCosts>(plan.traveler_ids.map((id) => [id, emptyCosts()]));
  const participations = new Map<string, Participation[]>(plan.traveler_ids.map((id) => [id, []]));
  const nightlyHotels = new Map<string, Set<string>>(plan.traveler_ids.map((id) => [id, new Set()]));
  const tripDays = daysBetween(scenario.trip.start_date, scenario.trip.end_date) + 1;
  const nights = tripDays - 1;

  for (const ticket of plan.transport) {
    const price = world.transport.get(ticket.transport_id)?.price_pp ?? 0;
    for (const id of ticket.traveler_ids) if (costs.has(id)) costs.get(id)!.transport += price;
  }
  for (const stay of plan.lodging) {
    const stayNights = daysBetween(stay.check_in, stay.check_out);
    const hotel = world.hotels.get(stay.hotel_id);
    for (const room of stay.rooms) {
      const price = hotel?.room_price_per_night[room.room_type] ?? 0;
      const share = (price * stayNights) / room.traveler_ids.length;
      for (const id of room.traveler_ids) {
        if (!costs.has(id)) continue;
        costs.get(id)!.lodging += share;
        nightlyHotels.get(id)!.add(stay.hotel_id);
      }
    }
  }
  let scheduledItems = 0;
  for (const day of plan.days) {
    for (const item of day.items) {
      scheduledItems += 1;
      const price = world.activities.get(item.activity_id)?.price_pp ?? 0;
      for (const id of item.traveler_ids) {
        if (!costs.has(id)) continue;
        costs.get(id)!.activities += price;
        participations.get(id)!.push({ date: day.date, activityId: item.activity_id });
      }
    }
  }
  const localRate = world.destinations[plan.destination]?.local_transport_pp_per_day ?? 0;
  for (const id of plan.traveler_ids) costs.get(id)!.local_transport = localRate * tripDays;
  for (const doc of plan.documents) {
    const fee = world.documents[doc.doc_id]?.fee_pp_ils ?? 0;
    for (const id of doc.traveler_ids) if (costs.has(id)) costs.get(id)!.documents += fee;
  }

  let computedTotal = 0;
  const categorySums = emptyCosts();
  for (const value of costs.values()) {
    value.total = value.transport + value.lodging + value.activities + value.documents + value.local_transport;
    computedTotal += value.total;
    categorySums.transport += value.transport;
    categorySums.lodging += value.lodging;
    categorySums.activities += value.activities;
    categorySums.documents += value.documents;
    categorySums.local_transport += value.local_transport;
  }
  const verified = plan.budget.by_category;
  const reconciles =
    computedTotal === plan.budget.total &&
    categorySums.transport === verified.transport &&
    categorySums.lodging === verified.lodging &&
    categorySums.activities === verified.activities &&
    categorySums.documents === verified.documents &&
    categorySums.local_transport === verified.local_transport;

  const travelers = plan.traveler_ids.map((id): TravelerAnalysis => {
    const traveler = scenario.travelers.find((t) => t.id === id) as Traveler;
    const own = costs.get(id)!;
    const cap = traveler.personal_budget_ils;
    return {
      traveler,
      costs: own,
      participations: participations.get(id)!,
      scheduledItems,
      withinPersonalCap: cap === null ? null : own.total <= cap,
      wishes: traveler.wishes.map((wish) => wishStatus(wish, id, plan, nightlyHotels.get(id)!, world)),
    };
  });
  return { travelers, nights, tripDays, reconciles, computedTotal };
}

const WISH_CATEGORY: Record<string, string> = { טבע: "nature", "חיי לילה": "nightlife" };

function wishStatus(wish: string, id: string, plan: PlanBody, hotels: Set<string>, world: World): WishStatus {
  if (wish === "שקט") {
    const loud = [...hotels].filter((h) => !world.hotels.get(h)?.quiet);
    return { wish, met: loud.length === 0, basis: { kind: "quiet", hotels: loud.length === 0 ? [...hotels] : loud } };
  }
  const category = WISH_CATEGORY[wish];
  if (!category) return { wish, met: null, basis: { kind: "unmapped" } };
  const joined = plan.days.flatMap((d) => d.items).filter((i) => i.traveler_ids.includes(id) && world.activities.get(i.activity_id)?.category === category);
  const ids = [...new Set(joined.map((i) => i.activity_id))];
  return { wish, met: ids.length > 0, basis: { kind: "category", category, ids } };
}

/** One readable line explaining a wish status, in the active language, with names instead of IDs. */
export function wishEvidence(status: WishStatus, world: World): string {
  const basis = status.basis;
  if (basis.kind === "unmapped") return t("plan.wish.unmapped");
  if (basis.kind === "quiet") {
    const hotels = basis.hotels.map((h) => entityName(h, world.hotels.get(h)?.name)).join(", ");
    return status.met ? t("plan.wish.quietOk", { hotels }) : t("plan.wish.quietNo", { hotels });
  }
  const category = t(`cat.${basis.category}` as MessageKey);
  if (basis.ids.length === 0) return t("plan.wish.none", { category: category.toLowerCase() });
  const names = basis.ids.map((id) => entityName(id, world.activities.get(id)?.name)).join(", ");
  return t("plan.wish.joins", { count: basis.ids.length, category: category.toLowerCase(), names });
}

export function formatDate(iso: string, options: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" }): string {
  return new Intl.DateTimeFormat(localeOf(getLang()), { ...options, timeZone: "UTC" }).format(new Date(`${iso}T00:00:00Z`));
}

export function formatMoney(value: number): string {
  return `₪${new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(value)}`;
}

export function nightsOf(scenario: Scenario): number {
  return daysBetween(scenario.trip.start_date, scenario.trip.end_date);
}

export function isHebrew(value: string): boolean {
  return /[\u0590-\u05FF]/.test(value);
}
