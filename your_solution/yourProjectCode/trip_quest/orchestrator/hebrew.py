"""Hebrew text rendered only from verified, structured facts.

Trace summaries, ``violated_constraints``, and fallback tradeoffs and
questions are produced here from engine reports and screening evidence, so
their numbers and IDs are authoritative by construction.
"""

from __future__ import annotations

from typing import Any, Iterable

from trip_quest.contracts import (
    ItineraryProposal,
    LogisticsProposal,
    TravelerReview,
    ValidationReport,
    Violation,
)
from trip_quest.data_access import World, get_hotel, weekday_code
from trip_quest.feasibility import Blocker, RelaxedOption, ScreeningResult
from trip_quest.orchestrator.routing import DATE_PATTERN

RELAX_HE = {
    "budget": "חריגה מהתקציב",
    "passport": "התעלמות מכלל תוקף הדרכון",
    "abroad_only": "יעד בארץ במקום בחו\"ל",
    "everyone_travels": "לא כל המטיילים נוסעים",
}
MAX_LISTED = 4


def name_of(scenario: dict[str, Any], traveler_id: str) -> str:
    for traveler in scenario["travelers"]:
        if traveler["id"] == traveler_id:
            return traveler["name"]
    return traveler_id


def names(scenario: dict[str, Any], traveler_ids: Iterable[str]) -> str:
    return ", ".join(name_of(scenario, item) for item in traveler_ids)


def city(world: World, destination: str) -> str:
    info = world.destinations.get(destination) or {}
    return f"{info.get('name', destination)} ({destination})"


def _date_in(violation: Violation) -> str:
    found = DATE_PATTERN.findall(violation.evidence)
    return found[0] if found else ""


# --------------------------------------------------------------------------
# Screening evidence
# --------------------------------------------------------------------------


def blocker_text(blocker: Blocker, scenario: dict[str, Any], world: World) -> str:
    place = city(world, blocker.destination)
    facts = blocker.facts
    who = names(scenario, blocker.traveler_ids)
    code = blocker.code
    if code == "ABROAD_ONLY":
        return f"{place} היא יעד בארץ, וההנהלה דורשת יעד בחו\"ל"
    if code == "PASSPORT_INVALID":
        if facts.get("rule") == "schengen":
            return (
                f"{place}: הדרכון של {who} בתוקף עד {facts['passport_expires']}, "
                f"ובאזור שנגן הוא צריך להיות בתוקף לפחות עד {facts['required_valid_through']} "
                f"(3 חודשים אחרי היציאה ב-{facts['trip_end']})"
            )
        return (
            f"{place}: הדרכון של {who} בתוקף עד {facts['passport_expires']}, "
            f"והוא צריך להיות בתוקף עד סוף השהות ({facts['required_valid_through']})"
        )
    if code == "GROUP_BUDGET":
        return (
            f"{place}: החבילה הזולה ביותר שעומדת בכל שאר האילוצים (תחבורה, לינה, מסמכים "
            f"ותחבורה מקומית, בלי אף פעילות) עולה {facts['min_logistics_total_ils']} ₪, "
            f"מעל תקציב הקבוצה של {facts['group_budget_ils']} ₪"
        )
    if code == "PERSONAL_BUDGET":
        return (
            f"{place}: העלות המינימלית של {who} היא {facts['min_personal_logistics_ils']} ₪, "
            f"מעל התקרה האישית של {facts['personal_budget_ils']} ₪"
        )
    if code == "BUDGET_COMBINATION":
        return f"{place}: אין חבילה שעומדת גם בתקציב הקבוצה ({facts['group_budget_ils']} ₪) וגם בתקרות האישיות"
    if code == "NO_ACCESSIBLE_HOTEL":
        return f"{place}: אין מלון עם עד {facts['max_steps']} מדרגות עבור {who}"
    if code in {"NO_OUTBOUND_TRANSPORT", "NO_RETURN_TRANSPORT"}:
        direction = "הלוך" if code == "NO_OUTBOUND_TRANSPORT" else "חזור"
        day = world.rules["days"].get(facts.get("weekday"), facts.get("weekday"))
        return f"{place}: אין תחבורה {direction} שפועלת ביום {day}"
    if code == "DESTINATION_NOT_ALLOWED":
        return f"{place}: היעד לא מותר בתרחיש"
    return f"{place}: {code}"


