from __future__ import annotations

import concurrent.futures as cf
import re
import xml.etree.ElementTree as ET

from ..config import SourceSpec
from ..http import HttpClient
from ..eligibility import DOMAIN
from ..models import Job, clean_text
from ..normalize import (
    json_ld_description, json_ld_employment, json_ld_location, json_ld_objects,
    json_ld_title, normalize_posted_at,
)
from .base import apply_default_location, detail_candidates, fail, result, title_from_url

JOB_PATH = re.compile(r"/jobs/(\d+)", re.I)


def _host(spec: SourceSpec) -> str:
    board = spec.board.strip().strip("/")
    if "." in board:
        return board
    return f"careers-{board}.icims.com"


def _title(url: str) -> str:
    match = re.search(r"/jobs/\d+/([^/]+)", url, re.I)
    return title_from_url(match.group(1)) if match else title_from_url(url)


def _job_id(url: str) -> str:
    match = JOB_PATH.search(url)
    return match.group(1) if match else ""


def _entries(root: ET.Element) -> tuple[list[tuple[str, str]], list[str]]:
    urls: list[tuple[str, str]] = []
    sitemaps: list[str] = []
    for node in root.iter():
        tag = node.tag.rsplit("}", 1)[-1].lower()
        if tag == "loc" and node.text:
            parent = None
            # ElementTree has no parent pointer; classify by the wrapper's tag later.
            urls.append((node.text.strip(), ""))
        elif tag == "sitemap":
            for child in node:
                if child.tag.rsplit("}", 1)[-1].lower() == "loc" and child.text:
                    sitemaps.append(child.text.strip())
        elif tag == "url":
            loc = ""
            lastmod = ""
            for child in node:
                name = child.tag.rsplit("}", 1)[-1].lower()
                if name == "loc" and child.text:
                    loc = child.text.strip()
                elif name == "lastmod" and child.text:
                    lastmod = child.text.strip()
            if loc:
                urls.append((loc, lastmod))
    # The generic <loc> walk also collected sitemap and url locs; keep the
    # richest map and let the caller de-duplicate.
    dedup: dict[str, str] = {}
    for loc, lastmod in urls:
        if loc:
            dedup[loc] = lastmod or dedup.get(loc, "")
    return sorted(dedup.items()), sitemaps


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    host = _host(spec)
    response = client.get(f"https://{host}/sitemap.xml", accept="application/xml, text/xml, */*")
    if not response.ok:
        return fail(spec, f"icims {host}: sitemap {response.error or response.status}")
    try:
        root = ET.fromstring(response.text)
    except ET.ParseError as exc:
        return fail(spec, f"icims {host}: invalid sitemap XML: {exc}")

    locs, sitemaps = _entries(root)
    for sitemap in sitemaps[:20]:
        sub = client.get(sitemap, accept="application/xml, text/xml, */*")
        if not sub.ok:
            return fail(spec, f"icims {host}: sub-sitemap {sitemap}: {sub.error or sub.status}")
        try:
            sub_locs, _ = _entries(ET.fromstring(sub.text))
        except ET.ParseError as exc:
            return fail(spec, f"icims {host}: invalid sub-sitemap {sitemap}: {exc}")
        locs.extend(sub_locs)

    by_id: dict[str, tuple[str, str]] = {}
    for loc, lastmod in locs:
        jid = _job_id(loc)
        if jid and jid not in by_id:
            by_id[jid] = (loc, lastmod)
    if not by_id:
        return fail(spec, f"icims {host}: sitemap has no /jobs/<id> entries")

    ordered = sorted(by_id.items(), key=lambda row: row[1][1], reverse=True)
    jobs: list[Job] = []
    for jid, (loc, lastmod) in ordered:
        location, location_source = apply_default_location(spec, "")
        raw_posted = str(lastmod or "")[:10]
        posted_at, estimated = normalize_posted_at(raw_posted)
        jobs.append(Job(
            source="icims",
            board=spec.board,
            external_id=jid,
            company=spec.company,
            title=_title(loc),
            location=location,
            location_source=location_source,
            url=loc,
            posted_at=posted_at,
            posted_at_raw=raw_posted,
            posted_at_estimated=estimated,
            raw={"lastmod": lastmod},
        ))

    notes: list[str] = []
    limit = int(spec.param("max_details", 200))

    def detail(job):
        loc = job.url
        frag = loc + ("&" if "?" in loc else "?") + "in_iframe=1"
        if "." in spec.board:
            frag = f"https://{host}/careers-home/jobs/{job.external_id}?in_iframe=1"
        response = client.get(frag, accept="text/html,application/xhtml+xml")
        if not response.ok:
            notes.append(f"detail {job.external_id}: {response.error or response.status}")
            return job
        objects = [o for o in json_ld_objects(response.text) if o.get("@type") in ("JobPosting", ["JobPosting"])]
        if not objects:
            notes.append(f"detail {job.external_id}: no JobPosting JSON-LD")
            return job
        obj = objects[0]
        job.title = json_ld_title(obj) or job.title
        detail_location = json_ld_location(obj)
        if detail_location:
            job.location = detail_location
            job.location_source = "detail"
        job.description = json_ld_description(obj)
        job.employment_type = json_ld_employment(obj)
        raw_posted = str(obj.get("datePosted") or "") or job.posted_at_raw
        posted_at, estimated = normalize_posted_at(raw_posted)
        if posted_at:
            job.posted_at = posted_at
            job.posted_at_raw = raw_posted
            job.posted_at_estimated = estimated
        job.raw = {**job.raw, "json_ld": obj}
        return job

    selected = detail_candidates(spec, jobs, known)
    # A global iCIMS sitemap has no location in the listing.  Read the detail
    # page for domain-relevant rows whose location is still unknown, so SG
    # roles are not silently rejected as not_singapore.
    try:
        location_limit = max(0, int(spec.param("max_location_details", 100))) if limit else 0
    except (TypeError, ValueError):
        location_limit = 100 if limit else 0
    seen = {job.key for job in selected}
    location_candidates = [
        job for job in jobs
        if not job.location and DOMAIN.search(job.title) and job.key not in seen
    ][:location_limit]
    selected.extend(location_candidates)
    with cf.ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(detail, selected))

    return result(spec, jobs, total=len(jobs), pages=1,
                  exhausted=True, notes=notes)
