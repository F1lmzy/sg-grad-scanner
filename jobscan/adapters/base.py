from __future__ import annotations

import hashlib
import re
import urllib.parse
from typing import Any

from ..config import SourceSpec
from ..eligibility import looks_target
from ..models import FetchResult, Job, clean_text

TAG = re.compile(r"<[^>]+>")
JOB_ID = re.compile(r"(\d{4,})")


def result(
    spec: SourceSpec,
    jobs: list[Job],
    *,
    total: int | None = None,
    pages: int = 1,
    exhausted: bool = True,
    notes: list[str] | None = None,
    error: str = "",
) -> FetchResult:
    return FetchResult(
        source=spec.adapter,
        board=spec.board,
        company=spec.company,
        jobs=jobs,
        total=len(jobs) if total is None else total,
        pages=pages,
        exhausted=exhausted,
        error=error,
        notes=notes or [],
    )


def fail(spec: SourceSpec, error: str, *, notes: list[str] | None = None) -> FetchResult:
    return FetchResult(
        source=spec.adapter,
        board=spec.board,
        company=spec.company,
        error=error,
        notes=notes or [],
    )


def max_details(spec: SourceSpec, default: int = 30) -> int:
    try:
        return max(0, int(spec.param("max_details", default)))
    except (TypeError, ValueError):
        return default


def close_after(spec: SourceSpec, default: int = 2) -> int:
    try:
        return max(1, int(spec.param("close_after", default)))
    except (TypeError, ValueError):
        return default


def title_from_url(url: str) -> str:
    path = urllib.parse.urlsplit(url).path.rstrip("/")
    slug = path.rsplit("/", 1)[-1]
    slug = urllib.parse.unquote(slug)
    slug = re.sub(r"\.(?:html?|php|aspx?)$", "", slug, flags=re.I)
    slug = re.sub(r"^[0-9]+[-_]", "", slug)
    slug = re.sub(r"[-_]+", " ", slug)
    return clean_text(slug)


def id_from_url(url: str, fallback_prefix: str = "") -> str:
    path = urllib.parse.urlsplit(url).path
    match = JOB_ID.search(path)
    if match:
        return match.group(1)
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    tail = urllib.parse.unquote(tail)
    if tail:
        return tail
    return hashlib.sha1(url.encode()).hexdigest()[:16]


def html_text(value: str) -> str:
    from ..normalize import strip_html
    return strip_html(value)


def meta_value(job: dict[str, Any], names: set[str]) -> str:
    for item in job.get("metadata") or []:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "").strip().lower()
        if name in names:
            value = item.get("value")
            if isinstance(value, list):
                return ", ".join(str(v) for v in value if v)
            if value:
                return clean_text(value)
    return ""


def apply_default_location(spec: SourceSpec, location: str, *, source: str = "listing") -> tuple[str, str]:
    """Return ``(location, location_source)``.

    ``default_location`` is opt-in per board, after the board has been audited
    as Singapore-scoped.  It is never inferred from the search URL alone.
    """
    text = clean_text(location)
    if text:
        return text, source
    default = clean_text(spec.param("default_location", ""))
    if default:
        return default, "default"
    return "", "unknown"


def _known_has_description(known, key: str) -> bool:
    if isinstance(known, dict):
        return bool(known.get(key, False))
    return False


def detail_candidates(spec: SourceSpec, jobs: list[Job], known) -> list[Job]:
    """Jobs worth spending a detail request on: new, SG/domain-relevant.

    Known jobs with no stored description are backfilled up to
    ``max_detail_backfill`` per board per run.  This is what lets the JD
    evidence path work for roles first seen before detail fetching existed.
    """
    limit = max_details(spec)
    if not limit:
        return []
    try:
        backfill_limit = max(0, int(spec.param("max_detail_backfill", 5)))
    except (TypeError, ValueError):
        backfill_limit = 5
    out: list[Job] = []
    backfilled = 0
    for job in jobs:
        if known and job.key in known:
            if _known_has_description(known, job.key):
                continue
            if backfilled >= backfill_limit:
                continue
            if not looks_target(job):
                continue
            out.append(job)
            backfilled += 1
            continue
        if not looks_target(job):
            continue
        out.append(job)
        if len(out) >= limit:
            break
    return out