def violated_constraints(
    screening: ScreeningResult, scenario: dict[str, Any], world: World
) -> list[str]:
    lines = []
    for destination, result in screening.destinations.items():
        for blocker in result.blockers:
            lines.append(blocker_text(blocker, scenario, world))
    return lines


def screening_summary(screening: ScreeningResult, world: World) -> str:
    parts = []
    for destination, result in screening.destinations.items():
        if result.exists:
            parts.append(
                f"{destination} אפשרי (חבילה מינימלית מאומתת {result.witness_total} ₪)"
            )
        else:
            codes = ", ".join(sorted({item.code for item in result.blockers}))
            parts.append(f"{destination} חסום ({codes})")
    return "; ".join(parts)


# --------------------------------------------------------------------------
# Trace summaries
# --------------------------------------------------------------------------


def logistics_summary(logistics: LogisticsProposal, world: World) -> str:
    tickets = ", ".join(ticket.transport_id for ticket in logistics.transport)
    stays = []
    for stay in logistics.lodging:
        singles = sum(1 for room in stay.rooms if room.room_type == "single")
        doubles = sum(1 for room in stay.rooms if room.room_type == "double")
        stays.append(f"{stay.hotel_id} ({doubles} זוגיים, {singles} יחידים)")
    docs = ", ".join(item.doc_id for item in logistics.documents) or "בלי מסמכים"
    return (
        f"{logistics.destination}: {tickets}; {'; '.join(stays)}; {docs}; "
        f"{len(logistics.traveler_ids)} מטיילים"
    )


def logistics_locked_summary(report: ValidationReport) -> str:
    budget = report.computed_budget
    text = f"הלוגיסטיקה אומתה במנוע ונעולה: עלות {budget.total} ₪" if budget else "הלוגיסטיקה אומתה במנוע ונעולה"
    if report.remaining_group_budget_ils is not None:
        text += f", נשארו {report.remaining_group_budget_ils} ₪ לפעילויות"
    return text


def itinerary_summary(itinerary: ItineraryProposal) -> str:
    items = [item for day in itinerary.days for item in day.items]
    distinct = sorted({item.activity_id for item in items})
    listed = ", ".join(distinct[:6]) + (" ועוד" if len(distinct) > 6 else "")
    return f"{len(items)} פעילויות ב-{len(itinerary.days)} ימים: {listed}"


def violation_text(
    violation: Violation, scenario: dict[str, Any], report: ValidationReport | None = None
) -> str:
    code = violation.code
    who = names(scenario, violation.traveler_ids)
    items = ", ".join(violation.item_ids)
    date = _date_in(violation)
    on_date = f" ב-{date}" if date else ""
    if code == "ACTIVITY_CLOSED_DAY":
        return f"{items} סגורה{on_date}"
    if code == "ACTIVITY_HOURS":
        return f"{items} מחוץ לשעות הפתיחה{on_date}"
    if code == "ACTIVITY_DURATION":
        return f"{items} קצרה מהמשך המינימלי{on_date}"
    if code in {"ACTIVITY_STEPS", "HOTEL_STEPS"}:
        return f"{who}: יותר מדי מדרגות ב-{items}"
    if code == "DIETARY_VEGETARIAN":
        return f"{who} צמחוני/ת ו-{items} לא מתאימה"
    if code == "ARRIVAL_WINDOW":
        return f"{who} עוד לא הגיע/ה כש-{items} מתחילה"
    if code == "DEPARTURE_WINDOW":
        return f"{who} צריך/ה לצאת לשדה או לתחנה לפני ש-{items} נגמרת"
    if code == "ACTIVITY_OVERLAP":
        return f"{who}: חפיפה בין {items}{on_date}"
    if code == "PERSONAL_BUDGET" and report and report.computed_budget:
        traveler_id = violation.traveler_ids[0]
        cap = next(t["personal_budget_ils"] for t in scenario["travelers"] if t["id"] == traveler_id)
        cost = report.computed_budget.per_traveler.get(traveler_id)
        return f"{who}: עלות אישית {cost} ₪ מעל התקרה {cap} ₪"
    if code == "GROUP_BUDGET" and report and report.computed_budget:
        return f"עלות {report.computed_budget.total} ₪ מעל תקציב הקבוצה {scenario['group_budget_ils']} ₪"
    if code == "DOCUMENT_MISSING":
        return f"חסר {items} עבור {who}"
    if code == "TRIP_DATES_MISSING":
        return "חסרים ימים בתוכנית"
    suffix = f" ({items})" if items else ""
    return f"{code}{suffix}"


