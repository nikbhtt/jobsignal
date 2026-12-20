"""Extract structured fields from one job posting.

Everything here is deterministic. An optional ``llm`` callable can fill in the
seniority when the rules find nothing; it is never asked about anything else.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from typing import Callable, Optional

from .taxonomy import Taxonomy

SENIORITY_ORDER = ["intern", "junior", "mid", "senior", "lead", "principal"]

_TITLE_LEVELS = [
    (r"\bintern(ship)?\b", "intern"),
    (r"\b(principal|distinguished|staff)\b", "principal"),
    (r"\b(lead|head of|manager|architect)\b", "lead"),
    (r"\b(senior|sr\.?)(?!\w)", "senior"),
    (r"\b(junior|jr\.?|associate|graduate|entry[- ]level|trainee)(?!\w)", "junior"),
    (r"\b(iii)\b", "senior"),
    (r"\b(ii)\b", "mid"),
    (r"\b(i)\b", "junior"),
]

_YEARS = re.compile(
    r"(?P<lo>\d{1,2})(?:\s*(?:-|–|to)\s*(?P<hi>\d{1,2}))?\s*\+?\s*(?:years?|yrs?)", re.I)

_NICE_HEADINGS = re.compile(
    r"^\s*(nice to have|good to have|bonus|preferred|plus points?|desirable)\b.*$", re.I | re.M)
_REQ_HEADINGS = re.compile(
    r"^\s*(requirements?|must have|what you('| wi)ll need|qualifications|responsibilities|"
    r"what you'll do|about (you|the role)|you have)\b.*$", re.I | re.M)
_NICE_INLINE = re.compile(r"\b(nice to have|is a plus|a plus|good to have|bonus|preferred)\b", re.I)

# Money: "₹25-35 LPA", "INR 18,00,000 - 24,00,000", "$120k-$150k", "USD 50,000-65,000/yr", "$40/hr"
_MONEY = re.compile(
    r"(?P<cur>₹|rs\.?|inr|\$|usd|us\$)\s*"
    r"(?P<lo>\d[\d,]*(?:\.\d+)?)\s*(?P<lo_unit>k|l|lpa|lakhs?|cr)?"
    r"(?:\s*(?:-|–|to)\s*(?:₹|rs\.?|inr|\$|usd|us\$)?\s*(?P<hi>\d[\d,]*(?:\.\d+)?)\s*(?P<hi_unit>k|l|lpa|lakhs?|cr)?)?"
    r"\s*(?P<per>(?:/|per\s*)\s*(?:hour|hr|year|yr|annum|month|mo)|p\.?a\.?|lpa|lakhs? per annum)?",
    re.I)
_LPA_ONLY = re.compile(r"(?P<lo>\d{1,3}(?:\.\d+)?)\s*(?:-|–|to)\s*(?P<hi>\d{1,3}(?:\.\d+)?)\s*(?:lpa|lakhs? per annum)", re.I)


@dataclass
class Salary:
    currency: str               # INR or USD
    period: str                 # year or hour or month
    low: float
    high: float
    annual_inr_low: float
    annual_inr_high: float
    text: str


@dataclass
class Posting:
    id: str
    title: str
    company: str = ""
    location: str = ""
    text: str = ""


@dataclass
class Extracted:
    id: str
    title: str
    company: str
    skills_required: list[str] = field(default_factory=list)
    skills_nice: list[str] = field(default_factory=list)
    seniority: str = "unknown"
    seniority_source: str = "none"
    years_min: Optional[int] = None
    years_max: Optional[int] = None
    salary: Optional[Salary] = None
    remote: str = "unknown"          # remote, hybrid, onsite, unknown
    remote_regions: list[str] = field(default_factory=list)

    def row(self) -> dict:
        d = asdict(self)
        s = d.pop("salary")
        d["skills_required"] = ";".join(self.skills_required)
        d["skills_nice"] = ";".join(self.skills_nice)
        d["remote_regions"] = ";".join(self.remote_regions)
        for k in ("currency", "period", "low", "high", "annual_inr_low", "annual_inr_high"):
            d["salary_" + k] = (s or {}).get(k, "")
        return d


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def _scale(value: float, unit: Optional[str]) -> float:
    unit = (unit or "").lower()
    if unit == "k":
        return value * 1_000
    if unit in ("l", "lpa", "lakh", "lakhs"):
        return value * 100_000
    if unit == "cr":
        return value * 10_000_000
    return value


def parse_salary(text: str, usd_to_inr: float = 85.0, hours_per_year: int = 2000) -> Optional[Salary]:
    """Find the first salary range in text and normalise it to annual INR."""
    m = _MONEY.search(text)
    if m:
        cur = "USD" if m.group("cur").lower() in ("$", "usd", "us$") else "INR"
        lo = _scale(_num(m.group("lo")), m.group("lo_unit") or m.group("hi_unit"))
        hi = _scale(_num(m.group("hi")), m.group("hi_unit") or m.group("lo_unit")) if m.group("hi") else lo
        per = (m.group("per") or "").lower()
        if cur == "INR" and ("lpa" in per or "lakh" in per) and lo < 1000:
            lo, hi = lo * 100_000, hi * 100_000
        period = "hour" if re.search(r"hour|hr", per) else "month" if re.search(r"month|mo\b", per) else "year"
        if lo == 0 or hi < lo:
            return None
        factor = usd_to_inr if cur == "USD" else 1.0
        mult = hours_per_year if period == "hour" else 12 if period == "month" else 1
        return Salary(cur, period, lo, hi, round(lo * factor * mult), round(hi * factor * mult), m.group(0).strip())
    m = _LPA_ONLY.search(text)
    if m:
        lo, hi = _num(m.group("lo")) * 100_000, _num(m.group("hi")) * 100_000
        if hi >= lo > 0:
            return Salary("INR", "year", lo, hi, round(lo), round(hi), m.group(0).strip())
    return None


def parse_years(text: str) -> tuple[Optional[int], Optional[int]]:
    best = None
    for m in _YEARS.finditer(text):
        lo = int(m.group("lo"))
        hi = int(m.group("hi")) if m.group("hi") else None
        if lo > 30 or (hi is not None and hi < lo):
            continue
        if best is None or lo > best[0]:   # the strictest requirement wins
            best = (lo, hi)
    return best if best else (None, None)


def seniority_from_years(lo: Optional[int]) -> Optional[str]:
    if lo is None:
        return None
    if lo <= 1:
        return "junior"
    if lo <= 3:
        return "mid"
    if lo <= 7:
        return "senior"
    return "lead"


def parse_seniority(title: str, years_min: Optional[int]) -> tuple[str, str]:
    for pat, level in _TITLE_LEVELS:
        if re.search(pat, title, re.I):
            return level, "title"
    lvl = seniority_from_years(years_min)
    if lvl:
        return lvl, "years"
    return "unknown", "none"


_REGIONS = {
    "India": r"\bindia\b|\bIST\b",
    "US": r"\b(us|usa|united states)\b(?!\$)",
    "EU": r"\b(eu|europe|emea)\b",
    "UK": r"\b(uk|united kingdom)\b",
    "Anywhere": r"\b(anywhere|worldwide|global(ly)?)\b",
}


def parse_remote(location: str, text: str) -> tuple[str, list[str]]:
    blob = f"{location}\n{text}"
    low = blob.lower()
    if re.search(r"\bhybrid\b", low):
        mode = "hybrid"
    elif re.search(r"\b(fully remote|remote[- ]first|100% remote|work from home|wfh|remote)\b", low) \
            and not re.search(r"\b(not remote|no remote|on-?site only)\b", low):
        mode = "remote"
    elif re.search(r"\b(on-?site|in[- ]office|office[- ]based|relocat)", low):
        mode = "onsite"
    else:
        mode = "unknown"
    regions: list[str] = []
    if mode == "remote":
        # Regions mentioned within the location field, or near the word "remote" in the text.
        windows = [location] + [blob[max(0, m.start() - 60): m.end() + 60]
                                for m in re.finditer(r"remote", blob, re.I)]
        for name, pat in _REGIONS.items():
            if any(re.search(pat, w, re.I if name != "US" else re.I) for w in windows):
                regions.append(name)
    return mode, regions


def _nice_spans(text: str) -> list[tuple[int, int]]:
    """Character spans that belong to a 'nice to have' section or sentence."""
    spans = []
    heads = sorted([(m.start(), "nice") for m in _NICE_HEADINGS.finditer(text)] +
                   [(m.start(), "req") for m in _REQ_HEADINGS.finditer(text)])
    for i, (pos, kind) in enumerate(heads):
        if kind == "nice":
            end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
            spans.append((pos, end))
    for m in _NICE_INLINE.finditer(text):
        # the sentence or bullet line the phrase sits in
        start = max(text.rfind("\n", 0, m.start()), text.rfind(". ", 0, m.start()))
        end_candidates = [i for i in (text.find("\n", m.end()), text.find(". ", m.end())) if i != -1]
        spans.append((start + 1, min(end_candidates) if end_candidates else len(text)))
    return spans


def extract(p: Posting, taxonomy: Taxonomy, llm: Optional[Callable[[str], str]] = None,
            usd_to_inr: float = 85.0) -> Extracted:
    text = p.text or ""
    found = taxonomy.find(f"{p.title}\n{text}")
    offset = len(p.title) + 1
    nice = _nice_spans(text)
    required, optional = [], []
    for name, positions in found.items():
        body_pos = [x - offset for x in positions if x >= offset]
        in_title = any(x < offset for x in positions)
        all_nice = body_pos and all(any(a <= x < b for a, b in nice) for x in body_pos)
        (optional if all_nice and not in_title else required).append(name)
    years_min, years_max = parse_years(text)
    level, source = parse_seniority(p.title, years_min)
    if level == "unknown" and llm is not None:
        answer = (llm(f"Seniority of this job (one word from {SENIORITY_ORDER}):\n{p.title}\n{text[:2000]}") or "").strip().lower()
        if answer in SENIORITY_ORDER:
            level, source = answer, "llm"
    mode, regions = parse_remote(p.location, text)
    return Extracted(
        id=p.id, title=p.title, company=p.company,
        skills_required=sorted(required, key=str.lower), skills_nice=sorted(optional, key=str.lower),
        seniority=level, seniority_source=source, years_min=years_min, years_max=years_max,
        salary=parse_salary(text, usd_to_inr=usd_to_inr), remote=mode, remote_regions=regions)
