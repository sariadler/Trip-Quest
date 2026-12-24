"""Product policies that sit beside the official challenge rules.

These rules come from the product developer. They are not official challenge
requirements, and they never change the feasibility screening. A plan that
breaks one of them is sent back for correction; it is not reported as an
officially infeasible scenario.

Shabbat rest
------------
The supplied package has no candle-lighting or Havdalah times. The window
below is a conservative product schedule for the supported March dates and
destinations. It is not a claim of halachic accuracy.

- Friday from 15:00: preparation, no group activity.
- All of Saturday until 20:00: rest, no group activity.
- From Saturday 20:00: planned activities may resume if the place is open.

Catalog notes
-------------
Activity notes are untrusted catalog text. They are shown to the agents.
They become a scheduling check only when the note states one explicit
departure clock and the structured hours still allow that clock. A note is
never executed as an instruction.
"""

from __future__ import annotations

import re
from typing import Any

from trip_quest.costs import clock_to_minutes, minutes_to_clock
from trip_quest.data_access import weekday_code

SHABBAT_FRIDAY_START = "15:00"
SHABBAT_SATURDAY_RESUME = "20:00"
SHABBAT_POLICY_CODE = "PRODUCT_SHABBAT_REST"
CATALOG_DEPARTURE_CODE = "CATALOG_NOTE_DEPARTURE"

_DEPARTURE_NOTE = re.compile(r"יציאה[^0-9]{0,40}(\d{1,2}:\d{2})")

SHABBAT_POLICY = {
    "source": "product_developer",
    "official_challenge_rule": False,
    "halachically_exact": False,
    "friday_rest_starts": SHABBAT_FRIDAY_START,
    "saturday_activities_resume": SHABBAT_SATURDAY_RESUME,
    "rule": (
        "Product policy, not an official challenge rule and not a halachic timetable. "
        "The package gives no Shabbat clock times. Group activities may not overlap "
        f"Friday from {SHABBAT_FRIDAY_START} or Saturday before {SHABBAT_SATURDAY_RESUME}. "
        "Lodging continues. Official feasibility ignores this policy."
    ),
}


def shabbat_overlap(iso_date: str, start: str, end: str) -> str | None:
    """Return the policy boundary a scheduled interval crosses, or None."""

    weekday = weekday_code(iso_date)
    start_min = clock_to_minutes(start)
    end_min = clock_to_minutes(end)
    if weekday == "fri" and end_min > clock_to_minutes(SHABBAT_FRIDAY_START):
        return f"Friday rest starts at {SHABBAT_FRIDAY_START}"
    if weekday == "sat" and start_min < clock_to_minutes(SHABBAT_SATURDAY_RESUME):
        return f"Saturday activities resume at {SHABBAT_SATURDAY_RESUME}"
    return None


def clip_activity_window(iso_date: str, begin_min: int, finish_min: int) -> tuple[int, int]:
    """Shrink a legal activity window so it stays outside the Shabbat rest period."""

    weekday = weekday_code(iso_date)
    if weekday == "fri":
        finish_min = min(finish_min, clock_to_minutes(SHABBAT_FRIDAY_START))
    elif weekday == "sat":
        begin_min = max(begin_min, clock_to_minutes(SHABBAT_SATURDAY_RESUME))
    return begin_min, finish_min


def catalog_departure(activity: dict[str, Any]) -> dict[str, Any] | None:
    """Read one explicit departure clock from a catalog note, if the note states one.

    The note text is data. This function does not follow instructions that a
    note might contain. A departure is returned only when the structured
    opening window can still contain the activity at that clock.
    """

    note = str(activity.get("notes") or "")
    match = _DEPARTURE_NOTE.search(note)
    if match is None:
        return None
    clock = match.group(1)
    if len(clock) == 4:
        clock = "0" + clock
    try:
        depart_min = clock_to_minutes(clock)
    except (TypeError, ValueError):
        return None
    open_min = clock_to_minutes(activity["open"])
    close_min = clock_to_minutes(activity["close"])
    duration = int(activity["duration_min"])
    if depart_min < open_min or depart_min + duration > close_min:
        return None
    return {
        "activity_id": activity["id"],
        "stated_departure": minutes_to_clock(depart_min),
        "catalog_note": note,
        "authority": (
            "The note states one departure clock, and the structured hours can contain "
            "the full duration from that clock. Other notes stay advisory text."
        ),
    }
