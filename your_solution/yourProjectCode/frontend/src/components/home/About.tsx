import { ArrowUpRight } from "lucide-react";
import { useI18n } from "../../i18n";
import { GITHUB_URL } from "../../router";
import { GithubMark } from "../Header";

const STACK = ["Python", "LangGraph", "Gemini", "Pydantic", "React", "TypeScript"];

export function About() {
  const { t } = useI18n();
  return (
    <section id="about" className="section about" aria-labelledby="about-title">
      <div className="tq-wrap about-grid">
        <div>
          <p className="eyebrow">{t("about.eyebrow")}</p>
          <h2 id="about-title" className="section-title">
            {t("about.title")}
          </h2>
          <a className="btn btn-ghost btn-small about-repo" href={GITHUB_URL} target="_blank" rel="noreferrer">
            <GithubMark size={18} /> {t("about.repo")} <ArrowUpRight size={16} aria-hidden="true" className="flip" />
            <span className="sr-only">{t("nav.newTab")}</span>
          </a>
        </div>
        <div className="about-body">
          <p>{t("about.p1")}</p>
          <p>{t("about.p2")}</p>

          <h3 className="credits-title">{t("about.stack")}</h3>
          <ul className="stack" aria-label={t("about.stack")}>
            {STACK.map((name) => (
              <li key={name} className="chip chip-plain" lang="en" dir="ltr">
                {name}
              </li>
            ))}
          </ul>
          <details className="tech-details">
            <summary>{t("about.techSummary")}</summary>
            <ul>
              <li>{t("about.tech.python")}</li>
              <li>{t("about.tech.langgraph")}</li>
              <li>{t("about.tech.gemini")}</li>
              <li>{t("about.tech.pydantic")}</li>
              <li>{t("about.tech.react")}</li>
            </ul>
          </details>

          <h3 className="credits-title">{t("about.credits")}</h3>
          <p className="credits">{t("about.creditPlaceIl")}</p>
          <p className="credits">{t("about.creditArt")}</p>
          <p className="credits">{t("about.creditFonts")}</p>
        </div>
      </div>
    </section>
  );
}
