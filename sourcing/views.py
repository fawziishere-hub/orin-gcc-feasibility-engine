"""Server-rendered recruiter workspace + the small JSON API the UI talks to."""
from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import connection
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import (
    Candidate,
    Match,
    MatchStage,
    Requirement,
    Role,
)
from .services import ingest, scoring
from .services import insights as insight_service

MAX_COMPARE = 4


def _json_body(request) -> dict:
    try:
        payload = json.loads(request.body or "{}")
    except json.JSONDecodeError as exc:
        raise ValueError("Request body is not valid JSON.") from exc
    if not isinstance(payload, dict):
        raise ValueError("Request body must be a JSON object.")
    return payload


def _error(message: str, status: int = 400) -> JsonResponse:
    return JsonResponse({"error": message}, status=status)


def _row(match: Match, rank: int) -> dict:
    items = (match.breakdown or {}).get("items", [])
    met = [i for i in items if i["status"] == "MET"]
    gaps = [i for i in items if i["status"] in ("MISS", "UNKNOWN")]
    must_gap = next((i for i in gaps if i["is_must_have"]), None)
    return {
        "match": match,
        "candidate": match.candidate,
        "rank": rank,
        "met": met[:3],
        "gap": must_gap or (gaps[0] if gaps else None),
        "blockers": (match.breakdown or {}).get("blockers", []),
        "counts": (match.breakdown or {}).get("counts", {}),
    }


def _serialize_row(row: dict) -> dict:
    """The JSON shape the live re-rank needs to repaint a row in place."""
    match = row["match"]
    gap = row["gap"]
    return {
        "match_id": match.id,
        "candidate_id": match.candidate_id,
        "rank": row["rank"],
        "score": match.score,
        "verdict": match.verdict,
        "verdict_label": match.get_verdict_display(),
        "stage": match.stage,
        "met": [item["label"] for item in row["met"]],
        "gap": (
            {
                "label": gap["label"],
                "status": gap["status"],
                "is_must_have": gap["is_must_have"],
            }
            if gap
            else None
        ),
        "blockers": row["blockers"],
    }


def _ranking_payload(role: Role) -> list[dict]:
    """The ranked, visible shortlist for a role, safe to send over the wire."""
    matches = sorted(
        list(role.matches.select_related("candidate")), key=scoring.sort_key
    )
    active = [m for m in matches if m.stage != MatchStage.DISMISSED]
    rows = [_row(m, i + 1) for i, m in enumerate(active)]
    return [
        _serialize_row(row)
        for row in rows
        if row["match"].score >= 30 or row["match"].stage == MatchStage.SHORTLISTED
    ]


@require_GET
def roles_index(request):
    roles = list(Role.objects.all())
    cards = []
    for role in roles:
        matches = sorted(
            list(role.matches.select_related("candidate")),
            key=scoring.sort_key,
        )
        active = [m for m in matches if m.stage != MatchStage.DISMISSED]
        cards.append(
            {
                "role": role,
                "stats": ingest.role_stats(role),
                "top": [_row(m, i + 1) for i, m in enumerate(active[:3])],
                "requirements": role.requirements.count(),
            }
        )
    return render(
        request,
        "sourcing/roles.html",
        {"cards": cards, "total_roles": len(roles)},
    )


@require_GET
def role_detail(request, role_id: int):
    role = get_object_or_404(Role, pk=role_id)
    requirements = list(role.requirements.all())
    matches = sorted(
        list(role.matches.select_related("candidate")), key=scoring.sort_key
    )
    active = [m for m in matches if m.stage != MatchStage.DISMISSED]
    dismissed = [m for m in matches if m.stage == MatchStage.DISMISSED]
    rows = [_row(m, i + 1) for i, m in enumerate(active)]
    visible = [
        row for row in rows
        if row["match"].score >= 30 or row["match"].stage == MatchStage.SHORTLISTED
    ]
    weak = [row for row in rows if row not in visible]
    return render(
        request,
        "sourcing/role.html",
        {
            "role": role,
            "must": [r for r in requirements if r.is_must_have],
            "nice": [r for r in requirements if not r.is_must_have],
            "rows": visible,
            "weak_rows": weak,
            "dismissed": [_row(m, 0) for m in dismissed],
            "stats": ingest.role_stats(role),
            "pool_size": Candidate.objects.count(),
        },
    )


