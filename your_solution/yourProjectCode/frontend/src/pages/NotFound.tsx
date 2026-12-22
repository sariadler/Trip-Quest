import { useI18n } from "../i18n";
import { links } from "../router";

export function NotFound({ what }: { what?: string }) {
  const { t } = useI18n();
  return (
    <main id="main" tabIndex={-1} className="page">
      <div className="state">
        <h2>{t("notFound.title")}</h2>
        <p>{what ?? t("notFound.text")}</p>
        <a className="btn btn-primary" href={links.home}>
          {t("notFound.back")}
        </a>
      </div>
    </main>
  );
}
