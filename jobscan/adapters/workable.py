from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import join_location, strip_html
from .base import fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true"
    data, error = client.get_json(url)
    if error:
        return fail(spec, f"workable {slug}: {error}")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return fail(spec, f"workable {slug}: response is missing a jobs list")

    jobs: list[Job] = []
    for row in data["jobs"]:
        if not isinstance(row, dict):
            continue
        location = row.get("location") or {}
        if isinstance(location, dict):
            loc = join_location(location.get("city"), location.get("region"), location.get("country"))
        else:
            loc = clean_text(location)
        jobs.append(Job(
            source="workable",
            board=slug,
            external_id=str(row.get("shortcode") or row.get("id") or ""),
            company=clean_text((row.get("company") or {}).get("name") if isinstance(row.get("company"), dict) else "") or spec.company,
            title=clean_text(row.get("title")),
            location=loc,
            url=row.get("url") or row.get("shortlink") or "",
            description=strip_html(row.get("description") or ""),
            posted_at=str(row.get("published") or row.get("created_at") or "")[:10],
            employment_type=clean_text(row.get("employment_type") or row.get("type")),
            remote=bool(row.get("telecommuting")),
            raw=row,
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
