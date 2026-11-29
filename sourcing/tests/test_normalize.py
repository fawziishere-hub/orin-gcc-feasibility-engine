from decimal import Decimal

from sourcing.services import normalize


def test_ambiguous_skills_are_case_sensitive():
    assert "Go" in normalize.skills_in("We write Go and Python.")
    assert "Go" in normalize.skills_in("Experience with golang.")
    # Ordinary English must not become a skill.
    assert "Go" not in normalize.skills_in("We go to market quickly.")
    assert "React" not in normalize.skills_in("Users react to the new design.")


def test_skill_synonyms_map_to_canonical_labels():
    assert normalize.skills_in("k8s, postgres, TS, golang") == [
        "Kubernetes", "PostgreSQL", "TypeScript", "Go",
    ]


def test_skills_are_ordered_by_first_mention():
    found = normalize.skills_in("Python then Kafka then Go")
    assert found == ["Python", "Kafka", "Go"]


def test_explicit_skill_tokens_include_punctuation():
    assert normalize.skill_from_token("Node.js") == "Node.js"
    assert normalize.skill_from_token("CI/CD") == "CI/CD"
    assert normalize.skill_from_token("Design Systems") == "Design Systems"
    assert normalize.skill_from_token("banana") is None


def test_languages_and_domains():
    assert normalize.languages_in("Speaks Arabic and English") == ["Arabic", "English"]
    assert "Fintech" in normalize.domains_in("payments infrastructure")


def test_location_prefers_city_and_fills_country():
    assert normalize.parse_location("Based in Dubai Marina, UAE") == ("Dubai", "UAE")
    assert normalize.parse_location("Riyadh") == ("Riyadh", "Saudi Arabia")
    assert normalize.parse_location("somewhere unlisted") == (None, None)


def test_currency_conversion_is_deterministic():
    assert round(normalize.monthly_usd(Decimal("3672.5"), "AED"), 2) == 1000.0
    assert normalize.monthly_usd(Decimal("1000"), "ZZZ") is None


def test_seniority_picks_highest_first_word():
    assert normalize.parse_seniority("Staff Data Engineer") == "STAFF"
    assert normalize.parse_seniority("Senior Product Designer") == "SENIOR"
    assert normalize.parse_seniority("Engineer") is None
