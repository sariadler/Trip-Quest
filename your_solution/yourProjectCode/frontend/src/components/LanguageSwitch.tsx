import { useI18n } from "../i18n";

/**
 * EN / HE switch. The choice is stored in localStorage and sets the document language and direction.
 * Both options are always visible, so the current language and the alternative are clear at a glance.
 */
export function LanguageSwitch() {
  const { lang, setLang, t } = useI18n();
  return (
    <div className="lang-switch" role="group" aria-label={t("lang.label")}>
      <button type="button" lang="en" aria-pressed={lang === "en"} aria-label={t("lang.toEn")} onClick={() => setLang("en")}>
        {t("lang.en")}
      </button>
      <button type="button" lang="he" aria-pressed={lang === "he"} aria-label={t("lang.toHe")} onClick={() => setLang("he")}>
        {t("lang.he")}
      </button>
    </div>
  );
}
