"""The single path from pasted text to a scored, ranked role.

parse -> dedupe/merge -> persist -> score against every open role.
Nothing here calls an LLM; the parsers are deterministic.
"""
from __future__ import annotations

import re
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from ..models import (
    Candidate,
    Match,
    MatchStage,
    Requirement,
    Role,
    RoleStatus,
    WorkAuthorization,
)
from . import candidate_parser, jd_parser, scoring

PROFILE_SPLIT = re.compile(r"^\s*(?:-{3,}|={3,})\s*$", re.MULTILINE)


def split_profiles(blob: str) -> list[str]:
    parts = PROFILE_SPLIT.split(blob or "")
    cleaned = [part.strip() for part in parts]
    return [part for part in cleaned if len(part) >= 20]


def _parsed_metadata(parsed: candidate_parser.ParsedCandidate, variants: int) -> dict:
    return {
        "extractor": parsed.extractor,
        "confidence": parsed.confidence,
        "variants": variants,
    }


def _merge_candidate(
    existing: Candidate,
    parsed: candidate_parser.ParsedCandidate,
    raw: str,
    source: str,
) -> Candidate:
    scalar_fields = [
        "headline", "current_title", "current_company", "city", "country",
        "salary_expectation", "salary_currency", "email", "phone", "linkedin_url",
    ]
    for field in scalar_fields:
        value = getattr(parsed, field)
        if value not in (None, "", 0) and not getattr(existing, field):
            setattr(existing, field, value)

    if parsed.years_experience is not None:
        if existing.years_experience is None:
            existing.years_experience = parsed.years_experience
        else:
            existing.years_experience = max(
                existing.years_experience, parsed.years_experience
            )

    if existing.work_authorization == WorkAuthorization.UNKNOWN:
        existing.work_authorization = parsed.work_authorization

    existing.open_to_relocation = existing.open_to_relocation or parsed.open_to_relocation
    if existing.notice_period_days is None:
        existing.notice_period_days = parsed.notice_period_days
    if not existing.seniority and parsed.seniority:
        existing.seniority = parsed.seniority

    for list_field in ("skills", "languages", "domains"):
        current = list(getattr(existing, list_field) or [])
        for value in getattr(parsed, list_field):
            if value not in current:
                current.append(value)
        setattr(existing, list_field, current)

    variants = list(existing.profile_variants or [])
    if not any(v.get("text") == raw and v.get("source") == source for v in variants):
        variants.append(
            {
                "source": source,
                "text": raw[:4000],
                "added_at": timezone.now().isoformat(timespec="seconds"),
            }
        )
    existing.profile_variants = variants[-12:]
    existing.parsed = _parsed_metadata(parsed, len(existing.profile_variants))
    existing.save()
    return existing


def _find_duplicate(parsed: candidate_parser.ParsedCandidate) -> Candidate | None:
    """Strong identifier first, then a unique name match with no conflict."""
    match = Candidate.objects.filter(identity_key=parsed.identity_key).first()
    if match:
        return match
    if not parsed.full_name or parsed.full_name == "Unnamed candidate":
        return None
    same_name = list(Candidate.objects.filter(full_name__iexact=parsed.full_name)[:2])
    if len(same_name) != 1:
        return None
    candidate = same_name[0]
    if parsed.email and candidate.email and parsed.email.lower() != candidate.email.lower():
        return None
    if (
        parsed.linkedin_url
        and candidate.linkedin_url
        and parsed.linkedin_url.lower().rstrip("/") != candidate.linkedin_url.lower().rstrip("/")
    ):
        return None
    return candidate


@transaction.atomic
def upsert_candidate(
    raw: str, source: str = "Manual"
) -> tuple[Candidate, bool, bool]:
    """Returns (candidate, created, merged_from_duplicate)."""
    parsed = candidate_parser.parse_candidate(raw, source=source)
    existing = _find_duplicate(parsed)
    if existing:
        return _merge_candidate(existing, parsed, raw, source), False, True

    fields = candidate_parser.to_model_fields(parsed)
    fields["identity_key"] = parsed.identity_key
    candidate = Candidate.objects.create(
        **fields,
        raw_profile=raw,
        profile_variants=[
            {
                "source": source,
                "text": raw[:4000],
                "added_at": timezone.now().isoformat(timespec="seconds"),
            }
        ],
        parsed=_parsed_metadata(parsed, 1),
    )
    return candidate, True, False


def score_match(role: Role, candidate: Candidate) -> Match:
    """Score one pair and persist the evidence trail. Stage is preserved."""
    requirements = list(role.requirements.all())
    result = scoring.score_candidate(role, candidate, requirements)
    match, _ = Match.objects.update_or_create(
        role=role,
        candidate=candidate,
        defaults={
            "score": result["score"],
            "verdict": result["verdict"],
            "breakdown": result["breakdown"],
        },
    )
    return match


def score_role(role: Role) -> int:
    """(Re)score every candidate in the pool against this role."""
    count = 0
    for candidate in Candidate.objects.all().only(
        "id", "full_name", "skills", "languages", "domains", "raw_profile",
        "years_experience", "city", "country", "salary_expectation",
        "salary_currency", "work_authorization", "open_to_relocation",
    ):
        score_match(role, candidate)
        count += 1
    return count


def score_candidate_everywhere(candidate: Candidate) -> int:
    count = 0
    for role in Role.objects.filter(status=RoleStatus.OPEN):
        score_match(role, candidate)
        count += 1
    return count


