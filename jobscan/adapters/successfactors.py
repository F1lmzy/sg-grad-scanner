from __future__ import annotations

import concurrent.futures as cf
import re
import threading
import urllib.parse
import xml.etree.ElementTree as ET

from ..config import SourceSpec
from ..http import HttpClient
from ..eligibility import DOMAIN
from ..models import Job, clean_text
from ..normalize import (
    json_ld_description, json_ld_employment, json_ld_location, json_ld_objects,
    json_ld_title, normalize_posted_at, strip_html,
)
from .base import apply_default_location, detail_candidates, fail, result, title_from_url

ANCHOR = re.compile(
    r'<a[^>]+href=["\']([^"\']*?/jobs?/[^"\']+)["\'][^>]*>(.*?)</a>',
    re.I | re.S,
)
LOCATION = re.compile(
    r'class=["\'][^"\']*(?:jobLocation|job_location|location)[^"\']*["\'][^>]*>(.*?)</(?:span|p|div|td)>',
    re.I | re.S,
)
TOTAL = re.compile(r"(?:of|/)\s*([\d,]+)\s*(?:jobs|results|positions)", re.I)
TOTAL2 = re.compile(r"([\d,]+)\s+(?:jobs|results|positions)\b", re.I)
EMPTY = re.compile(r"no\s+(?:jobs|results|positions)|0\s+(?:jobs|results|positions)", re.I)

# SuccessFactors tenants often share one SAP data centre and rate-limit by IP.
# Three concurrent boards keeps the burst below their threshold.
_SF_GATE = threading.Semaphore(3)


def _job_id(url: str) -> str:
    path = urllib.parse.urlsplit(url).path
    match = re.search(r"/(\d{5,})(?:[/?]|$)", path)
    if match:
        return match.group(1)
    return path.rstrip("/").rsplit("/", 1)[-1]


def _title_from_url(url: str) -> str:
    path = urllib.parse.urlsplit(url).path
    segs = [urllib.parse.unquote(p) for p in path.split("/") if p]
    for seg in reversed(segs):
        if seg.isdigit():
            continue
        seg = re.sub(r"-\d{5,}$", "", seg)
        seg = re.sub(r"[-_]+", " ", seg).strip()
        if seg:
            return seg
    return ""


def _read_total(html: str) -> int | None:
    match = TOTAL.search(html) or TOTAL2.search(html)
    if not match:
        return None
    try:
        return int(match.group(1).replace(",", ""))
    except ValueError:
        return None


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    with _SF_GATE:
        return _fetch(spec, client, known)


def _fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    host = spec.board
    base = f"https://{host}"
    search = str(spec.param("search_path", "/search/?q=&locationsearch=Singapore"))
    if not search.startswith("/"):
        search = "/" + search
    max_pages = int(spec.param("max_pages", 20))
    rows: list[dict] = []
    seen: set[str] = set()
    total: int | None = None
    pages = 0
    exhausted = False
    empty_evidence = False

    for page in range(max_pages):
        sep = "&" if "?" in search else "?"
        url = f"{base}{search}{sep}startrow={page * 25}" if page else f"{base}{search}"
        response = client.get(url, accept="text/html,application/xhtml+xml")
        if not response.ok:
            return fail(spec, f"successfactors {host}: {response.error or response.status}")
        html = response.text
        pages += 1
        if total is None:
            total = _read_total(html)
        found = 0
        for match in ANCHOR.finditer(html):
            href, inner = match.group(1), match.group(2)
            full = urllib.parse.urljoin(base + "/", href)
            if full in seen:
                continue
            seen.add(full)
            found += 1
            tail = html[match.end():]
            row_end = tail.find("</tr>")
            window = tail[: row_end if row_end >= 0 else 1500]
            location = ""
            loc_match = LOCATION.search(window)
            if loc_match:
                location = strip_html(loc_match.group(1))
            if not location:
                head = html[max(0, match.start() - 1200):match.start()]
                loc_match = LOCATION.search(head)
                if loc_match:
                    location = strip_html(loc_match.group(1))
            rows.append({
                "url": full,
                "title": strip_html(inner),
                "id": _job_id(full),
                "location": location,
            })
        if found == 0:
            empty_evidence = bool(EMPTY.search(html))
            exhausted = True
            break
        if total is not None and total < len(rows):
            total = None
    if not exhausted and pages >= max_pages:
        exhausted = False

    if not rows and not empty_evidence:
        sitemap_rows = _sitemap_fallback(spec, client, host, base, known)
        if sitemap_rows:
            rows = sitemap_rows
            pages = 1
            total = len(rows)
            exhausted = True
        else:
            return fail(
                spec,
                f"successfactors {host}: no /job/ rows found (client-rendered or schema changed)",
            )

    jobs: list[Job] = []
    for row in rows:
        title = row["title"] or _title_from_url(row["url"])
        location, location_source = apply_default_location(spec, row.get("location") or "")
        raw_posted = row.get("posted_at") or str(row.get("lastmod") or "")[:10]
        posted_at, estimated = normalize_posted_at(raw_posted)
        jobs.append(Job(
            source="successfactors",
            board=host,
            external_id=row["id"],
            company=spec.company,
            title=title,
            location=location,
            location_source=location_source,
            url=row["url"],
            description=row.get("description") or "",
            posted_at=posted_at,
            posted_at_raw=raw_posted,
            posted_at_estimated=estimated,
            employment_type=row.get("employment_type") or "",
            raw=row,
        ))

    notes: list[str] = []
    for job in detail_candidates(spec, jobs, known):
        if job.raw.get("json_ld"):
            continue
        response = client.get(job.url, accept="text/html,application/xhtml+xml")
        if not response.ok:
            notes.append(f"detail {job.external_id}: {response.error or response.status}")
            continue
        objects = [o for o in json_ld_objects(response.text) if o.get("@type") in ("JobPosting", ["JobPosting"])]
        if not objects:
            notes.append(f"detail {job.external_id}: no JobPosting JSON-LD")
            continue
        obj = objects[0]
        job.title = json_ld_title(obj) or job.title
        job.description = json_ld_description(obj)
        job.employment_type = json_ld_employment(obj)
        detail_location = json_ld_location(obj)
        if detail_location:
            job.location = detail_location
            job.location_source = "detail"
        raw_posted = str(obj.get("datePosted") or "") or job.posted_at_raw
        posted_at, estimated = normalize_posted_at(raw_posted)
        if posted_at:
            job.posted_at = posted_at
            job.posted_at_raw = raw_posted
            job.posted_at_estimated = estimated
        job.raw = {**job.raw, "json_ld": obj}

    if total is not None and total < len(rows):
        total = len(rows)
    return result(spec, jobs, total=total, pages=pages,
                  exhausted=exhausted, notes=notes)


