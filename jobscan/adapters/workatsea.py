from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import first_nonempty, normalize_posted_at, strip_html
from .base import apply_default_location, fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    base = "https://ats.workatsea.com/ats/api/v1/user/job/list/"
    rows: list[dict] = []
    total: int | None = None
    offset = 0
    pages = 0
    max_pages = int(spec.param("max_pages", 60))
    exhausted = False
    while pages < max_pages:
        data, error = client.get_json(
            f"{base}?limit=100&offset={offset}",
            headers={"Origin": "https://careers.shopee.sg",
                     "Referer": "https://careers.shopee.sg/"},
        )
        if error:
            return fail(spec, f"workatsea: {error}")
        node = data.get("data") if isinstance(data, dict) else None
        if not isinstance(node, dict):
            return fail(spec, "workatsea: response is missing data")
        batch = node.get("job_list") or []
        if total is None and isinstance(node.get("total_count"), int):
            total = node["total_count"]
        rows.extend(batch)
        pages += 1
        if not batch:
            exhausted = True
            break
        offset += len(batch)
        if total is not None and offset >= total:
            exhausted = True
            break
    if pages >= max_pages and not exhausted:
        exhausted = False

    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        jid = str(row.get("job_id") or row.get("id") or "")
        if not jid:
            continue
        location = first_nonempty(
            row.get("city_name"),
            row.get("location"),
            "Singapore" if row.get("city_id") == 6 else "",
        )
        location, location_source = apply_default_location(spec, location)
        raw_posted = clean_text(row.get("create_time") or row.get("update_time"))
        posted_at, estimated = normalize_posted_at(raw_posted)
        jobs.append(Job(
            source="workatsea",
            board=spec.board,
            external_id=jid,
            company=spec.company,
            title=clean_text(row.get("job_name") or row.get("title")),
            location=location,
            location_source=location_source,
            url=f"https://careers.shopee.sg/job/{jid}",
            description=strip_html(
                (row.get("job_description") or "") + "\n" + (row.get("requirements") or "")
            ),
            posted_at=posted_at,
            posted_at_raw=raw_posted,
            posted_at_estimated=estimated,
            employment_type=clean_text(row.get("employment_type") or row.get("employment_id")),
            raw=row,
        ))
    return result(spec, jobs, total=total, pages=pages, exhausted=exhausted)
