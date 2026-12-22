/** Typed shapes of the real project files the UI reads (scenarios, trip plans, traces, run logs). */

export interface Traveler {
  id: string;
  name: string;
  passport_expires: string;
  max_steps: number | null;
  dietary: string | null;
  personal_budget_ils: number | null;
  wishes: string[];
  notes: string;
}

export interface Scenario {
  scenario_id: string;
  title: string;
  story: string;
  today: string;
  trip: { start_date: string; end_date: string; origin: string; note: string };
  group_budget_ils: number;
  abroad_only: boolean;
  currency: string;
  destinations_allowed: string[];
  travelers: Traveler[];
}

export interface Ticket {
  transport_id: string;
  date: string;
  traveler_ids: string[];
}

export interface Room {
  room_type: "single" | "double";
  traveler_ids: string[];
}

export interface Stay {
  hotel_id: string;
  check_in: string;
  check_out: string;
  rooms: Room[];
}

export interface ActivityItem {
  activity_id: string;
  start: string;
  end: string;
  traveler_ids: string[];
}

export interface DayPlan {
  date: string;
  items: ActivityItem[];
}

export interface DocumentEntry {
  doc_id: string;
  traveler_ids: string[];
}

export interface Tradeoff {
  traveler_id: string;
  issue: string;
  decision: string;
  reason: string;
}

export interface Budget {
  total: number;
  by_category: {
    transport: number;
    lodging: number;
    activities: number;
    documents: number;
    local_transport: number;
  };
}

export type RelaxationName = "budget" | "passport" | "abroad_only" | "everyone_travels";

/** The part of a plan that describes one concrete trip. */
export interface PlanBody {
  destination: string;
  traveler_ids: string[];
  transport: Ticket[];
  lodging: Stay[];
  days: DayPlan[];
  documents: DocumentEntry[];
  tradeoffs: Tradeoff[];
  budget: Budget;
}

export interface FeasiblePlan extends PlanBody {
  scenario_id: string;
  status: "feasible";
}

export interface Alternative extends PlanBody {
  relaxes: RelaxationName[];
}

export interface InfeasiblePlan {
  scenario_id: string;
  status: "infeasible";
  violated_constraints: string[];
  question_for_human: string;
  alternatives: Alternative[];
}

export type TripPlan = FeasiblePlan | InfeasiblePlan;

export type AgentId = "travel_agent" | "logistics" | "itinerary" | "traveler_advocate";
/** Who a message is addressed to: an agent, or Noa (the human) when the team escalates. */
export type Recipient = AgentId | "noa";
export type TraceAction = "propose" | "veto" | "revise" | "approve" | "escalate";

/** One line of the official trace file. */
export interface TraceStep {
  step: number;
  agent: AgentId;
  action: TraceAction;
  summary: string;
  round: number;
}

export type RunEventKind = "message" | "engine_check" | "decision" | "review" | "gemini_call" | "system";

export interface EngineViolation {
  code: string;
  message: string;
  blocking: boolean;
  evidence: string;
  traveler_ids: string[];
  item_ids: string[];
}

/** One line of the extended run log saved next to the official trace. */
export interface RunEvent {
  seq: number;
  kind: RunEventKind;
  agent: AgentId | null;
  action: TraceAction | null;
  summary: string;
  round: number;
  track: string;
  recipient?: Recipient | null;
  details?: { violations?: EngineViolation[]; passed?: boolean } & Record<string, unknown>;
  at: string;
  official_step?: number;
}

export interface RunDecision {
  track: string;
  round: number;
  decision_type: string;
  action?: string;
  decided_by?: string;
  rationale?: string;
}

export interface RunSummary {
  scenario_id: string;
  outcome: string;
  outcome_reason: string;
  generations_used: number;
  error: unknown;
}

// ---- World data (the travel catalog) -------------------------------------------------

export interface TransportRecord {
  id: string;
  direction: "outbound" | "return";
  city: string;
  mode: string;
  depart: string;
  arrive: string;
  price_pp: number;
  name: string;
}

export interface HotelRecord {
  id: string;
  city: string;
  name: string;
  stars: number;
  steps: number;
  quiet: boolean;
  room_price_per_night: { single?: number; double?: number };
}

export interface ActivityRecord {
  id: string;
  city: string;
  name: string;
  category: string;
  price_pp: number;
  duration_min: number;
  steps: number;
  quiet: boolean | null;
  vegetarian_ok: boolean | null;
  /** Opening hours and notes exist in activities.json; shown only in the optional details. */
  open?: string;
  close?: string;
  notes?: string;
}

/** Passport rule of a destination (rules.json). Null for destinations without one. */
export interface PassportRule {
  type: "schengen" | "valid_through_stay" | string;
  min_validity_months_after_departure?: number;
  note: string;
}

export interface DestinationRule {
  name: string;
  country: string;
  abroad: boolean;
  local_transport_pp_per_day: number;
  passport?: PassportRule | null;
  documents?: string[];
}

export interface DocumentRule {
  name: string;
  fee_pp_ils: number;
}

