"""Advocate recommendations are screened against verified facts before they can be adopted.

Regression for run17/s3: with the whole group in one verified hotel, the Advocate
suggested a quiet hotel whose steps exceed a step-limited traveler's limit; the
orchestrator adopted it and the run spent its rounds on a candidate the engine
then rejected. Every traveler, hotel and destination here is derived from the
data, not named.
"""

from __future__ import annotations

from orchestrator_mocks import ScriptedClient, brief, decision, greedy_itinerary, review
from trip_quest.contracts import Recommendation
from trip_quest.data_access import load_scenario, load_world
from trip_quest.feasibility import screen_scenario
from trip_quest.orchestrator import evaluation
from trip_quest.orchestrator.recommendations import adoptable_indexes, screen_recommendations
from trip_quest.orchestrator.runner import run_workflow

WORLD = load_world()
SCENARIOS = ("s1", "s2", "s3", "s4")


def _case():
    """A feasible scenario and destination with a shared hotel and a hotel blocked for a step-limited traveler."""

    for sid in SCENARIOS:
        scenario = load_scenario(sid)
        screening = screen_scenario(scenario, world=WORLD)
        limited = [t for t in scenario["travelers"] if t.get("max_steps") is not None]
        free = [t for t in scenario["travelers"] if t.get("max_steps") is None]
        if not limited or not free:
            continue
        for destination, result in screening.destinations.items():
            if result.witness is None:
                continue
            witness = result.witness
            options = evaluation.shared_hotel_review(WORLD, scenario, witness, ())
            feasible = [h for h in options["hotels"] if h["feasible"]]
            blocked = [
                h for h in WORLD.hotels.values()
                if h["city"] == destination and h["steps"] > limited[0]["max_steps"]
            ]
            if feasible and blocked:
                shared = witness.model_copy(update={"lodging": type(witness).model_validate(
                    {**witness.model_dump(), "lodging": feasible[0]["lodging"]}).lodging})
                return sid, scenario, destination, shared, feasible, blocked[0], limited[0], free[0]
    raise AssertionError("no scenario with a shared hotel and a step-blocked hotel")


SID, SCENARIO, DESTINATION, SHARED, FEASIBLE, BLOCKED_HOTEL, LIMITED, FREE = _case()
ALL = [t["id"] for t in SCENARIO["travelers"]]


def _rec(text: str, traveler_id: str | None = None) -> Recommendation:
    return Recommendation(traveler_id=traveler_id, kind="preference", issue=text, suggestion=text, evidence="wish")


def _screen(recs, *, together=True):
    return screen_recommendations(
        WORLD, SCENARIO, recs, destination=DESTINATION, traveler_ids=ALL, group_shares_one_hotel=together,
    )


def test_hotel_that_cannot_host_the_whole_group_is_rejected_while_the_group_shares_one_hotel():
    screened = _screen([_rec(f"Switch to {BLOCKED_HOTEL['id']}, it is quiet.", FREE["id"])])

    assert screened[0]["rejected"] and screened[0]["owner"] == "logistics"
    reason = screened[0]["rejection_reasons"][0]
    assert reason["code"] == "HOTEL_CANNOT_HOST_WHOLE_GROUP" and LIMITED["id"] in reason["blocked_for"]


def test_the_same_hotel_stays_adoptable_for_an_unrestricted_traveler_when_the_group_is_already_split():
    screened = _screen([_rec(f"Move to {BLOCKED_HOTEL['id']}.", FREE["id"])], together=False)

    assert not screened[0]["rejected"]


def test_a_hotel_forbidden_for_the_recommending_traveler_is_always_rejected():
    screened = _screen([_rec(f"Move to {BLOCKED_HOTEL['id']}.", LIMITED["id"])], together=False)

    assert screened[0]["rejection_reasons"][0]["code"] == "BLOCKED_FOR_TRAVELER"


