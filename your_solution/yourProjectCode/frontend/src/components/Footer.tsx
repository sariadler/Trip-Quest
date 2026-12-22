import { useI18n } from "../i18n";
import { GITHUB_URL, links } from "../router";
import { Logo } from "./Logo";

export function Footer() {
  const { t } = useI18n();
  return (
    <footer className="site-footer">
      <div className="tq-wrap footer-row">
        <Logo size={30} />
        <p>{t("footer.credit")}</p>
        <nav aria-label={t("footer.label")}>
          <a href={links.scenarios}>{t("nav.scenarios")}</a>
          <a href={links.howItWorks}>{t("nav.how")}</a>
          <a href={links.about}>{t("nav.about")}</a>
          <a href={GITHUB_URL} target="_blank" rel="noreferrer">
            {t("nav.github")}
          </a>
        </nav>
      </div>
    </footer>
  );
}
