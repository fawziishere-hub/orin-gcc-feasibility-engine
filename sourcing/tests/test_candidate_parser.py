from decimal import Decimal

from sourcing.services.candidate_parser import parse_candidate


def test_reads_the_standard_profile_shape():
    parsed = parse_candidate(
        """Name: Omar Haddad
Senior Backend Engineer at Zenda Payments. Based in Dubai Marina, UAE. 6 years of experience.
Skills: Go, Python, Kafka, PostgreSQL
UAE resident visa, transferable. Current package AED 32,000 per month.
Arabic and English. LinkedIn: linkedin.com/in/omahaddad"""
    )
    assert parsed.full_name == "Omar Haddad"
    assert parsed.current_title == "Senior Backend Engineer"
    assert parsed.current_company == "Zenda Payments"
    assert (parsed.city, parsed.country) == ("Dubai", "UAE")
    assert parsed.years_experience == Decimal("6")
    assert parsed.salary_expectation == Decimal("32000")
    assert parsed.salary_currency == "AED"
    assert parsed.work_authorization == "LOCAL_RIGHT"
    assert parsed.open_to_relocation is False
    assert parsed.languages == ["Arabic", "English"]
    assert parsed.identity_key == "li:omahaddad"
    assert parsed.confidence >= 70


def test_sponsorship_and_relocation_signals():
    parsed = parse_candidate(
        """Name: Priya Nair
Staff Data Engineer in Bengaluru, India. 7 years of experience.
Needs visa sponsorship and is open to relocating to the Gulf.
Expectation USD 6,500 per month. priya.nair@example.com"""
    )
    assert parsed.work_authorization == "NEEDS_SPONSORSHIP"
    assert parsed.open_to_relocation is True
    assert parsed.identity_key.startswith("em:")
    assert parsed.current_company == ""


def test_national_and_notice_period():
    parsed = parse_candidate(
        """Name: Sara Al-Mutairi
Frontend Engineer in Riyadh, Saudi Arabia. 3 years.
Saudi national, needs no sponsorship, available in 30 days."""
    )
    assert parsed.work_authorization == "NATIONAL"
    assert parsed.notice_period_days == 30


def test_annual_salary_is_normalised_to_monthly():
    parsed = parse_candidate("Name: Annual Person\nBackend Engineer in Dubai. USD 120,000 per year.")
    assert parsed.salary_expectation == Decimal("10000.00")
    assert parsed.salary_currency == "USD"


def test_thin_profile_still_produces_a_candidate():
    parsed = parse_candidate("Some text with no obvious structure at all")
    assert parsed.full_name == "Unnamed candidate"
    assert parsed.work_authorization == "UNKNOWN"
    assert parsed.identity_key.startswith("raw:")
