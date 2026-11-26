from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
    data, error = client.get_json(url)
    if error:
        return fail(spec, f"ashby {slug}: {error}")
    rows = data.get("jobs") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return fail(spec, f"ashby {slug}: response is missing a jobs list")
    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        jobs.append(Job(
            source="ashby",
            board=slug,
            external_id=str(row.get("id") or row.get("jobUrl") or ""),
            company=spec.company,
            title=clean_text(row.get("title")),
            location=clean_text(row.get("location")),
            url=row.get("jobUrl") or "",
            description=strip_html(row.get("descriptionPlain") or row.get("descriptionHtml") or ""),
            posted_at=str(row.get("publishedAt") or "")[:10],
            employment_type=clean_text(row.get("employmentType")),
            remote=bool(row.get("isRemote")),
            raw=row,
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
