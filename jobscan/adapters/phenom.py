from __future__ import annotations

import urllib.parse

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import join_location, strip_html
from .base import detail_candidates, fail, result


def _payload(spec: SourceSpec, start: int, size: int = 100) -> dict:
    country = str(spec.param("country", "Singapore") or "Singapore")
    return {
        "lang": str(spec.param("lang", "en_global")),
        "deviceType": "desktop",
        "country": str(spec.param("site_country", "global")),
        "pageName": "search-results",
        "ddoKey": "refineSearch",
        "sortBy": "",
        "subsearch": "",
        "from": start,
        "jobs": True,
        "counts": True,
        "all_fields": ["category", "country", "state", "city", "type"],
        "size": size,
        "clicks": 0,
        "isSliderEnable": False,
        "pageId": "page20",
        "siteType": "external",
        "keywords": "",
        "global": False,
        "selected_fields": {"country": [country]},
        "sort": [{"order": "", "field": ""}],
        "locationData": {},
    }


def _rows(data: dict) -> tuple[list[dict], int | None]:
    refine = data.get("refineSearch") if isinstance(data, dict) else None
    node = refine if isinstance(refine, dict) else data
    inner = node.get("data") if isinstance(node, dict) else None
    if isinstance(inner, dict):
        jobs = inner.get("jobs") or []
        total = inner.get("totalHits")
    else:
        jobs = node.get("jobs") if isinstance(node, dict) else []
        total = node.get("totalHits") if isinstance(node, dict) else None
    return (jobs if isinstance(jobs, list) else []), (total if isinstance(total, int) else None)


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    host = spec.board
    headers = {"Referer": f"https://{host}/", "Origin": f"https://{host}"}
    rows: list[dict] = []
    total: int | None = None
    start = 0
    pages = 0
    max_pages = int(spec.param("max_pages", 40))
    exhausted = False
    while pages < max_pages and start < 10000:
        data, error = client.post_json(
            f"https://{host}/widgets", _payload(spec, start), headers=headers
        )
        if error:
            return fail(spec, f"phenom {host}: {error}")
        if not isinstance(data, dict):
            return fail(spec, f"phenom {host}: response is not an object")
        batch, reported = _rows(data)
        if total is None and reported is not None:
            total = reported
        rows.extend(batch)
        pages += 1
        if not batch:
            exhausted = True
            break
        start += len(batch)
        if total is not None and len(rows) >= total:
            exhausted = True
            break
    if start >= 10000 and not exhausted:
        exhausted = False

    jobs: list[Job] = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        jid = str(row.get("jobId") or row.get("reqId") or row.get("id") or "")
        if not jid or jid in seen:
            continue
        seen.add(jid)
        location = join_location(row.get("city"), row.get("state"), row.get("country"))
        url = row.get("jobUrl") or row.get("applyUrl") or ""
        if url.startswith("/"):
            url = f"https://{host}{url}"
        if not url:
            locale = str(spec.param("locale", "global/en"))
            url = f"https://{host}/{locale}/job/{jid}"
        jobs.append(Job(
            source="phenom",
            board=host,
            external_id=jid,
            company=spec.company,
            title=clean_text(row.get("title")),
            location=clean_text(location),
            url=url,
            description=strip_html(row.get("description") or ""),
            posted_at=clean_text(row.get("postedDate")),
            employment_type=clean_text(row.get("type")),
            raw=row,
        ))

    notes: list[str] = []
    for job in detail_candidates(spec, jobs, known):
        payload = {
            "lang": str(spec.param("lang", "en_global")),
            "deviceType": "desktop",
            "country": str(spec.param("site_country", "global")),
            "pageName": "job-detail",
            "ddoKey": "jobDetail",
            "jobId": job.external_id,
            "siteType": "external",
        }
        data, error = client.post_json(f"https://{host}/widgets", payload, headers=headers)
        if error or not isinstance(data, dict):
            notes.append(f"detail {job.external_id}: {error or 'no payload'}")
            continue
        detail = data.get("jobDetail") or data
        inner = detail.get("data") if isinstance(detail, dict) else None
        job_node = inner.get("job") if isinstance(inner, dict) else detail.get("job")
        if not isinstance(job_node, dict):
            notes.append(f"detail {job.external_id}: no job object")
            continue
        job.description = strip_html(job_node.get("description") or "")
        job.employment_type = clean_text(job_node.get("type")) or job.employment_type
        job.posted_at = clean_text(job_node.get("postedDate")) or job.posted_at
        job.raw = {**job.raw, "detail": job_node}

    return result(spec, jobs, total=total, pages=pages,
                  exhausted=exhausted, notes=notes)
