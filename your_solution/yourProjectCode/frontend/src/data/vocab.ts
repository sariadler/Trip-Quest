import { t, getLang } from "../i18n/core";
import { DESTINATION_NAMES, travelerName } from "../i18n/content";
import type { AgentId, RelaxationName, TraceAction } from "./types";

/**
 * Product vocabulary: labels for the project's own agents, actions and relaxations in the active language.
 * These are functions (not constants) so they always follow the language switch.
 */

export const AGENT_ORDER: AgentId[] = ["travel_agent", "logistics", "itinerary", "traveler_advocate"];

export const agentLabel = (id: AgentId): string => t(`agent.${id}`);
export const agentShort = (id: AgentId): string => t(`agent.short.${id}`);
export const agentRole = (id: AgentId): string => t(`role.${id}`);

export const actionLabel = (action: TraceAction): string => t(`action.${action}`);
export const actionPast = (action: TraceAction): string => t(`action.past.${action}`);

export const relaxLabel = (name: RelaxationName): string => t(`relax.${name}`);
export const relaxHint = (name: RelaxationName): string => t(`relaxHint.${name}`);

export function destinationName(code: string): string {
  return DESTINATION_NAMES[code]?.[getLang()].name ?? code;
}

export function destinationCountry(code: string): string {
  return DESTINATION_NAMES[code]?.[getLang()].country ?? "";
}

export function travelerLabel(id: string): string {
  return travelerName(id);
}

export function recipientLabel(recipient: AgentId | "noa"): string {
  return recipient === "noa" ? t("agent.noa") : agentLabel(recipient);
}

/** "Noa", "Noa and Dana", "Noa, Dana and Itai": a readable list of traveler names in the active language. */
export function joinNames(ids: string[]): string {
  const names = ids.map(travelerLabel);
  if (names.length <= 1) return names.join("");
  const head = names.slice(0, -1).join(", ");
  return t("x.and", { a: head, b: names[names.length - 1] });
}
