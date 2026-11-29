"""Role-centric sourcing domain.

A Role is the centre of the product. The JD is parsed into weighted
Requirements; every Candidate is scored against every requirement, and the
result of that comparison is stored as a Match with a full evidence trail.
"""
from __future__ import annotations

from django.db import models


class RoleStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    PAUSED = "PAUSED", "Paused"
    CLOSED = "CLOSED", "Closed"


class WorkModel(models.TextChoices):
    ONSITE = "ONSITE", "On-site"
    HYBRID = "HYBRID", "Hybrid"
    REMOTE = "REMOTE", "Remote"


class Seniority(models.TextChoices):
    JUNIOR = "JUNIOR", "Junior"
    MID = "MID", "Mid"
    SENIOR = "SENIOR", "Senior"
    STAFF = "STAFF", "Staff"
    LEAD = "LEAD", "Lead"
    PRINCIPAL = "PRINCIPAL", "Principal"
    HEAD = "HEAD", "Head"
    DIRECTOR = "DIRECTOR", "Director"


class RequirementKind(models.TextChoices):
    SKILL = "SKILL", "Skill"
    YEARS = "YEARS", "Years of experience"
    LOCATION = "LOCATION", "Location"
    LANGUAGE = "LANGUAGE", "Language"
    DOMAIN = "DOMAIN", "Domain"
    EDUCATION = "EDUCATION", "Education"
    AUTHORIZATION = "AUTHORIZATION", "Work authorisation"
    SALARY = "SALARY", "Salary fit"
    OTHER = "OTHER", "Other"


class WorkAuthorization(models.TextChoices):
    LOCAL_RIGHT = "LOCAL_RIGHT", "Local work authorisation"
    NEEDS_SPONSORSHIP = "NEEDS_SPONSORSHIP", "Needs sponsorship"
    NATIONAL = "NATIONAL", "National"
    UNKNOWN = "UNKNOWN", "Unknown"


class MatchStage(models.TextChoices):
    RANKED = "RANKED", "Ranked"
    SHORTLISTED = "SHORTLISTED", "Shortlisted"
    DISMISSED = "DISMISSED", "Dismissed"


class MatchVerdict(models.TextChoices):
    STRONG = "STRONG", "Strong match"
    PROMISING = "PROMISING", "Promising"
    STRETCH = "STRETCH", "Stretch"
    WEAK = "WEAK", "Weak"


class Role(models.Model):
    title = models.CharField(max_length=140)
    client = models.CharField(max_length=120, blank=True)
    city = models.CharField(max_length=64, blank=True)
    country = models.CharField(max_length=64, blank=True)
    work_model = models.CharField(
        max_length=8, choices=WorkModel.choices, default=WorkModel.HYBRID
    )
    seniority = models.CharField(
        max_length=10, choices=Seniority.choices, default=Seniority.SENIOR
    )
    employment_type = models.CharField(max_length=32, default="Full-time")

    currency = models.CharField(max_length=3, default="AED")
    salary_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salary_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)

    jd_raw = models.TextField()
    summary = models.TextField(blank=True)
    status = models.CharField(
        max_length=8, choices=RoleStatus.choices, default=RoleStatus.OPEN
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.title} ({self.city or '—'})"

    @property
    def location_label(self) -> str:
        parts = [p for p in (self.city, self.country) if p]
        return ", ".join(parts) if parts else "Location not set"

    @property
    def salary_label(self) -> str:
        if self.salary_min is None and self.salary_max is None:
            return "Band not set"
        lo = f"{self.salary_min:,.0f}" if self.salary_min is not None else "—"
        hi = f"{self.salary_max:,.0f}" if self.salary_max is not None else "—"
        return f"{self.currency} {lo}–{hi} / month"