def test_unknown_ids_and_other_destinations_are_rejected():
    other = next(h for h in WORLD.hotels.values() if h["city"] != DESTINATION)
    screened = _screen([_rec("Use H-XXX-9 instead."), _rec(f"Use {other['id']} instead.")])

    assert [s["rejection_reasons"][0]["code"] for s in screened] == ["UNKNOWN_ID", "OTHER_DESTINATION"]


def test_valid_recommendations_keep_the_orchestrators_discretion_and_are_routed_by_owner():
    activity = next(
        a for a in WORLD.activities.values()
        if a["city"] == DESTINATION and a["steps"] <= LIMITED["max_steps"] and a["category"] != "food"
    )
    recs = [
        _rec(f"Keep everyone at {FEASIBLE[0]['hotel_id']}."),
        _rec(f"Add {activity['id']} on a free afternoon.", LIMITED["id"]),
        _rec("A quieter hotel would suit this traveler.", FREE["id"]),
        _rec("Add more shared evenings."),
    ]
    screened = _screen(recs)

    assert adoptable_indexes(screened) == [0, 1, 2, 3]
    assert [s["owner"] for s in screened] == ["logistics", "itinerary", "logistics", "itinerary"]


def test_run17_pattern_rejected_recommendation_is_not_adoptable_not_forwarded_and_kept_as_evidence():
    blocked_rec = {"traveler_id": FREE["id"], "kind": "preference", "issue": "Wish for a quiet hotel is unmet.",
                   "suggestion": f"Consider switching to {BLOCKED_HOTEL['id']}.", "evidence": "quiet hotel"}
    valid_rec = {"traveler_id": None, "kind": "preference", "issue": "Keep the group together.",
                 "suggestion": f"Stay at {FEASIBLE[0]['hotel_id']}.", "evidence": "shared hotel"}
    seen = {}

    def first_decision(context):
        seen["context"] = context
        return decision("revise_logistics", logistics_fields=["lodging"], adopted_recommendations=[0, 1],
                        instructions="scripted")

    client = ScriptedClient({
        "PlanningBrief": [brief([DESTINATION])],
        "LogisticsProposal": [SHARED.model_dump(), SHARED.model_dump()],
        "ItineraryProposal": [greedy_itinerary(), greedy_itinerary()],
        "TravelerReview": [review(recommendations=[blocked_rec, valid_rec]), review(), review()],
        "RevisionDecision": [first_decision, decision("approve"), decision("approve")],
    })
    result = run_workflow(SID, client, world=WORLD)

    schema = next(c["schema"] for c in client.calls if c["title"] == "RevisionDecision")
    node = schema["properties"]["adopted_recommendations"]
    assert (node["maxItems"], node["items"]["minimum"], node["items"]["maximum"]) == (1, 1, 1)

    recs = seen["context"]["advocate"]["recommendations"]
    assert [r["adoptable"] for r in recs] == [False, True]
    assert recs[0]["rejection_reasons"][0]["code"] == "HOTEL_CANNOT_HOST_WHOLE_GROUP"
    options = {h["hotel_id"]: h for h in seen["context"]["shared_hotel_options"]["hotels"]}
    assert options[FEASIBLE[0]["hotel_id"]]["feasible"]
    if BLOCKED_HOTEL["id"] in options:
        assert not options[BLOCKED_HOTEL["id"]]["feasible"]

    first = next(d for d in result["decisions"] if d["decision_type"] == "revision_decision")
    assert first["rejected_recommendations"][0]["recommendation"]["suggestion"] == blocked_rec["suggestion"]

    revision = [c for c in client.calls if c["title"] == "LogisticsProposal"][1]["context"]
    adopted = [f for f in revision["revision_feedback"] if f["code"] == "ADVOCATE_RECOMMENDATION"]
    assert [f["suggestion"] for f in adopted] == [valid_rec["suggestion"]]
    assert adopted[0]["owner"] == "logistics"
    assert result["outcome"] == "feasible"
