import { only, worldFiles } from "./raw";
import type { ActivityRecord, DestinationRule, DocumentRule, HotelRecord, TransportRecord } from "./types";

/** Indexed view of the supplied travel package (read from instructions_and_data/data). */
export interface World {
  transport: Map<string, TransportRecord>;
  hotels: Map<string, HotelRecord>;
  activities: Map<string, ActivityRecord>;
  destinations: Record<string, DestinationRule>;
  documents: Record<string, DocumentRule>;
}

function index<T extends { id: string }>(value: unknown, label: string): Map<string, T> {
  if (!Array.isArray(value)) throw new Error(`${label} must be a list`);
  return new Map((value as T[]).map((item) => [item.id, item]));
}

export function buildWorld(raw: {
  transport: unknown;
  hotels: unknown;
  activities: unknown;
  rules: unknown;
}): World {
  const rules = raw.rules as { destinations?: Record<string, DestinationRule>; documents?: Record<string, DocumentRule> };
  if (!rules?.destinations || !rules.documents) throw new Error("rules.json is missing destinations or documents");
  return {
    transport: index<TransportRecord>(raw.transport, "transport.json"),
    hotels: index<HotelRecord>(raw.hotels, "hotels.json"),
    activities: index<ActivityRecord>(raw.activities, "activities.json"),
    destinations: rules.destinations,
    documents: rules.documents,
  };
}

export const world: World = buildWorld({
  transport: only(worldFiles.transport, "transport"),
  hotels: only(worldFiles.hotels, "hotels"),
  activities: only(worldFiles.activities, "activities"),
  rules: only(worldFiles.rules, "rules"),
});

export function activityOf(w: World, id: string): ActivityRecord | undefined {
  return w.activities.get(id);
}
