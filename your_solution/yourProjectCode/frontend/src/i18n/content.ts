import { getLang, type Lang } from "./core";
import { RECORDED_EN } from "./recorded.en";

/**
 * Centralized local translations of the project's own content: scenario texts, traveler notes,
 * and the names of the travel catalog entries. Nothing here calls a translation service, and the
 * official JSON files are never modified; Hebrew is simply read from them.
 */

export const TRAVELER_NAMES: Record<string, Record<Lang, string>> = {
  noa: { en: "Noa", he: "נועה" },
  dana: { en: "Dana", he: "דנה" },
  itai: { en: "Itai", he: "איתי" },
  ran: { en: "Ran", he: "רן" },
  yael: { en: "Yael", he: "יעל" },
};

export function travelerName(id: string, lang: Lang = getLang()): string {
  return TRAVELER_NAMES[id]?.[lang] ?? id.charAt(0).toUpperCase() + id.slice(1);
}

export const DESTINATION_NAMES: Record<string, Record<Lang, { name: string; country: string }>> = {
  ETH: { en: { name: "Eilat", country: "Israel" }, he: { name: "אילת", country: "ישראל" } },
  ATH: { en: { name: "Athens", country: "Greece" }, he: { name: "אתונה", country: "יוון" } },
  LON: { en: { name: "London", country: "United Kingdom" }, he: { name: "לונדון", country: "בריטניה" } },
};

export const SCENARIO_TEXT_EN: Record<string, { title: string; story: string }> = {
  s1: {
    title: "Setting off",
    story:
      "The startup’s management was generous and set a large budget. The team leaves on Sunday and returns on Thursday, with no Shabbat in between. Every available destination is open for choice.",
  },
  s2: {
    title: "A packed weekend",
    story: "This trip spans a weekend, and the budget is tighter. Itai wants to go out in the evening, Noa wants quiet, and Ran cannot go over his personal cap.",
  },
  s3: {
    title: "The fine print",
    story: "Every destination looks possible, and the prices at one of them are tempting. It is worth checking the rules of each destination before booking anything.",
  },
  s4: {
    title: "Management demands",
    story: "Management approved a trip only if it is abroad and within a group budget of ₪17,000. Everyone must come.",
  },
};

export const TRAVELER_NOTE_EN: Record<string, string> = {
  noa: "Trip organizer",
  dana: "Cannot climb more than 10 steps",
  itai: "Vegetarian",
  ran: "Limited personal budget",
  yael: "Passport expires on 20 May 2027",
};

export const WISH_EN: Record<string, string> = { שקט: "quiet", טבע: "nature", "חיי לילה": "nightlife" };

export function wishLabel(wish: string, lang: Lang = getLang()): string {
  return lang === "he" ? wish : (WISH_EN[wish] ?? wish);
}

const ACTIVITY_EN: Record<string, string> = {
  "A-ETH-01": "Snorkeling at the Coral Beach Reserve",
  "A-ETH-02": "Jeep tour in the Eilat Mountains",
  "A-ETH-03": "Underwater Observatory",
  "A-ETH-04": "Red Sea sunset cruise",
  "A-ETH-05": "“HaNamal” fish restaurant",
  "A-ETH-06": "“HaPardes” vegetarian restaurant",
  "A-ETH-07": "“Almog” bar and club",
  "A-ETH-08": "Spa and mineral-water pool",
  "A-ETH-09": "“HaEsh” steakhouse",
  "A-ETH-10": "Promenade bars: a cocktail evening",
  "A-ATH-01": "The Acropolis",
  "A-ATH-02": "Acropolis Museum",
  "A-ATH-03": "Walking tour of Plaka and Monastiraki",
  "A-ATH-04": "Mount Lycabettus (cable car)",
  "A-ATH-05": "Temple of Poseidon at Sounion",
  "A-ATH-06": "“Plaka” taverna",
  "A-ATH-07": "“Souvlaki” grill",
  "A-ATH-08": "Bars in Gazi",
  "A-ATH-09": "Historic hammam and spa",
  "A-ATH-10": "Rooftop dinner overlooking the Acropolis",
  "A-LON-01": "The British Museum",
  "A-LON-02": "Kew Gardens",
  "A-LON-03": "Tower of London",
  "A-LON-04": "Hyde Park and Kensington Gardens",
  "A-LON-05": "Vegetarian Indian restaurant",
  "A-LON-06": "Pub steakhouse",
  "A-LON-07": "West End show",
  "A-LON-08": "Cocktail bar in Soho",
  "A-LON-09": "Thames cruise",
  "A-LON-10": "Camden Market",
};

