"""Canonical vocabularies and text normalisation for Orin.

Everything here is deterministic: the same text always yields the same
structured fields. If the optional LLM extractor runs, its output is passed
through these same maps before anything is written to the database.

Ambiguous English words (go, react, spark, excel, ...) are matched
case-sensitively via the inline ``(?-i:...)`` group; everything else is
case-insensitive.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation

# --- Skills ---------------------------------------------------------------
# canonical display label -> regex aliases
SKILL_ALIASES: dict[str, tuple[str, ...]] = {
    "Go": (r"\bgolang\b", r"(?-i:\bGo\b)"),
    "Python": (r"\bpython\b",),
    "Java": (r"(?-i:\bJava\b)",),
    "JavaScript": (r"\bjavascript\b", r"(?-i:\bJS\b)"),
    "TypeScript": (r"\btypescript\b", r"(?-i:\bTS\b)"),
    "Node.js": (r"\bnode\.?js\b", r"(?-i:\bNode\b)"),
    "React": (r"(?-i:\bReact\b)", r"\breactjs\b", r"\breact\.js\b"),
    "React Native": (r"\breact native\b",),
    "Next.js": (r"\bnext\.?js\b",),
    "Vue": (r"\bvue(?:\.?js)?\b",),
    "Angular": (r"\bangular\b",),
    "Svelte": (r"\bsvelte\b",),
    "Swift": (r"(?-i:\bSwift\b)",),
    "Kotlin": (r"\bkotlin\b",),
    "Scala": (r"(?-i:\bScala\b)",),
    "Rust": (r"(?-i:\bRust\b)",),
    "C++": (r"C\+\+",),
    "C#": (r"C#",),
    ".NET": (r"\.net\b",),
    "Django": (r"\bdjango\b",),
    "Flask": (r"(?-i:\bFlask\b)",),
    "FastAPI": (r"\bfastapi\b",),
    "Spring": (r"(?-i:\bSpring\b)",),
    "GraphQL": (r"\bgraphql\b",),
    "REST": (r"(?-i:\bREST(?:ful)?\b)",),
    "gRPC": (r"\bgrpc\b",),
    "Microservices": (r"\bmicroservices?\b",),
    "Event-Driven Architecture": (r"\bevent[- ]driven\b",),
    "PostgreSQL": (r"\bpostgres(?:ql)?\b",),
    "MySQL": (r"\bmysql\b",),
    "MongoDB": (r"\bmongo(?:db)?\b",),
    "Redis": (r"(?-i:\bRedis\b)",),
    "Elasticsearch": (r"\belastic(?:search)?\b",),
    "Kafka": (r"\bkafka\b",),
    "RabbitMQ": (r"\brabbitmq\b",),
    "Kubernetes": (r"\bkubernetes\b", r"\bk8s\b"),
    "Docker": (r"\bdocker\b",),
    "Terraform": (r"\bterraform\b",),
    "AWS": (r"(?-i:\bAWS\b)", r"\bamazon web services\b"),
    "GCP": (r"(?-i:\bGCP\b)", r"\bgoogle cloud\b"),
    "Azure": (r"(?-i:\bAzure\b)",),
    "CI/CD": (r"\bci[/ ]?cd\b",),
    "Git": (r"(?-i:\bGit\b)",),
    "Linux": (r"(?-i:\bLinux\b)",),
    "SQL": (r"(?-i:\bSQL\b)",),
    "NoSQL": (r"\bnosql\b",),
    "Spark": (r"(?-i:\bSpark\b)", r"\bapache spark\b"),
    "Airflow": (r"\bairflow\b",),
    "dbt": (r"\bdbt\b",),
    "Snowflake": (r"(?-i:\bSnowflake\b)",),
    "BigQuery": (r"\bbigquery\b",),
    "Databricks": (r"\bdatabricks\b",),
    "Redshift": (r"\bredshift\b",),
    "ETL": (r"(?-i:\bETL\b)",),
    "Data Modeling": (r"\bdata models?\b", r"\bdata modelling\b", r"\bdata modeling\b"),
    "Data Warehousing": (r"\bdata warehouse\b", r"\bdata warehousing\b"),
    "Machine Learning": (r"\bmachine learning\b", r"(?-i:\bML\b)"),
    "LLMs": (r"\bllms?\b", r"\blarge language models?\b"),
    "NLP": (r"(?-i:\bNLP\b)",),
    "MLOps": (r"\bmlops\b",),
    "Playwright": (r"\bplaywright\b",),
    "Cypress": (r"\bcypress\b",),
    "Selenium": (r"\bselenium\b",),
    "Jest": (r"(?-i:\bJest\b)",),
    "pytest": (r"\bpytest\b",),
    "Figma": (r"\bfigma\b",),
    "Sketch": (r"(?-i:\bSketch\b)",),
    "Adobe XD": (r"\badobe xd\b",),
    "Design Systems": (r"\bdesign systems?\b",),
    "Prototyping": (r"\bprototyp(?:e|es|ing)\b",),
    "User Research": (r"\buser research\b",),
    "Usability Testing": (r"\busability test(?:ing|s)?\b",),
    "Accessibility": (r"\baccessibility\b", r"\ba11y\b"),
    "HTML": (r"\bhtml5?\b",),
    "CSS": (r"\bcss3?\b",),
    "Tailwind": (r"\btailwind(?:css)?\b",),
    "Webpack": (r"\bwebpack\b",),
    "Vite": (r"(?-i:\bVite\b)",),
    "Salesforce": (r"\bsalesforce\b",),
    "HubSpot": (r"\bhubspot\b",),
    "SAP": (r"(?-i:\bSAP\b)",),
    "Workday": (r"\bworkday\b",),
    "Tableau": (r"\btableau\b",),
    "Power BI": (r"\bpower ?bi\b",),
    "Excel": (r"(?-i:\bExcel\b)",),
    "Jira": (r"\bjira\b",),
    "Agile": (r"\bagile\b",),
    "Scrum": (r"\bscrum\b",),
    "Product Strategy": (r"\bproduct strategy\b",),
    "Roadmapping": (r"\broadmaps?\b", r"\broadmapping\b"),
    "Stakeholder Management": (r"\bstakeholder management\b",),
    "A/B Testing": (r"\ba/b tests?\b", r"\bexperimentation\b"),
    "Analytics": (r"(?-i:\bAnalytics\b)",),
    "Payroll": (r"\bpayroll\b",),
    "HRIS": (r"(?-i:\bHRIS\b)",),
    "Recruiting": (r"\brecruit(?:ing|ment)\b",),
    "ATS": (r"(?-i:\bATS\b)",),
    "Employer Branding": (r"\bemployer brand(?:ing)?\b",),
}

# --- Languages ------------------------------------------------------------
LANGUAGE_ALIASES: dict[str, tuple[str, ...]] = {
    "Arabic": (r"\barabic\b", r"\barab\b"),
    "English": (r"\benglish\b",),
    "Hindi": (r"\bhindi\b",),
    "Urdu": (r"\burdu\b",),
    "French": (r"\bfrench\b", r"\bfran[cç]ais\b"),
    "Tagalog": (r"\btagalog\b", r"\bfilipino\b"),
    "Malayalam": (r"\bmalayalam\b",),
    "Tamil": (r"\btamil\b",),
    "Bengali": (r"\bbengali\b",),
    "Russian": (r"\brussian\b",),
    "German": (r"\bgerman\b", r"\bdeutsch\b"),
    "Spanish": (r"\bspanish\b",),
    "Mandarin": (r"\bmandarin\b", r"\bchinese\b"),
    "Turkish": (r"\bturkish\b",),
    "Persian": (r"\bpersian\b", r"\bfarsi\b"),
    "Punjabi": (r"\bpunjabi\b",),
    "Nepali": (r"\bnepali\b",),
    "Swahili": (r"\bswahili\b",),
}

# --- Geography ------------------------------------------------------------
CITY_TO_COUNTRY: dict[str, str] = {
    "dubai": "UAE", "abu dhabi": "UAE", "sharjah": "UAE", "ajman": "UAE",
    "riyadh": "Saudi Arabia", "jeddah": "Saudi Arabia", "dammam": "Saudi Arabia",
    "neom": "Saudi Arabia", "doha": "Qatar", "cairo": "Egypt", "alexandria": "Egypt",
    "bengaluru": "India", "bangalore": "India", "mumbai": "India", "pune": "India",
    "delhi": "India", "new delhi": "India", "hyderabad": "India", "chennai": "India",
    "karachi": "Pakistan", "lahore": "Pakistan", "islamabad": "Pakistan",
    "istanbul": "Turkey", "ankara": "Turkey", "london": "United Kingdom",
    "manchester": "United Kingdom", "paris": "France", "berlin": "Germany",
    "munich": "Germany", "amsterdam": "Netherlands", "madrid": "Spain",
    "barcelona": "Spain", "lisbon": "Portugal", "prague": "Czechia",
    "warsaw": "Poland", "budapest": "Hungary", "manila": "Philippines",
    "singapore": "Singapore", "kuala lumpur": "Malaysia", "jakarta": "Indonesia",
    "amman": "Jordan", "beirut": "Lebanon", "tunis": "Tunisia",
    "casablanca": "Morocco", "nairobi": "Kenya", "lagos": "Nigeria",
    "johannesburg": "South Africa", "cape town": "South Africa",
    "new york": "United States", "san francisco": "United States",
    "austin": "United States", "seattle": "United States", "toronto": "Canada",
    "vancouver": "Canada", "sydney": "Australia", "melbourne": "Australia",
    "tokyo": "Japan", "seoul": "South Korea", "colombo": "Sri Lanka",
    "dhaka": "Bangladesh", "tehran": "Iran", "athens": "Greece", "rome": "Italy",
    "milan": "Italy", "zurich": "Switzerland", "stockholm": "Sweden",
    "copenhagen": "Denmark", "oslo": "Norway", "helsinki": "Finland",
    "dublin": "Ireland", "brussels": "Belgium", "vienna": "Austria",
}

COUNTRY_ALIASES: dict[str, str] = {
    "uae": "UAE", "u.a.e.": "UAE", "united arab emirates": "UAE", "emirates": "UAE",
    "ksa": "Saudi Arabia", "saudi": "Saudi Arabia", "saudi arabia": "Saudi Arabia",
    "qatar": "Qatar", "egypt": "Egypt", "india": "India", "pakistan": "Pakistan",
    "turkey": "Turkey", "türkiye": "Turkey", "uk": "United Kingdom",
    "united kingdom": "United Kingdom", "england": "United Kingdom",
    "france": "France", "germany": "Germany", "netherlands": "Netherlands",
    "spain": "Spain", "portugal": "Portugal", "czechia": "Czechia",
    "czech republic": "Czechia", "poland": "Poland", "hungary": "Hungary",
    "philippines": "Philippines", "singapore": "Singapore", "malaysia": "Malaysia",
    "indonesia": "Indonesia", "jordan": "Jordan", "lebanon": "Lebanon",
    "tunisia": "Tunisia", "morocco": "Morocco", "kenya": "Kenya", "nigeria": "Nigeria",
    "south africa": "South Africa", "usa": "United States", "us": "United States",
    "united states": "United States", "canada": "Canada", "australia": "Australia",
    "japan": "Japan", "south korea": "South Korea", "korea": "South Korea",
    "sri lanka": "Sri Lanka", "bangladesh": "Bangladesh", "iran": "Iran",
    "greece": "Greece", "italy": "Italy", "switzerland": "Switzerland",
    "sweden": "Sweden", "denmark": "Denmark", "norway": "Norway",
    "finland": "Finland", "ireland": "Ireland", "belgium": "Belgium",
    "austria": "Austria",
}

GCC_COUNTRIES = {"UAE", "Saudi Arabia", "Qatar", "Kuwait", "Bahrain", "Oman"}

# --- Domains --------------------------------------------------------------
DOMAIN_ALIASES: dict[str, tuple[str, ...]] = {
    "Fintech": (r"\bfintech\b", r"\bpayments?\b", r"\bbanking\b",
                r"\bfinancial services\b", r"\bremittance\b", r"\bneobank\b"),
    "E-commerce": (r"\be-?commerce\b", r"\bmarketplace\b", r"\bretail\b"),
    "Logistics": (r"\blogistics\b", r"\bsupply chain\b", r"\blast mile\b",
                  r"\bfreight\b", r"\bshipping\b"),
    "Healthcare": (r"\bhealthcare\b", r"\bhealth ?tech\b", r"\bclinical\b",
                   r"\bmedical\b"),
    "SaaS": (r"\bsaas\b", r"\bb2b software\b", r"\bsubscription\b"),
    "Government": (r"\bgovernment\b", r"\bpublic sector\b", r"\bgovtech\b"),
    "Telecom": (r"\btelecom\b", r"\btelco\b"),
    "Crypto": (r"\bcrypto\b", r"\bweb3\b", r"\bblockchain\b", r"\bdefi\b"),
    "AI": (r"\bai/ml\b", r"\bartificial intelligence\b", r"\bml platform\b"),
    "Edtech": (r"\bedtech\b", r"\beducation technology\b"),
    "Travel": (r"\btravel\b", r"\bhospitality\b", r"\bairlines?\b"),
    "Energy": (r"\benergy\b", r"\boil (?:&|and) gas\b", r"\brenewables?\b"),
}

# --- Money ----------------------------------------------------------------
# Illustrative monthly rates for matching only (units of currency per 1 USD).
CURRENCY_PER_USD: dict[str, float] = {
    "USD": 1.0, "AED": 3.6725, "SAR": 3.75, "QAR": 3.64, "KWD": 0.31,
    "BHD": 0.376, "OMR": 0.385, "EGP": 48.5, "INR": 83.5, "PKR": 278.0,
    "GBP": 0.79, "EUR": 0.92, "TRY": 34.0, "PHP": 58.0, "BDT": 118.0,
    "LKR": 295.0, "JPY": 150.0, "CAD": 1.37, "AUD": 1.52, "SGD": 1.34,
    "MYR": 4.5, "IDR": 15800.0, "ZAR": 18.2, "KES": 129.0, "NGN": 1600.0,
    "MAD": 10.0, "TND": 3.1, "JOD": 0.71, "LBP": 89500.0, "IRR": 42000.0,
}

CURRENCY_SYMBOLS = {"$": "USD", "£": "GBP", "€": "EUR", "د.إ": "AED", "﷼": "SAR"}

SENIORITY_RANK = {
    "INTERN": 0, "JUNIOR": 1, "MID": 2, "SENIOR": 3, "STAFF": 4,
    "LEAD": 4, "PRINCIPAL": 5, "HEAD": 6, "DIRECTOR": 7,
}

# --- Compiled matchers ----------------------------------------------------
_skill_patterns = {
    canonical: re.compile("|".join(aliases), re.IGNORECASE)
    for canonical, aliases in SKILL_ALIASES.items()
}
_language_patterns = {
    canonical: re.compile("|".join(aliases), re.IGNORECASE)
    for canonical, aliases in LANGUAGE_ALIASES.items()
}
_domain_patterns = {
    canonical: re.compile("|".join(aliases), re.IGNORECASE)
    for canonical, aliases in DOMAIN_ALIASES.items()
}

# Explicit-token lookup for "Skills: Go, Kafka, Postgres" style lists.
_TOKEN_CLEAN = re.compile(r"[^a-z0-9+#]")
_PLAIN_ALIAS = re.compile(r"[a-z0-9+#.]+")


def _token_key(token: str) -> str:
    return _TOKEN_CLEAN.sub("", token.lower().replace(".", ""))


SKILL_TOKENS: dict[str, str] = {}
for _canonical in SKILL_ALIASES:
    SKILL_TOKENS.setdefault(_token_key(_canonical), _canonical)
for _canonical, _aliases in SKILL_ALIASES.items():
    for _alias in _aliases:
        if _PLAIN_ALIAS.fullmatch(_alias):
            SKILL_TOKENS.setdefault(_token_key(_alias), _canonical)


def skills_in(text: str) -> list[str]:
    """Canonical skills mentioned in free text, ordered by first mention."""
    if not text:
        return []
    hits: list[tuple[int, str]] = []
    for canonical, pattern in _skill_patterns.items():
        match = pattern.search(text)
        if match:
            hits.append((match.start(), canonical))
    hits.sort()
    return [canonical for _, canonical in hits]


def skill_from_token(token: str) -> str | None:
    return SKILL_TOKENS.get(_token_key(token))


def languages_in(text: str) -> list[str]:
    if not text:
        return []
    hits: list[tuple[int, str]] = []
    for canonical, pattern in _language_patterns.items():
        match = pattern.search(text)
        if match:
            hits.append((match.start(), canonical))
    hits.sort()
    return [canonical for _, canonical in hits]


def domains_in(text: str) -> list[str]:
    if not text:
        return []
    return [c for c, p in _domain_patterns.items() if p.search(text)]


def skill_pattern(canonical: str) -> re.Pattern[str] | None:
    return _skill_patterns.get(canonical)


def parse_seniority(text: str) -> str | None:
    """Highest seniority word found, e.g. 'Staff Data Engineer' -> STAFF."""
    if not text:
        return None
    found: list[tuple[int, str]] = []
    for label, pattern in (
        ("JUNIOR", r"\bjunior\b|\bgraduate\b|\bintern\b"),
        ("MID", r"\bmid[- ]level\b"),
        ("SENIOR", r"\bsenior\b|\bsr\.?\b"),
        ("STAFF", r"\bstaff\b"),
        ("LEAD", r"\blead\b|\bleader\b"),
        ("PRINCIPAL", r"\bprincipal\b"),
        ("HEAD", r"\bhead of\b"),
        ("DIRECTOR", r"\bdirector\b"),
    ):
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            found.append((match.start(), label))
    if not found:
        return None
    found.sort()
    return found[0][1]


def parse_location(text: str) -> tuple[str | None, str | None]:
    """Best-effort (city, country). City names win; country names fill gaps."""
    if not text:
        return None, None
    lowered = text.lower()
    city = None
    earliest = len(lowered) + 1
    for name in CITY_TO_COUNTRY:
        match = re.search(rf"\b{re.escape(name)}\b", lowered)
        if match and match.start() < earliest:
            city, earliest = name, match.start()
    country = CITY_TO_COUNTRY.get(city) if city else None
    if country is None:
        for alias, canonical in COUNTRY_ALIASES.items():
            if re.search(rf"\b{re.escape(alias)}\b", lowered):
                country = canonical
                break
    return (city.title() if city else None), country


def country_from_text(text: str) -> str | None:
    return parse_location(text)[1]


def monthly_usd(amount: float | Decimal | None, currency: str) -> float | None:
    if amount is None:
        return None
    rate = CURRENCY_PER_USD.get((currency or "USD").upper())
    if not rate:
        return None
    return float(amount) / rate


def slug(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def clean_amount(raw: str) -> Decimal | None:
    try:
        return Decimal(raw.replace(",", "").strip())
    except (InvalidOperation, AttributeError):
        return None