@require_GET
def candidate_detail(request, candidate_id: int, role_id: int | None = None):
    candidate = get_object_or_404(Candidate, pk=candidate_id)
    match = None
    if role_id is not None:
        match = get_object_or_404(Match, role_id=role_id, candidate=candidate)
        role = match.role
    else:
        match = (
            candidate.matches.select_related("role")
            .order_by("-score")
            .first()
        )
        role = match.role if match else None

    breakdown = (match.breakdown if match else {}) or {}
    items = scoring.ordered_items(breakdown.get("items", []))
    variants = candidate.profile_variants or []
    return render(
        request,
        "sourcing/candidate.html",
        {
            "candidate": candidate,
            "match": match,
            "role": role,
            "items": items,
            "blockers": breakdown.get("blockers", []),
            "counts": breakdown.get("counts", {}),
            "variants": variants,
            "is_shortlisted": bool(match and match.stage == MatchStage.SHORTLISTED),
        },
    )


@require_GET
def pool(request):
    candidates = []
    for candidate in Candidate.objects.all():
        matches = [m for m in candidate.matches.all() if m.score >= 60]
        best = max(matches, key=lambda m: m.score, default=None)
        candidates.append(
            {
                "candidate": candidate,
                "strong_roles": len(matches),
                "best": best,
            }
        )
    candidates.sort(
        key=lambda row: (-(row["best"].score if row["best"] else 0),
                         row["candidate"].full_name)
    )
    return render(
        request,
        "sourcing/pool.html",
        {"rows": candidates, "total": len(candidates)},
    )


@require_GET
def health(request):
    payload = {
        "status": "ok",
        "service": "orin-sourcing",
        "engine": "deterministic",
        "llm_configured": bool(getattr(settings, "DEEPINFRA_API_KEY", "")),
        "database_engine": connection.settings_dict.get("ENGINE", "unknown"),
    }
    try:
        payload["roles"] = Role.objects.count()
        payload["candidates"] = Candidate.objects.count()
        payload["matches"] = Match.objects.count()
    except Exception as exc:  # noqa: BLE001 — health must never 500
        name = type(exc).__name__
        payload.update(
            status="degraded",
            database="unreachable" if name == "OperationalError" else "schema_missing",
            error=name,
        )
        return JsonResponse(payload, status=503)
    return JsonResponse(payload)


# --- JSON API -------------------------------------------------------------


@require_POST
def api_preview_jd(request):
    try:
        payload = _json_body(request)
    except ValueError as exc:
        return _error(str(exc))
    raw = (payload.get("jd_raw") or "").strip()
    if len(raw) < 20:
        return _error("Paste a job description first.")
    return JsonResponse(ingest.parse_preview(raw))


@require_POST
def api_create_role(request):
    try:
        payload = _json_body(request)
    except ValueError as exc:
        return _error(str(exc))

    title = (payload.get("title") or "").strip()
    jd_raw = (payload.get("jd_raw") or "").strip()
    if not title:
        return _error("A role title is required.")
    if len(jd_raw) < 20:
        return _error("Paste the job description (at least a couple of lines).")

    def money(key):
        value = payload.get(key)
        if value in (None, ""):
            return None
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            return None

    role, parsed = ingest.create_role_from_jd(
        title=title,
        jd_raw=jd_raw,
        client=(payload.get("client") or "").strip(),
        city=(payload.get("city") or "").strip(),
        country=(payload.get("country") or "").strip(),
        work_model=payload.get("work_model") or "HYBRID",
        seniority=payload.get("seniority") or "SENIOR",
        employment_type=payload.get("employment_type") or "Full-time",
        currency=(payload.get("currency") or "AED").upper(),
        salary_min=money("salary_min"),
        salary_max=money("salary_max"),
    )
    return JsonResponse(
        {
            "role_id": role.id,
            "requirements": role.requirements.count(),
            "candidates_scored": role.matches.count(),
            "summary": parsed.summary,
        },
        status=201,
    )


