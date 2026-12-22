import { ArrowLeft, ArrowRight, CalendarDays, CircleCheck, PlaneTakeoff, Play, Scale, Users, Wallet } from "lucide-react";
import { catalog, getBundle, isFeasible } from "../data/adapter";
import { passportRestrictions } from "../data/passport";
import { scenarioBrief, travelerProfile, travelerSummaryLine } from "../data/profile";
import { scenarioFacts } from "../data/summary";
import { Avatar } from "../components/Avatar";
import { InfeasibleView } from "../components/plan/InfeasibleView";
import { PlanView } from "../components/plan/PlanView";
import { formatDate } from "../data/analysis";
import { travelerLabel } from "../data/vocab";
import { world } from "../data/world";
import { useI18n } from "../i18n";
import { links } from "../router";
import { NotFound } from "./NotFound";

function BriefGroup({ title, items, note, tone }: { title: string; items: string[]; note?: string; tone: "must" | "dest" | "pref" }) {
  const { t } = useI18n();
  return (
    <section className="brief-group" data-tone={tone}>
      <h3>{title}</h3>
      {items.length === 0 ? (
        <p className="muted">{t("brief.empty")}</p>
      ) : (
        <ul>
          {items.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      )}
      {note && <p className="fine">{note}</p>}
    </section>
  );
}

export function ScenarioPage({ id }: { id: string }) {
  const { t } = useI18n();
  const bundle = getBundle(id);
  if (!bundle) return <NotFound what={t("notFound.scenario", { id })} />;
  const facts = scenarioFacts(bundle);
  const { scenario, plan } = bundle;
  const index = catalog.bundles.findIndex((b) => b.id === id);
  const previous = catalog.bundles[index - 1];
  const next = catalog.bundles[index + 1];
  const feasible = isFeasible(plan);
  const brief = scenarioBrief(scenario, world);
  const hasPassportRule = scenario.travelers.some((traveler) => passportRestrictions(traveler, scenario, world.destinations).length > 0);

  return (
    <main id="main" tabIndex={-1} className="page">
      <div className="wrap">
        <a className="back" href={links.scenarios}>
          <ArrowLeft size={16} aria-hidden="true" className="flip" /> {t("page.back")}
        </a>

        <header className="sc-head">
          <div className="sc-head-main">
            <p className="eyebrow sc-eyebrow">{t("page.eyebrow", { n: facts.number })}</p>
            <h1 className="display sc-title" lang={facts.translated ? "en" : "he"}>
              {facts.title}
            </h1>
            <p className="sc-story" lang={facts.translated ? "en" : "he"}>
              {facts.story}
            </p>

            <dl className="sc-meta">
              <div>
                <CalendarDays size={18} aria-hidden="true" />
                <dt>{t("page.dates")}</dt>
                <dd>
                  {formatDate(scenario.trip.start_date, { day: "numeric", month: "short" })} – {formatDate(scenario.trip.end_date, { day: "numeric", month: "short", year: "numeric" })}
                </dd>
              </div>
              <div>
                <PlaneTakeoff size={18} aria-hidden="true" />
                <dt>{t("page.origin")}</dt>
                <dd>{t("page.originValue", { code: scenario.trip.origin })}</dd>
              </div>
              <div>
                <Wallet size={18} aria-hidden="true" />
                <dt>{t("page.budget")}</dt>
                <dd>{facts.groupBudget}</dd>
              </div>
              <div>
                <Users size={18} aria-hidden="true" />
                <dt>{t("page.travelers")}</dt>
                <dd>{t("page.people", { count: scenario.travelers.length })}</dd>
              </div>
            </dl>
          </div>

          <div className={`sc-banner ${feasible ? "ok" : "stop"}`} role="status">
            <span className="sc-banner-icon">{feasible ? <CircleCheck size={20} aria-hidden="true" /> : <Scale size={20} aria-hidden="true" />}</span>
            <p>
              <strong>{feasible ? t("page.statusOk") : t("page.statusStop")}</strong>
              <span>{feasible ? t("page.statusOkNote") : t("page.statusStopNote")}</span>
            </p>
            {bundle.recordedRun && (
              <a className="btn btn-primary btn-small" href={links.replay(bundle.id)}>
                <Play size={15} aria-hidden="true" /> {t("page.watch")}
              </a>
            )}
          </div>
        </header>

        <section className="brief" aria-label={t("page.who")}>
          <ul className="brief-travelers">
            {scenario.travelers.map((traveler) => (
              <li key={traveler.id}>
                <Avatar id={traveler.id} size={40} />
                <span>
                  <b>{travelerLabel(traveler.id)}</b>
                  <span className="muted">{travelerSummaryLine(traveler, travelerProfile(traveler, scenario, world))}</span>
                </span>
              </li>
            ))}
          </ul>
          <div className="brief-rules">
            <BriefGroup title={t("brief.mandatory")} items={brief.mandatory} tone="must" />
            <BriefGroup title={t("brief.destination")} items={brief.destination} note={hasPassportRule ? t("brief.passportNote") : undefined} tone="dest" />
            <BriefGroup title={t("brief.preferences")} items={brief.preferences} note={t("brief.prefsNote")} tone="pref" />
          </div>
        </section>

        {feasible ? <PlanView plan={plan} scenario={scenario} /> : <InfeasibleView plan={plan} scenario={scenario} bundle={bundle} />}

        <nav className="pager" aria-label={t("page.pagerAria")}>
          {previous ? (
            <a href={links.scenario(previous.id)}>
              <ArrowLeft size={16} aria-hidden="true" className="flip" /> {t("page.pagerItem", { n: previous.id.slice(1) })}
            </a>
          ) : (
            <span />
          )}
          {next && (
            <a href={links.scenario(next.id)}>
              {t("page.pagerItem", { n: next.id.slice(1) })} <ArrowRight size={16} aria-hidden="true" className="flip" />
            </a>
          )}
        </nav>
      </div>
    </main>
  );
}
