"""Seed a realistic demo: three roles and a talent pool, parsed for real.

Nothing here writes a score directly — every requirement is extracted by the
JD parser and every score is computed by the scoring engine from raw text.
Re-running with --force rebuilds the demo from scratch.
"""
from __future__ import annotations

from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from sourcing.models import Candidate, Role
from sourcing.services import ingest

ROLES = [
    {
        "title": "Senior Backend Engineer",
        "client": "Nova Pay",
        "city": "Dubai",
        "country": "UAE",
        "work_model": "HYBRID",
        "seniority": "SENIOR",
        "currency": "AED",
        "salary_min": Decimal("28000"),
        "salary_max": Decimal("38000"),
        "jd_raw": """Senior Backend Engineer — Payments
Nova Pay is a Dubai-based fintech building embedded payments infrastructure for the GCC.

About the role
You will design and scale our ledger and payment rails, and own services from RFC to production.

Requirements
- 6+ years of backend engineering experience
- Strong Go and Python; PostgreSQL and Kafka in production
- Hands-on AWS and Kubernetes
- Experience in fintech or payments
- English required, Arabic a plus

Nice to have
- Terraform
- Experience with event-driven architecture

Location: Dubai, UAE. Hybrid.
Salary: AED 28,000 - 38,000 per month.
""",
    },
    {
        "title": "Staff Data Engineer",
        "client": "Meridian Data",
        "city": "Riyadh",
        "country": "Saudi Arabia",
        "work_model": "ONSITE",
        "seniority": "STAFF",
        "currency": "SAR",
        "salary_min": Decimal("35000"),
        "salary_max": Decimal("45000"),
        "jd_raw": """Staff Data Engineer — Health Data Platform
Meridian Data builds the analytics layer for hospitals across the Gulf.

About the role
You will own the batch and streaming pipelines that feed clinical dashboards used by 40+ hospitals.

Requirements
- 8+ years of data engineering experience
- Expert-level Spark and Python
- Production experience with Kafka, Airflow and dbt
- Strong data modeling and SQL; Snowflake or BigQuery
- Experience with healthcare or other regulated data
- English required, Arabic preferred

Nice to have
- Databricks
- Machine learning pipelines
- Team leadership and mentoring

Location: Riyadh, Saudi Arabia. On-site.
Salary: SAR 35,000 - 45,000 per month.
""",
    },
    {
        "title": "Senior Product Designer",
        "client": "Halo Studio",
        "city": "Dubai",
        "country": "UAE",
        "work_model": "HYBRID",
        "seniority": "SENIOR",
        "currency": "AED",
        "salary_min": Decimal("22000"),
        "salary_max": Decimal("30000"),
        "jd_raw": """Senior Product Designer — B2B SaaS
Halo Studio designs operations software for logistics companies.

About the role
You will own the end-to-end design of our dispatch product, from research to shipped interface.

Requirements
- 5+ years of product design experience
- Strong Figma and design systems
- User research, prototyping and usability testing
- Accessibility (WCAG) as a default, not an afterthought
- Experience in B2B SaaS or logistics
- English required; Arabic a plus

Nice to have
- HTML and CSS literacy
- Product strategy experience

Location: Dubai, UAE. Hybrid.
Salary: AED 22,000 - 30,000 per month.
""",
    },
]

