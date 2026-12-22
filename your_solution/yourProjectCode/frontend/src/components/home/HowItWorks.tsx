import { ShieldCheck } from "lucide-react";
import { agentLabel, agentRole, actionLabel } from "../../data/vocab";
import type { AgentId, TraceAction } from "../../data/types";
import { useI18n } from "../../i18n";
import { ACTION_ICON, ACTION_TONE, AGENT_ICON } from "../replay/icons";

const ACTIONS: TraceAction[] = ["propose", "veto", "revise", "approve", "escalate"];
const SPECIALISTS: AgentId[] = ["logistics", "itinerary", "traveler_advocate"];

/** Behind the scenes: three specialists connected only to the Travel Agent, plus the Python validator. */
export function HowItWorks() {
  const { t } = useI18n();
  const TravelIcon = AGENT_ICON.travel_agent;
  return (
    <section id="how-it-works" className="section section-white" aria-labelledby="how-title">
      <div className="tq-wrap">
        <div className="section-head">
          <p className="eyebrow">{t("how.eyebrow")}</p>
          <h2 id="how-title" className="section-title">
            {t("how.title")}
          </h2>
          <p className="section-lead">{t("how.lead")}</p>
        </div>

        <div className="org">
          <div className="org-top">
            <div className="org-node org-hub" data-agent="travel_agent">
              <span className="step-agent-icon big" data-agent="travel_agent">
                <TravelIcon size={22} aria-hidden="true" />
              </span>
              <div>
                <h3>{agentLabel("travel_agent")}</h3>
                <p>{agentRole("travel_agent")}</p>
              </div>
            </div>
            <div className="org-link" aria-hidden="true">
              <span>{t("how.checks")}</span>
            </div>
            <div className="org-node org-validator">
              <span className="org-validator-icon">
                <ShieldCheck size={22} aria-hidden="true" />
              </span>
              <div>
                <h3>{t("how.validator")}</h3>
                <p>{t("how.validatorText")}</p>
              </div>
            </div>
          </div>

          <ul className="org-roles" aria-label={t("how.listAria")}>
            {SPECIALISTS.map((id) => {
              const Icon = AGENT_ICON[id];
              return (
                <li key={id} className="org-node" data-agent={id}>
                  <span className="step-agent-icon big" data-agent={id}>
                    <Icon size={22} aria-hidden="true" />
                  </span>
                  <div>
                    <h3>{agentLabel(id)}</h3>
                    <p>{agentRole(id)}</p>
                  </div>
                </li>
              );
            })}
          </ul>
        </div>

        <details className="loop-details">
          <summary>{t("how.stepsSummary")}</summary>
          <ol className="loop">
            {ACTIONS.map((action, i) => {
              const Icon = ACTION_ICON[action];
              return (
                <li key={action} data-tone={ACTION_TONE[action]}>
                  <span className="loop-dot">
                    <Icon size={16} aria-hidden="true" />
                  </span>
                  <div>
                    <b>
                      {i + 1}. {actionLabel(action)}
                    </b>
                    <p>{t(`meaning.${action}`)}</p>
                  </div>
                </li>
              );
            })}
          </ol>
          <p className="fine">{t("how.rules")}</p>
        </details>
      </div>
    </section>
  );
}