def _sitemap_locs(host: str, client: HttpClient) -> list[tuple[str, str]]:
    """Read a SuccessFactors job sitemap (following a sitemap index once)."""
    for path in ("/job_sitemap.xml", "/sitemap.xml"):
        response = client.get(f"https://{host}{path}", accept="application/xml, text/xml, */*")
        if not response.ok:
            continue
        try:
            root = ET.fromstring(response.text)
        except ET.ParseError:
            continue
        sub_sitemaps = []
        entries = []
        for node in root.iter():
            tag = node.tag.rsplit("}", 1)[-1].lower()
            if tag == "sitemap":
                for child in node:
                    if child.tag.rsplit("}", 1)[-1].lower() == "loc" and child.text:
                        sub_sitemaps.append(child.text.strip())
            elif tag == "url":
                loc, lastmod = "", ""
                for child in node:
                    name = child.tag.rsplit("}", 1)[-1].lower()
                    if name == "loc" and child.text:
                        loc = child.text.strip()
                    elif name == "lastmod" and child.text:
                        lastmod = child.text.strip()
                if loc:
                    entries.append((loc, lastmod))
        for sitemap in sub_sitemaps[:20]:
            sub = client.get(sitemap, accept="application/xml, text/xml, */*")
            if not sub.ok:
                continue
            try:
                sub_root = ET.fromstring(sub.text)
            except ET.ParseError:
                continue
            for node in sub_root.iter():
                if node.tag.rsplit("}", 1)[-1].lower() != "url":
                    continue
                loc, lastmod = "", ""
                for child in node:
                    name = child.tag.rsplit("}", 1)[-1].lower()
                    if name == "loc" and child.text:
                        loc = child.text.strip()
                    elif name == "lastmod" and child.text:
                        lastmod = child.text.strip()
                if loc:
                    entries.append((loc, lastmod))
        if entries:
            return entries
    return []


def _sitemap_fallback(spec: SourceSpec, client: HttpClient, host: str, base: str,
                      known: set[str] | None = None) -> list[dict]:
    entries = _sitemap_locs(host, client)
    rows: list[dict] = []
    seen: set[str] = set()
    for loc, lastmod in sorted(entries, key=lambda row: row[1], reverse=True):
        if not re.search(r"/jobs?/", loc, re.I):
            continue
        if loc in seen:
            continue
        title = _title_from_url(loc)
        # A sitemap has no location. Keep Singapore slugs, plus target-domain
        # titles whose detail is worth reading; discard the global long tail.
        if "singapore" not in loc.lower() and not DOMAIN.search(title):
            continue
        seen.add(loc)
        fallback_location = ""
        if "singapore" in loc.lower():
            fallback_location = "Singapore"
        elif spec.param("sitemap_is_sg"):
            fallback_location = str(spec.param("default_location", "") or "")
        rows.append({
            "url": loc,
            "title": title,
            "id": _job_id(loc),
            "location": fallback_location,
            "lastmod": lastmod,
        })
    limit = int(spec.param("max_details", 80))
    selected = [
        row for row in rows
        if not known or f"successfactors:{host}:{row['id']}" not in known
    ][:limit]

    def detail(row):
        response = client.get(row["url"], accept="text/html,application/xhtml+xml")
        if not response.ok:
            return row
        objects = [o for o in json_ld_objects(response.text) if o.get("@type") in ("JobPosting", ["JobPosting"])]
        if not objects:
            return row
        obj = objects[0]
        row["title"] = json_ld_title(obj) or row["title"]
        row["location"] = json_ld_location(obj) or row["location"]
        row["description"] = json_ld_description(obj)
        row["employment_type"] = json_ld_employment(obj)
        row["posted_at"] = str(obj.get("datePosted") or "")[:10] or row.get("lastmod", "")[:10]
        row["json_ld"] = obj
        return row

    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(detail, selected))
    return rows
