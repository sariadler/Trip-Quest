import type { DestinationRule, Scenario, Traveler } from "./types";

/**
 * Passport eligibility, computed from the destination rule in rules.json and the scenario dates.
 * The rule depends on the destination and the trip end date, so a traveler can be eligible for one
 * destination and not for another in the same scenario.
 */

/** Adds calendar months to an ISO date, clamping to the last day of a shorter month. */
export function addMonths(iso: string, months: number): string {
  const [year, month, day] = iso.split("-").map(Number);
  const target = new Date(Date.UTC(year, month - 1 + months, 1));
  const lastDay = new Date(Date.UTC(target.getUTCFullYear(), target.getUTCMonth() + 1, 0)).getUTCDate();
  target.setUTCDate(Math.min(day, lastDay));
  return target.toISOString().slice(0, 10);
}

/** The date a passport has to be valid through for this destination, or null when there is no rule. */
export function requiredValidThrough(rule: DestinationRule | undefined, tripEnd: string): string | null {
  const passport = rule?.passport;
  if (!passport) return null;
  if (passport.type === "schengen") return addMonths(tripEnd, passport.min_validity_months_after_departure ?? 0);
  return tripEnd;
}

export interface PassportRestriction {
  destination: string;
  required: string;
  expires: string;
}

/** Destinations of the scenario that this traveler's passport does not qualify for. */
export function passportRestrictions(traveler: Traveler, scenario: Scenario, destinations: Record<string, DestinationRule>): PassportRestriction[] {
  const result: PassportRestriction[] = [];
  for (const code of scenario.destinations_allowed) {
    const required = requiredValidThrough(destinations[code], scenario.trip.end_date);
    if (required && traveler.passport_expires < required) result.push({ destination: code, required, expires: traveler.passport_expires });
  }
  return result;
}
