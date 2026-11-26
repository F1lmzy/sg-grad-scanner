from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://{slug}.bamboohr.com/careers/list"
    data, error = client.get_json(url)
    if error:
        return fail(spec, f"bamboohr {slug}: {error}")
    rows = data.get("result") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return fail(spec, f"bamboohr {slug}: response is missing a result list")
    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        location = row.get("location") or {}
        loc = location.get("city") if isinstance(location, dict) else ""
        jid = str(row.get("id") or "")
        jobs.append(Job(
            source="bamboohr",
            board=slug,
            external_id=jid,
            company=spec.company,
            title=clean_text(row.get("jobOpeningName")),
            location=clean_text(loc),
            url=f"https://{slug}.bamboohr.com/careers/{jid}",
            description=strip_html(row.get("description") or ""),
            posted_at=str(row.get("datePosted") or "")[:10],
            employment_type=clean_text(row.get("employmentStatusLabel")),
            raw=row,
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
