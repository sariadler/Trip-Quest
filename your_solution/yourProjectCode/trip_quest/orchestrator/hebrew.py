"""Hebrew text rendered only from verified, structured facts.

Trace summaries, ``violated_constraints``, and fallback tradeoffs and
questions are produced here from engine reports and screening evidence, so
their numbers and IDs are authoritative by construction.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from trip_quest.contracts import (
    ItineraryProposal,
    LogisticsProposal,
    TravelerReview,
    ValidationReport,
    Violation,
)
from trip_quest.budget_overruns import verified_budget_overruns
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


HEBREW_PATTERN = re.compile(r"[\u0590-\u05FF]")


def is_hebrew(text: str) -> bool:
    return bool(HEBREW_PATTERN.search(text))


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


WISH_CATEGORY = {"WISH_NATURE_UNMET": ("nature", "טבע"), "WISH_NIGHTLIFE_UNMET": ("nightlife", "חיי לילה")}


def _ids(items: Iterable[str]) -> str:
    unique = list(dict.fromkeys(items))
    listed = ", ".join(unique[:MAX_LISTED])
    return listed + (f" ועוד {len(unique) - MAX_LISTED}" if len(unique) > MAX_LISTED else "")


def wish_tradeoff(
    violation: Violation,
    scenario: dict[str, Any],
    world: World,
    logistics: LogisticsProposal,
    options: dict[str, list[dict[str, Any]]],
    report: ValidationReport | None = None,
    relax: Iterable[str] = (),
    shared_review: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    """Unmet wish, with reasons whose numbers belong to the named hotel or activity."""

    traveler_id = violation.traveler_ids[0] if violation.traveler_ids else None
    if traveler_id is None:
        return None
    who = name_of(scenario, traveler_id)
    place = city(world, logistics.destination)
    if violation.code == "WISH_QUIET_UNMET":
        hotels = sorted({stay.hotel_id for stay in logistics.lodging if any(traveler_id in room.traveler_ids for room in stay.rooms)})
        quiet = [hotel for hotel in world.hotels.values() if hotel["city"] == logistics.destination and hotel.get("quiet")]
        if not quiet:
            reason = f"אין ב-{place} מלון שמסומן כשקט"
        else:
            reason = "; ".join(
                f"המלון השקט {hotel['id']} עולה {hotel['room_price_per_night']['single']} ₪ ללילה בחדר יחיד "
                f"ו-{hotel['room_price_per_night']['double']} ₪ ללילה בחדר זוגי, והוא לא נבחר בחבילה המאומתת"
                for hotel in quiet
            )
            if shared_review is not None and len(hotels) == 1:
                clause = shared_quiet_clause(shared_review, scenario, hotels[0])
                if clause:
                    reason = f"{reason}; {clause}"
        return {
            "traveler_id": traveler_id,
            "issue": f"{who} ביקש/ה שקט, והמלון ({_ids(hotels)}) לא מסומן כשקט",
            "decision": f"{who} לן/ה ב-{_ids(hotels)}",
            "reason": reason,
        }
    if violation.code in WISH_CATEGORY:
        category, label = WISH_CATEGORY[violation.code]
        matching = [a for a in world.activities.values() if a["city"] == logistics.destination and a["category"] == category]
        allowed = sorted(
            {
                option["activity_id"]
                for day in options.values()
                for option in day
                if option["category"] == category and traveler_id in option["allowed_travelers"]
            }
        )
        if not matching:
            reason = f"אין ב-{place} פעילויות בקטגוריה הזאת בנתונים"
        elif not allowed:
            reason = f"פעילויות ה{label} ביעד ({_ids(a['id'] for a in matching)}) לא מותרות ל{who} באף יום בטיול"
        else:
            reason = _unscheduled_wish_reason(world, scenario, traveler_id, allowed, report, tuple(relax), who)
        return {
            "traveler_id": traveler_id,
            "issue": f"{who} ביקש/ה {label}, ואין לו/ה פעילות {label} בתוכנית",
            "decision": f"התוכנית נשארת בלי פעילות {label} ל{who}",
            "reason": reason,
        }
    return None


def _unscheduled_wish_reason(
    world: World,
    scenario: dict[str, Any],
    traveler_id: str,
    allowed: list[str],
    report: ValidationReport | None,
    relax: tuple[str, ...],
    who: str,
) -> str:
    """Why an allowed wished activity is not in the approved plan, from verified numbers only."""

    base = f"{_ids(allowed)} היו מותרות ל{who} לפי הנתונים, והתוכנית המאושרת לא כוללת אותן"
    budget = report.computed_budget if report else None
    if budget is None or "budget" in relax:
        return base
    cheapest_id = min(allowed, key=lambda item: world.activities[item]["price_pp"])
    price = world.activities[cheapest_id]["price_pp"]
    group_left = scenario["group_budget_ils"] - budget.total
    traveler = next(t for t in scenario["travelers"] if t["id"] == traveler_id)
    personal_left = traveler["personal_budget_ils"] - budget.per_traveler[traveler_id] if traveler.get("personal_budget_ils") is not None else None
    if price > group_left:
        return f"{base}; {cheapest_id} (הזולה מביניהן) עולה {price} ₪ לאדם, ונשארו בתקציב הקבוצה רק {group_left} ₪"
    if personal_left is not None and price > personal_left:
        return f"{base}; {cheapest_id} (הזולה מביניהן) עולה {price} ₪, ונשארו ל{who} בתקרה האישית רק {personal_left} ₪"
    return (
        f"{base}; {cheapest_id} (הזולה מביניהן) עולה {price} ₪ ונשאר מקום בתקציב ({group_left} ₪ לקבוצה), "
        "כך שזו בחירת תכנון ולא אילוץ"
    )


REASON_ORDER = ("steps", "diet", "arrival", "departure", "personal_budget", "group_budget", "avoidable")


def participation_tradeoff(
    traveler_id: str,
    facts: dict[str, Any],
    misses: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
    scenario: dict[str, Any],
    shared_items: int,
) -> dict[str, str] | None:
    """One tradeoff per traveler for missed shared items and empty full days.

    Overlaps are not reported: the traveler was in another item at that time.
    Each reason clause uses fields of the activity or budget it names.
    """

    relevant = [miss for miss in misses if miss["reason"] in REASON_ORDER]
    empty_days = facts["full_days_without_activity"]
    if not relevant and not empty_days:
        return None
    who = name_of(scenario, traveler_id)
    traveler = next(t for t in scenario["travelers"] if t["id"] == traveler_id)
    issues = []
    if relevant:
        issues.append(f"{who} לא משתתף/ת ב-{len(relevant)} מתוך {shared_items} הפעילויות המשותפות")
    if empty_days:
        issues.append(f"ל{who} אין פעילות ב-{', '.join(empty_days)}")

    clauses = []
    by_reason: dict[str, list[dict[str, Any]]] = {}
    for miss in relevant:
        by_reason.setdefault(miss["reason"], []).append(miss)
    for reason in REASON_ORDER:
        items = by_reason.get(reason)
        if not items:
            continue
        if reason == "steps":
            listed = _ids(f"{m['activity_id']} ({m['steps']} מדרגות)" for m in items)
            clauses.append(f"ב-{listed} יש יותר מדרגות מהמקסימום של {who}, {traveler['max_steps']} מדרגות")
        elif reason == "diet":
            clauses.append(f"{_ids(m['activity_id'] for m in items)} לא מתאימות לתזונה הצמחונית של {who}")
        elif reason == "arrival":
            clauses.append(
                f"{who} מוכן/ה לפעילויות ביום ההגעה רק מ-{items[0]['ready_at']}, "
                f"ו-{_ids(m['activity_id'] for m in items)} מתחילות קודם"
            )
        elif reason == "departure":
            clauses.append(
                f"ביום החזרה {who} צריך/ה לצאת ב-{items[0]['must_leave_at']}, "
                f"ו-{_ids(m['activity_id'] for m in items)} נגמרות מאוחר יותר"
            )
        elif reason == "personal_budget":
            clauses.append(
                f"העלות האישית המאומתת של {who} היא {items[0]['personal_cost_ils']} ₪ מתוך תקרה של "
                f"{items[0]['personal_budget_ils']} ₪, והצטרפות ל-{_ids(m['activity_id'] for m in items)} "
                "הייתה חורגת מהתקרה"
            )
        elif reason == "group_budget":
            clauses.append(
                f"עלות התוכנית {items[0]['plan_total_ils']} ₪ מתוך תקציב של {items[0]['group_budget_ils']} ₪, "
                f"והצטרפות של {who} ל-{_ids(m['activity_id'] for m in items)} הייתה חורגת מהתקציב"
            )
        else:
            clauses.append(
                f"{_ids(m['activity_id'] for m in items)}: בחירת תכנון ולא אילוץ קשיח; "
                f"{who} היה/תה רשאי/ת להצטרף ויכול/ה לממן כל אחת מהן בנפרד"
            )
    for gap in gaps:
        if gap["options"]:
            cheapest = gap["options"][0]
            clauses.append(
                f"ב-{gap['date']}: בחירת תכנון; פעילות מותרת וזולה ל{who} באותו יום היא "
                f"{cheapest['activity_id']} ב-{cheapest['price_pp']} ₪"
            )
        else:
            clauses.append(f"ב-{gap['date']} אין פעילות מותרת ל{who} שמתאימה ליתרת התקציב שלו/ה")
    return {
        "traveler_id": traveler_id,
        "issue": "; ".join(issues),
        "decision": f"{who} משתתף/ת ב-{facts['activities']} פעילויות בתוכנית המאושרת",
        "reason": "; ".join(clauses),
    }


def strip_summary(impact: dict[str, list[str]], scenario: dict[str, Any]) -> str:
    removed = sum(len(items) for items in impact.values())
    per_traveler = ", ".join(f"{name_of(scenario, t)}: {len(items)}" for t, items in impact.items())
    return (
        f"תיקון בהסרה בלבד של מה שהמנוע סימן, בסבב חדש: הוסרו {removed} השתתפויות "
        f"({per_traveler}); התוכנית נבדקת מחדש במלואה"
    )


BUDGET_CODES = ("GROUP_BUDGET", "PERSONAL_BUDGET")


def organizer_id(scenario: dict[str, Any]) -> str:
    """The traveler who decides for the group (Noa in the supplied scenarios)."""

    ids = [traveler["id"] for traveler in scenario["travelers"]]
    return "noa" if "noa" in ids else ids[0]


def budget_relaxation_tradeoffs(
    option: RelaxedOption,
    report: ValidationReport,
    scenario: dict[str, Any],
    world: World,
) -> list[tuple[str, dict[str, str]]]:
    """One tradeoff for the group budget and one for each personal budget that is exceeded.

    The practical consequence for the decision maker is stated in the group
    entry (or in the personal entry when only a personal cap is exceeded).
    """

    overruns = verified_budget_overruns(report, scenario)
    group, personal = overruns["group"], overruns["personal"]
    decider = name_of(scenario, organizer_id(scenario))
    place = city(world, option.destination)
    affected = ", ".join(
        f"{name_of(scenario, item['traveler_id'])} ({item['excess']} ₪)" for item in personal
    )
    entries: list[tuple[str, dict[str, str]]] = []
    if group is not None:
        decision = f"החלופה דורשת אישור של {decider} לחריגה מתקציב הקבוצה"
        if personal:
            decision += f", ולחריגה מהתקרה האישית של: {affected}"
        entries.append(
            (
                "RELAXED_BUDGET",
                {
                    "traveler_id": organizer_id(scenario),
                    "issue": (
                        f"החלופה עולה {group['cost']} ₪, מעל תקציב הקבוצה של {group['limit']} ₪ "
                        f"(חריגה של {group['excess']} ₪)"
                    ),
                    "decision": decision,
                    "reason": (
                        f"החבילה הזולה ביותר ב-{place} שעומדת בכל שאר האילוצים, בלי אף פעילות, "
                        f"עולה {option.search.witness_total} ₪, כבר מעל התקציב. אם {decider} מאשרת, "
                        f"הקבוצה משלמת {group['excess']} ₪ מעבר למה שהוקצה"
                    ),
                },
            )
        )
    for item in personal:
        traveler_id = item["traveler_id"]
        who = name_of(scenario, traveler_id)
        entries.append(
            (
                f"RELAXED_PERSONAL_BUDGET_{traveler_id.upper()}",
                {
                    "traveler_id": traveler_id,
                    "issue": (
                        f"העלות האישית של {who} היא {item['cost']} ₪, מעל התקרה האישית של {item['limit']} ₪ "
                        f"(חריגה של {item['excess']} ₪)"
                    ),
                    "decision": f"{who} נוסע/ת רק אם {decider} מאשרת חריגה מהתקרה האישית",
                    "reason": (
                        "התקרה האישית היא אילוץ קשיח בתרחיש, והחלופה משחררת אותו יחד עם תקציב הקבוצה. "
                        f"אישור החלופה פירושו ש{who} עובר/ת את התקרה שלו/ה ב-{item['excess']} ₪"
                    ),
                },
            )
        )
    return entries


def accommodation_split(logistics: LogisticsProposal) -> list[dict[str, Any]]:
    """Groups of travelers who share a hotel on a night when the group is split.

    Returns one record per hotel, with its travelers and the nights covered,
    or an empty list when every traveler sleeps in the same hotel every night.
    """

    from datetime import date, timedelta

    per_night: dict[str, dict[str, list[str]]] = {}
    for stay in logistics.lodging:
        start, end = date.fromisoformat(stay.check_in), date.fromisoformat(stay.check_out)
        for offset in range((end - start).days):
            night = (start + timedelta(days=offset)).isoformat()
            for room in stay.rooms:
                per_night.setdefault(night, {}).setdefault(stay.hotel_id, []).extend(room.traveler_ids)
    split_nights = {night: hotels for night, hotels in per_night.items() if len(hotels) > 1}
    if not split_nights:
        return []
    merged: dict[str, dict[str, Any]] = {}
    for night, hotels in sorted(split_nights.items()):
        for hotel_id, travelers in hotels.items():
            entry = merged.setdefault(hotel_id, {"hotel_id": hotel_id, "traveler_ids": [], "nights": 0})
            for traveler in travelers:
                if traveler not in entry["traveler_ids"]:
                    entry["traveler_ids"].append(traveler)
            entry["nights"] += 1
    return list(merged.values())


def accommodation_split_tradeoff(
    logistics: LogisticsProposal, scenario: dict[str, Any], world: World
) -> dict[str, str] | None:
    """Non-blocking group tradeoff when the group sleeps in more than one hotel.

    The reason is the Logistics Agent's recorded note when it wrote one,
    labelled as unverified. Otherwise the text says that no reason was
    recorded and lists only verified facts from the hotel records. Nothing is
    invented, and shared accommodation is not required by any rule.
    """

    groups = accommodation_split(logistics)
    if not groups:
        return None
    assignments = "; ".join(
        f"{names(scenario, group['traveler_ids'])} ב-{hotel_name(world, group['hotel_id'])} ({group['hotel_id']})"
        for group in groups
    )
    facts = []
    for group in groups:
        hotel = get_hotel(world, group["hotel_id"]) or {}
        facts.append(
            f"{group['hotel_id']}: {hotel.get('stars', '?')} כוכבים, {hotel.get('steps', '?')} מדרגות, "
            f"{'שקט' if hotel.get('quiet') else 'לא מסומן כשקט'}, "
            f"{hotel.get('room_price_per_night', {}).get('single', '?')} ₪ ללילה לחדר יחיד "
            f"ו-{hotel.get('room_price_per_night', {}).get('double', '?')} ₪ לחדר זוגי"
        )
    note = (getattr(logistics, "notes", None) or "").strip()
    if note:
        why = f"נימוק כפי שנרשם בהצעת סוכן הלוגיסטיקה (לא אומת בנפרד): \"{note[:300]}\""
    else:
        why = "סוכן הלוגיסטיקה לא רשם נימוק לפיצול"
    return {
        "traveler_id": organizer_id(scenario),
        "issue": f"הקבוצה לא ישנה באותו מלון: {assignments}",
        "decision": f"הקבוצה מפוצלת בין {len(groups)} מלונות; הפיצול אינו אילוץ קשיח ואינו נפסל",
        "reason": (
            f"{why}. עובדות מאומתות מנתוני המלונות: {'; '.join(facts)}. "
            "בנתונים אין מידע על המרחק בין המלונות, ולכן הנוסעים לא נמצאים באותו מקום בלילה"
        ),
    }


def shared_hotel_blockers(entry: dict[str, Any], scenario: dict[str, Any]) -> str:
    """Why the whole group cannot sleep in this hotel, from the verified shared-hotel review."""

    parts = []
    for item in entry["blocked_by"]:
        code = item["code"]
        if code == "STEPS":
            limits = ", ".join(f"{name_of(scenario, t)} ({limit})" for t, limit in item["max_steps_by_traveler"].items())
            parts.append(f"{item['hotel_steps']} מדרגות, יותר מהמקסימום של {limits}")
        elif code == "GROUP_BUDGET":
            parts.append(
                f"הלוגיסטיקה עם כל הקבוצה במלון עולה לפחות {item['min_logistics_total_ils']} ₪, "
                f"מעל תקציב הקבוצה של {item['group_budget_ils']} ₪"
            )
        elif code == "PERSONAL_CAP":
            parts.append(
                f"העלות האישית של {name_of(scenario, item['traveler_id'])} בלוגיסטיקה בלבד היא לפחות "
                f"{item['min_logistics_cost_ils']} ₪, מעל התקרה האישית של {item['cap_ils']} ₪"
            )
        elif code == "BUDGET_AND_CAPS":
            parts.append("אין סידור חדרים שעומד גם בתקציב הקבוצה וגם בתקרות האישיות")
        elif code == "ENGINE":
            parts.append(f"הסידור לא עבר את בדיקת המנוע ({', '.join(item['violations'])})")
        else:
            parts.append("אין סידור חדרים מתאים")
    return ", וגם ".join(parts)


def shared_accommodation_tradeoff(
    review: dict[str, Any], scenario: dict[str, Any], world: World, destination: str
) -> dict[str, str]:
    """Why a split group is not in one hotel, or that a verified shared hotel existed and was not used."""

    organizer = organizer_id(scenario)
    if review["available"]:
        hotel = next(h for h in review["hotels"] if h["hotel_id"] == review["cheapest_hotel_id"])
        return {
            "traveler_id": organizer,
            "issue": "קיים מלון מאומת שמתאים לכל הקבוצה, והתוכנית המאושרת מפצלת אותה",
            "decision": "הקבוצה מפוצלת בתוכנית המאושרת",
            "reason": (
                f"לינה משותפת ב-{hotel['hotel_id']} עומדת בכל האילוצים הקשיחים ועולה {hotel['logistics_total_ils']} ₪ "
                f"בלוגיסטיקה, לעומת {review['current_logistics_total_ils']} ₪ בחבילה שנבחרה"
            ),
        }
    place = city(world, destination)
    return {
        "traveler_id": organizer,
        "issue": f"אין ב-{place} מלון אחד שמתאים לכל הקבוצה",
        "decision": "הקבוצה מפוצלת כי לינה משותפת אינה אפשרית",
        "reason": "; ".join(f"{h['hotel_id']}: {shared_hotel_blockers(h, scenario)}" for h in review["hotels"]),
    }


def shared_quiet_clause(review: dict[str, Any], scenario: dict[str, Any], hotel_id: str) -> str | None:
    """For a group sleeping together: what sharing the quiet hotel instead would have meant."""

    quiet = [h for h in review["hotels"] if h["quiet"] and h["hotel_id"] != hotel_id]
    if not quiet:
        return None
    clauses = []
    for entry in quiet:
        if not entry["feasible"]:
            clauses.append(
                f"הקבוצה לנה יחד ב-{hotel_id}, ולינה משותפת במלון השקט {entry['hotel_id']} אינה אפשרית: "
                f"{shared_hotel_blockers(entry, scenario)}"
            )
        elif entry["delta_vs_current_logistics_ils"] > 0:
            clauses.append(
                f"הקבוצה לנה יחד ב-{hotel_id}, ולינה משותפת במלון השקט {entry['hotel_id']} הייתה עולה "
                f"{entry['delta_vs_current_logistics_ils']} ₪ יותר בלוגיסטיקה"
            )
        else:
            clauses.append(
                f"הקבוצה לנה יחד ב-{hotel_id}, ולינה משותפת במלון השקט {entry['hotel_id']} הייתה אפשרית בלי תוספת עלות, ולא נבחרה"
            )
    return "; ".join(clauses)


def isolation_tradeoff(
    entry: dict[str, Any], scenario: dict[str, Any], report: ValidationReport
) -> dict[str, str]:
    """Tradeoff for a traveler who is the only group member in their hotel.

    ``entry`` is one ``alone_in_hotel`` record of the accommodation review; the
    reason restates its verified classification and the engine-checked cost
    of the cheapest arrangement that avoids it.
    """

    traveler_id = entry["traveler_id"]
    who = name_of(scenario, traveler_id)
    alternative = entry.get("best_alternative") or {}
    budget = report.computed_budget
    current_overrun = sum(
        max(0, budget.per_traveler[t["id"]] - t["personal_budget_ils"])
        for t in scenario["travelers"]
        if t.get("personal_budget_ils") is not None and t["id"] in budget.per_traveler
    )
    total = alternative.get("total_ils")
    classification = entry["classification"]
    if classification == "necessary":
        reason = f"אין סידור לינה שעומד בכל האילוצים הקשיחים ובו {who} חולק/ת מלון עם מטיילים אחרים"
    elif classification == "wish_tradeoff":
        reason = (
            f"כל סידור מאומת שבו {who} לא לבד מוציא את {names(scenario, alternative['quiet_wish_hotel_lost_for'])} "
            f"ממלון שקט; הזול מביניהם עולה {total} ₪ בסך הכול"
        )
    else:
        prefix = (
            f"הסידור המאומת הזול ביותר שבו {who} לא לבד, בלי להוציא מטייל שביקש שקט ממלון שקט, "
            f"עולה {total} ₪ בסך הכול"
        )
        added_overrun = sum(alternative["personal_overrun_ils"].values()) - current_overrun
        if classification == "avoidable":
            reason = f"{prefix}, לא יותר מהתוכנית ({budget.total} ₪), והוא לא נבחר"
        elif total > budget.total:
            reason = f"{prefix}, {total - budget.total} ₪ יותר מהתוכנית"
        else:
            reason = f"{prefix}, אבל מגדיל את החריגה מהתקרות האישיות ב-{added_overrun} ₪"
    return {
        "traveler_id": traveler_id,
        "issue": f"{who} לן/ה לבד ב-{', '.join(entry['hotel_ids'])} ב-{len(entry['nights'])} לילות, ושאר הקבוצה במלון אחר",
        "decision": f"{who} נשאר/ת לבד במלון בתוכנית המאושרת",
        "reason": reason,
    }


def comparison_note(comparison: dict[str, Any], other_round: int) -> str:
    """One sentence on how a candidate compares with another verified candidate."""

    from trip_quest.orchestrator.evaluation import CRITERION_HE

    better = ", ".join(CRITERION_HE[name] for name in comparison["better_on"])
    worse = ", ".join(CRITERION_HE[name] for name in comparison["worse_on"])
    head = f"בהשוואה למועמד מסבב {other_round}: "
    verdict = comparison["verdict"]
    if comparison.get("decided_by") == "shared_accommodation":
        return f"{head}טוב יותר במדדים: {better}; פחות טוב במדדים: {worse}; לינה משותפת של כל הקבוצה קודמת למדדים האלה"
    if verdict == "tradeoff":
        return f"{head}טוב יותר במדדים: {better}; פחות טוב במדדים: {worse}"
    if verdict == "better":
        return f"{head}טוב יותר במדדים: {better}, ולא פחות טוב באף מדד"
    if verdict == "worse":
        return f"{head}פחות טוב במדדים: {worse}, ולא טוב יותר באף מדד"
    return f"{head}שקול בכל המדדים"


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
            entries.extend(budget_relaxation_tradeoffs(option, report, scenario, world))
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
                        "traveler_id": organizer_id(scenario),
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
        if cause:
            reason = cause[0]
        else:
            reason = (
                f"בלי {name_of(scenario, traveler_id)} החבילה הזולה המאומתת ב-{city(world, option.destination)} "
                f"עולה {option.search.witness_total} ₪; זו הצעה לבחירת מי שנשאר בבית, ולא חסם שקשור "
                f"ל{name_of(scenario, traveler_id)} עצמו/ה"
            )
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
