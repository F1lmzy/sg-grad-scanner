from __future__ import annotations

import re
import time
import urllib.parse

from ..eligibility import DOMAIN, NON_FULL_TIME, NON_TARGET, SENIOR, SG_RE, evaluate
from ..http import HttpClient
from ..leads import Lead
from ..models import Job, clean_text

BASE = "https://freehire.me/api/v1/jobs/search"

# freehire provider names that map onto an adapter we already have.  Aggregator
# providers (whatjobs-sg, mycareersfuture, jobstreet, ...) are deliberately
# absent: they are not employer ATS boards.
SUPPORTED_SOURCES = {
    "greenhouse", "lever", "workable", "smartrecruiters", "workday",
    "successfactors", "phenom", "eightfold", "oracle", "icims", "ashby",
    "breezy", "jobvite", "personio", "recruitee", "teamtailor", "bamboohr",
    "jazzhr", "workatsea", "bytedance", "oraclecloud",
}
PRIORITY_SOURCES = [
    "workday", "oracle", "greenhouse", "smartrecruiters", "successfactors",
    "eightfold", "ashby", "lever", "workable", "breezy", "phenom", "icims",
    "jobvite", "personio", "recruitee", "teamtailor", "bamboohr", "jazzhr",
    "workatsea", "bytedance",
]
SOURCE_ALIASES = {
    "sf": "successfactors",
    "oraclecloud": "oracle",
    "sr": "smartrecruiters",
    "br": "breezy",
    "applytojob": "jazzhr",
    "bd": "bytedance",
    "tiktok": "bytedance",
    "feishujobs": "bytedance",
}


def _provider(value: str) -> str:
    text = clean_text(value).lower()
    return SOURCE_ALIASES.get(text, text)


def _is_sg(item: dict) -> bool:
    countries = item.get("countries") or []
    if isinstance(countries, list) and any(str(c).upper() == "SG" for c in countries):
        return True
    return bool(SG_RE.search(str(item.get("location") or "")))


def _lead_worthy(item: dict) -> tuple[bool, str]:
    title = clean_text(item.get("title"))
    location = clean_text(item.get("location")) or "Singapore"
    description = clean_text(item.get("description"))
    if not title or not _is_sg(item):
        return False, "not_singapore"
    if NON_TARGET.search(title):
        return False, "non_target_title"
    if NON_FULL_TIME.search(title):
        return False, "non_full_time"
    if SENIOR.search(title) and not any(
        word in title.lower() for word in ("junior", "graduate", "entry", "trainee", "associate")
    ):
        return False, "senior"
    if not DOMAIN.search(title):
        return False, "non_target_domain"
    job = Job(
        source="freehire",
        board="",
        external_id="",
        company=clean_text(item.get("company")),
        title=title,
        location=location,
        url=clean_text(item.get("url")),
        description=description,
    )
    verdict = evaluate(job)
    if verdict.reason in {
        "non_target_title", "non_full_time", "senior", "non_target_domain",
        "not_singapore", "experience_floor",
    }:
        return False, verdict.reason
    return True, verdict.confidence or verdict.reason


def search_source(
    client: HttpClient,
    source: str,
    *,
    posted_within_days: int = 1,
    limit: int = 100,
    max_pages: int = 2,
) -> tuple[list[dict], str]:
    items: list[dict] = []
    for page in range(max_pages):
        params = {
            "countries": "SG",
            "source": source,
            "posted_within_days": max(1, int(posted_within_days)),
            "sort": "posted_at",
            "order": "desc",
            "limit": min(100, max(1, limit)),
            "offset": page * min(100, max(1, limit)),
        }
        url = BASE + "?" + urllib.parse.urlencode(params)
        data, error = client.get_json(
            url,
            headers={"User-Agent": "jobscan/1.0 (personal job search)"},
        )
        if error:
            return items, f"freehire {source}: {error}"
        batch = data.get("data") if isinstance(data, dict) else None
        if not isinstance(batch, list):
            return items, f"freehire {source}: response is missing data"
        items.extend(item for item in batch if isinstance(item, dict))
        total = (data.get("meta") or {}).get("total") if isinstance(data, dict) else None
        if not batch or (isinstance(total, int) and len(items) >= total):
            break
    return items, ""


def fetch_leads(
    client: HttpClient,
    *,
    posted_within_days: int = 1,
    max_sources: int = 11,
    max_leads: int = 200,
    max_pages: int = 1,
    delay: float = 0.4,
) -> tuple[list[Lead], list[str], dict[str, int]]:
    """Query freehire's keyless API for recent Singapore ATS postings.

    Returns ``(leads, errors, source_counts)``.  The caller validates and
    registers the boards; this function only emits employer-URL leads.
    """
    ordered = [source for source in PRIORITY_SOURCES if source in SUPPORTED_SOURCES]
    ordered.extend(sorted(SUPPORTED_SOURCES - set(ordered)))
    sources = ordered[:max(1, max_sources)]
    leads: list[Lead] = []
    errors: list[str] = []
    counts: dict[str, int] = {}
    seen: set[str] = set()
    for index, source in enumerate(sources):
        items, error = search_source(
            client, source, posted_within_days=posted_within_days,
            limit=100, max_pages=max_pages,
        )
        if error:
            errors.append(error)
        counts[source] = len(items)
        for item in items:
            if len(leads) >= max_leads:
                break
            ok, confidence = _lead_worthy(item)
            if not ok:
                continue
            url = clean_text(item.get("url"))
            company = clean_text(item.get("company"))
            title = clean_text(item.get("title"))
            marker = f"{company.casefold()}|{title.casefold()}|{url}"
            if marker in seen:
                continue
            seen.add(marker)
            leads.append(Lead(
                channel="freehire",
                company=company,
                title=title,
                location=clean_text(item.get("location")) or "Singapore",
                url=url,
                posted_at=clean_text(item.get("posted_at")),
                ats_source=_provider(source),
                confidence=confidence,
                raw=item,
            ))
        if index + 1 < len(sources):
            time.sleep(max(0.0, delay))
    return leads, errors, counts


def _company_key(name: str) -> str:
    text = clean_text(name).casefold()
    for suffix in (
        "private limited", "pte limited", "pte ltd", "limited", "ltd", "llc",
        "inc", "incorporated", "singapore", "group", "holdings",
    ):
        text = re.sub(rf"\b{re.escape(suffix)}\b", " ", text)
    return re.sub(r"[^a-z0-9]+", "", text)


def _same_company(left: str, right: str) -> bool:
    a, b = _company_key(left), _company_key(right)
    if not a or not b:
        return False
    if a == b:
        return True
    shorter, longer = sorted((a, b), key=len)
    return len(shorter) >= 3 and longer.startswith(shorter)


def find_company_candidate(company: str, client: HttpClient) -> object | None:
    """Best-effort: find an ATS candidate for a company name via freehire."""
    if not clean_text(company):
        return None
    from ..discovery import extract_candidate

    params = {
        "q": clean_text(company),
        "q_fields": "company",
        "countries": "SG",
        "limit": 10,
        "sort": "posted_at",
        "order": "desc",
    }
    url = BASE + "?" + urllib.parse.urlencode(params)
    data, error = client.get_json(
        url, headers={"User-Agent": "jobscan/1.0 (personal job search)"}
    )
    if error or not isinstance(data, dict):
        return None
    for item in data.get("data") or []:
        if not isinstance(item, dict):
            continue
        if not _same_company(company, clean_text(item.get("company"))):
            continue
        candidate = extract_candidate(
            clean_text(item.get("url")), source_hint=clean_text(item.get("source"))
        )
        if candidate is not None:
            return candidate
    return None
