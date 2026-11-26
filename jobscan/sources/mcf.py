from __future__ import annotations

import time

from ..eligibility import evaluate
from ..http import HttpClient
from ..leads import Lead
from ..models import Job, clean_text

BASE = "https://api.mycareersfuture.gov.sg/v2/search"
HEADERS = {
    "Content-Type": "application/json",
    "Origin": "https://www.mycareersfuture.gov.sg",
    "Referer": "https://www.mycareersfuture.gov.sg/",
    "User-Agent": "Mozilla/5.0 (jobscan/1.0; personal job search)",
}

QUERIES = [
    "software engineer", "graduate software engineer", "junior software engineer",
    "data engineer", "data analyst", "data scientist", "machine learning engineer",
    "graduate engineer", "junior electrical engineer", "robotics engineer",
    "embedded engineer", "firmware engineer", "devops engineer", "cloud engineer",
    "security engineer", "qa engineer", "analyst programmer", "technology analyst",
    "management associate", "graduate analyst", "quantitative analyst",
]

_ENTRY_LEVELS = {"Fresh/entry level", "Junior Executive", "Non-executive"}
_SENIOR_LEVELS = {"Senior Management", "Middle Management", "Manager"}


def _positions(item: dict) -> set[str]:
    out = set()
    for entry in item.get("positionLevels") or []:
        if isinstance(entry, dict) and entry.get("position"):
            out.add(str(entry["position"]))
    return out


def _full_time(item: dict) -> bool:
    types = item.get("employmentTypes") or []
    if not types:
        return True
    for entry in types:
        if isinstance(entry, dict) and "full time" in str(entry.get("employmentType") or "").lower():
            return True
    return False


def search(client: HttpClient, query: str, page: int = 0, limit: int = 100) -> tuple[list[dict], str]:
    data, error = client.post_json(
        f"{BASE}?limit={limit}&page={page}",
        {"search": query, "sortBy": []},
        headers=HEADERS,
    )
    if error:
        return [], f"mcf {query!r}: {error}"
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        return [], f"mcf {query!r}: response is missing results"
    return [item for item in data["results"] if isinstance(item, dict)], ""


def fetch_leads(
    client: HttpClient,
    *,
    max_queries: int = 12,
    max_leads: int = 200,
    delay: float = 0.5,
) -> tuple[list[Lead], list[str], dict[str, int]]:
    """Use MCF as a lead engine only; never expose its apply URLs."""
    leads: list[Lead] = []
    errors: list[str] = []
    counts: dict[str, int] = {}
    seen: set[str] = set()
    for index, query in enumerate(QUERIES[:max(1, max_queries)]):
        items, error = search(client, query)
        if error:
            errors.append(error)
        counts[query] = len(items)
        for item in items:
            if len(leads) >= max_leads:
                break
            uid = str(item.get("uuid") or "")
            if not uid or uid in seen:
                continue
            seen.add(uid)
            title = clean_text(item.get("title"))
            company = clean_text((item.get("postedCompany") or {}).get("name") or "")
            if not title or not company:
                continue
            levels = _positions(item)
            if levels & _SENIOR_LEVELS:
                continue
            if not _full_time(item):
                continue
            job = Job(
                source="mcf", board="", external_id=uid, company=company,
                title=title, location="Singapore", url="",
                description=clean_text(item.get("description")),
            )
            verdict = evaluate(job)
            if verdict.reason in {
                "non_target_title", "non_full_time", "senior",
                "non_target_domain", "not_singapore", "experience_floor",
            }:
                continue
            entry_level = bool(levels & _ENTRY_LEVELS)
            if not (verdict.eligible or verdict.entry_band or entry_level):
                continue
            confidence = verdict.confidence or ("mcf_entry_level" if entry_level else "unconfirmed")
            posted = clean_text(
                (item.get("metadata") or {}).get("newPostingDate")
                or (item.get("metadata") or {}).get("originalPostingDate")
            )
            leads.append(Lead(
                channel="mcf",
                company=company,
                title=title,
                location="Singapore",
                url="",  # lead-only: never surface an MCF apply link
                posted_at=posted,
                confidence=confidence,
                raw=item,
            ))
        if index + 1 < len(QUERIES[:max_queries]):
            time.sleep(max(0.0, delay))
    return leads, errors, counts