# (source, profile text). Two people appear twice on purpose — the second
# paste must merge into the first rather than create a duplicate.
PROFILES: list[tuple[str, str]] = [
    (
        "LinkedIn",
        """Name: Omar Haddad
Senior Backend Engineer at Zenda Payments. Based in Dubai Marina, UAE. 6 years of experience building payment systems in Go and Python.
Skills: Go, Python, Kafka, PostgreSQL, AWS, Kubernetes, Microservices, Terraform
UAE resident visa, transferable with immediate join. Current package AED 32,000 per month.
Speaks Arabic and English. LinkedIn: linkedin.com/in/omahaddad""",
    ),
    (
        "Talent pool CSV",
        """Name: Priya Nair
Staff Data Engineer at DataForge Analytics, based in Bengaluru, India. 7 years of experience.
Skills: Spark, dbt, Kafka, Airflow, Snowflake, Python, SQL, Data Modeling
Built healthcare analytics pipelines for hospital groups. Needs visa sponsorship and is open to relocating to the Gulf. Expectation USD 6,500 per month. English and Hindi. priya.nair@example.com""",
    ),
    (
        "LinkedIn",
        """Name: Yusuf Demir
Platform/DevOps Lead at Bosphorus Cloud, Istanbul, Turkey. 9 years of experience.
Skills: Kubernetes, Terraform, AWS, Docker, Go, CI/CD, Linux
Led a six-person SRE team. Open to relocate and needs a work permit. Expectation USD 8,500 per month. Turkish and English.""",
    ),
    (
        "Inbound",
        """Name: Sara Al-Mutairi
Frontend Engineer at Tamweel, Riyadh, Saudi Arabia. 3 years of experience.
Skills: React, TypeScript, HTML, CSS, Tailwind
Saudi national, needs no sponsorship, available in 30 days. Expectation SAR 18,000 per month. Arabic and English.""",
    ),
    (
        "Referral",
        """Name: Layla Mansour
QA Automation Engineer at NileSoft, Cairo, Egypt. 4 years of experience with Playwright, Cypress, JavaScript and CI/CD.
Open to relocate to the Gulf and will need sponsorship. Expectation EGP 65,000 per month. Arabic and English.""",
    ),
    (
        "LinkedIn",
        """Name: Daniel Okafor
Principal Platform Architect at Northwind Systems, London, United Kingdom. 12 years across fintech and logistics.
Skills: AWS, Kubernetes, Terraform, Go, Docker, Microservices
Remote-first; open to relocating to the UAE. Expectation USD 14,000 per month. English.""",
    ),
    (
        "LinkedIn",
        """Name: Amina Benali
Senior Frontend Engineer at Lumière, Paris, France. 5 years of experience.
Skills: React, TypeScript, Design Systems, Accessibility, HTML, CSS
Seeking a role in the Gulf and requires a work permit. Expectation USD 9,500 per month. French, Arabic and English.""",
    ),
    (
        "Talent pool CSV",
        """Name: Rohan Mehta
Backend Engineer at Kite Labs, Mumbai, India. 4 years of experience.
Skills: Node.js, PostgreSQL, AWS, Docker, REST
Open to relocation and needs visa sponsorship. Expectation INR 350,000 per month. English and Hindi.""",
    ),
    (
        "LinkedIn",
        """Name: Fatima Al-Zahrani
Senior Product Designer at Sadeem, Riyadh, Saudi Arabia. 6 years of experience.
Skills: Figma, Design Systems, User Research, Prototyping, Usability Testing, Accessibility
Saudi national, open to relocating to Dubai. Expectation SAR 24,000 per month. Arabic and English.""",
    ),
    (
        "Inbound",
        """Name: Marcus Lindqvist
Product Designer at Fable, Berlin, Germany. 8 years of experience.
Skills: Figma, Prototyping, User Research, Design Systems, Accessibility
B2B SaaS background. Remote-first and open to relocation. Expectation EUR 7,000 per month. English and German.""",
    ),
    (
        "Referral",
        """Name: Nadia Haddad
Product Designer at Rihla, Dubai, UAE. 4 years of experience.
Skills: Figma, Prototyping, User Research, HTML, CSS
Needs visa sponsorship. Expectation AED 20,000 per month. Arabic and English.""",
    ),
    (
        "LinkedIn",
        """Name: Karim Fadel
Data Engineer at Orbits, Dubai, UAE. 6 years of experience.
Skills: Spark, dbt, Airflow, Python, SQL, Kafka
Builds warehouse pipelines for retail clients. UAE residency visa. Expectation AED 30,000 per month. Arabic and English.""",
    ),
    (
        "LinkedIn",
        """Name: Meera Krishnan
Senior Data Engineer at Helix Health, Dubai, UAE. 8 years of experience.
Skills: Spark, Kafka, Snowflake, dbt, Airflow, Python, Data Modeling, SQL
Healthcare analytics background; open to relocation within the Gulf. UAE residency visa, transferable. Expectation AED 38,000 per month. English, Hindi and Malayalam.""",
    ),
    (
        "Talent pool CSV",
        """Name: Tomas Novak
Backend Engineer at Skala, Prague, Czechia. 5 years of experience.
Skills: Go, Kafka, PostgreSQL, Docker, AWS, Microservices
Remote-first and open to relocation. Expectation EUR 6,000 per month. English.""",
    ),
    (
        "Inbound",
        """Name: Hassan Raza
Senior Backend Engineer at Fatora, Dubai, UAE. 7 years of experience building payments and reconciliation systems for a fintech.
Skills: Go, Python, Kafka, PostgreSQL, AWS, Kubernetes, Microservices, Terraform
Needs visa sponsorship. Expectation AED 34,000 per month. English and Urdu.""",
    ),
    (
        "Referral",
        """Name: Omar Haddad
Referred by our Dubai team. Senior backend engineer, six years in payments. Works in Go and Python with Kafka, Postgres and Kubernetes on AWS. Based in Dubai and already has a UAE visa. Expects AED 33,000 per month. Arabic and English.""",
    ),
    (
        "Talent pool CSV",
        """Name: Priya Nair
Data engineer in Bengaluru with seven years across Spark, dbt, Kafka and Snowflake. Open to relocation; requires a work visa. USD 6,500 monthly. English and Hindi.""",
    ),
]


