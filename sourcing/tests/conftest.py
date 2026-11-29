from types import SimpleNamespace

import pytest

from sourcing.services import ingest


def make_role(**overrides):
    defaults = dict(
        work_model="HYBRID",
        country="UAE",
        city="Dubai",
        currency="AED",
        salary_min=28000,
        salary_max=38000,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def make_candidate(**overrides):
    defaults = dict(
        skills=["Go", "Python"],
        raw_profile="Go and Python engineer",
        languages=["English"],
        domains=["Fintech"],
        years_experience=6,
        city="Dubai",
        country="UAE",
        salary_expectation=32000,
        salary_currency="AED",
        work_authorization="LOCAL_RIGHT",
        open_to_relocation=False,
    )
    defaults.update(overrides)
    candidate = SimpleNamespace(**defaults)
    candidate.location_label = ", ".join(
        p for p in (candidate.city, candidate.country) if p
    ) or "Location unknown"
    return candidate


def make_requirement(**overrides):
    defaults = dict(
        id=None, kind="SKILL", label="Go", detail="", weight=3,
        is_must_have=False,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


@pytest.fixture
def role():
    return make_role()


@pytest.fixture
def candidate():
    return make_candidate()


@pytest.fixture
def jd():
    return """Senior Backend Engineer — Payments
We are a Dubai fintech building payments infrastructure.

Requirements
- 6+ years of backend engineering experience
- Strong Go and Python; PostgreSQL and Kafka
- English required, Arabic a plus

Nice to have
- Terraform

Location: Dubai, UAE. Hybrid.
Salary: AED 28,000 - 38,000 per month.
"""


@pytest.fixture
def db_role(db, jd):
    role, _ = ingest.create_role_from_jd(
        title="Senior Backend Engineer",
        client="Nova Pay",
        city="Dubai",
        country="UAE",
        currency="AED",
        jd_raw=jd,
    )
    return role