class Requirement(models.Model):
    """One auditable hiring criterion, owned by the recruiter, not the LLM."""

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="requirements")
    kind = models.CharField(max_length=16, choices=RequirementKind.choices)
    label = models.CharField(max_length=80)
    detail = models.CharField(max_length=140, blank=True)
    weight = models.PositiveSmallIntegerField(default=3)  # 1 (low) .. 5 (critical)
    is_must_have = models.BooleanField(default=False)
    evidence = models.TextField(blank=True, help_text="The JD line this came from.")
    origin = models.CharField(max_length=12, default="JD")
    order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]
        unique_together = [("role", "kind", "label")]

    def __str__(self) -> str:
        marker = "must" if self.is_must_have else "nice"
        return f"{self.label} ({marker}, w{self.weight})"


class Candidate(models.Model):
    full_name = models.CharField(max_length=120)
    headline = models.CharField(max_length=200, blank=True)
    current_title = models.CharField(max_length=120, blank=True)
    current_company = models.CharField(max_length=120, blank=True)
    city = models.CharField(max_length=64, blank=True)
    country = models.CharField(max_length=64, blank=True)

    years_experience = models.DecimalField(
        max_digits=4, decimal_places=1, null=True, blank=True
    )
    seniority = models.CharField(max_length=10, blank=True)
    skills = models.JSONField(default=list, blank=True)
    languages = models.JSONField(default=list, blank=True)
    domains = models.JSONField(default=list, blank=True)

    salary_expectation = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True
    )
    salary_currency = models.CharField(max_length=3, blank=True)
    work_authorization = models.CharField(
        max_length=20, choices=WorkAuthorization.choices,
        default=WorkAuthorization.UNKNOWN,
    )
    open_to_relocation = models.BooleanField(default=False)
    notice_period_days = models.PositiveSmallIntegerField(null=True, blank=True)

    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    linkedin_url = models.URLField(blank=True)

    raw_profile = models.TextField()
    profile_variants = models.JSONField(default=list, blank=True)
    parsed = models.JSONField(default=dict, blank=True)
    identity_key = models.CharField(max_length=160, unique=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["full_name"]

    def __str__(self) -> str:
        return self.full_name

    @property
    def location_label(self) -> str:
        parts = [p for p in (self.city, self.country) if p]
        return ", ".join(parts) if parts else "Location unknown"

    @property
    def salary_label(self) -> str:
        if self.salary_expectation is None:
            return "Not stated"
        currency = self.salary_currency or "USD"
        return f"{currency} {self.salary_expectation:,.0f} / month"

    @property
    def years_label(self) -> str:
        if self.years_experience is None:
            return "—"
        value = float(self.years_experience)
        return f"{value:g} yr" + ("" if value == 1 else "s")

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"

    @property
    def avatar_tone(self) -> int:
        return (self.id or 0) % 5

    @property
    def sources(self) -> list[str]:
        return [v.get("source", "Manual") for v in (self.profile_variants or [])]


class Match(models.Model):
    """Score + full evidence trail for one candidate against one role."""

    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name="matches")
    candidate = models.ForeignKey(
        Candidate, on_delete=models.CASCADE, related_name="matches"
    )
    score = models.PositiveSmallIntegerField(default=0)
    verdict = models.CharField(
        max_length=12, choices=MatchVerdict.choices, default=MatchVerdict.WEAK
    )
    stage = models.CharField(
        max_length=12, choices=MatchStage.choices, default=MatchStage.RANKED
    )
    breakdown = models.JSONField(default=dict, blank=True)
    scored_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-score", "-id"]
        unique_together = [("role", "candidate")]
        indexes = [models.Index(fields=["role", "-score"])]

    def __str__(self) -> str:
        return f"{self.candidate} · {self.role} · {self.score}"

    @property
    def blockers(self) -> list[str]:
        return (self.breakdown or {}).get("blockers", [])

    @property
    def met(self) -> list[dict]:
        return [i for i in (self.breakdown or {}).get("items", []) if i["status"] == "MET"]

    @property
    def gaps(self) -> list[dict]:
        return [
            i for i in (self.breakdown or {}).get("items", [])
            if i["status"] in ("MISS", "UNKNOWN")
        ]

    @property
    def counts(self) -> dict:
        return (self.breakdown or {}).get("counts", {})
