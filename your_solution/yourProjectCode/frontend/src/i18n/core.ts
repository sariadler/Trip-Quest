import { en, type MessageKey } from "./messages.en";
import { he } from "./messages.he";

export type Lang = "en" | "he";
export const LANGS: Lang[] = ["en", "he"];

const STORAGE_KEY = "tripquest.lang";
const dictionaries: Record<Lang, Record<MessageKey, string>> = { en, he };

function readStored(): Lang {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (stored === "en" || stored === "he") return stored;
  } catch {
    /* storage can be blocked (private mode); fall back to the default */
  }
  return "en";
}

let current: Lang = typeof window === "undefined" ? "en" : readStored();
const listeners = new Set<() => void>();

export function getLang(): Lang {
  return current;
}

export function dirOf(lang: Lang): "ltr" | "rtl" {
  return lang === "he" ? "rtl" : "ltr";
}

export function localeOf(lang: Lang): string {
  return lang === "he" ? "he-IL" : "en-GB";
}

/** Keeps the document in sync: language, direction and the stored choice. */
export function applyDocumentLanguage(lang: Lang): void {
  if (typeof document === "undefined") return;
  document.documentElement.lang = lang;
  document.documentElement.dir = dirOf(lang);
}

export function setLang(lang: Lang): void {
  if (lang === current) return;
  current = lang;
  try {
    window.localStorage.setItem(STORAGE_KEY, lang);
  } catch {
    /* ignore */
  }
  applyDocumentLanguage(lang);
  listeners.forEach((listener) => listener());
}

export function subscribeLang(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export type Params = Record<string, string | number>;
export type Translator = (key: MessageKey, params?: Params) => string;

function fill(template: string, params?: Params): string {
  if (!params) return template;
  return template.replace(/\{(\w+)\}/g, (match, name: string) => (name in params ? String(params[name]) : match));
}

/** Looks a message up in the central dictionaries. Plural forms use "<key>.one" and "<key>.other". */
export function translate(lang: Lang, key: MessageKey, params?: Params): string {
  const dictionary = dictionaries[lang];
  if (params && typeof params.count === "number") {
    const form = `${key}.${params.count === 1 ? "one" : "other"}` as MessageKey;
    if (form in dictionary) return fill(dictionary[form], params);
  }
  return fill(dictionary[key] ?? en[key] ?? key, params);
}

export function translatorFor(lang: Lang): Translator {
  return (key, params) => translate(lang, key, params);
}

/** Translator for the current language, for plain (non-component) code. */
export const t: Translator = (key, params) => translate(current, key, params);
