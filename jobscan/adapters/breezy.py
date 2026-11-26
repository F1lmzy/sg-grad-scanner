from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://{slug}.breezy.hr/json"
    data, error = client.get_json(url)
    if error:
        return fail(spec, f"breezy {slug}: {error}")
    if not isinstance(data, list):
        return fail(spec, f"breezy {slug}: response is not a list")
    jobs = []
    for row in data:
        if not isinstance(row, dict):
            continue
        location = row.get("location") or {}
        loc = location.get("name") if isinstance(location, dict) else location
        jobs.append(Job(
            source="breezy",
            board=slug,
            external_id=str(row.get("id") or row.get("url") or ""),
            company=spec.company,
            title=clean_text(row.get("name") or row.get("title")),
            location=clean_text(loc),
            url=row.get("url") or "",
            description=strip_html(row.get("description") or ""),
            posted_at=str(row.get("published_date") or "")[:10],
            employment_type=clean_text(row.get("type")),
            remote=bool(row.get("remote")),
            raw=row,
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