def veto_summary(
    violations: Iterable[Violation], scenario: dict[str, Any], report: ValidationReport | None
) -> str:
    hard = [item for item in violations if item.blocking]
    parts = [violation_text(item, scenario, report) for item in hard[:MAX_LISTED]]
    more = f"; ועוד {len(hard) - MAX_LISTED}" if len(hard) > MAX_LISTED else ""
    return f"המנוע מצא {len(hard)} הפרות קשיחות: " + "; ".join(parts) + more


def advocate_summary(review: TravelerReview, veto_status: str, scenario: dict[str, Any]) -> str:
    reviewed = len({item.traveler_id for item in review.findings})
    text = (
        f"בדק {reviewed} מטיילים: {len(review.recommendations)} המלצות לא מחייבות, "
        f"{len(review.tradeoffs)} פשרות מוצעות"
    )
    if review.veto is not None:
        text = (
            f"וטו עבור {name_of(scenario, review.veto.traveler_id)} "
            f"({review.veto.violation_code}); " + text
        )
    return text


def revise_summary(target: str, scope: Iterable[str], reason: str) -> str:
    listed = ", ".join(scope)
    if target == "itinerary":
        return f"מחזיר לסוכן המסלול את {listed} לתיקון ({reason}); שאר הימים נשמרים"
    return f"מחזיר לסוכן הלוגיסטיקה את {listed} לתיקון ({reason}); שאר השדות נשמרים"


def approve_summary(report: ValidationReport, relax: Iterable[str]) -> str:
    total = report.computed_budget.total if report.computed_budget else None
    relax = list(relax)
    if relax:
        return (
            f"החלופה מוכנה: עוברת את כל הבדיקות חוץ מ-{', '.join(relax)}, "
            f"עלות מאומתת {total} ₪"
        )
    return f"התוכנית מוכנה: כל הבדיקות הקשיחות עברו, עלות מאומתת {total} ₪"


# --------------------------------------------------------------------------
# Deterministic tradeoffs and question (fallbacks)
# --------------------------------------------------------------------------


def wish_tradeoff(
    code: str,
    scenario: dict[str, Any],
    world: World,
    logistics: LogisticsProposal,
    destination_facts: dict[str, Any],
) -> dict[str, str] | None:
    if code == "WISH_QUIET_UNMET":
        hotels = sorted({stay.hotel_id for stay in logistics.lodging if any("noa" in room.traveler_ids for room in stay.rooms)})
        quiet = destination_facts.get("quiet_hotels", [])
        reason = (
            f"אין ב-{city(world, logistics.destination)} מלון שקט בחבילה"
            if not quiet
            else f"המלון השקט ביעד ({', '.join(quiet)}) לא נבחר בתוכנית המאומתת"
        )
        return {
            "traveler_id": "noa",
            "issue": f"נועה ביקשה שקט, והמלון שלה ({', '.join(hotels)}) לא מסומן כשקט",
            "decision": f"נועה נשארת ב-{', '.join(hotels)}",
            "reason": reason,
        }
    if code == "WISH_NATURE_UNMET":
        return {
            "traveler_id": "noa",
            "issue": "נועה ביקשה טבע, ואין לה פעילות טבע בתוכנית",
            "decision": "התוכנית נשארת בלי פעילות טבע לנועה",
            "reason": "לא נמצאה בסבבי התיקון תוכנית מאומתת שכוללת פעילות טבע לנועה",
        }
    if code == "WISH_NIGHTLIFE_UNMET":
        return {
            "traveler_id": "itai",
            "issue": "איתי ביקש חיי לילה, ואין לו פעילות לילה בתוכנית",
            "decision": "התוכנית נשארת בלי פעילות לילה לאיתי",
            "reason": "לא נמצאה בסבבי התיקון תוכנית מאומתת שכוללת פעילות לילה לאיתי",
        }
    return None


