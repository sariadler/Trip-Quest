import { Globe, IdCard, Info, MessageCircleQuestion, SearchCheck, TriangleAlert, Wallet, type LucideIcon } from "lucide-react";
import { useId, useState } from "react";
import type { ScenarioBundle } from "../../data/adapter";
import { formatDate, formatMoney } from "../../data/analysis";
import { destinationConflicts, type ConflictKind, type DestinationConflict } from "../../data/conflicts";
import { imageUrl, photoFor } from "../../data/destinations";
import { passportRestrictions } from "../../data/passport";
import type { Alternative, InfeasiblePlan, Scenario } from "../../data/types";
import { destinationName, relaxHint, relaxLabel, travelerLabel } from "../../data/vocab";
import { world } from "../../data/world";
import { useReplay } from "../../hooks";
import { useI18n } from "../../i18n";
import { Avatar } from "../Avatar";
import { Recorded } from "../Recorded";
import { PlanView } from "./PlanView";

interface Props {
  plan: InfeasiblePlan;
  scenario: Scenario;
  /** The scenario bundle. When a recorded run exists, its screening facts add verified figures to the cards. */
  bundle?: ScenarioBundle;
}

const KIND_ICON: Record<ConflictKind, LucideIcon> = {
  abroad_only: Globe,
  passport: IdCard,
  group_budget: Wallet,
  personal_budget: Wallet,
  other: Info,
};

/** One destination that cannot be planned as requested: photo, short reason, verified figures, full text on demand. */
function ConflictCard({ conflict }: { conflict: DestinationConflict }) {
  const { t } = useI18n();
  const photo = conflict.code ? photoFor(conflict.code) : undefined;
  const name = conflict.code ? destinationName(conflict.code) : t("inf.card.other.title");
  return (
    <article className="conflict" data-kind={conflict.kinds[0]}>
      <div className="conflict-photo" aria-hidden={photo ? undefined : true}>
        {photo && <img src={imageUrl(photo)} alt="" style={{ objectPosition: photo.focus }} loading="lazy" decoding="async" />}
      </div>
      <header className="conflict-head">
        <span className="conflict-icons" aria-hidden="true">
          {conflict.kinds.map((kind) => {
            const Icon = KIND_ICON[kind];
            return (
              <span key={kind} className="conflict-icon">
                <Icon size={18} />
              </span>
            );
          })}
        </span>
        <div>
          <h4>{name}</h4>
          <p className="conflict-title">{conflict.title}</p>
        </div>
      </header>
      <p className="conflict-text">{conflict.text}</p>
      <dl className="conflict-figures">
        {conflict.figures.map((figure, i) => (
          <div key={`${figure.label}-${i}`} data-emphasis={figure.emphasis || undefined}>
            <dt>{figure.label}</dt>
            <dd>{figure.value}</dd>
          </div>
        ))}
      </dl>
      <details className="conflict-details">
        <summary>{t("inf.card.details")}</summary>
        <div className="conflict-details-body">
          <span className="step-recorded-label">{t("inf.card.recorded")}</span>
          <Recorded as="p" text={conflict.recorded} />
        </div>
      </details>
    </article>
  );
}

/** What has to be true in reality for an alternative to work, derived from the rules and the scenario. */
function AlternativeNotes({ alternative, scenario }: { alternative: Alternative; scenario: Scenario }) {
  const { t } = useI18n();
  const notes: string[] = [];
  if (alternative.relaxes.includes("abroad_only")) notes.push(t("inf.abroadNote"));
  if (alternative.relaxes.includes("budget")) notes.push(t("inf.budgetNote"));
  const passportLines = alternative.relaxes.includes("passport")
    ? scenario.travelers.flatMap((traveler) =>
        passportRestrictions(traveler, scenario, world.destinations)
          .filter((r) => r.destination === alternative.destination)
          .map((r) =>
            t("inf.passportDetail", {
              name: travelerLabel(traveler.id),
              expires: formatDate(r.expires, { day: "numeric", month: "short", year: "numeric" }),
              dest: destinationName(r.destination),
              required: formatDate(r.required, { day: "numeric", month: "short", year: "numeric" }),
            }),
          ),
      )
    : [];
  if (notes.length === 0 && passportLines.length === 0) return null;
  return (
    <div className="alt-notes">
      {passportLines.length > 0 && (
        <p className="alt-warning">
          <TriangleAlert size={18} aria-hidden="true" />
          <span>
            {passportLines.join(" ")} {t("inf.passportWarn")}
          </span>
        </p>
      )}
      {notes.map((note) => (
        <p key={note} className="alt-note">
          <Info size={16} aria-hidden="true" /> {note}
        </p>
      ))}
    </div>
  );
}

