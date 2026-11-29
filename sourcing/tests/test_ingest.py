import pytest

from sourcing.models import Candidate, Match, MatchStage, Role
from sourcing.services import ingest

OMAR_LINKEDIN = """Name: Omar Haddad
Senior Backend Engineer at Zenda Payments, Dubai, UAE. 6 years.
Skills: Go, Python, Kafka, PostgreSQL
UAE resident visa. AED 32,000 per month. Arabic and English.
LinkedIn: linkedin.com/in/omahaddad"""

OMAR_REFERRAL = """Name: Omar Haddad
Senior backend engineer in Dubai. Six years in payments. Go and Python.
Already has a UAE visa. Expects AED 33,000 per month."""


def test_role_creation_parses_jd_and_adds_role_derived_requirements(db_role):
    kinds = set(db_role.requirements.values_list("kind", flat=True))
    assert {"SKILL", "YEARS", "LOCATION", "AUTHORIZATION", "SALARY"} <= kinds
    assert db_role.salary_min == 28000
    assert (db_role.salary_max, db_role.currency) == (38000, "AED")


def test_duplicate_arriving_without_identifier_merges_by_name(db):
    candidate, created, merged = ingest.upsert_candidate(OMAR_LINKEDIN, source="LinkedIn")
    assert created and not merged

    again, created2, merged2 = ingest.upsert_candidate(OMAR_REFERRAL, source="Referral")
    assert not created2 and merged2
    assert Candidate.objects.count() == 1
    assert again.id == candidate.id
    assert len(again.profile_variants) == 2
    assert set(again.sources) == {"LinkedIn", "Referral"}
    # The merge fills gaps without destroying richer data.
    assert again.years_experience == 6
    assert again.salary_expectation == 32000


def test_conflicting_strong_identifiers_do_not_merge(db):
    ingest.upsert_candidate(OMAR_LINKEDIN, source="LinkedIn")
    other = OMAR_REFERRAL.replace(
        "Already has a UAE visa.", "LinkedIn: linkedin.com/in/omar-haddad-2"
    )
    _, created, merged = ingest.upsert_candidate(other, source="LinkedIn")
    assert created and not merged
    assert Candidate.objects.count() == 2


def test_candidates_are_scored_against_every_open_role(db_role):
    ingest.ingest_profiles(OMAR_LINKEDIN, source="LinkedIn")
    match = Match.objects.get(role=db_role)
    assert 0 <= match.score <= 100
    assert match.breakdown["items"]
    assert match.verdict in {"STRONG", "PROMISING", "STRETCH", "WEAK"}


def test_rescoring_is_idempotent(db_role):
    ingest.ingest_profiles(OMAR_LINKEDIN, source="LinkedIn")
    first = Match.objects.get(role=db_role)
    ingest.score_role(db_role)
    ingest.score_role(db_role)
    assert Match.objects.filter(role=db_role).count() == 1
    assert Match.objects.get(role=db_role).score == first.score


def test_stage_transitions_are_validated(db_role):
    ingest.ingest_profiles(OMAR_LINKEDIN, source="LinkedIn")
    match = Match.objects.get(role=db_role)
    ingest.set_stage(match, MatchStage.SHORTLISTED)
    match.refresh_from_db()
    assert match.stage == MatchStage.SHORTLISTED

    with pytest.raises(ValueError):
        ingest.set_stage(match, "NOT_A_STAGE")


def test_profile_split_respects_the_delimiter(db):
    blob = OMAR_LINKEDIN + "\n---\n" + """Name: Priya Nair
Data Engineer in Bengaluru, India. 7 years.
Needs visa sponsorship. USD 6,500 per month."""
    results = ingest.ingest_profiles(blob, source="Batch")
    assert len(results) == 2
    assert Candidate.objects.count() == 2