class Command(BaseCommand):
    help = "Create the demo roles and talent pool, parsed and scored by the real pipeline."

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true",
                            help="Delete existing roles and candidates first.")

    @transaction.atomic
    def handle(self, *args, **options):
        if Role.objects.exists() or Candidate.objects.exists():
            if not options["force"]:
                self.stdout.write(self.style.WARNING(
                    "Demo data already present. Re-run with --force to rebuild."
                ))
                return
            Candidate.objects.all().delete()
            Role.objects.all().delete()
            self.stdout.write("Cleared existing data.")

        for spec in ROLES:
            role, parsed = ingest.create_role_from_jd(**spec)
            self.stdout.write(
                f"  role: {role.title:<26} {role.requirements.count():>2} requirements "
                f"· salary {role.salary_min}–{role.salary_max} {role.currency}"
            )
            if not parsed.requirements:
                self.stdout.write(self.style.WARNING("    (no JD requirements detected)"))

        # Keep source labels: ingest one profile at a time so each keeps its source.
        created = merged = 0
        for source, text in PROFILES:
            results = ingest.ingest_profiles(text, source=source)
            created += sum(1 for r in results if r["created"])
            merged += sum(1 for r in results if r["merged"])

        self.stdout.write("")
        self.stdout.write(
            f"  pool: {Candidate.objects.count()} people from {len(PROFILES)} pastes "
            f"({created} added, {merged} merged as duplicates)"
        )

        self.stdout.write("")
        for role in Role.objects.all().order_by("title"):
            top = sorted(role.matches.select_related("candidate"), key=lambda m: -m.score)[:4]
            self.stdout.write(f"{role.title}")
            for match in top:
                blockers = match.breakdown.get("blockers") or []
                suffix = f"  blocked: {', '.join(blockers)}" if blockers else ""
                self.stdout.write(
                    f"    {match.score:>3}  {match.verdict:<9} {match.candidate.full_name}{suffix}"
                )
            self.stdout.write("")

        self.stdout.write(self.style.SUCCESS("Demo ready. Run: python manage.py runserver"))