const HOTEL_EN: Record<string, string> = {
  "H-ETH-1": "“Red Sea” hotel: a quiet beachfront resort",
  "H-ETH-2": "“HaTayelet” hotel: in the entertainment center",
  "H-ETH-3": "“Har” hostel",
  "H-ATH-1": "Boutique hotel in Plaka",
  "H-ATH-2": "“Metropolis” hotel with an elevator",
  "H-ATH-3": "Hostel Monastiraki",
  "H-LON-1": "King’s Cross hotel",
  "H-LON-2": "Boutique house in Notting Hill",
  "H-LON-3": "Budget lodge in Chelsea",
};

const DOCUMENT_EN: Record<string, string> = {
  "DOC-UK-ETA": "UK electronic travel authorisation (ETA)",
};

const TRANSPORT_EN: Record<string, string> = {
  "T-ETH-F1": "Domestic flight Tel Aviv to Eilat (morning)",
  "T-ETH-F2": "Domestic flight Tel Aviv to Eilat (evening)",
  "T-ETH-B1": "Bus Tel Aviv to Eilat",
  "T-ETH-R1": "Domestic flight Eilat to Tel Aviv (noon)",
  "T-ETH-R2": "Domestic flight Eilat to Tel Aviv (evening)",
  "T-ETH-B2": "Bus Eilat to Tel Aviv",
  "T-ATH-F1": "Flight to Athens (morning)",
  "T-ATH-F2": "Flight to Athens (afternoon)",
  "T-ATH-R1": "Flight from Athens (morning)",
  "T-ATH-R2": "Flight from Athens (evening)",
  "T-LON-F1": "Flight to London (morning)",
  "T-LON-F2": "Flight to London (afternoon)",
  "T-LON-R1": "Flight from London (morning)",
  "T-LON-R2": "Flight from London (evening)",
};

/** The display name of a catalog entry in the active language. Falls back to the original (Hebrew) name. */
export function entityName(id: string, original: string | undefined, lang: Lang = getLang()): string {
  if (lang === "he") return original ?? id;
  return ACTIVITY_EN[id] ?? HOTEL_EN[id] ?? TRANSPORT_EN[id] ?? DOCUMENT_EN[id] ?? original ?? id;
}

export interface ScenarioText {
  title: string;
  story: string;
  /** True when the text shown is a translation of the original Hebrew. */
  translated: boolean;
}

export function scenarioText(id: string, original: { title: string; story: string }, lang: Lang = getLang()): ScenarioText {
  const english = SCENARIO_TEXT_EN[id];
  if (lang === "en" && english) return { ...english, translated: true };
  return { title: original.title, story: original.story, translated: false };
}

export function travelerNote(id: string, original: string, lang: Lang = getLang()): string {
  return lang === "en" ? (TRAVELER_NOTE_EN[id] ?? original) : original;
}

export interface Recorded {
  text: string;
  /** True when the visible text is the original Hebrew (no translation needed or available). */
  original: boolean;
}

/** Text recorded in the saved outputs. Shown translated in English when a translation exists. */
export function recordedText(hebrew: string, lang: Lang = getLang()): Recorded {
  if (lang === "en") {
    const translation = RECORDED_EN[hebrew];
    if (translation) return { text: translation, original: false };
  }
  return { text: hebrew, original: true };
}
