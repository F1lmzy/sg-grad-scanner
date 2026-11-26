from __future__ import annotations

import time
import urllib.parse

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import join_location, strip_html
from .base import detail_candidates, fail, result


def _parts(spec: SourceSpec) -> tuple[str, str]:
    raw = spec.board.strip().strip("/")
    if "/" in raw:
        host, domain = raw.split("/", 1)
    else:
        host, domain = raw, ""
    domain = domain or str(spec.param("domain") or "")
    if not domain:
        domain = host
        for prefix in ("careers.", "jobs.", "apply.", "www."):
            if domain.startswith(prefix):
                domain = domain[len(prefix):]
    return host, domain


def _posted(value) -> str:
    try:
        stamp = int(value)
    except (TypeError, ValueError):
        return str(value or "")[:10]
    if stamp > 1_000_000_000:
        return time.strftime("%Y-%m-%d", time.gmtime(stamp))
    return str(value or "")[:10]


def _url(host: str, jid: str, row: dict) -> str:
    url = str(row.get("canonicalPositionUrl") or row.get("positionUrl") or "")
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("https:///"):
        url = f"https://{host}/" + url[len("https:///"):]
    elif url.startswith("/"):
        url = f"https://{host}{url}"
    return url or f"https://{host}/careers/job/{jid}"


def _location(row: dict) -> str:
    locations = row.get("locations")
    if isinstance(locations, list) and locations:
        return join_location(*locations)
    return str(row.get("location") or "")


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    host, domain = _parts(spec)
    if not domain:
        return fail(spec, f"eightfold {spec.board}: no domain configured")

    rows: list[dict] = []
    total: int | None = None
    start = 0
    pages = 0
    max_pages = int(spec.param("max_pages", 100))
    exhausted = False
    legacy = False
    while pages < max_pages:
        if legacy:
            url = (
                f"https://{host}/api/apply/v2/jobs?domain={urllib.parse.quote(domain)}"
                f"&start={start}&num=10&location=Singapore"
            )
        else:
            url = (
                f"https://{host}/api/pcsx/search?domain={urllib.parse.quote(domain)}"
                f"&start={start}&num=10&location=Singapore&sort_by=timestamp"
            )
        data, error = client.get_json(url, headers={"Referer": f"https://{host}/careers"})
        if error and not legacy:
            legacy = True
            continue
        if error:
            return fail(spec, f"eightfold {host}: {error}")
        if not isinstance(data, dict):
            return fail(spec, f"eightfold {host}: response is not an object")
        node = data.get("data") if isinstance(data.get("data"), dict) else data
        batch = node.get("positions") or []
        count = node.get("count")
        if not isinstance(batch, list):
            return fail(spec, f"eightfold {host}: positions is not a list")
        if total is None and isinstance(count, int):
            total = count
        rows.extend(batch)
        pages += 1
        if not batch:
            exhausted = True
            break
        start += len(batch)
        if total is not None and start >= total:
            exhausted = True
            break
    if pages >= max_pages and not exhausted:
        exhausted = False

    jobs: list[Job] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        jid = str(row.get("id") or "")
        if not jid:
            continue
        url = _url(host, jid, row)
        jobs.append(Job(
            source="eightfold",
            board=spec.board,
            external_id=jid,
            company=spec.company,
            title=clean_text(row.get("name")),
            location=clean_text(_location(row)),
            url=url,
            posted_at=_posted(row.get("postedTs") or row.get("t_create")),
            employment_type=clean_text(row.get("employmentType")),
            remote=str(row.get("workLocationOption") or "").lower() == "remote",
            raw=row,
        ))

    notes: list[str] = []
    for job in detail_candidates(spec, jobs, known):
        url = (
            f"https://{host}/api/pcsx/position_details?position_id={job.external_id}"
            f"&domain={urllib.parse.quote(domain)}&hl=en"
        )
        data, error = client.get_json(url, headers={"Referer": f"https://{host}/careers"})
        if error or not isinstance(data, dict):
            notes.append(f"detail {job.external_id}: {error or 'no payload'}")
            continue
        node = data.get("data") if isinstance(data.get("data"), dict) else data
        pos = node.get("position") if isinstance(node.get("position"), dict) else node
        if not isinstance(pos, dict):
            notes.append(f"detail {job.external_id}: no position object")
            continue
        job.description = strip_html(pos.get("jobDescription") or "")
        job.location = join_location(pos.get("location"), *(pos.get("standardizedLocations") or [])) or job.location
        job.employment_type = clean_text(pos.get("employmentType")) or job.employment_type
        job.posted_at = _posted(pos.get("postedTs")) or job.posted_at
        job.url = _url(host, job.external_id, pos) or job.url
        job.raw = {**job.raw, "detail": pos}

    return result(spec, jobs, total=total, pages=pages,
                  exhausted=exhausted, notes=notes)
