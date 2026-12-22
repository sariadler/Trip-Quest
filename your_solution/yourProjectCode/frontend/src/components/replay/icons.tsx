import { Ban, CalendarDays, CircleCheck, Compass, Flag, RefreshCw, Route, Send, UserCheck, type LucideIcon } from "lucide-react";
import type { AgentId, TraceAction } from "../../data/types";

export const AGENT_ICON: Record<AgentId, LucideIcon> = {
  travel_agent: Compass,
  logistics: Route,
  itinerary: CalendarDays,
  traveler_advocate: UserCheck,
};

export const ACTION_ICON: Record<TraceAction, LucideIcon> = {
  propose: Send,
  veto: Ban,
  revise: RefreshCw,
  approve: CircleCheck,
  escalate: Flag,
};

export const ACTION_TONE: Record<TraceAction, string> = {
  propose: "blue",
  veto: "plum",
  revise: "lav",
  approve: "good",
  escalate: "ink",
};
