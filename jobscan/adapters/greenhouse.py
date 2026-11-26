from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import normalize_posted_at, strip_html
from .base import fail, meta_value, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    slug = spec.board
    url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
    data, error = client.get_json(url)
    if error:
        return fail(spec, f"greenhouse {slug}: {error}")
    if not isinstance(data, dict) or not isinstance(data.get("jobs"), list):
        return fail(spec, f"greenhouse {slug}: response is missing a jobs list")

    jobs: list[Job] = []
    for row in data["jobs"]:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        location = (row.get("location") or {}).get("name") or ""
        employment = meta_value(
            row, {"employment type", "employment_type", "type", "commitment"}
        )
        raw_posted = str(row.get("first_published") or row.get("updated_at") or "")
        posted_at, estimated = normalize_posted_at(raw_posted)
        jobs.append(Job(
            source="greenhouse",
            board=slug,
            external_id=str(row["id"]),
            company=spec.company,
            title=clean_text(row.get("title")),
            location=clean_text(location),
            url=row.get("absolute_url") or f"https://boards.greenhouse.io/{slug}/jobs/{row['id']}",
            description=strip_html(row.get("content") or ""),
            posted_at=posted_at,
            posted_at_raw=raw_posted,
            posted_at_estimated=estimated,
            employment_type=employment,
            raw=row,
        ))
    return result(spec, jobs, total=len(jobs), pages=1)
