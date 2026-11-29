"""Turn a pasted job description into weighted, auditable requirements.

Deterministic by design. The optional LLM extractor (services/llm.py) can add
requirement candidates, but they are merged through the same maps and
validation used here before they reach the database.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal

from . import normalize

MUST_HEADERS = re.compile(
    r"^(?:\W*)(requirements?|must[- ]haves?|what you(?:'|’)ll need|you have|"
    r"essential|qualifications?|who you are)\b",
    re.IGNORECASE,
)
NICE_HEADERS = re.compile(
    r"^(?:\W*)(nice[- ]to[- ]haves?|bonus(?: points)?|preferred|good to have|"
    r"plus(?:es)?|extra credit)\b",
    re.IGNORECASE,
)
OTHER_HEADERS = re.compile(
    r"^(?:\W*)(responsibilities|what you(?:'|’)ll do|the role|about|benefits?|"
    r"offer|our stack|tech stack|we offer|why join)\b",
    re.IGNORECASE,
)
BULLET = re.compile(r"^\s*(?:[-•*·–—]|\d+[.)])\s+")

MUST_MARKER = re.compile(r"\b(required|must|essential|mandatory)\b", re.IGNORECASE)
NICE_MARKER = re.compile(r"\b(nice to have|bonus|preferred|plus|a plus)\b", re.IGNORECASE)

YEARS_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:\+|plus)?\s*(?:years?|yrs?)(?:\s+of)?(?:\s+[a-z ,/&-]{0,40}?)?"
    r"(?:experience|exp\b)?",
    re.IGNORECASE,
)
SALARY_RANGE = re.compile(
    r"(?:(AED|SAR|QAR|KWD|BHD|OMR|EGP|USD|GBP|EUR|INR|PKR|TRY|PHP)\s*)?"
    r"([\d][\d,]{2,})\s*(?:-|–|—|to)\s*"
    r"(?:(AED|SAR|QAR|KWD|BHD|OMR|EGP|USD|GBP|EUR|INR|PKR|TRY|PHP)\s*)?"
    r"([\d][\d,]{2,})",
    re.IGNORECASE,
)
SINGLE_SALARY = re.compile(
    r"(?:(AED|SAR|QAR|KWD|BHD|OMR|EGP|USD|GBP|EUR|INR|PKR|TRY|PHP)|(\$|£|€))\s*"
    r"([\d][\d,]*)",
    re.IGNORECASE,
)

KIND_WEIGHT = {
    "SKILL": 3,
    "YEARS": 5,
    "LOCATION": 4,
    "LANGUAGE": 3,
    "DOMAIN": 2,
    "EDUCATION": 2,
    "AUTHORIZATION": 3,
    "SALARY": 3,
    "OTHER": 2,
}


@dataclass
class ParsedJD:
    summary: str = ""
    seniority: str | None = None
    salary_min: Decimal | None = None
    salary_max: Decimal | None = None
    currency: str | None = None
    requirements: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _clean(line: str) -> str:
    return re.sub(r"\s+", " ", BULLET.sub("", line)).strip()


def _summary(lines: list[str]) -> str:
    """First two meaningful sentences, skipping the title, headers and bullets."""
    prose: list[str] = []
    first_nonempty = next((i for i, raw in enumerate(lines) if _clean(raw)), None)
    for index, raw in enumerate(lines):
        line = _clean(raw)
        if not line:
            if prose:
                break
            continue
        if MUST_HEADERS.match(line) or NICE_HEADERS.match(line) or OTHER_HEADERS.match(line):
            continue
        # The first line of a JD is usually the title, not prose.
        if index == first_nonempty and len(line) <= 90 and not line.endswith((".", "!", "?")):
            continue
        if BULLET.match(raw):
            if prose:
                break
            continue
        prose.append(line)
        if len(" ".join(prose)) > 220:
            break
    text = " ".join(prose)
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(sentences[:2])[:400].strip()


CLAUSE_SPLIT = re.compile(r"[;·,]")


def _clauses(line: str) -> list[tuple[int, int, str]]:
    """(start, end, text) for each ;-separated clause of a line."""
    spans, cursor = [], 0
    for part in CLAUSE_SPLIT.split(line):
        start = line.find(part, cursor)
        if start < 0:
            start = cursor
        end = start + len(part)
        spans.append((start, end, part))
        cursor = end
    return spans


def _clause_text(line: str, position: int) -> str:
    for start, end, text in _clauses(line):
        if start <= position <= end:
            return text
    return line


def _bucket_for(
    line: str, position: int, line_bucket: str, *, alternatives_optional: bool = False
) -> str:
    """Markers are scoped to their clause, not the whole line.

    A clause like "Snowflake or BigQuery" expresses alternatives — neither
    item should become a must-have blocker on its own.
    """
    clause = _clause_text(line, position)
    if alternatives_optional and re.search(r"\bor\b", clause, re.IGNORECASE):
        return "nice"
    if NICE_MARKER.search(clause):
        return "nice"
    if MUST_MARKER.search(clause):
        return "must"
    return line_bucket


def parse_jd(raw: str) -> ParsedJD:
    raw = (raw or "").replace("\r\n", "\n")
    lines = raw.split("\n")
    parsed = ParsedJD(summary=_summary(lines))

    requirements: dict[tuple[str, str], dict] = {}

    def add(kind: str, label: str, *, detail: str = "", bucketed: str = "other",
            evidence: str = "") -> None:
        label = label.strip()
        if not label:
            return
        key = (kind, label)
        must = bucketed == "must"
        weight = KIND_WEIGHT.get(kind, 2)
        if bucketed == "must":
            weight += 1
        elif bucketed == "nice":
            weight = max(1, weight - 1)
        existing = requirements.get(key)
        if existing:
            if must and not existing["is_must_have"]:
                existing["is_must_have"] = True
                existing["weight"] = max(existing["weight"], weight)
            existing["evidence"] = existing["evidence"] or evidence
            return
        requirements[key] = {
            "kind": kind,
            "label": label,
            "detail": detail,
            "weight": min(5, max(1, weight)),
            "is_must_have": must,
            "evidence": evidence[:300],
            "origin": "JD",
        }

    bucket = "other"
    for raw_line in lines:
        line = _clean(raw_line)
        if not line:
            continue

        # Section headers flip the bucket; they are not requirements themselves.
        if MUST_HEADERS.match(line) and len(line) < 70:
            bucket = "must"
            continue
        if NICE_HEADERS.match(line) and len(line) < 70:
            bucket = "nice"
            continue
        if OTHER_HEADERS.match(line) and len(line) < 70:
            bucket = "other"
            continue

        line_bucket = bucket

        def position_of(label: str) -> int:
            pattern = normalize.skill_pattern(label)
            match = pattern.search(line) if pattern else None
            return match.start() if match else 0

        for skill in normalize.skills_in(line):
            add(
                "SKILL", skill,
                bucketed=_bucket_for(line, position_of(skill), line_bucket,
                                     alternatives_optional=True),
                evidence=line,
            )

        for language in normalize.languages_in(line):
            match = re.search(
                "|".join(normalize.LANGUAGE_ALIASES[language]), line, re.IGNORECASE
            )
            add(
                "LANGUAGE", language,
                bucketed=_bucket_for(line, match.start() if match else 0, line_bucket,
                                     alternatives_optional=True),
                evidence=line,
            )

        for domain in normalize.domains_in(line):
            matches = [
                m for p in normalize.DOMAIN_ALIASES[domain]
                if (m := re.search(p, line, re.IGNORECASE))
            ]
            position = min((m.start() for m in matches), default=0)
            add(
                "DOMAIN", domain,
                bucketed=_bucket_for(line, position, line_bucket,
                                     alternatives_optional=True),
                evidence=line,
            )

        education = re.search(
            r"\b(bachelor|bsc|b\.sc|master|msc|m\.sc|mba|degree|phd)\b",
            line, re.IGNORECASE,
        )
        if education:
            add(
                "EDUCATION", "Degree",
                bucketed=_bucket_for(line, education.start(), line_bucket),
                evidence=line,
            )

    # Years of experience: prefer the largest plausible figure tied to experience.
    year_values = []
    for match in YEARS_PATTERN.finditer(raw):
        try:
            value = float(match.group(1))
        except (TypeError, ValueError):
            continue
        if 0 < value <= 30:
            year_values.append(value)
    if year_values:
        required = max(year_values)
        add(
            "YEARS",
            "Experience",
            detail=f"{required:g}+ years",
            bucketed="must",
            evidence=", ".join(sorted({f"{v:g} yrs" for v in year_values})),
        )

    # Salary band
    for match in SALARY_RANGE.finditer(raw):
        currency = (match.group(1) or match.group(3) or "").upper()
        low = normalize.clean_amount(match.group(2))
        high = normalize.clean_amount(match.group(4))
        if low and high and low < high:
            parsed.currency = currency or parsed.currency
            parsed.salary_min, parsed.salary_max = low, high
            break
    if parsed.salary_min is None:
        single = SINGLE_SALARY.search(raw)
        if single:
            currency = (single.group(1) or normalize.CURRENCY_SYMBOLS.get(single.group(2) or "", "")) or ""
            if not currency and re.search(r"per (?:month|annum|year)|monthly|annually", raw, re.I):
                currency = "AED" if "aed" in raw.lower() else currency
            amount = normalize.clean_amount(single.group(3))
            if amount and currency:
                parsed.currency = parsed.currency or currency.upper()
                parsed.salary_min = amount
                parsed.salary_max = amount

    parsed.seniority = normalize.parse_seniority(raw)
    parsed.requirements = list(requirements.values())
    if not parsed.requirements:
        parsed.notes.append("No explicit requirements detected — add them manually.")
    return parsed


def capped_requirements(requirements: list[dict], limit: int = 20) -> list[dict]:
    """Keep every must-have, then fill with the highest-weighted criteria."""
    ordered = sorted(
        requirements,
        key=lambda r: (not r["is_must_have"], -r["weight"]),
    )[:limit]
    return ordered