@require_POST
def api_add_candidates(request, role_id: int | None = None):
    role = get_object_or_404(Role, pk=role_id) if role_id else None
    try:
        payload = _json_body(request)
    except ValueError as exc:
        return _error(str(exc))
    blob = (payload.get("text") or "").strip()
    source = (payload.get("source") or "Pasted").strip()[:40]
    if len(blob) < 20:
        return _error("Paste at least one profile.")
    results = ingest.ingest_profiles(blob, source=source, role=role)
    if not results:
        return _error("No profiles could be read — check the format.")
    return JsonResponse(
        {
            "results": results,
            "created": sum(1 for r in results if r["created"]),
            "merged": sum(1 for r in results if r["merged"]),
        },
        status=201,
    )


@require_POST
def api_rescore_role(request, role_id: int):
    role = get_object_or_404(Role, pk=role_id)
    count = ingest.score_role(role)
    return JsonResponse({"scored": count, "stats": ingest.role_stats(role)})


@require_POST
def api_set_stage(request, match_id: int):
    match = get_object_or_404(Match, pk=match_id)
    try:
        payload = _json_body(request)
    except ValueError as exc:
        return _error(str(exc))
    stage = payload.get("stage")
    try:
        ingest.set_stage(match, stage)
    except ValueError as exc:
        return _error(str(exc))
    return JsonResponse({"match_id": match.id, "stage": match.stage})


@require_http_methods(["PATCH", "POST"])
def api_update_requirement(request, requirement_id: int):
    requirement = get_object_or_404(Requirement, pk=requirement_id)
    try:
        payload = _json_body(request)
    except ValueError as exc:
        return _error(str(exc))

    if "weight" in payload:
        try:
            requirement.weight = min(5, max(1, int(payload["weight"])))
        except (TypeError, ValueError):
            return _error("Weight must be a number between 1 and 5.")
    if "is_must_have" in payload:
        requirement.is_must_have = bool(payload["is_must_have"])
    requirement.save(update_fields=["weight", "is_must_have"])
    ingest.score_role(requirement.role)
    return JsonResponse(
        {
            "requirement_id": requirement.id,
            "weight": requirement.weight,
            "is_must_have": requirement.is_must_have,
            "ranking": _ranking_payload(requirement.role),
            "stats": ingest.role_stats(requirement.role),
        }
    )


@require_POST
def api_add_requirement(request, role_id: int):
    role = get_object_or_404(Role, pk=role_id)
    try:
        payload = _json_body(request)
    except ValueError as exc:
        return _error(str(exc))
    label = (payload.get("label") or "").strip()[:80]
    kind = payload.get("kind") or "SKILL"
    if not label:
        return _error("Give the requirement a label.")
    from .models import RequirementKind

    if kind not in RequirementKind.values:
        return _error("Unknown requirement kind.")
    requirement, created = Requirement.objects.get_or_create(
        role=role,
        kind=kind,
        label=label,
        defaults={
            "weight": min(5, max(1, int(payload.get("weight") or 3))),
            "is_must_have": bool(payload.get("is_must_have")),
            "detail": (payload.get("detail") or "")[:140],
            "origin": "MANUAL",
            "order": role.requirements.count(),
        },
    )
    if not created:
        return _error("That requirement already exists on this role.")
    ingest.score_role(role)
    return JsonResponse({"requirement_id": requirement.id}, status=201)


@require_POST
def api_delete_requirement(request, requirement_id: int):
    requirement = get_object_or_404(Requirement, pk=requirement_id)
    role = requirement.role
    requirement.delete()
    ingest.score_role(role)
    return JsonResponse({"deleted": True})


