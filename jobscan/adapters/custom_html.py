from __future__ import annotations

import re
import urllib.parse

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import (
    json_ld_description, json_ld_employment, json_ld_id, json_ld_location,
    json_ld_objects, json_ld_title, normalize_posted_at, strip_html,
)
from .base import apply_default_location, fail, id_from_url, result, title_from_url

JOB_LINK = re.compile(
    r'<a[^>]+href=["\']([^"\']*(?:/job/|/jobs/|/position/|/positions/|/careers/)[^"\']*)["\'][^>]*>(.*?)</a>',
    re.I | re.S,
)
BAD_TITLE = re.compile(r"^(?:apply|view|details?|learn more|read more|see more|back|home|careers?)$", re.I)


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    url = spec.board if spec.board.startswith("http") else spec.careers_url
    if not url:
        return fail(spec, f"custom_html {spec.board}: no URL configured")
    response = client.get(url, accept="text/html,application/xhtml+xml")
    if not response.ok:
        return fail(spec, f"custom_html {url}: {response.error or response.status}")
    html = response.text
    jobs: list[Job] = []

    for obj in json_ld_objects(html):
        kind = obj.get("@type")
        if kind not in ("JobPosting", ["JobPosting"]):
            continue
        title = json_ld_title(obj)
        if not title:
            continue
        job_url = str(obj.get("url") or url)
        if job_url.startswith("/"):
            job_url = urllib.parse.urljoin(url, job_url)
        company = spec.company
        hiring = obj.get("hiringOrganization")
        if isinstance(hiring, dict) and hiring.get("name"):
            company = str(hiring["name"])
        location, location_source = apply_default_location(spec, json_ld_location(obj))
        raw_posted = str(obj.get("datePosted") or "")
        posted_at, estimated = normalize_posted_at(raw_posted)
        jobs.append(Job(
            source="custom_html",
            board=spec.board,
            external_id=json_ld_id(obj) or id_from_url(job_url),
            company=company,
            title=title,
            location=location,
            location_source=location_source,
            url=job_url,
            description=json_ld_description(obj),
            posted_at=posted_at,
            posted_at_raw=raw_posted,
            posted_at_estimated=estimated,
            employment_type=json_ld_employment(obj),
            raw=obj,
        ))

    if not jobs:
        seen: set[str] = set()
        for href, inner in JOB_LINK.findall(html):
            title = strip_html(inner)
            if not title or BAD_TITLE.match(title):
                continue
            full = urllib.parse.urljoin(url, href)
            if full in seen:
                continue
            seen.add(full)
            location, location_source = apply_default_location(spec, "")
            jobs.append(Job(
                source="custom_html",
                board=spec.board,
                external_id=id_from_url(full),
                company=spec.company,
                title=title or title_from_url(full),
                location=location,
                location_source=location_source,
                url=full,
                raw={"href": href},
            ))

    if not jobs:
        return fail(
            spec,
            f"custom_html {url}: no JobPosting JSON-LD or job links found",
        )
    return result(spec, jobs, total=len(jobs), pages=1, exhausted=True)