export function InfeasibleView({ plan, scenario, bundle }: Props) {
  const { t } = useI18n();
  const [replayState] = useReplay(bundle);
  const conflicts = destinationConflicts(plan, scenario, replayState.status === "ready" ? replayState.replay : undefined);
  const [selected, setSelected] = useState(0);
  const groupId = useId();
  const alternative = plan.alternatives[selected];

  return (
    <div className="infeasible">
      <section className="why" aria-labelledby="why-title">
        <h3 id="why-title">
          <SearchCheck size={22} aria-hidden="true" /> {t("inf.whyTitle")}
        </h3>
        <p className="muted">{t("inf.whyText")}</p>
        <div className="conflict-grid">
          {conflicts.map((conflict, i) => (
            <ConflictCard key={`${conflict.code ?? "x"}-${i}`} conflict={conflict} />
          ))}
        </div>
      </section>

      <section className="question" aria-labelledby="question-title">
        <Avatar id="noa" size={64} selected />
        <div>
          <h3 id="question-title">
            <MessageCircleQuestion size={20} aria-hidden="true" /> {t("inf.questionTitle")}
          </h3>
          <Recorded as="p" text={plan.question_for_human} />
        </div>
      </section>

      <section aria-labelledby="alt-title">
        <h3 id="alt-title" className="alt-title">
          {t("inf.altTitle", { count: plan.alternatives.length })}
        </h3>
        <p className="notice-soft">
          <Info size={16} aria-hidden="true" /> {t("inf.altNote")}
        </p>

        <div className="table-scroll">
          <table className="compare">
            <thead>
              <tr>
                <th scope="col">
                  <span className="sr-only">{t("inf.col.select")}</span>
                </th>
                <th scope="col">{t("inf.col.destination")}</th>
                <th scope="col">{t("inf.col.relaxes")}</th>
                <th scope="col">{t("inf.col.total")}</th>
                <th scope="col">{t("inf.col.vs")}</th>
              </tr>
            </thead>
            <tbody>
              {plan.alternatives.map((alt, i) => {
                const diff = alt.budget.total - scenario.group_budget_ils;
                return (
                  <tr key={`${alt.destination}-${alt.relaxes.join()}`} data-selected={i === selected || undefined}>
                    <td>
                      <input
                        type="radio"
                        name={groupId}
                        id={`${groupId}-${i}`}
                        checked={i === selected}
                        onChange={() => setSelected(i)}
                        aria-label={t("inf.explore", { dest: destinationName(alt.destination) })}
                      />
                    </td>
                    <th scope="row">
                      <label htmlFor={`${groupId}-${i}`}>{destinationName(alt.destination)}</label>
                    </th>
                    <td>
                      {alt.relaxes.map((r) => (
                        <span key={r} className="chip chip-plum">
                          {relaxLabel(r)}
                        </span>
                      ))}
                    </td>
                    <td>{formatMoney(alt.budget.total)}</td>
                    <td>
                      <span className={diff > 0 ? "over" : "under"}>{diff > 0 ? t("inf.over", { amount: formatMoney(diff) }) : t("inf.under", { amount: formatMoney(-diff) })}</span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {alternative && (
          <div className="alt-detail" aria-live="polite">
            <div className="alt-banner">
              <span className="chip chip-plum">{t("inf.relaxes", { rules: alternative.relaxes.map(relaxLabel).join(", ") })}</span>
              <p>
                {alternative.relaxes.map(relaxHint).join(" ")} {t("inf.stillHolds")}
              </p>
            </div>
            <AlternativeNotes alternative={alternative} scenario={scenario} />
            <PlanView plan={alternative} scenario={scenario} />
          </div>
        )}
      </section>
    </div>
  );
}
