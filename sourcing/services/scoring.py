"""The scoring engine. Pure functions, no database, no model calls.

A score is always reproducible from (role, candidate, requirements): the same
inputs yield the same number and the same evidence. The LLM never writes a
score; it may only help populate the fields these functions read.

Credit model
------------
    MET      1.00      PARTIAL  0.50
    UNKNOWN  0.25      MISS     0.00

"UNKNOWN" earns a little credit rather than nothing: a field the parser could
not read is a gap in *our* data, not proof the candidate lacks it. It is
surfaced separately so a recruiter can verify instead of assuming.

A missed must-have caps the score at 65 so a candidate with a blocker can
never outrank a clean match of the same shape.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from . import normalize

MET = "MET"
PARTIAL = "PARTIAL"
MISS = "MISS"
UNKNOWN = "UNKNOWN"

CREDIT = {MET: 1.0, PARTIAL: 0.5, UNKNOWN: 0.25, MISS: 0.0}
# Worst first — the evidence page leads with what is missing.
STATUS_RANK = {MISS: 0, UNKNOWN: 1, PARTIAL: 2, MET: 3}

MUST_HAVE_CAP = 65
STRONG_AT = 80
PROMISING_AT = 60
STRETCH_AT = 35


@dataclass(frozen=True)
class Evaluation:
    status: str
    evidence: str


def _text(value: str | None) -> str:
    return (value or "").strip()


def _snippet(text: str, pattern: re.Pattern[str], width: int = 70) -> str:
    match = pattern.search(text)
    if not match:
        return ""
    start = max(0, match.start() - 20)
    end = min(len(text), match.end() + width)
    body = re.sub(r"\s+", " ", text[start:end]).strip()
    return f"“…{body}…”"


def _evaluate_skill(req, candidate) -> Evaluation:
    skills = candidate.skills or []
    if req.label in skills:
        return Evaluation(MET, f"Listed skill: {req.label}")
    pattern = normalize.skill_pattern(req.label)
    text = _text(candidate.raw_profile)
    if pattern and pattern.search(text):
        return Evaluation(PARTIAL, f"{req.label} mentioned in profile — not a listed skill. {_snippet(text, pattern)}")
    return Evaluation(MISS, f"{req.label} not found in profile")


def _evaluate_years(req, candidate) -> Evaluation:
    match = re.search(r"(\d+(?:\.\d+)?)", req.detail or req.label)
    required = float(match.group(1)) if match else None
    if candidate.years_experience is None:
        return Evaluation(UNKNOWN, "Years of experience not stated")
    years = float(candidate.years_experience)
    if required is None:
        return Evaluation(MET if years >= 1 else UNKNOWN, f"{years:g} yrs experience")
    if years >= required:
        return Evaluation(MET, f"{years:g} yrs vs {required:g}+ required")
    if years >= required - 1:
        return Evaluation(
            PARTIAL, f"{years:g} yrs vs {required:g}+ required — just short"
        )
    return Evaluation(MISS, f"{years:g} yrs vs {required:g}+ required")


def _evaluate_location(req, role, candidate) -> Evaluation:
    if role.work_model == "REMOTE":
        return Evaluation(MET, "Role is remote")
    target_country = _text(role.country)
    target_city = _text(role.city).lower()
    city = _text(candidate.city).lower()
    country = _text(candidate.country)
    if not country and not city:
        return Evaluation(UNKNOWN, "Candidate location unknown")
    if city and target_city and city == target_city:
        return Evaluation(MET, f"Based in {candidate.city}")
    if country and target_country and country == target_country:
        return Evaluation(
            PARTIAL, f"In {country}, different city ({candidate.city or '—'})"
        )
    if candidate.open_to_relocation:
        return Evaluation(
            PARTIAL, f"In {candidate.location_label} — open to relocation"
        )
    return Evaluation(
        MISS, f"In {candidate.location_label} — no relocation signal"
    )


def _evaluate_language(req, candidate) -> Evaluation:
    languages = candidate.languages or []
    if req.label in languages:
        listed = ", ".join(languages) or "none listed"
        return Evaluation(MET, f"Speaks {req.label} ({listed})")
    return Evaluation(MISS, f"{req.label} not listed ({', '.join(languages) or 'none'})")


def _evaluate_authorization(req, role, candidate) -> Evaluation:
    status = candidate.work_authorization
    if status == "UNKNOWN":
        return Evaluation(UNKNOWN, "Work authorisation not stated")
    if status in ("LOCAL_RIGHT", "NATIONAL"):
        label = "National" if status == "NATIONAL" else "Has local right to work"
        if candidate.country and role.country and candidate.country != role.country:
            return Evaluation(
                PARTIAL, f"{label} in {candidate.country}, role is in {role.country}"
            )
        return Evaluation(MET, f"{label} in {candidate.location_label}")
    return Evaluation(
        PARTIAL, "Needs sponsorship — feasible via employer of record"
    )


def _evaluate_salary(req, role, candidate) -> Evaluation:
    expectation = candidate.salary_expectation
    if expectation is None:
        return Evaluation(UNKNOWN, "No salary expectation stated")
    if role.salary_min is None and role.salary_max is None:
        return Evaluation(UNKNOWN, "Role has no salary band")
    expected = normalize.monthly_usd(expectation, candidate.salary_currency or "USD")
    low = normalize.monthly_usd(role.salary_min, role.currency)
    high = normalize.monthly_usd(role.salary_max, role.currency)
    if expected is None or low is None or high is None:
        return Evaluation(UNKNOWN, "Could not convert salary to a common currency")
    band = f"${low:,.0f}–${high:,.0f}/mo band"
    if low <= expected <= high:
        return Evaluation(MET, f"${expected:,.0f}/mo expectation fits the {band}")
    if expected < low:
        return Evaluation(PARTIAL, f"${expected:,.0f}/mo — below the {band}, check level")
    if expected <= high * 1.15:
        return Evaluation(PARTIAL, f"${expected:,.0f}/mo — slightly above the {band}")
    return Evaluation(MISS, f"${expected:,.0f}/mo — far above the {band}")


def _evaluate_domain(req, candidate) -> Evaluation:
    domains = candidate.domains or []
    if req.label in domains:
        return Evaluation(MET, f"Has {req.label} experience")
    text = _text(candidate.raw_profile)
    aliases = normalize.DOMAIN_ALIASES.get(req.label, ())
    if any(re.search(p, text, re.IGNORECASE) for p in aliases):
        return Evaluation(PARTIAL, f"{req.label} mentioned in profile")
    return Evaluation(MISS, f"No {req.label} experience found")


def _evaluate_education(req, candidate) -> Evaluation:
    text = _text(candidate.raw_profile)
    pattern = r"\b(bachelor|bsc|b\.sc|master|msc|m\.sc|mba|degree|university|phd)\b"
    if re.search(pattern, text, re.IGNORECASE):
        return Evaluation(MET, "Degree mentioned in profile")
    return Evaluation(UNKNOWN, "No education details in profile")


def evaluate_requirement(req, role, candidate) -> Evaluation:
    kind = req.kind
    if kind == "SKILL":
        return _evaluate_skill(req, candidate)
    if kind == "YEARS":
        return _evaluate_years(req, candidate)
    if kind == "LOCATION":
        return _evaluate_location(req, role, candidate)
    if kind == "LANGUAGE":
        return _evaluate_language(req, candidate)
    if kind == "AUTHORIZATION":
        return _evaluate_authorization(req, role, candidate)
    if kind == "SALARY":
        return _evaluate_salary(req, role, candidate)
    if kind == "DOMAIN":
        return _evaluate_domain(req, candidate)
    if kind == "EDUCATION":
        return _evaluate_education(req, candidate)
    return Evaluation(UNKNOWN, "Not machine-checkable")


def score_candidate(role, candidate, requirements) -> dict[str, Any]:
    """Return {score, verdict, breakdown} for one candidate against one role."""
    items: list[dict] = []
    earned = 0.0
    possible_total = 0.0
    blockers: list[str] = []
    counts = {MET: 0, PARTIAL: 0, MISS: 0, UNKNOWN: 0}

    for req in requirements:
        result = evaluate_requirement(req, role, candidate)
        multiplier = 2 if req.is_must_have else 1
        possible = float(req.weight * multiplier)
        points = possible * CREDIT[result.status]
        earned += points
        possible_total += possible
        counts[result.status] += 1
        if req.is_must_have and result.status == MISS:
            blockers.append(req.label)
        items.append(
            {
                "requirement_id": getattr(req, "id", None),
                "kind": req.kind,
                "label": req.label,
                "detail": req.detail,
                "weight": req.weight,
                "is_must_have": req.is_must_have,
                "status": result.status,
                "evidence": result.evidence,
                "points": round(points, 2),
                "possible": round(possible, 2),
            }
        )

    score = round(100 * earned / possible_total) if possible_total else 0
    if blockers:
        score = min(score, MUST_HAVE_CAP)

    if blockers:
        verdict = "STRETCH" if score >= STRETCH_AT else "WEAK"
    elif score >= STRONG_AT:
        verdict = "STRONG"
    elif score >= PROMISING_AT:
        verdict = "PROMISING"
    elif score >= STRETCH_AT:
        verdict = "STRETCH"
    else:
        verdict = "WEAK"

    return {
        "score": score,
        "verdict": verdict,
        "breakdown": {
            "items": items,
            "blockers": blockers,
            "counts": counts,
            "earned": round(earned, 2),
            "possible": round(possible_total, 2),
            "capped": bool(blockers),
        },
    }


def sort_key(match) -> tuple:
    """Stable ranking: score desc, fewer blockers, more experience, name."""
    blockers = len((match.breakdown or {}).get("blockers", []))
    years = float(match.candidate.years_experience or 0)
    return (-match.score, blockers, -years, match.candidate.full_name)


def ordered_items(items: list[dict]) -> list[dict]:
    """Must-haves first, then worst status first — the recruiter's view."""
    return sorted(
        items,
        key=lambda i: (
            0 if i["is_must_have"] else 1,
            STATUS_RANK.get(i["status"], 9),
            i["label"],
        ),
    )


def to_decimal(value: Decimal | float | None) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))
