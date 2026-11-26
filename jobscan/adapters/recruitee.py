from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://{slug}.recruitee.com/api/offers/"
    data, error = client.get_json(url)
    if error:
        return fail(spec, f"recruitee {slug}: {error}")
    rows = data.get("offers") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return fail(spec, f"recruitee {slug}: response is missing an offers list")
    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        jobs.append(Job(
            source="recruitee",
            board=slug,
            external_id=str(row.get("id") or row.get("careers_url") or ""),
            company=spec.company,
            title=clean_text(row.get("title")),
            location=clean_text(row.get("location")),
            url=row.get("careers_url") or row.get("url") or "",
            description=strip_html(row.get("description") or ""),
            posted_at=str(row.get("created_at") or "")[:10],
            employment_type=clean_text(row.get("employment_type_code")),
            remote=bool(row.get("remote")),
            raw=row,
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
