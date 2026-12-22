import { Check, Info, X } from "lucide-react";
import { explainStep, type ExplainContext, type PointTone } from "../../data/explain";
import { trackLabel, type ReplayStep } from "../../data/replay";
import { actionLabel, agentLabel } from "../../data/vocab";
import { useI18n } from "../../i18n";
import { HebrewText } from "../HebrewText";
import { ACTION_ICON, ACTION_TONE, AGENT_ICON } from "./icons";

interface Props {
  step: ReplayStep;
  total: number;
  context: ExplainContext;
  /** Show the explanation details and the technical records. */
  detailed?: boolean;
}

export function ActionChip({ step }: { step: ReplayStep }) {
  const Icon = ACTION_ICON[step.action];
  return (
    <span className="action-chip" data-tone={ACTION_TONE[step.action]}>
      <Icon size={14} aria-hidden="true" />
      {actionLabel(step.action)}
    </span>
  );
}

function PointIcon({ tone }: { tone: PointTone }) {
  if (tone === "ok") return <Check size={15} aria-hidden="true" />;
  if (tone === "bad") return <X size={15} aria-hidden="true" />;
  if (tone === "note") return <Info size={15} aria-hidden="true" />;
  return <span className="point-dot" aria-hidden="true" />;
}

export function StepCard({ step, total, context, detailed = false }: Props) {
  const { t } = useI18n();
  const AgentIcon = AGENT_ICON[step.agent];
  const explanation = explainStep(step, context);
  const checks = step.evidence.filter((e) => e.kind === "engine_check" || e.kind === "decision");
  const violations = step.evidence.flatMap((e) => e.violations);

  return (
    <article className="step-card" data-tone={ACTION_TONE[step.action]}>
      <header className="step-card-head">
        <span className="step-agent">
          <span className="step-agent-icon" data-agent={step.agent}>
            <AgentIcon size={18} aria-hidden="true" />
          </span>
          <span>
            <span className="step-agent-name">{agentLabel(step.agent)}</span>
            <span className="step-meta">
              {t("card.step", { i: step.index + 1, n: total })} · {t("card.round", { n: step.round })} · {trackLabel(step.track)}
            </span>
          </span>
        </span>
        <ActionChip step={step} />
      </header>

      <p className="step-sentence">{explanation.what}</p>

      {detailed && explanation.why && (
        <p className="step-why">
          <b>{t("card.why")}</b> {explanation.why}
        </p>
      )}

      {detailed && explanation.points.length > 0 && (
        <ul className="step-points">
          {explanation.points.map((point, i) => (
            <li key={i} data-tone={point.tone}>
              <PointIcon tone={point.tone} />
              <span>{point.text}</span>
            </li>
          ))}
        </ul>
      )}

      {detailed && (
        <details className="step-tech">
          <summary>{t("card.technical")}</summary>
          <div className="step-tech-body">
            <div>
              <span className="step-recorded-label">{t("card.recorded")}</span>
              <HebrewText as="p" text={step.summary} />
            </div>
            {step.rationale && (
              <div>
                <span className="step-recorded-label">{t("card.reason")}</span>
                <p dir="auto">{step.rationale}</p>
              </div>
            )}
            {(checks.length > 0 || violations.length > 0) && (
              <div>
                <span className="step-recorded-label">{t("card.engine")}</span>
                <ul className="step-records">
                  {checks.map((check) => (
                    <li key={check.seq}>
                      <bdi dir="auto">{check.summary}</bdi>
                    </li>
                  ))}
                  {violations.map((violation, i) => (
                    <li key={`${violation.code}-${i}`}>
                      <code>{violation.code}</code> <bdi dir="auto">{violation.evidence || violation.message}</bdi>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        </details>
      )}
    </article>
  );
}
