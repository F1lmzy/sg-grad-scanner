from __future__ import annotations

import urllib.parse

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import join_location, strip_html
from .base import detail_candidates, fail, result

BASE = "https://api.smartrecruiters.com/v1/companies"


def _sections(posting: dict) -> str:
    sections = ((posting.get("jobAd") or {}).get("sections") or {})
    parts = []
    if isinstance(sections, dict):
        for value in sections.values():
            if isinstance(value, dict):
                parts.append(strip_html(value.get("text") or ""))
            elif isinstance(value, str):
                parts.append(strip_html(value))
    return "\n\n".join(p for p in parts if p)


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    country = str(spec.param("country", "sg") or "")
    max_pages = int(spec.param("max_pages", 40))
    rows: list[dict] = []
    total: int | None = None
    offset = 0
    pages = 0
    exhausted = False
    while pages < max_pages:
        query = f"?limit=100&offset={offset}"
        if country:
            query += f"&country={urllib.parse.quote(country)}"
        data, error = client.get_json(f"{BASE}/{slug}/postings{query}")
        if error:
            return fail(spec, f"smartrecruiters {slug}: {error}")
        if not isinstance(data, dict) or not isinstance(data.get("content"), list):
            return fail(spec, f"smartrecruiters {slug}: response is missing content")
        batch = data["content"]
        rows.extend(batch)
        pages += 1
        if total is None and isinstance(data.get("totalFound"), int):
            total = data["totalFound"]
        if not batch:
            exhausted = True
            break
        offset += len(batch)
        if total is not None and offset >= total:
            exhausted = True
            break
    if not exhausted and pages >= max_pages:
        exhausted = False

    jobs: list[Job] = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        loc = row.get("location") or {}
        location = join_location(loc.get("city"), loc.get("region"), loc.get("country"))
        employment = ""
        for key in ("typeOfEmployment", "employmentType"):
            value = row.get(key)
            if isinstance(value, dict):
                employment = value.get("label") or value.get("id") or ""
            elif value:
                employment = str(value)
            if employment:
                break
        jobs.append(Job(
            source="smartrecruiters",
            board=slug,
            external_id=str(row["id"]),
            company=spec.company,
            title=clean_text(row.get("name")),
            location=clean_text(location),
            url=f"https://jobs.smartrecruiters.com/{slug}/{row['id']}",
            posted_at=str(row.get("releasedDate") or "")[:10],
            employment_type=clean_text(employment),
            raw=row,
        ))

    notes: list[str] = []
    for job in detail_candidates(spec, jobs, known):
        data, error = client.get_json(f"{BASE}/{slug}/postings/{job.external_id}")
        if error or not isinstance(data, dict):
            notes.append(f"detail {job.external_id}: {error or 'no payload'}")
            continue
        loc = data.get("location") or {}
        if isinstance(loc, dict):
            location = join_location(loc.get("city"), loc.get("region"), loc.get("country"))
            if location:
                job.location = location
        job.description = _sections(data)
        job.url = data.get("postingUrl") or job.url
        employment = data.get("typeOfEmployment")
        if isinstance(employment, dict) and employment.get("label"):
            job.employment_type = clean_text(employment["label"])
        job.raw = {**job.raw, "detail": data}

    return result(spec, jobs, total=total, pages=pages,
                  exhausted=exhausted, notes=notes)
