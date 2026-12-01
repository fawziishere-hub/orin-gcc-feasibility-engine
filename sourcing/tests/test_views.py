import json

import pytest
from django.test import Client

from sourcing.models import Candidate, Match, Requirement, Role
from sourcing.services import ingest

PROFILE = """Name: Omar Haddad
Senior Backend Engineer at Zenda Payments, Dubai, UAE. 6 years.
Skills: Go, Python, Kafka, PostgreSQL
UAE resident visa. AED 32,000 per month. Arabic and English."""


@pytest.fixture
def populated(db_role):
    ingest.ingest_profiles(PROFILE, source="LinkedIn", role=db_role)
    match = Match.objects.get(role=db_role)
    return db_role, match


SECOND_PROFILE = """Name: Layla Mansour
QA Automation Engineer at NileSoft, Cairo, Egypt. 4 years.
Skills: Playwright, Cypress, JavaScript
Open to relocation, needs sponsorship. Arabic and English."""


def test_pages_render(db_role):
    ingest.ingest_profiles(PROFILE, source="LinkedIn", role=db_role)
    ingest.ingest_profiles(SECOND_PROFILE, source="Referral", role=db_role)
    candidate_ids = list(
        Match.objects.filter(role=db_role).values_list("candidate_id", flat=True)
    )
    assert len(candidate_ids) == 2
    pair = ",".join(str(cid) for cid in candidate_ids)
    client = Client()
    for url in [
        "/",
        "/pool/",
        "/insights/",
        f"/roles/{db_role.id}/",
        f"/roles/{db_role.id}/brief/",
        f"/roles/{db_role.id}/compare/?candidates={pair}",
        f"/roles/{db_role.id}/candidates/{candidate_ids[0]}/",
        f"/candidates/{candidate_ids[0]}/",
        "/health",
    ]:
        response = client.get(url)
        assert response.status_code == 200, url


def test_create_role_endpoint(populated):
    payload = {
        "title": "QA Engineer",
        "city": "Dubai",
        "country": "UAE",
        "jd_raw": "Requirements\n- 4+ years of QA experience\n- Playwright and TypeScript\n",
    }
    response = Client().post(
        "/api/roles", data=json.dumps(payload), content_type="application/json"
    )
    assert response.status_code == 201
    body = response.json()
    assert Role.objects.filter(id=body["role_id"]).exists()
    assert body["requirements"] >= 3


def test_create_role_validation(populated):
    response = Client().post(
        "/api/roles", data=json.dumps({"jd_raw": "too short"}), content_type="application/json"
    )
    assert response.status_code == 400
    assert "title" in response.json()["error"].lower()


def test_add_candidates_endpoint_merges_and_scores(populated):
    role, _ = populated
    before = Candidate.objects.count()
    response = Client().post(
        f"/api/roles/{role.id}/candidates",
        data=json.dumps({"text": PROFILE, "source": "Referral"}),
        content_type="application/json",
    )
    assert response.status_code == 201
    body = response.json()
    assert body["merged"] == 1
    assert body["created"] == 0
    assert Candidate.objects.count() == before
    assert Match.objects.filter(role=role).count() == 1


def test_stage_endpoint_persists(populated):
    _, match = populated
    response = Client().post(
        f"/api/matches/{match.id}/stage",
        data=json.dumps({"stage": "SHORTLISTED"}),
        content_type="application/json",
    )
    assert response.status_code == 200
    match.refresh_from_db()
    assert match.stage == "SHORTLISTED"


def test_requirement_patch_rescores(populated):
    role, match = populated
    requirement = role.requirements.first()
    response = Client().patch(
        f"/api/requirements/{requirement.id}",
        data=json.dumps({"weight": 5, "is_must_have": True}),
        content_type="application/json",
    )
    assert response.status_code == 200
    requirement.refresh_from_db()
    assert requirement.weight == 5 and requirement.is_must_have is True
    assert Match.objects.filter(role=role).count() == 1
    body = response.json()
    assert "ranking" in body and "stats" in body
    assert body["ranking"][0]["match_id"] == match.id


def test_add_and_delete_requirement(populated):
    role, _ = populated
    client = Client()
    response = client.post(
        f"/api/roles/{role.id}/requirements",
        data=json.dumps({"label": "Malayalam", "kind": "LANGUAGE"}),
        content_type="application/json",
    )
    assert response.status_code == 201
    requirement_id = response.json()["requirement_id"]
    assert Requirement.objects.filter(id=requirement_id).exists()

    response = client.post(
        f"/api/requirements/{requirement_id}/delete", data="{}",
        content_type="application/json",
    )
    assert response.status_code == 200
    assert not Requirement.objects.filter(id=requirement_id).exists()


def test_preview_endpoint(populated):
    response = Client().post(
        "/api/preview-jd",
        data=json.dumps({"jd_raw": "Requirements\n- 5+ years\n- Strong Go and Kafka"}),
        content_type="application/json",
    )
    assert response.status_code == 200
    labels = {r["label"] for r in response.json()["requirements"]}
    assert {"Go", "Kafka"} <= labels


def test_csrf_is_enforced_for_api_writes(populated):
    client = Client(enforce_csrf_checks=True)
    page = client.get("/")
    token = page.cookies["csrftoken"].value
    url = "/api/preview-jd"
    body = json.dumps({"jd_raw": "Requirements\n- Strong Go"})

    denied = client.post(url, data=body, content_type="application/json")
    assert denied.status_code == 403

    allowed = client.post(
        url, data=body, content_type="application/json", HTTP_X_CSRFTOKEN=token
    )
    assert allowed.status_code == 200
