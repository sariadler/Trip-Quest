"""Offline orchestrator tests: scripted model answers, real datasets, real engine."""

from __future__ import annotations

import ast
import copy
import importlib.util
from pathlib import Path
from typing import Any

import pytest

from orchestrator_mocks import (
    ScriptedClient,
    brief,
    decision,
    greedy_itinerary,
    human_question,
    review,
)
from trip_quest.agent_runtime import REPO_ROOT
from trip_quest.data_access import load_scenario, load_world
from trip_quest.engine import validate_plan
from trip_quest.contracts import ItineraryProposal, LogisticsProposal
from trip_quest.feasibility import screen_scenario
from trip_quest.gemini_client import GeminiAPIError
from trip_quest.orchestrator.runner import run_workflow, write_outputs

WORLD = load_world()
VALIDATOR_PATH = REPO_ROOT / "instructions_and_data" / "selfValidationTool" / "validate.py"
CODE_DIR = Path(__file__).resolve().parents[1] / "trip_quest"
S2_DATES = ["2027-03-11", "2027-03-12", "2027-03-13", "2027-03-14", "2027-03-15"]


def official_validator():
    spec = importlib.util.spec_from_file_location("official_validate", VALIDATOR_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


VALIDATOR = official_validator()
VALIDATOR_WORLD = VALIDATOR.World(str(REPO_ROOT / "instructions_and_data" / "data"))


def assert_official(result: dict[str, Any]) -> None:
    scenario = load_scenario(result["scenario_id"])
    plan = copy.deepcopy(result["trip_plan"])
    fails, _ = VALIDATOR.check_trip_plan(VALIDATOR_WORLD, scenario, plan)
    trace_fails, _ = VALIDATOR.check_trace(result["trace"], scenario, plan["status"])
    assert fails == [] and trace_fails == [], fails + trace_fails


def witness(sid: str, destination: str) -> dict[str, Any]:
    screening = screen_scenario(load_scenario(sid), world=WORLD)
    return screening.destinations[destination].witness.model_dump()


def inject(base, mutate):
    """Build a valid itinerary from the context, then let ``mutate`` break it."""

    def build(context):
        payload = base(context)
        mutate(context, payload)
        return payload

    return build


def open_days(context, payload):
    allowed = context.get("dates_to_change")
    return [day for day in payload["days"] if allowed is None or day["date"] in allowed]


def add_closed_activity(context, payload):
    for day in open_days(context, payload):
        closed = context["closed_activity_ids_by_date"][day["date"]]
        if closed:
            travelers = [t["id"] for t in context["travelers"]]
            day["items"].append({"activity_id": closed[0], "start": "10:00", "end": "12:00", "traveler_ids": travelers})
            return
    raise AssertionError("no closed activity in this scenario")


def add_step_violation(context, payload):
    limited = [t for t in context["travelers"] if t["max_steps"] is not None]
    full_days = context["trip_dates"][1:-1]
    for traveler in limited:
        for activity in context["activities"]:
            if activity["steps"] <= traveler["max_steps"]:
                continue
            for day in [d for d in open_days(context, payload) if d["date"] in full_days]:
                window = activity["hours_by_date"][day["date"]]
                if window["available"]:
                    start = window["open"]
                    hours, minutes = map(int, start.split(":"))
                    end_min = hours * 60 + minutes + activity["duration_min"]
                    day["items"] = [i for i in day["items"] if i["start"] >= f"{end_min // 60:02d}:{end_min % 60:02d}"]
                    day["items"].insert(0, {
                        "activity_id": activity["id"], "start": start,
                        "end": f"{end_min // 60:02d}:{end_min % 60:02d}", "traveler_ids": [traveler["id"]],
                    })
                    return
    raise AssertionError("no step violation available")


def happy_script(sid="s2", destination="ETH", **overrides):
    script = {
        "PlanningBrief": [brief()],
        "LogisticsProposal": [witness(sid, destination)],
        "ItineraryProposal": [greedy_itinerary()],
        "TravelerReview": [review()],
        "RevisionDecision": [decision("approve")],
    }
    script.update(overrides)
    return script


def specialist_events(result):
    return [e for e in result["trace"] if e["agent"] in {"logistics", "itinerary", "traveler_advocate"}]


# --------------------------------------------------------------------------
# Success path
# --------------------------------------------------------------------------


def test_feasible_run_produces_official_plan_and_trace(tmp_path):
    client = ScriptedClient(happy_script())
    result = run_workflow("s2", client, world=WORLD)

    assert result["outcome"] == "feasible"
    assert client.titles() == [
        "PlanningBrief", "LogisticsProposal", "ItineraryProposal",
        "TravelerReview", "RevisionDecision",
    ]
    assert_official(result)
    plan = result["trip_plan"]
    report = validate_plan(
        load_scenario("s2"),
        LogisticsProposal.model_validate({k: plan[k] for k in ("destination", "traveler_ids", "transport", "lodging", "documents")}),
        ItineraryProposal.model_validate({"destination": plan["destination"], "days": plan["days"]}),
        world=WORLD,
    )
    assert report.unrestricted_passed
    assert plan["budget"]["total"] == report.computed_budget.total
    written = write_outputs(result, tmp_path)
    assert {path.name for path in written} == {"trip_plan_s2.json", "trace_s2.json"}


def test_trace_matches_real_calls_and_official_fields():
    client = ScriptedClient(happy_script())
    result = run_workflow("s2", client, world=WORLD)

    specialist_calls = [c for c in result["calls"] if c["agent"] != "travel_agent"]
    assert len(specialist_events(result)) == len(specialist_calls)
    assert all(set(event) == {"step", "agent", "action", "summary", "round"} for event in result["trace"])
    assert [event["step"] for event in result["trace"]] == list(range(1, len(result["trace"]) + 1))
    assert result["generations_used"] == len(client.calls) == len(result["calls"])


# --------------------------------------------------------------------------
# Veto, targeted correction, preservation
# --------------------------------------------------------------------------


def test_engine_veto_routes_only_the_violating_date_and_preserves_others():
    changed_everything = inject(greedy_itinerary(per_day=1), lambda ctx, p: None)
    client = ScriptedClient(happy_script(
        ItineraryProposal=[inject(greedy_itinerary(), add_closed_activity), changed_everything],
        RevisionDecision=[decision("revise_itinerary"), decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    assert result["outcome"] == "feasible"
    actions = [(e["agent"], e["action"], e["round"]) for e in result["trace"]]
    assert ("travel_agent", "veto", 1) in actions
    assert ("travel_agent", "revise", 2) in actions
    assert ("itinerary", "revise", 2) in actions

    revision_call = [c for c in client.calls if c["title"] == "ItineraryProposal"][1]["context"]
    assert len(revision_call["dates_to_change"]) == 1
    assert revision_call["revision_feedback"][0]["code"] == "ACTIVITY_CLOSED_DAY"
    first = [c for c in client.calls if c["title"] == "ItineraryProposal"][0]
    first_days = {d["date"]: d for d in greedy_itinerary()(first["context"])["days"]}
    final_days = {d["date"]: d for d in result["trip_plan"]["days"]}
    for date in revision_call["preserve_dates"]:
        assert final_days[date] == first_days[date]
    assert_official(result)


def test_multiple_violations_are_aggregated_into_one_round():
    def two_problems(ctx, payload):
        add_closed_activity(ctx, payload)
        add_step_violation(ctx, payload)

    client = ScriptedClient(happy_script(
        ItineraryProposal=[inject(greedy_itinerary(), two_problems), greedy_itinerary()],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_itinerary"), decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    assert result["outcome"] == "feasible"
    revise_events = [e for e in result["trace"] if e["agent"] == "travel_agent" and e["action"] == "revise"]
    assert len(revise_events) == 1
    feedback = [c for c in client.calls if c["title"] == "ItineraryProposal"][1]["context"]["revision_feedback"]
    assert {"ACTIVITY_CLOSED_DAY", "ACTIVITY_STEPS"} <= {item["code"] for item in feedback}
    assert max(e["round"] for e in result["trace"]) == 2


def test_round_limit_stops_after_three_rounds_without_a_verified_candidate():
    broken = {"destination": "ETH"}
    client = ScriptedClient(happy_script(
        ItineraryProposal=[broken, broken, broken],
        TravelerReview=[], RevisionDecision=[],
    ))
    result = run_workflow("s2", client, world=WORLD)

    assert client.titles().count("ItineraryProposal") == 3
    rounds = [e["round"] for e in result["run_log"] if e["kind"] == "message"]
    assert max(rounds) == 3
    assert result["run_log"][-2]["action"] == "escalate"
    assert result["outcome"] == "unresolved"
    assert result["trip_plan"] is None and result["trace"] is None


def test_last_round_allows_no_correction_and_escalates_without_verified_candidate():
    client = ScriptedClient(happy_script(
        ItineraryProposal=[
            inject(greedy_itinerary(), add_closed_activity),
            inject(greedy_itinerary(), add_step_violation),
            inject(greedy_itinerary(), add_closed_activity),
        ],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_itinerary", itinerary_dates=S2_DATES)] * 2,
    ))
    result = run_workflow("s2", client, world=WORLD)

    third = [d for d in result["decisions"] if d["decision_type"] == "revision_decision" and d["round"] == 3]
    assert [d["allowed"] for d in third] == [["escalate"]]
    assert max(e["round"] for e in result["run_log"]) == 3
    assert not any("strip" in str(e.get("summary", "")) for e in result["run_log"] if e["round"] == 3)
    assert result["outcome"] == "unresolved"
    assert result["trip_plan"] is None


def test_repeated_identical_proposal_strip_opens_a_new_traced_round():
    bad = inject(greedy_itinerary(), add_closed_activity)
    client = ScriptedClient(happy_script(
        ItineraryProposal=[bad, bad],
        RevisionDecision=[decision("revise_itinerary")],
        TravelerReview=[review()],
    ))
    result = run_workflow("s2", client, world=WORLD)

    round_two = [d for d in result["decisions"] if d["decision_type"] == "revision_decision" and d["round"] == 2]
    assert round_two[0]["allowed"] == ["strip_flagged_items"]
    assert round_two[0]["decided_by"] == "python_rule"
    assert round_two[0]["removed_participations"]
    strip_events = [e for e in result["trace"] if e["agent"] == "travel_agent" and e["action"] == "revise" and e["round"] == 3]
    assert len(strip_events) == 1 and "הוסרו" in strip_events[0]["summary"]
    round_three = [e for e in result["run_log"] if e["round"] == 3]
    assert any(e["kind"] == "engine_check" for e in round_three)
    assert ("traveler_advocate", "approve") in [(e["agent"], e["action"]) for e in round_three]
    final = [d for d in result["decisions"] if d["decision_type"] == "revision_decision"][-1]
    assert final["round"] == 3 and final["allowed"] == ["approve"]
    assert max(e["round"] for e in result["trace"]) == 3
    assert result["outcome"] == "feasible"
    assert_official(result)


def test_contract_failure_consumes_a_round_not_the_run():
    client = ScriptedClient(happy_script(
        ItineraryProposal=[{"destination": "ETH"}, greedy_itinerary()],
        RevisionDecision=[decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    assert result["outcome"] == "feasible"
    actions = [(e["agent"], e["action"], e["round"]) for e in result["trace"]]
    assert ("travel_agent", "veto", 1) in actions
    assert ("itinerary", "propose", 2) in actions
    assert result["calls"][2]["error"]["kind"] == "contract"


def test_non_json_model_output_is_invalid_output_not_a_provider_failure():
    from trip_quest.gemini_client import GeminiResponseError

    client = ScriptedClient(happy_script(
        ItineraryProposal=[GeminiResponseError("Gemini returned a non-JSON response."), greedy_itinerary()],
        RevisionDecision=[decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    assert result["outcome"] == "feasible"
    assert result["calls"][2]["error"] == {
        "kind": "contract", "type": "GeminiResponseError", "message": "Gemini returned a non-JSON response.",
    }


def test_logistics_violation_goes_to_logistics_and_preserves_other_fields():
    good = witness("s2", "ETH")
    scenario = load_scenario("s2")
    limited = next(t for t in scenario["travelers"] if t["max_steps"] is not None)
    steep = next(h for h in WORLD.hotels.values() if h["city"] == "ETH" and h["steps"] > limited["max_steps"])
    bad = copy.deepcopy(good)
    for stay in bad["lodging"]:
        if any(limited["id"] in room["traveler_ids"] for room in stay["rooms"]):
            stay["hotel_id"] = steep["id"]

    def revised_with_other_transport(context):
        payload = copy.deepcopy(good)
        options = context["destinations"]["ETH"]["outbound_operating_on_start_date"]
        other = next(o["id"] for o in options if o["id"] != good["transport"][0]["transport_id"])
        payload["transport"][0]["transport_id"] = other
        return payload

    client = ScriptedClient(happy_script(
        LogisticsProposal=[bad, revised_with_other_transport],
        RevisionDecision=[decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    actions = [(e["agent"], e["action"], e["round"]) for e in result["trace"]]
    assert actions[:5] == [
        ("travel_agent", "propose", 1), ("logistics", "propose", 1), ("travel_agent", "veto", 1),
        ("travel_agent", "revise", 2), ("logistics", "revise", 2),
    ]
    request = [c for c in client.calls if c["title"] == "LogisticsProposal"][1]["context"]["revision"]
    assert request["affected_fields"] == ["lodging"] and "transport" in request["preserve_fields"]
    assert result["trip_plan"]["transport"][0]["transport_id"] == good["transport"][0]["transport_id"]
    assert result["outcome"] == "feasible"
    assert_official(result)


# --------------------------------------------------------------------------
# Advocate veto verification
# --------------------------------------------------------------------------


def test_unsupported_advocate_veto_is_rejected_and_plan_still_approved():
    veto = {"traveler_id": "noa", "violation_code": "PERSONAL_BUDGET", "explanation": "too expensive"}
    client = ScriptedClient(happy_script(TravelerReview=[review(veto=veto)]))
    result = run_workflow("s2", client, world=WORLD)

    assert result["outcome"] == "feasible"
    assert ("traveler_advocate", "veto") in [(e["agent"], e["action"]) for e in result["trace"]]
    assert result["tracks"][0]["advocate_veto_status"] == "rejected"
    decision_context = [c for c in client.calls if c["title"] == "RevisionDecision"][0]["context"]
    assert decision_context["advocate"]["veto_status"] == "rejected"
    assert "approve" in decision_context["allowed_actions"]


def test_supported_advocate_veto_blocks_approval():
    veto_holder = {}

    def veto_for_step_violation(context):
        violation = next(v for v in context["validation_report"]["violations"] if v["code"] == "ACTIVITY_STEPS")
        veto_holder["traveler"] = violation["traveler_ids"][0]
        return review(veto={"traveler_id": violation["traveler_ids"][0], "violation_code": "ACTIVITY_STEPS",
                            "explanation": "steps"})(context)

    client = ScriptedClient(happy_script(
        ItineraryProposal=[inject(greedy_itinerary(), add_step_violation), greedy_itinerary()],
        TravelerReview=[veto_for_step_violation, review()],
        RevisionDecision=[decision("revise_itinerary"), decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    first_allowed = [c for c in client.calls if c["title"] == "RevisionDecision"][0]["schema"]["properties"]["action"]["enum"]
    assert "approve" not in first_allowed
    assert result["outcome"] == "feasible"
    assert_official(result)


# --------------------------------------------------------------------------
# Infeasible scenario: alternatives and relaxation isolation
# --------------------------------------------------------------------------


def s4_script(keys, question=None):
    screening = screen_scenario(load_scenario("s4"), world=WORLD)
    options = {item.key: item for item in screening.relaxed_options}
    return {
        "AlternativeSelection": [{"selected_keys": keys, "rationale": "scripted"}],
        "LogisticsProposal": [options[key].search.witness.model_dump() for key in keys],
        "ItineraryProposal": [greedy_itinerary() for _ in keys],
        "TravelerReview": [review() for _ in keys],
        "RevisionDecision": [decision("approve") for _ in keys],
        "HumanQuestion": [human_question(question)],
    }


def test_infeasible_scenario_escalates_with_validated_alternatives():
    keys = ["ETH:abroad_only", "ATH:passport"]
    question = "נועה, מה עדיף לך: אילת בארץ, או אתונה בלי כלל תוקף הדרכון?"
    client = ScriptedClient(s4_script(keys, question=question))
    result = run_workflow("s4", client, world=WORLD)

    assert result["outcome"] == "infeasible"
    plan = result["trip_plan"]
    assert [alt["relaxes"] for alt in plan["alternatives"]] == [["abroad_only"], ["passport"]]
    assert plan["question_for_human"] == question
    assert plan["violated_constraints"] and all(any("\u0590" <= ch <= "\u05ff" for ch in line) for line in plan["violated_constraints"])
    assert result["trace"][-1]["action"] == "escalate"
    assert "PlanningBrief" not in client.titles()
    assert_official(result)


def test_relaxation_is_isolated_per_alternative():
    keys = ["ETH:abroad_only", "ATH:passport"]
    client = ScriptedClient(s4_script(keys))
    result = run_workflow("s4", client, world=WORLD)

    logistics_calls = [c["context"] for c in client.calls if c["title"] == "LogisticsProposal"]
    assert [ctx["requested_relaxations"] for ctx in logistics_calls] == [["abroad_only"], ["passport"]]
    assert [list(ctx["destinations"]) for ctx in logistics_calls] == [["ETH"], ["ATH"]]
    scenario = load_scenario("s4")
    for alt in result["trip_plan"]["alternatives"]:
        logistics = LogisticsProposal.model_validate({k: alt[k] for k in ("destination", "traveler_ids", "transport", "lodging", "documents")})
        itinerary = ItineraryProposal.model_validate({"destination": alt["destination"], "days": alt["days"]})
        own = validate_plan(scenario, logistics, itinerary, world=WORLD, relax=alt["relaxes"])
        unrestricted = validate_plan(scenario, logistics, itinerary, world=WORLD)
        assert own.passed and not unrestricted.passed


@pytest.mark.parametrize("question", [
    "נועה, אילת או אתונה, ויש 12345 אפשרויות?",
    "נועה, איזו חלופה את מעדיפה?",
])
def test_question_with_digits_or_missing_destination_falls_back(question):
    keys = ["ETH:abroad_only", "ATH:passport"]
    client = ScriptedClient(s4_script(keys, question=question))
    result = run_workflow("s4", client, world=WORLD)

    plan = result["trip_plan"]
    assert plan["question_for_human"] != question
    assert "אילת" in plan["question_for_human"] and "אתונה" in plan["question_for_human"]
    eth = plan["alternatives"][0]
    assert any("בארץ" in t["issue"] for t in eth["tradeoffs"])
    final = [d for d in result["decisions"] if d["decision_type"] == "final_assembly"][0]
    assert final["decided_by"] == "python_fallback" and final["question_rejections"]
    assert_official(result)


def test_excluded_traveler_is_explained_in_everyone_travels_alternative():
    keys = ["ATH:everyone_travels:-yael", "ETH:abroad_only"]
    client = ScriptedClient(s4_script(keys))
    result = run_workflow("s4", client, world=WORLD)

    alt = result["trip_plan"]["alternatives"][0]
    assert "yael" not in alt["traveler_ids"]
    assert any(t["traveler_id"] == "yael" for t in alt["tradeoffs"])
    assert_official(result)


def drop_traveler_on_second_day(traveler_id):
    def mutate(context, payload):
        day = payload["days"][1]
        for item in day["items"]:
            item["traveler_ids"] = [t for t in item["traveler_ids"] if t != traveler_id]
        day["items"] = [item for item in day["items"] if item["traveler_ids"]]

    return mutate


def test_participation_gap_gets_a_grounded_tradeoff():
    client = ScriptedClient(happy_script(
        ItineraryProposal=[inject(greedy_itinerary(), drop_traveler_on_second_day("ran"))],
    ))
    result = run_workflow("s2", client, world=WORLD)

    final = [d for d in result["decisions"] if d["decision_type"] == "final_assembly"][0]
    assert "PARTICIPATION_RAN" in final["tradeoff_codes"]["main"]
    ran = [t for t in result["trip_plan"]["tradeoffs"] if t["traveler_id"] == "ran"]
    assert ran and S2_DATES[1] in ran[0]["issue"]
    assert "HumanQuestion" not in client.titles()
    assert_official(result)


def over_budget(context, payload):
    """Add every paid option a traveler may join on every full day (forces budget violations)."""

    for day in payload["days"][1:-1]:
        taken = []
        for option in context["schedulable_options_by_date"][day["date"]]:
            if option["price_pp"] > 0 and all(
                option["earliest_start"] >= t["end"] or option["must_end_by"] <= t["start"] for t in taken
            ):
                start = option["earliest_start"]
                h, m = map(int, start.split(":"))
                end = h * 60 + m + option["duration_min"]
                item = {"activity_id": option["activity_id"], "start": start,
                        "end": f"{end // 60:02d}:{end % 60:02d}", "traveler_ids": option["allowed_travelers"]}
                taken.append(item)
        day["items"] = taken or day["items"]


PRICEY_S2_LOGISTICS = {
    "destination": "ETH",
    "traveler_ids": ["noa", "dana", "itai", "ran", "yael"],
    "transport": [
        {"transport_id": "T-ETH-F1", "date": "2027-03-11", "traveler_ids": ["noa", "dana", "itai", "ran", "yael"]},
        {"transport_id": "T-ETH-R1", "date": "2027-03-15", "traveler_ids": ["noa", "dana", "itai", "ran", "yael"]},
    ],
    "lodging": [{
        "hotel_id": "H-ETH-1", "check_in": "2027-03-11", "check_out": "2027-03-15",
        "rooms": [
            {"room_type": "double", "traveler_ids": ["noa", "dana"]},
            {"room_type": "single", "traveler_ids": ["itai"]},
            {"room_type": "single", "traveler_ids": ["ran"]},
            {"room_type": "single", "traveler_ids": ["yael"]},
        ],
    }],
    "documents": [],
}


def test_budget_feedback_lists_paid_participations_and_logistics_share():
    client = ScriptedClient(happy_script(
        LogisticsProposal=[PRICEY_S2_LOGISTICS],
        ItineraryProposal=[inject(greedy_itinerary(), over_budget), greedy_itinerary()],
        TravelerReview=[review(), review()],
        RevisionDecision=[decision("revise_itinerary"), decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    first_decision = [c for c in client.calls if c["title"] == "RevisionDecision"][0]["context"]
    comparison = first_decision["logistics_cost_vs_cheapest_valid_package"]
    assert comparison["cheapest_valid_logistics_total_ils"] < comparison["current_logistics_total_ils"]
    feedback = [c for c in client.calls if c["title"] == "ItineraryProposal"][1]["context"]["revision_feedback"]
    personal = [item for item in feedback if item["code"] == "PERSONAL_BUDGET"]
    assert personal and personal[0]["paid_participations"]
    assert result["outcome"] == "feasible"


# --------------------------------------------------------------------------
# Technical failures and budget
# --------------------------------------------------------------------------


def test_api_failure_stops_without_official_output(tmp_path):
    client = ScriptedClient(happy_script(LogisticsProposal=[GeminiAPIError("503 after retries")]))
    result = run_workflow("s2", client, world=WORLD)

    assert result["outcome"] == "technical_failure"
    assert result["trip_plan"] is None and result["trace"] is None
    assert write_outputs(result, tmp_path) == []
    assert result["calls"][-1]["error"]["kind"] == "technical"


def test_generation_budget_is_a_hard_stop():
    client = ScriptedClient(happy_script())
    result = run_workflow("s2", client, world=WORLD, max_generations=3)

    assert result["outcome"] == "technical_failure"
    assert result["generations_used"] == 3
    assert len(client.calls) == 3


def test_failure_summary_is_actionable_classified_and_secret_free(tmp_path):
    from trip_quest.orchestrator.runner import failure_summary

    leaked = "AIza" + "x" * 35
    client = ScriptedClient(happy_script(LogisticsProposal=[GeminiAPIError(f"503 UNAVAILABLE key={leaked}")]))
    result = run_workflow("s2", client, world=WORLD)
    text = failure_summary(result, tmp_path / "s2")

    assert "scenario s2 - PROVIDER_FAILURE" in text and "agent: logistics" in text
    assert "not an infeasibility conclusion" in text and str(tmp_path / "s2") in text
    assert leaked not in text and "Rerun later" in text

    budget = run_workflow("s2", ScriptedClient(happy_script()), world=WORLD, max_generations=2)
    assert "GENERATION_BUDGET_EXHAUSTED" in failure_summary(budget, None)
    assert "not saved" in failure_summary(budget, None)

    feasible = run_workflow("s2", ScriptedClient(happy_script()), world=WORLD)
    assert failure_summary(feasible, None) is None


def test_unresolved_negotiation_is_classified_separately_from_technical_failures():
    from trip_quest.orchestrator.runner import failure_category

    assert failure_category({"outcome": "unresolved", "error": None}) == "NEGOTIATION_UNRESOLVED"
    assert failure_category({"outcome": "technical_failure", "error": {"message": "Gemini authentication failed: 401"}}) \
        == "PROVIDER_AUTH_FAILURE"
    assert failure_category({"outcome": "technical_failure", "error": {
        "message": "You exceeded your current quota, please check your plan and billing details."}}) \
        == "PROVIDER_QUOTA_EXHAUSTED"
    assert failure_category({"outcome": "infeasible", "error": None}) is None


def test_provider_failure_during_alternatives_is_not_reported_as_infeasible(tmp_path):
    script = s4_script(["ETH:abroad_only", "ATH:passport"])
    script["TravelerReview"] = [review(), GeminiAPIError("503 UNAVAILABLE after retries")]
    result = run_workflow("s4", ScriptedClient(script), world=WORLD)

    assert result["outcome"] == "technical_failure"
    assert result["trip_plan"] is None and result["trace"] is None
    assert write_outputs(result, tmp_path) == []


def test_provider_usage_aggregates_attempts_retries_failures_and_tokens():
    from trip_quest.orchestrator.runner import provider_usage

    calls = [
        {"model": "m", "attempts": 1, "infrastructure_retries": 0, "elapsed_ms": 10,
         "usage": {"prompt_token_count": 5, "candidates_token_count": 2, "total_token_count": 7}},
        {"model": "m", "attempts": 3, "infrastructure_retries": 2, "elapsed_ms": 30, "usage": None,
         "error": {"kind": "contract"}},
        {"model": "m", "attempts": 4, "infrastructure_retries": 3, "elapsed_ms": 40, "usage": None,
         "error": {"kind": "technical"}},
    ]
    usage = provider_usage(calls)

    assert usage["models"] == ["m"]
    assert (usage["logical_generations"], usage["attempts"], usage["infrastructure_retries"]) == (3, 8, 5)
    assert (usage["technical_failures"], usage["contract_failures"]) == (1, 1)
    assert usage["tokens"]["total_token_count"] == 7 and usage["elapsed_ms"] == 80


# --------------------------------------------------------------------------
# Communication boundaries
# --------------------------------------------------------------------------


def test_specialists_only_receive_orchestrator_filtered_context():
    recommendation = {"traveler_id": "itai", "kind": "preference", "issue": "more nightlife",
                      "suggestion": "add nightlife", "evidence": "wish"}
    client = ScriptedClient(happy_script(
        ItineraryProposal=[greedy_itinerary(), greedy_itinerary()],
        TravelerReview=[review(recommendations=[recommendation]), review()],
        RevisionDecision=[decision("revise_itinerary", adopted_recommendations=[0],
                                   itinerary_dates=["2027-03-12"]), decision("approve")],
    ))
    result = run_workflow("s2", client, world=WORLD)

    second = [c for c in client.calls if c["title"] == "ItineraryProposal"][1]["context"]
    assert "findings" not in str(second.keys())
    adopted = [item for item in second["revision_feedback"] if item["code"] == "ADVOCATE_RECOMMENDATION"]
    assert adopted and adopted[0]["suggestion"] == "add nightlife"
    advocate_ctx = [c for c in client.calls if c["title"] == "TravelerReview"][0]["context"]
    assert advocate_ctx["candidate_itinerary"]["participation_notes"] == []
    assert result["outcome"] == "feasible"


def test_only_the_gateway_calls_the_model():
    callers = []
    for path in (CODE_DIR / "orchestrator").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and node.attr == "generate_json":
                callers.append(path.name)
    assert set(callers) == {"gateway.py"}


def test_specialist_modules_do_not_import_the_orchestrator():
    for path in (CODE_DIR / "agents").glob("*.py"):
        assert "orchestrator" not in path.read_text(encoding="utf-8")
