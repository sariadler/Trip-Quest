import { t } from "../i18n/core";
import type { PlanBody } from "./types";
import type { World } from "./world";

/** One scheduled activity, with everything the itinerary view shows, read from the plan and the package data. */
export interface ItineraryItem {
  activityId: string;
  name: string;
  category: string;
  start: string;
  end: string;
  /** Minutes between the planned start and end. */
  minutes: number;
  pricePp: number;
  participants: string[];
  /** Price per person times the number of participants. */
  total: number;
  steps: number | null;
  open: string | null;
  close: string | null;
  notes: string | null;
}

export interface ItineraryDay {
  /** 1-based day number. */
  number: number;
  date: string;
  items: ItineraryItem[];
  /** Sum of the activity costs of that day. */
  total: number;
}

export function minutesBetween(start: string, end: string): number {
  const toMinutes = (hhmm: string) => {
    const [h, m] = hhmm.split(":").map(Number);
    return h * 60 + m;
  };
  return Math.max(0, toMinutes(end) - toMinutes(start));
}

/** "3 h", "1 h 30 min", "45 min". */
export function formatSpan(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return t("span.min", { n: m });
  return m === 0 ? t("span.h", { h }) : t("span.hm", { h, m });
}

/** Builds the day-by-day view of a plan. Days without activities are kept (with no items). */
export function buildItinerary(plan: Pick<PlanBody, "days">, world: Pick<World, "activities">): ItineraryDay[] {
  return plan.days.map((day, i) => {
    const items = [...day.items]
      .sort((a, b) => a.start.localeCompare(b.start) || a.end.localeCompare(b.end))
      .map((item): ItineraryItem => {
        const activity = world.activities.get(item.activity_id);
        const pricePp = activity?.price_pp ?? 0;
        return {
          activityId: item.activity_id,
          name: activity?.name ?? item.activity_id,
          category: activity?.category ?? "other",
          start: item.start,
          end: item.end,
          minutes: minutesBetween(item.start, item.end),
          pricePp,
          participants: item.traveler_ids,
          total: pricePp * item.traveler_ids.length,
          steps: activity?.steps ?? null,
          open: activity?.open ?? null,
          close: activity?.close ?? null,
          notes: activity?.notes ?? null,
        };
      });
    return { number: i + 1, date: day.date, items, total: items.reduce((sum, item) => sum + item.total, 0) };
  });
}
