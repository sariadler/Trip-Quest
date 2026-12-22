import { createContext, useCallback, useContext, useEffect, useMemo, useSyncExternalStore, type ReactNode } from "react";
import { applyDocumentLanguage, dirOf, getLang, localeOf, setLang, subscribeLang, translatorFor, type Lang, type Translator } from "./core";

export type { Lang, Translator } from "./core";

interface I18n {
  lang: Lang;
  dir: "ltr" | "rtl";
  locale: string;
  t: Translator;
  setLang: (lang: Lang) => void;
}

const Context = createContext<I18n | null>(null);

/** Provides the active language. Everything that reads text calls useI18n() so it updates on a switch. */
export function LanguageProvider({ children }: { children: ReactNode }) {
  const lang = useSyncExternalStore(subscribeLang, getLang, getLang);
  useEffect(() => applyDocumentLanguage(lang), [lang]);
  const change = useCallback((next: Lang) => setLang(next), []);
  const value = useMemo<I18n>(() => ({ lang, dir: dirOf(lang), locale: localeOf(lang), t: translatorFor(lang), setLang: change }), [lang, change]);
  return <Context.Provider value={value}>{children}</Context.Provider>;
}

export function useI18n(): I18n {
  const value = useContext(Context);
  if (!value) throw new Error("useI18n must be used inside LanguageProvider");
  return value;
}
