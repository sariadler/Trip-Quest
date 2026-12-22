import { UserRound } from "lucide-react";
import { agentShort } from "../../data/vocab";
import { useI18n } from "../../i18n";
import type { ReplayStep } from "../../data/replay";
import type { AgentId, Recipient } from "../../data/types";
import { ACTION_TONE, AGENT_ICON } from "./icons";

/**
 * The team as the product runs it: every message goes through the orchestrator.
 * Nodes are HTML (crisp text, real focus order); the lines are an SVG underlay.
 * Noa is the human the team escalates to when no plan can satisfy every rule.
 */
type NodeId = AgentId | "noa";

const POSITIONS: Record<NodeId, { x: number; y: number }> = {
  travel_agent: { x: 50, y: 52 },
  logistics: { x: 14, y: 22 },
  itinerary: { x: 86, y: 22 },
  traveler_advocate: { x: 22, y: 86 },
  noa: { x: 78, y: 86 },
};

const SPOKES: NodeId[] = ["logistics", "itinerary", "traveler_advocate", "noa"];

function activeSpoke(step: ReplayStep | undefined): NodeId | null {
  if (!step) return null;
  if (step.agent !== "travel_agent") return step.agent;
  const target: Recipient | null = step.recipient;
  return target && target !== "travel_agent" ? target : null;
}

interface Props {
  step: ReplayStep | undefined;
  compact?: boolean;
}

export function AgentGraph({ step, compact = false }: Props) {
  const { t } = useI18n();
  const spoke = activeSpoke(step);
  const tone = step ? ACTION_TONE[step.action] : "blue";
  const nodes = Object.keys(POSITIONS) as NodeId[];
  return (
    <div className={`graph${compact ? " graph-compact" : ""}`} data-tone={tone}>
      <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        {SPOKES.map((id) => (
          <line
            key={id}
            x1={POSITIONS.travel_agent.x}
            y1={POSITIONS.travel_agent.y}
            x2={POSITIONS[id].x}
            y2={POSITIONS[id].y}
            vectorEffect="non-scaling-stroke"
            className={spoke === id ? "graph-line active" : id === "noa" ? "graph-line human" : "graph-line"}
          />
        ))}
      </svg>
      {nodes.map((id) => {
        const Icon = id === "noa" ? UserRound : AGENT_ICON[id];
        const isActor = step?.agent === id;
        const isTarget = step?.recipient === id;
        return (
          <div
            key={id}
            className="graph-node"
            data-agent={id}
            data-human={id === "noa" || undefined}
            data-state={isActor ? "actor" : isTarget ? "target" : "idle"}
            style={{ left: `${POSITIONS[id].x}%`, top: `${POSITIONS[id].y}%` }}
          >
            <span className="graph-icon">
              <Icon size={compact ? 18 : 22} aria-hidden="true" />
            </span>
            <span className="graph-label">{id === "noa" ? t("graph.noa") : agentShort(id)}</span>
          </div>
        );
      })}
    </div>
  );
}