@require_GET
def api_role_preview(request, role_id: int):
    """Lightweight status for the polling UI after long rescoring."""
    role = get_object_or_404(Role, pk=role_id)
    return JsonResponse({"stats": ingest.role_stats(role)})


# --- recruiter views ------------------------------------------------------


@require_GET
def compare(request, role_id: int):
    """The same requirements read across several people, side by side."""
    role = get_object_or_404(Role, pk=role_id)

    ids: list[int] = []
    for part in (request.GET.get("candidates") or "").split(","):
        part = part.strip()
        if part.isdigit() and int(part) not in ids:
            ids.append(int(part))
    ids = ids[:MAX_COMPARE]

    matches = {
        match.candidate_id: match
        for match in role.matches.select_related("candidate").filter(
            candidate_id__in=ids
        )
    }
    columns = []
    for candidate_id in ids:
        match = matches.get(candidate_id)
        if not match:
            continue
        items = {
            item["requirement_id"]: item
            for item in (match.breakdown or {}).get("items", [])
        }
        columns.append(
            {
                "match": match,
                "candidate": match.candidate,
                "items": items,
                "leads": 0,
            }
        )

    matrix = []
    for requirement in role.requirements.all():
        items = [column["items"].get(requirement.id) for column in columns]
        ranks = [
            scoring.STATUS_RANK.get(item["status"], -1) if item else -1
            for item in items
        ]
        best = max(ranks) if ranks else -1
        all_tied = ranks and all(rank == best for rank in ranks)
        cells = []
        for item, rank in zip(items, ranks):
            lead = bool(
                item and len(columns) > 1 and not all_tied and rank == best
            )
            cells.append({"item": item, "lead": lead})
        matrix.append({"requirement": requirement, "cells": cells})

    for row in matrix:
        for index, cell in enumerate(row["cells"]):
            if cell["lead"]:
                columns[index]["leads"] += 1

    active = sorted(
        list(role.matches.select_related("candidate")), key=scoring.sort_key
    )
    chosen_ids = {column["candidate"].id for column in columns}
    suggestions = [
        {"candidate": match.candidate, "match": match}
        for match in active
        if match.candidate_id not in chosen_ids
    ][:6]

    return render(
        request,
        "sourcing/compare.html",
        {
            "role": role,
            "columns": columns,
            "matrix": matrix,
            "suggestions": suggestions,
            "max_compare": MAX_COMPARE,
            "candidate_ids": ",".join(str(column["candidate"].id) for column in columns),
        },
    )


@require_GET
def brief(request, role_id: int):
    """A client-ready shortlist document: printable, shareable, evidence attached."""
    role = get_object_or_404(Role, pk=role_id)
    matches = sorted(
        list(role.matches.select_related("candidate")), key=scoring.sort_key
    )
    active = [m for m in matches if m.stage != MatchStage.DISMISSED]
    shortlisted = [m for m in active if m.stage == MatchStage.SHORTLISTED]
    chosen = shortlisted or active[:5]

    entries = []
    for match in chosen:
        items = scoring.ordered_items((match.breakdown or {}).get("items", []))
        entries.append(
            {
                "match": match,
                "candidate": match.candidate,
                "met": [i for i in items if i["status"] == "MET"][:5],
                "gaps": [i for i in items if i["status"] in ("MISS", "UNKNOWN")][:4],
                "blockers": (match.breakdown or {}).get("blockers", []),
                "counts": (match.breakdown or {}).get("counts", {}),
            }
        )

    return render(
        request,
        "sourcing/brief.html",
        {
            "role": role,
            "entries": entries,
            "from_shortlist": bool(shortlisted),
            "stats": ingest.role_stats(role),
            "generated": timezone.localtime(),
        },
    )


@require_GET
def insights(request):
    """The supply side: what the pool can cover, and where it is thin."""
    return render(request, "sourcing/insights.html", insight_service.build_insights())
