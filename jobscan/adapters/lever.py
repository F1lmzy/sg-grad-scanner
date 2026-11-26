from __future__ import annotations

import time

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    data, error = client.get_json(url)
    if error:
        return fail(spec, f"lever {slug}: {error}")
    if not isinstance(data, list):
        return fail(spec, f"lever {slug}: response is not a list")

    jobs: list[Job] = []
    for row in data:
        if not isinstance(row, dict) or not (row.get("id") or row.get("text")):
            continue
        categories = row.get("categories") or {}
        created = row.get("createdAt")
        posted = ""
        if isinstance(created, (int, float)):
            posted = time.strftime("%Y-%m-%d", time.gmtime(created / 1000))
        jobs.append(Job(
            source="lever",
            board=slug,
            external_id=str(row.get("id") or row.get("text")),
            company=spec.company,
            title=clean_text(row.get("text")),
            location=clean_text(categories.get("location")),
            url=row.get("hostedUrl") or row.get("applyUrl") or "",
            description=strip_html(row.get("descriptionPlain") or row.get("description") or ""),
            posted_at=posted,
            employment_type=clean_text(categories.get("commitment")),
            raw=row,
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
