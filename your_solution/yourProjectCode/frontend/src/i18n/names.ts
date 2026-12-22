import type { Lang } from "./core";

/** Traveler and destination names in both languages (no dependencies, so any i18n module can import it). */

export const TRAVELER_NAMES: Record<string, Record<Lang, string>> = {
  noa: { en: "Noa", he: "נועה" },
  dana: { en: "Dana", he: "דנה" },
  itai: { en: "Itai", he: "איתי" },
  ran: { en: "Ran", he: "רן" },
  yael: { en: "Yael", he: "יעל" },
};

export const DESTINATION_NAMES: Record<string, Record<Lang, { name: string; country: string }>> = {
  ETH: { en: { name: "Eilat", country: "Israel" }, he: { name: "אילת", country: "ישראל" } },
  ATH: { en: { name: "Athens", country: "Greece" }, he: { name: "אתונה", country: "יוון" } },
  LON: { en: { name: "London", country: "United Kingdom" }, he: { name: "לונדון", country: "בריטניה" } },
};
