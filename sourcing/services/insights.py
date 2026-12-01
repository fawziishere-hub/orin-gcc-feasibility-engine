"""Pool-level supply analytics — the market side of the shortlist.

Every figure here is derived from the *same* deterministic evaluators the
ranking uses, so an insight can never disagree with a score on a role page.
Nothing in this module calls a model or writes to the database.
"""
from __future__ import annotations

from collections import Counter

from ..models import Candidate, Role, RoleStatus, WorkAuthorization
from . import normalize, scoring

VISA_LABELS = dict(WorkAuthorization.choices)


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def pool_overview() -> dict:
    candidates = list(Candidate.objects.all())
    total = len(candidates)
    years = [
        float(c.years_experience)
        for c in candidates
        if c.years_experience is not None
    ]
    salaries = [
        normalize.monthly_usd(c.salary_expectation, c.salary_currency or "USD")
        for c in candidates
    ]
    salaries = [s for s in salaries if s]
    relocate = sum(1 for c in candidates if c.open_to_relocation)
    countries = Counter(c.country or "Unknown" for c in candidates)
    sponsors = sum(
        1 for c in candidates if c.work_authorization == WorkAuthorization.NEEDS_SPONSORSHIP
    )
    local = sum(
        1
        for c in candidates
        if c.work_authorization in (WorkAuthorization.LOCAL_RIGHT, WorkAuthorization.NATIONAL)
    )
    return {
        "total": total,
        "open_roles": Role.objects.filter(status=RoleStatus.OPEN).count(),
        "median_years": _median(years),
        "median_salary_usd": _median(salaries),
        "relocate": relocate,
        "relocate_pct": round(100 * relocate / total) if total else 0,
        "sponsors": sponsors,
        "local_right": local,
        "countries": countries.most_common(6),
    }


def skill_supply(limit: int = 14) -> list[dict]:
    counts: Counter[str] = Counter()
    for candidate in Candidate.objects.only("skills"):
        for skill in candidate.skills or []:
            counts[skill] += 1
    top = counts.most_common(limit)
    peak = top[0][1] if top else 1
    return [
        {"label": label, "count": count, "pct": round(100 * count / peak)}
        for label, count in top
    ]


def language_supply(limit: int = 8) -> list[dict]:
    counts: Counter[str] = Counter()
    for candidate in Candidate.objects.only("languages"):
        for language in candidate.languages or []:
            counts[language] += 1
    top = counts.most_common(limit)
    peak = top[0][1] if top else 1
    return [
        {"label": label, "count": count, "pct": round(100 * count / peak)}
        for label, count in top
    ]


def visa_supply() -> list[dict]:
    counts: Counter[str] = Counter(
        c.work_authorization or WorkAuthorization.UNKNOWN
        for c in Candidate.objects.only("work_authorization")
    )
    peak = max(counts.values(), default=1) or 1
    rows = []
    for key, count in counts.most_common():
        rows.append(
            {
                "label": VISA_LABELS.get(key, key),
                "count": count,
                "pct": round(100 * count / peak),
                "tone": "ok" if key in ("LOCAL_RIGHT", "NATIONAL")
                else "warn" if key == "NEEDS_SPONSORSHIP" else "",
            }
        )
    return rows


def role_gaps(role: Role, pool: list[Candidate]) -> list[dict]:
    """Must-have requirements ordered by how few people in the pool can meet them."""
    total = len(pool)
    rows = []
    for requirement in role.requirements.all():
        if not requirement.is_must_have:
            continue
        met = partial = 0
        for candidate in pool:
            status = scoring.evaluate_requirement(requirement, role, candidate).status
            if status == scoring.MET:
                met += 1
            elif status == scoring.PARTIAL:
                partial += 1
        rows.append(
            {
                "label": requirement.label,
                "kind": requirement.kind,
                "weight": requirement.weight,
                "met": met,
                "partial": partial,
                "met_pct": round(100 * met / total) if total else 0,
                "thin": met <= 1,
                "none": met == 0,
            }
        )
    rows.sort(key=lambda row: (row["met"], -row["weight"]))
    return rows


def coverage(limit_roles: int = 6) -> list[dict]:
    pool = list(Candidate.objects.all())
    roles = list(Role.objects.filter(status=RoleStatus.OPEN).order_by("-created_at")[:limit_roles])
    cards = []
    for role in roles:
        rows = role_gaps(role, pool)
        if not rows:
            continue
        thin = [row for row in rows if row["thin"]]
        supply = round(sum(row["met_pct"] for row in rows) / len(rows))
        cards.append(
            {
                "role": role,
                "must_count": len(rows),
                "rows": rows[:8],
                "thin": thin,
                "supply": supply,
            }
        )
    cards.sort(key=lambda card: card["supply"])
    return cards


def build_insights() -> dict:
    """Everything the insights screen needs, in one call."""
    return {
        "overview": pool_overview(),
        "skills": skill_supply(),
        "languages": language_supply(),
        "visas": visa_supply(),
        "coverage": coverage(),
    }
