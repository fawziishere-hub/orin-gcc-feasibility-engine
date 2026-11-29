from sourcing.services.jd_parser import parse_jd


def test_full_jd_is_parsed_into_weighted_requirements(jd):
    parsed = parse_jd(jd)
    assert parsed.summary.startswith("We are a Dubai fintech")
    assert parsed.seniority == "SENIOR"
    assert (parsed.salary_min, parsed.salary_max) == (28000, 38000)
    assert parsed.currency == "AED"

    by_label = {r["label"]: r for r in parsed.requirements}
    assert by_label["Go"]["is_must_have"] is True
    assert by_label["Go"]["weight"] == 4
    assert by_label["Terraform"]["is_must_have"] is False
    assert by_label["Arabic"]["is_must_have"] is False  # "Arabic a plus"
    assert by_label["English"]["is_must_have"] is True  # "English required"
    assert by_label["Experience"]["detail"] == "6+ years"


def test_alternatives_are_not_must_have_blockers():
    parsed = parse_jd(
        """Data Engineer
Requirements
- 5+ years of experience
- Strong SQL; Snowflake or BigQuery
"""
    )
    by_label = {r["label"]: r for r in parsed.requirements}
    assert by_label["Snowflake"]["is_must_have"] is False
    assert by_label["BigQuery"]["is_must_have"] is False
    assert by_label["SQL"]["is_must_have"] is True


def test_empty_jd_records_a_note_instead_of_crashing():
    parsed = parse_jd("hello")
    assert parsed.requirements == []
    assert parsed.notes