@transaction.atomic
def ingest_profiles(
    blob: str, source: str = "Pasted", role: Role | None = None
) -> list[dict]:
    """Parse one or more `---`-separated profiles, dedupe, then score."""
    results = []
    for raw in split_profiles(blob):
        candidate, created, merged = upsert_candidate(raw, source=source)
        roles_scored = score_candidate_everywhere(candidate)
        if role is not None:
            score_match(role, candidate)
        results.append(
            {
                "candidate_id": candidate.id,
                "name": candidate.full_name,
                "created": created,
                "merged": merged,
                "roles_scored": roles_scored,
            }
        )
    return results


def role_requirements(role: Role) -> list[dict]:
    """Requirements implied by the role fields, not the JD text."""
    items: list[dict] = []
    location = ", ".join(p for p in (role.city, role.country) if p)
    if location:
        onsite = role.work_model != "REMOTE"
        items.append(
            {
                "kind": "LOCATION",
                "label": location,
                "detail": role.get_work_model_display(),
                "weight": 4 if onsite else 2,
                "is_must_have": onsite,
                "evidence": f"Role is {role.get_work_model_display().lower()} in {location}.",
                "origin": "ROLE",
            }
        )
    if role.country:
        items.append(
            {
                "kind": "AUTHORIZATION",
                "label": f"Right to work in {role.country}",
                "detail": "Sponsorship possible via EOR",
                "weight": 3,
                "is_must_have": False,
                "evidence": "Employer-of-record routes make sponsorship feasible.",
                "origin": "ROLE",
            }
        )
    if role.salary_min is not None or role.salary_max is not None:
        items.append(
            {
                "kind": "SALARY",
                "label": "Salary within band",
                "detail": role.salary_label,
                "weight": 3,
                "is_must_have": False,
                "evidence": "Derived from the role's salary band.",
                "origin": "ROLE",
            }
        )
    return items


@transaction.atomic
def create_role_from_jd(
    *,
    title: str,
    jd_raw: str,
    client: str = "",
    city: str = "",
    country: str = "",
    work_model: str = "HYBRID",
    seniority: str = "SENIOR",
    employment_type: str = "Full-time",
    currency: str = "AED",
    salary_min: Decimal | None = None,
    salary_max: Decimal | None = None,
) -> tuple[Role, jd_parser.ParsedJD]:
    parsed = jd_parser.parse_jd(jd_raw)

    role = Role.objects.create(
        title=title.strip()[:140] or "Untitled role",
        client=client.strip()[:120],
        city=(city or "").strip()[:64],
        country=(country or "").strip()[:64],
        work_model=work_model,
        seniority=seniority,
        employment_type=employment_type,
        currency=(currency or parsed.currency or "AED")[:3].upper(),
        salary_min=salary_min if salary_min is not None else parsed.salary_min,
        salary_max=salary_max if salary_max is not None else parsed.salary_max,
        jd_raw=jd_raw,
        summary=parsed.summary,
    )

    merged = {**{f"{r['kind']}|{r['label']}": r for r in parsed.requirements}}
    for item in role_requirements(role):
        merged.setdefault(f"{item['kind']}|{item['label']}", item)

    chosen = jd_parser.capped_requirements(list(merged.values()), limit=20)
    _write_requirements(role, chosen)
    score_role(role)
    return role, parsed


def _write_requirements(role: Role, items: list[dict]) -> None:
    requirements = []
    for order, item in enumerate(items):
        requirements.append(
            Requirement(
                role=role,
                kind=item["kind"],
                label=item["label"][:80],
                detail=(item.get("detail") or "")[:140],
                weight=min(5, max(1, int(item.get("weight", 3)))),
                is_must_have=bool(item.get("is_must_have")),
                evidence=(item.get("evidence") or "")[:300],
                origin=(item.get("origin") or "JD")[:12],
                order=order,
            )
        )
    Requirement.objects.bulk_create(requirements, ignore_conflicts=True)


def set_stage(match: Match, stage: str) -> Match:
    if stage not in MatchStage.values:
        raise ValueError(f"Unknown stage: {stage}")
    match.stage = stage
    match.save(update_fields=["stage"])
    return match


def role_stats(role: Role) -> dict:
    matches = list(role.matches.select_related("candidate"))
    active = [m for m in matches if m.stage != MatchStage.DISMISSED]
    shortlisted = [m for m in matches if m.stage == MatchStage.SHORTLISTED]
    blocked = [m for m in active if m.breakdown.get("blockers")]
    strong = [m for m in active if m.verdict in ("STRONG", "PROMISING")]
    average = round(sum(m.score for m in active) / len(active)) if active else 0
    return {
        "candidates": len(active),
        "shortlisted": len(shortlisted),
        "average_score": average,
        "blocked": len(blocked),
        "strong": len(strong),
    }


def parse_preview(raw: str) -> dict:
    """Read-only preview for the new-role dialog (nothing is saved)."""
    parsed = jd_parser.parse_jd(raw)
    return {
        "summary": parsed.summary,
        "seniority": parsed.seniority,
        "currency": parsed.currency,
        "salary_min": str(parsed.salary_min) if parsed.salary_min is not None else None,
        "salary_max": str(parsed.salary_max) if parsed.salary_max is not None else None,
        "requirements": parsed.requirements,
        "notes": parsed.notes,
    }
