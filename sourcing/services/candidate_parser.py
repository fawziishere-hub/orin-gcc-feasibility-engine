"""Read a pasted candidate profile into structured fields.

Deterministic extraction with explicit, testable rules. Every field is
optional — a thin profile still produces a candidate, just with more UNKNOWN
evaluations when scored.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal

from . import normalize

NAME_FIELD = re.compile(r"^\s*(?:full\s+)?name\s*[:\-]\s*(.+)$", re.IGNORECASE | re.MULTILINE)
SKILLS_FIELD = re.compile(r"^\s*(?:skills?|tech stack|technologies)\s*[:\-]\s*(.+)$",
                          re.IGNORECASE | re.MULTILINE)
LANGUAGES_FIELD = re.compile(r"^\s*languages?\s*[:\-]\s*(.+)$", re.IGNORECASE | re.MULTILINE)
COMPANY_FIELD = re.compile(r"^\s*(?:current\s+)?company\s*[:\-]\s*(.+)$", re.IGNORECASE | re.MULTILINE)
TITLE_FIELD = re.compile(r"^\s*(?:current\s+)?(?:title|role|position)\s*[:\-]\s*(.+)$",
                         re.IGNORECASE | re.MULTILINE)
LOCATION_FIELD = re.compile(
    r"(?:based in|currently in|located in|location\s*[:\-])\s+([A-Za-zÀ-ÿ.'\- ]{2,40}(?:,\s*[A-Za-zÀ-ÿ.'\- ]{2,30})?)",
    re.IGNORECASE,
)
TITLE_PATTERN = re.compile(
    r"\b(?:(?:Senior|Staff|Principal|Lead|Junior|Mid[- ]level|Head of|Director of)\s+)?"
    r"(?:Backend|Frontend|Full[- ]?Stack|Data|Platform|DevOps|Site Reliability|QA|"
    r"Software|Mobile|Cloud|Security|Machine Learning|Product|UX|UI|Growth|"
    r"Marketing|Sales|Finance|Operations|Design)?\s*"
    r"(?:Engineer|Developer|Architect|Designer|Manager|Analyst|Scientist|Consultant|Specialist)\b",
    re.IGNORECASE,
)
YEARS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:\+|plus)?\s*(?:years?|yrs?)", re.IGNORECASE)
SALARY = re.compile(
    r"(?:(AED|SAR|QAR|KWD|BHD|OMR|EGP|USD|GBP|EUR|INR|PKR|TRY|PHP)|(\$|£|€))\s*"
    r"([\d][\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?:\+\d{1,3}[\s-]?)?(?:\(?\d{2,4}\)?[\s-]?)?\d{3,4}[\s-]?\d{3,4}")
LINKEDIN = re.compile(r"(?:https?://)?(?:www\.)?linkedin\.com/in/([A-Za-z0-9\-_%]+)", re.IGNORECASE)
NOTICE = re.compile(
    r"(?:available in|notice period(?:\s+of)?|notice)\D{0,12}(\d{1,3})\s*days?",
    re.IGNORECASE,
)

NATIONAL = re.compile(
    r"\b(?:uae|emirati|saudi|qatari|kuwaiti|bahraini|omani)\s+national\b|"
    r"\bnational of\b|\bcitizen\b",
    re.IGNORECASE,
)
LOCAL_RIGHT = re.compile(
    r"\bvalid\s+(?:uae|ksa|saudi|qatari)?\s*visa\b|\btransferable\s+(?:visa|permit|sponsorship)\b|"
    r"\bno sponsorship\b|\bdoes(?:n'?t| not)\s+(?:require|need)\s+sponsorship\b|"
    r"\bhas\s+(?:the\s+)?right to work\b|\bresiden(?:t|cy)\s+visa\b|\biqama\b|\bwork authorisation\b",
    re.IGNORECASE,
)
NEEDS_SPONSORSHIP = re.compile(
    r"\bneeds?\s+(?:a\s+)?(?:work\s+)?(?:visa\s+)?sponsorship\b|"
    r"\brequires?\s+(?:a\s+)?(?:work\s+)?(?:visa|permit|sponsorship)\b|"
    r"\bvisa\s+sponsorship\b|\bneeds?\s+a\s+work\s+permit\b|\brequires?\s+relocation support\b",
    re.IGNORECASE,
)
RELOCATION = re.compile(
    r"\bopen to relocat(?:e|ing|ion)\b|\bwilling to relocat(?:e|ing)\b|"
    r"\bopen to moving\b|\bseeking a role in\b|\bwants? to move\b|"
    r"\bopen to relocation\b|\brelocation to the gulf\b",
    re.IGNORECASE,
)

TYPE_WORDS = {"engineer", "developer", "designer", "manager", "architect", "analyst",
              "scientist", "consultant", "specialist", "lead", "director", "head"}


@dataclass
class ParsedCandidate:
    full_name: str = ""
    headline: str = ""
    current_title: str = ""
    current_company: str = ""
    city: str = ""
    country: str = ""
    years_experience: Decimal | None = None
    seniority: str = ""
    skills: list[str] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    domains: list[str] = field(default_factory=list)
    salary_expectation: Decimal | None = None
    salary_currency: str = ""
    work_authorization: str = "UNKNOWN"
    open_to_relocation: bool = False
    notice_period_days: int | None = None
    email: str = ""
    phone: str = ""
    linkedin_url: str = ""
    identity_key: str = ""
    extractor: str = "heuristic"
    confidence: int = 0


def _lines(raw: str) -> list[str]:
    return [line.strip() for line in raw.replace("\r\n", "\n").split("\n") if line.strip()]


def _looks_like_name(line: str) -> bool:
    if not line or len(line) > 60:
        return False
    if re.search(r"\d|@|http|linkedin|\.com", line, re.IGNORECASE):
        return False
    if re.search(r"\b(engineer|designer|manager|architect|based|experience|years|skills|"
                 r"requirements|profile|candidate summary)\b", line, re.IGNORECASE):
        return False
    words = line.split()
    return 2 <= len(words) <= 4 and line[0].isupper()


def _extract_name(raw: str) -> str:
    match = NAME_FIELD.search(raw)
    if match:
        return re.sub(r"\s+", " ", match.group(1)).strip(" .-|")
    for line in _lines(raw)[:5]:
        if _looks_like_name(line):
            return line.strip(" .-|")
    return ""


def _extract_title(raw: str, lines: list[str]) -> tuple[str, str]:
    explicit = TITLE_FIELD.search(raw)
    if explicit:
        title = explicit.group(1).strip(" .-|")
        company = ""
        if " at " in title:
            title, company = (part.strip() for part in title.split(" at ", 1))
        return title, company
    company = ""
    company_match = COMPANY_FIELD.search(raw)
    if company_match:
        company = company_match.group(1).strip(" .-|")
    for line in lines[:6]:
        match = TITLE_PATTERN.search(line)
        if match:
            title = re.sub(r"\s+", " ", match.group(0)).strip()
            if not company:
                at = re.search(r"\bat\s+([A-Z][\w&'-]*(?:\s+[A-Z][\w&'-]*){0,3})", line)
                if at:
                    # Cut at a sentence boundary — "Zenda Payments. Based in…".
                    company = re.split(r"[.,;]", at.group(1).strip())[0].strip()
            return title, company
    return "", company


def _extract_years(raw: str) -> Decimal | None:
    values = []
    for match in YEARS.finditer(raw):
        try:
            value = float(match.group(1))
        except (TypeError, ValueError):
            continue
        if 0 < value <= 45:
            values.append(value)
    if not values:
        return None
    return Decimal(str(max(values)))


def _extract_salary(raw: str) -> tuple[Decimal | None, str]:
    match = SALARY.search(raw)
    if not match:
        return None, ""
    currency = match.group(1) or normalize.CURRENCY_SYMBOLS.get(match.group(2) or "", "")
    amount = normalize.clean_amount(match.group(3))
    if amount is None:
        return None, ""
    tail = raw[match.end():match.end() + 24].lower()
    if re.search(r"per (?:year|annum)|annually|\bp\.?a\.?\b", tail):
        amount = (amount / 12).quantize(Decimal("0.01"))
    return amount, currency.upper()


def _extract_skills(raw: str) -> list[str]:
    found: list[str] = []
    explicit = SKILLS_FIELD.search(raw)
    if explicit:
        for token in re.split(r"[,;|·]", explicit.group(1)):
            canonical = normalize.skill_from_token(token.strip())
            if canonical and canonical not in found:
                found.append(canonical)
    for canonical in normalize.skills_in(raw):
        if canonical not in found:
            found.append(canonical)
    return found


def _extract_languages(raw: str) -> list[str]:
    found: list[str] = []
    explicit = LANGUAGES_FIELD.search(raw)
    if explicit:
        for canonical, _ in normalize.LANGUAGE_ALIASES.items():
            if re.search(rf"\b{re.escape(canonical)}\b", explicit.group(1), re.IGNORECASE):
                found.append(canonical)
    for canonical in normalize.languages_in(raw):
        if canonical not in found:
            found.append(canonical)
    return found


def _extract_authorization(raw: str) -> str:
    if NATIONAL.search(raw):
        return "NATIONAL"
    if LOCAL_RIGHT.search(raw):
        return "LOCAL_RIGHT"
    if NEEDS_SPONSORSHIP.search(raw):
        return "NEEDS_SPONSORSHIP"
    return "UNKNOWN"


def _extract_location(raw: str) -> tuple[str, str]:
    explicit = LOCATION_FIELD.search(raw)
    if explicit:
        city, country = normalize.parse_location(explicit.group(1))
        if city or country:
            return city or "", country or ""
    city, country = normalize.parse_location(raw)
    return city or "", country or ""


def _identity_key(name: str, email: str, linkedin: str, raw: str) -> str:
    linkedin_slug = LINKEDIN.search(linkedin or "")
    if linkedin_slug:
        return f"li:{linkedin_slug.group(1).lower()}"
    if email:
        return f"em:{email.lower()}"
    if name:
        return f"nm:{normalize.slug(name)}"
    digest = hashlib.sha1((raw or "").encode("utf-8")).hexdigest()[:12]
    return f"raw:{digest}"


def parse_candidate(raw: str, source: str = "Manual") -> ParsedCandidate:
    raw = (raw or "").replace("\r\n", "\n")
    lines = _lines(raw)

    name = _extract_name(raw)
    title, company = _extract_title(raw, lines)
    city, country = _extract_location(raw)
    email_match = EMAIL.search(raw)
    linkedin_match = LINKEDIN.search(raw)
    phone_match = PHONE.search(raw)
    notice_match = NOTICE.search(raw)
    salary, currency = _extract_salary(raw)
    years = _extract_years(raw)

    if not title and name:
        # Fall back to a seniority/function phrase in the first lines.
        for line in lines[:4]:
            title_match = TITLE_PATTERN.search(line)
            if title_match:
                title = re.sub(r"\s+", " ", title_match.group(0)).strip()
                break

    headline = " · ".join(part for part in (title, company) if part)
    if not headline:
        headline = next((line for line in lines[:3] if line != name), "")[:200]

    parsed = ParsedCandidate(
        full_name=name or "Unnamed candidate",
        headline=headline[:200],
        current_title=title[:120],
        current_company=company[:120],
        city=city,
        country=country,
        years_experience=years,
        seniority=normalize.parse_seniority(title or raw) or "",
        skills=_extract_skills(raw),
        languages=_extract_languages(raw),
        domains=normalize.domains_in(raw),
        salary_expectation=salary,
        salary_currency=currency,
        work_authorization=_extract_authorization(raw),
        open_to_relocation=bool(RELOCATION.search(raw)),
        notice_period_days=int(notice_match.group(1)) if notice_match else None,
        email=email_match.group(0) if email_match else "",
        phone=phone_match.group(0).strip() if phone_match else "",
        linkedin_url=linkedin_match.group(0) if linkedin_match else "",
    )
    parsed.identity_key = _identity_key(
        "" if parsed.full_name == "Unnamed candidate" else parsed.full_name,
        parsed.email,
        parsed.linkedin_url,
        raw,
    )

    key_fields = [
        bool(name), bool(title), bool(city or country), years is not None,
        bool(parsed.skills), bool(parsed.languages), salary is not None,
        parsed.work_authorization != "UNKNOWN", bool(email_match or linkedin_match),
    ]
    parsed.confidence = round(100 * sum(key_fields) / len(key_fields))
    return parsed


def to_model_fields(parsed: ParsedCandidate) -> dict:
    data = asdict(parsed)
    for key in ("extractor", "confidence", "identity_key"):
        data.pop(key, None)
    return data