def participation_tradeoff(
    traveler_id: str,
    facts: dict[str, Any],
    scenario: dict[str, Any],
    report: ValidationReport,
) -> dict[str, str] | None:
    """Tradeoff for a traveler with a full day without activity or heavy repetition."""

    missing = facts["full_days_without_activity"]
    repeated = {key: value for key, value in facts["repeated_activities"].items() if value > 2}
    if not missing and not repeated:
        return None
    who = name_of(scenario, traveler_id)
    issues = []
    if missing:
        issues.append(f"ל{who} אין פעילות ב-{', '.join(missing)}")
    for activity_id, count in repeated.items():
        issues.append(f"{who} משתתף/ת ב-{activity_id} {count} פעמים")
    budget = report.computed_budget
    cap = next(t["personal_budget_ils"] for t in scenario["travelers"] if t["id"] == traveler_id)
    if cap is not None and budget is not None:
        reason = f"העלות האישית המאומתת של {who} היא {budget.per_traveler[traveler_id]} ₪ מתוך תקרה של {cap} ₪"
    elif budget is not None:
        reason = f"העלות המאומתת של התוכנית היא {budget.total} ₪ מתוך תקציב של {scenario['group_budget_ils']} ₪"
    else:
        reason = "זו התוכנית שעברה את כל הבדיקות הקשיחות"
    return {
        "traveler_id": traveler_id,
        "issue": "; ".join(issues),
        "decision": f"{who} משתתף/ת ב-{facts['activities']} פעילויות בתוכנית המאושרת",
        "reason": reason,
    }


def relaxation_tradeoffs(
    option: RelaxedOption,
    report: ValidationReport,
    scenario: dict[str, Any],
    world: World,
    screening: ScreeningResult,
) -> list[tuple[str, dict[str, str]]]:
    """Observation code and tradeoff for every relaxation and exclusion."""

    entries: list[tuple[str, dict[str, str]]] = []
    blockers = screening.destinations[option.destination].blockers
    for relax in option.relax:
        if relax == "budget" and report.computed_budget:
            entries.append(
                (
                    "RELAXED_BUDGET",
                    {
                        "traveler_id": "noa",
                        "issue": f"החלופה עולה {report.computed_budget.total} ₪, מעל תקציב הקבוצה של {scenario['group_budget_ils']} ₪",
                        "decision": "החלופה דורשת אישור לחריגה מהתקציב",
                        "reason": f"{city(world, option.destination)} היא היעד הזה, והחבילה הזולה בו עולה יותר מהתקציב",
                    },
                )
            )
        elif relax == "passport":
            for blocker in blockers:
                if blocker.code == "PASSPORT_INVALID":
                    traveler_id = blocker.traveler_ids[0]
                    entries.append(
                        (
                            "RELAXED_PASSPORT",
                            {
                                "traveler_id": traveler_id,
                                "issue": blocker_text(blocker, scenario, world),
                                "decision": f"{name_of(scenario, traveler_id)} נוסע/ת רק אם כלל הדרכון לא נאכף",
                                "reason": "החלופה משחררת את כלל תוקף הדרכון, ולכן היא דורשת החלטה של נועה",
                            },
                        )
                    )
        elif relax == "abroad_only":
            entries.append(
                (
                    "RELAXED_ABROAD_ONLY",
                    {
                        "traveler_id": "noa",
                        "issue": f"{city(world, option.destination)} היא יעד בארץ, וההנהלה דרשה חו\"ל",
                        "decision": "החלופה נשארת בארץ",
                        "reason": "החלופה משחררת את דרישת החו\"ל, ולכן היא דורשת החלטה של נועה",
                    },
                )
            )
    for traveler_id in option.excluded:
        cause = [
            blocker_text(blocker, scenario, world)
            for blocker in blockers
            if traveler_id in blocker.traveler_ids
        ]
        reason = cause[0] if cause else "כדי שהחבילה תעמוד בשאר האילוצים"
        entries.append(
            (
                f"EXCLUDED_{traveler_id.upper()}",
                {
                    "traveler_id": traveler_id,
                    "issue": f"{name_of(scenario, traveler_id)} לא נוסע/ת בחלופה הזאת",
                    "decision": f"החלופה כוללת רק את {names(scenario, option.traveler_ids)}",
                    "reason": reason,
                },
            )
        )
    return entries


def fallback_question(options: list[RelaxedOption], world: World) -> str:
    described = [
        f"{city(world, item.destination)} עם {' + '.join(RELAX_HE[r] for r in item.relax)}"
        for item in options
    ]
    return "נועה, אף יעד לא עומד בכל האילוצים. איזו חלופה לבחור: " + " או ".join(described) + "?"


def weekday_he(world: World, iso_date: str) -> str:
    return world.rules["days"][weekday_code(iso_date)]


def hotel_name(world: World, hotel_id: str) -> str:
    hotel = get_hotel(world, hotel_id) or {}
    return hotel.get("name", hotel_id)
