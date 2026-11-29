from types import SimpleNamespace

from sourcing.services import scoring

from .conftest import make_candidate, make_requirement, make_role


def requirements():
    return [
        make_requirement(kind="SKILL", label="Go", weight=4, is_must_have=True),
        make_requirement(kind="YEARS", label="Experience", detail="5+ years",
                         weight=5, is_must_have=True),
        make_requirement(kind="LOCATION", label="Dubai, UAE", weight=4, is_must_have=True),
        make_requirement(kind="LANGUAGE", label="English", weight=3),
        make_requirement(kind="AUTHORIZATION", label="Right to work", weight=3),
        make_requirement(kind="SALARY", label="Salary", weight=3),
    ]


def test_perfect_match_scores_100():
    result = scoring.score_candidate(make_role(), make_candidate(), requirements())
    assert result["score"] == 100
    assert result["verdict"] == "STRONG"
    assert result["breakdown"]["blockers"] == []
    assert result["breakdown"]["counts"]["MET"] == 6


def test_missed_must_have_caps_the_score_and_marks_a_blocker():
    candidate = make_candidate(skills=[], raw_profile="An engineer with no relevant background")
    result = scoring.score_candidate(make_role(), candidate, requirements())
    assert result["breakdown"]["blockers"] == ["Go"]
    assert result["score"] <= scoring.MUST_HAVE_CAP
    assert result["verdict"] == "STRETCH"


def test_unknown_earns_partial_credit_but_is_not_a_blocker():
    candidate = make_candidate(years_experience=None)
    result = scoring.score_candidate(make_role(), candidate, requirements())
    item = next(i for i in result["breakdown"]["items"] if i["kind"] == "YEARS")
    assert item["status"] == "UNKNOWN"
    assert item["points"] == item["possible"] * 0.25
    assert result["breakdown"]["blockers"] == []
    assert result["score"] < 100


def test_salary_band_comparison_handles_currency():
    role = make_role(currency="AED", salary_min=28000, salary_max=38000)
    inside = make_candidate(salary_expectation=32000, salary_currency="AED")
    above = make_candidate(salary_expectation=42000, salary_currency="AED")
    far = make_candidate(salary_expectation=60000, salary_currency="AED")

    def status(candidate):
        result = scoring.score_candidate(
            role, candidate,
            [make_requirement(kind="SALARY", label="Salary", weight=3)],
        )
        return result["breakdown"]["items"][0]["status"]

    assert status(inside) == "MET"
    assert status(above) == "PARTIAL"
    assert status(far) == "MISS"


def test_remote_role_ignores_location():
    role = make_role(work_model="REMOTE")
    candidate = make_candidate(city="London", country="United Kingdom")
    result = scoring.score_candidate(
        role, candidate,
        [make_requirement(kind="LOCATION", label="Anywhere", weight=4, is_must_have=True)],
    )
    assert result["breakdown"]["items"][0]["status"] == "MET"


def test_ranking_is_deterministic():
    high = SimpleNamespace(
        score=90,
        breakdown={"blockers": []},
        candidate=SimpleNamespace(years_experience=5, full_name="A"),
    )
    low = SimpleNamespace(
        score=70,
        breakdown={"blockers": []},
        candidate=SimpleNamespace(years_experience=9, full_name="B"),
    )
    blocked = SimpleNamespace(
        score=70,
        breakdown={"blockers": ["Python"]},
        candidate=SimpleNamespace(years_experience=9, full_name="C"),
    )
    assert sorted([low, high, blocked], key=scoring.sort_key) == [high, low, blocked]


def test_ordered_items_puts_must_haves_and_gaps_first():
    items = [
        {"label": "Nice met", "is_must_have": False, "status": "MET"},
        {"label": "Must miss", "is_must_have": True, "status": "MISS"},
        {"label": "Must met", "is_must_have": True, "status": "MET"},
    ]
    ordered = [i["label"] for i in scoring.ordered_items(items)]
    assert ordered == ["Must miss", "Must met", "Nice met"]
