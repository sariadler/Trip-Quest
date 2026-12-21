"""Guards for model-written text that reaches the final user-facing output.

A sentence may only mention package IDs that exist and numbers, dates, or
times that appear in the verified fact sheet given to the model. Anything
else is treated as an unverified claim and the sentence is not used.
"""

from __future__ import annotations

import json
import re
from typing import Any, Iterable

from trip_quest.data_access import World

ID_PATTERN = re.compile(r"\b(?:T-[A-Z]+-[A-Z0-9]+|H-[A-Z]+-\d+|A-[A-Z]+-\d+|DOC-[A-Z0-9-]+)\b")
DATE_PATTERN = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
TIME_PATTERN = re.compile(r"\b\d{1,2}:\d{2}\b")
NUMBER_PATTERN = re.compile(r"\d+(?:[.,]\d{3})*(?:\.\d+)?")
HEBREW_PATTERN = re.compile(r"[\u0590-\u05FF]")


def _normalize_number(token: str) -> str:
    value = token.replace(",", "")
    if "." in value:
        value = value.rstrip("0").rstrip(".")
    return value


def claims_in(text: str) -> set[str]:
    """Numeric claims: dates, clock times, and plain numbers outside IDs."""

    stripped = ID_PATTERN.sub(" ", text)
    found: set[str] = set(DATE_PATTERN.findall(stripped))
    stripped = DATE_PATTERN.sub(" ", stripped)
    found.update(TIME_PATTERN.findall(stripped))
    stripped = TIME_PATTERN.sub(" ", stripped)
    found.update(_normalize_number(token) for token in NUMBER_PATTERN.findall(stripped))
    return found


def verified_claims(facts: Any) -> set[str]:
    encoded = json.dumps(facts, ensure_ascii=False)
    claims = claims_in(encoded)
    for token in list(claims):
        if TIME_PATTERN.fullmatch(token) and token.startswith("0"):
            claims.add(token[1:])
    return claims


def unknown_ids(text: str, world: World) -> list[str]:
    known = set(world.transport) | set(world.hotels) | set(world.activities) | set(world.documents)
    return sorted(set(ID_PATTERN.findall(text)) - known)


def check_text(text: str, allowed: set[str], world: World) -> list[str]:
    problems = []
    bad_ids = unknown_ids(text, world)
    if bad_ids:
        problems.append("unknown IDs: " + ", ".join(bad_ids))
    unverified = sorted(claims_in(text) - allowed)
    if unverified:
        problems.append("unverified numbers: " + ", ".join(unverified))
    return problems


def is_hebrew(text: str) -> bool:
    return bool(HEBREW_PATTERN.search(text))


def check_texts(texts: Iterable[str], allowed: set[str], world: World) -> list[str]:
    problems: list[str] = []
    for text in texts:
        problems.extend(check_text(text, allowed, world))
    return problems
