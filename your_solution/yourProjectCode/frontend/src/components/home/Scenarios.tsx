import { ArrowRight, CircleCheck, Flag } from "lucide-react";
import { catalog, isFeasible, type ScenarioBundle } from "../../data/adapter";
import { formatMoney } from "../../data/analysis";
import { outcomeOf, scenarioFacts, titleWithoutNumber } from "../../data/summary";
import { destinationName, relaxLabel } from "../../data/vocab";
import { useI18n } from "../../i18n";
import { links } from "../../router";
import { HebrewText } from "../HebrewText";

export function Scenarios() {
  const { t } = useI18n();
  return (
    <section id="scenarios" className="section scenarios" aria-labelledby="scenarios-title">
      <div className="tq-wrap">
        <div className="section-head">
          <p className="eyebrow">{t("sc.eyebrow")}</p>
          <h2 id="scenarios-title" className="section-title">
            {t("sc.title")}
          </h2>
          <p className="section-lead">{t("sc.lead")}</p>
        </div>

        {catalog.problems.length > 0 && (
          <div className="notice" role="alert">
            <strong>{t("problems.title")}</strong>
            <ul>
              {catalog.problems.map((problem) => (
                <li key={problem}>{problem}</li>
              ))}
            </ul>
          </div>
        )}

        <ol className="scenario-grid">
          {catalog.bundles.map((bundle) => (
            <ScenarioPanel key={bundle.id} bundle={bundle} />
          ))}
        </ol>
      </div>
    </section>
  );
}

function ScenarioPanel({ bundle }: { bundle: ScenarioBundle }) {
  const { t, lang } = useI18n();
  const facts = scenarioFacts(bundle);
  const outcome = outcomeOf(bundle);
  const { plan, scenario } = bundle;
  const feasible = isFeasible(plan);

  return (
    <li className="scenario-panel" data-outcome={outcome.kind}>
      <div className="scenario-panel-top">
        <span className="scenario-num" aria-hidden="true">
          {facts.number.padStart(2, "0")}
        </span>
        <span className={`chip ${feasible ? "chip-good" : "chip-plum"}`}>
          {feasible ? <CircleCheck aria-hidden="true" /> : <Flag aria-hidden="true" />}
          {feasible ? t("sc.feasible") : t("sc.escalated")}
        </span>
      </div>

      <h3 className="scenario-title">
        <a href={links.scenario(bundle.id)}>
          <span className="sr-only">{t("page.eyebrow", { n: facts.number })}: </span>
          {facts.title}
        </a>
      </h3>
      <p className="scenario-story" lang={facts.translated ? "en" : "he"}>
        {facts.story}
      </p>

      <dl className="scenario-meta">
        <div>
          <dt>{t("sc.dates")}</dt>
          <dd>{facts.dates}</dd>
        </div>
        <div>
          <dt>{t("sc.groupBudget")}</dt>
          <dd>{facts.groupBudget}</dd>
        </div>
        <div>
          <dt>{t("sc.outcome")}</dt>
          <dd>{feasible ? `${destinationName(plan.destination)} · ${formatMoney(plan.budget.total)}` : t("sc.humanDecision")}</dd>
        </div>
      </dl>

      <p className="scenario-rules">{facts.constraints.join(" · ")}</p>

      {!feasible && (
        <div className="scenario-decision">
          <p className="scenario-decision-title">{t("sc.decides", { count: plan.alternatives.length })}</p>
          <ul>
            {plan.alternatives.map((alt) => (
              <li key={`${alt.destination}-${alt.relaxes.join("-")}`}>
                <b>{destinationName(alt.destination)}</b>
                <span>{alt.relaxes.map(relaxLabel).join(", ")}</span>
                <span className="amount">{formatMoney(alt.budget.total)}</span>
              </li>
            ))}
          </ul>
          <p className="fine">{t("sc.proposalsOnly")}</p>
        </div>
      )}

      <div className="scenario-links">
        <a className="btn btn-primary btn-small" href={links.scenario(bundle.id)}>
          {t("sc.viewResult")} <ArrowRight size={16} aria-hidden="true" className="flip" />
          <span className="sr-only">{t("sc.forScenario", { n: facts.number })}</span>
        </a>
        {bundle.recordedRun && (
          <a className="btn btn-ghost btn-small" href={links.replay(bundle.id)}>
            {t("sc.replay")}
            <span className="sr-only">{t("sc.forScenario", { n: facts.number })}</span>
          </a>
        )}
      </div>

      {lang === "en" && (
        <details className="scenario-he">
          <summary>{t("sc.original")}</summary>
          <div className="scenario-he-body">
            <HebrewText as="h4" text={titleWithoutNumber(scenario.title)} />
            <HebrewText as="p" text={scenario.story} />
            {!feasible && (
              <>
                <p className="scenario-he-label">{t("sc.originalLabel")}</p>
                <ul>
                  {plan.violated_constraints.map((line) => (
                    <li key={line}>
                      <HebrewText text={line} />
                    </li>
                  ))}
                </ul>
                <HebrewText as="p" className="scenario-he-question" text={plan.question_for_human} />
              </>
            )}
          </div>
        </details>
      )}
    </li>
  );
}
