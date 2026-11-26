from __future__ import annotations

import re
from dataclasses import dataclass

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import join_location, normalize_posted_at, strip_html
from .base import apply_default_location, detail_candidates, fail, result


@dataclass(frozen=True)
class Board:
    host: str
    tenant: str
    site: str


def parse_board(spec: SourceSpec) -> Board:
    raw = spec.board.strip().strip("/")
    host = str(spec.param("host") or "")
    site = str(spec.param("site") or "")
    tenant = str(spec.param("tenant") or "")
    if not host:
        if "/" not in raw:
            host = raw
        else:
            host, rest = raw.split("/", 1)
            if "/" in rest:
                tenant, site = rest.split("/", 1)
            else:
                site = rest
    tenant = tenant or host.split(".")[0]
    return Board(host=host, tenant=tenant, site=site)


def _url(b: Board) -> str:
    return f"https://{b.host}/wday/cxs/{b.tenant}/{b.site}/jobs"


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    b = parse_board(spec)
    if not b.site:
        return fail(spec, f"workday {spec.board}: no site configured")
    search_text = str(spec.param("search_text", "Singapore") or "")
    applied_facets = spec.param("applied_facets", {}) or {}
    max_pages = int(spec.param("max_pages", 100))
    referer = f"https://{b.host}/en-US/{b.site}"
    headers = {"Referer": referer, "Origin": f"https://{b.host}"}

    rows: list[dict] = []
    total: int | None = None
    offset = 0
    pages = 0
    exhausted = False
    while pages < max_pages:
        payload = {
            "appliedFacets": applied_facets,
            "limit": 20,
            "offset": offset,
            "searchText": search_text,
        }
        data, error = client.post_json(_url(b), payload, headers=headers)
        if error:
            return fail(spec, f"workday {b.host}/{b.site}: {error}")
        if not isinstance(data, dict):
            return fail(spec, f"workday {b.host}/{b.site}: response is not an object")
        batch = data.get("jobPostings") or []
        if not isinstance(batch, list):
            return fail(spec, f"workday {b.host}/{b.site}: jobPostings is not a list")
        rows.extend(batch)
        pages += 1
        reported = data.get("total")
        if total is None and isinstance(reported, int) and reported > 0:
            total = reported
        if not batch:
            exhausted = True
            break
        offset += len(batch)
        if total is not None and len(rows) >= total:
            exhausted = True
            break
    if pages >= max_pages and not exhausted:
        exhausted = False

    jobs: list[Job] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        path = str(row.get("externalPath") or "")
        if not path:
            continue
        bullets = row.get("bulletFields") or []
        ext_id = str(bullets[0]) if bullets and bullets[0] else path.rsplit("/", 1)[-1]
        raw_posted = clean_text(row.get("postedOn"))
        posted_at, estimated = normalize_posted_at(raw_posted)
        location, location_source = apply_default_location(
            spec, clean_text(row.get("locationsText"))
        )
        jobs.append(Job(
            source="workday",
            board=spec.board,
            external_id=ext_id,
            company=spec.company,
            title=clean_text(row.get("title")),
            location=location,
            location_source=location_source,
            url=f"https://{b.host}/en-US/{b.site}{path}",
            posted_at=posted_at,
            posted_at_raw=raw_posted,
            posted_at_estimated=estimated,
            raw=row,
        ))

    notes: list[str] = []
    for job in detail_candidates(spec, jobs, known):
        path = str((job.raw or {}).get("externalPath") or "")
        if not path:
            continue
        detail_url = f"https://{b.host}/wday/cxs/{b.tenant}/{b.site}{path}"
        data, error = client.get_json(detail_url, headers=headers)
        if error or not isinstance(data, dict):
            notes.append(f"detail {job.external_id}: {error or 'no payload'}")
            continue
        info = data.get("jobPostingInfo") or data
        if not isinstance(info, dict):
            continue
        job.description = strip_html(info.get("jobDescription") or "")
        detail_location = clean_text(info.get("location"))
        if detail_location:
            job.location = detail_location
            job.location_source = "detail"
        extra = info.get("additionalLocations")
        if isinstance(extra, list) and extra:
            job.location = join_location(job.location, *extra)
        job.employment_type = clean_text(info.get("timeType")) or job.employment_type
        raw_posted = clean_text(info.get("startDate") or info.get("postedOn")) or job.posted_at_raw
        posted_at, estimated = normalize_posted_at(raw_posted)
        if posted_at:
            job.posted_at = posted_at
            job.posted_at_raw = raw_posted
            job.posted_at_estimated = estimated
        job.url = info.get("externalUrl") or job.url
        job.raw = {**job.raw, "detail": info}
    return result(spec, jobs, total=total, pages=pages,
                  exhausted=exhausted, notes=notes)
