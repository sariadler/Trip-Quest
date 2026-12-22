import { entityName } from "../i18n/content";
import type { Lang } from "../i18n/core";
import { world } from "./world";

const CATALOG_ID = /(ב-)?\b((?:A|H)-[A-Z]{3}-\d{1,2}|T-[A-Z]{3}-[A-Z]\d|DOC-[A-Z0-9]+(?:-[A-Z0-9]+)*)\b/g;

/**
 * Replaces catalog IDs inside a recorded sentence (activities, hotels, transport, documents) with the name
 * of the item. Unknown IDs are left untouched. The original sentence stays available in the technical details.
 */
export function humanizeIds(text: string, lang: Lang): string {
  return text.replace(CATALOG_ID, (match, prefix: string | undefined, id: string) => {
    const original = world.activities.get(id)?.name ?? world.hotels.get(id)?.name ?? world.transport.get(id)?.name ?? world.documents[id]?.name;
    if (!original) return match;
    const name = entityName(id, original, lang);
    return prefix ? `«${name}»` : name;
  });
}
