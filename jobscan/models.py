from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any

_WS = re.compile(r"\s+")
_WS_LINES = re.compile(r"[ \t\xa0]+")
_BLANKS = re.compile(r"\n{3,}")

TRACKING_QUERY_PREFIXES = (
    "utm_", "gh_src", "lever-source", "lever-origin", "source", "src",
    "ref", "referrer", "tracking", "trk", "campaign",
)


def clean_text(value: Any) -> str:
    if value is None:
        return ""
    return _WS.sub(" ", str(value)).strip()


def clean_multiline(value: Any) -> str:
    """Normalise horizontal whitespace while preserving paragraph breaks."""
    if value is None:
        return ""
    text = str(value).replace("\r\n", "\n").replace("\r", "\n")
    lines = [_WS_LINES.sub(" ", line).strip() for line in text.splitlines()]
    return _BLANKS.sub("\n\n", "\n".join(lines)).strip()


def canonical_url(url: str) -> str:
    """A stable URL for dedup/reporting.

    Keeps the path case (requisition ids can be case-sensitive), lowercases the
    host, drops fragments, and removes common tracking parameters.
    """
    import urllib.parse

    url = clean_text(url)
    if not url:
        return ""
    parsed = urllib.parse.urlsplit(url)
    query = []
    for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True):
        if key.lower().startswith(TRACKING_QUERY_PREFIXES):
            continue
        query.append((key, value))
    query.sort()
    return urllib.parse.urlunsplit((
        parsed.scheme.lower() or "https",
        parsed.netloc.lower(),
        parsed.path or "/",
        urllib.parse.urlencode(query),
        "",
    ))


def description_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", "replace")).hexdigest()


@dataclass
class Job:
    source: str
    board: str
    external_id: str
    company: str
    title: str
    location: str
    url: str
    description: str = ""
    posted_at: str = ""
    posted_at_raw: str = ""
    posted_at_estimated: bool = False
    employment_type: str = ""
    location_source: str = ""
    detected_lag_minutes: int | None = None
    dedupe_key: str = ""
    remote: bool = False
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.source = clean_text(self.source).lower()
        self.board = clean_text(self.board)
        self.external_id = clean_text(self.external_id)
        self.company = clean_text(self.company)
        self.title = clean_text(self.title)
        self.location = clean_text(self.location)
        self.url = canonical_url(self.url)
        self.description = clean_multiline(self.description)
        self.posted_at = clean_text(self.posted_at)
        self.posted_at_raw = clean_text(self.posted_at_raw) or self.posted_at
        self.employment_type = clean_text(self.employment_type)
        self.location_source = clean_text(self.location_source)
        if not self.dedupe_key:
            self.dedupe_key = self._make_dedupe_key()
        if not self.external_id:
            self.external_id = hashlib.sha1(
                (self.url or f"{self.company}|{self.title}").encode()
            ).hexdigest()[:16]
        if not self.company:
            self.company = self.board

    @property
    def key(self) -> str:
        return f"{self.source}:{self.board}:{self.external_id}"

    @property
    def description_sha(self) -> str:
        return description_hash(self.description)

    def _make_dedupe_key(self) -> str:
        def norm(value: str) -> str:
            return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()
        raw = "|".join((norm(self.company), norm(self.title), norm(self.location)))
        return hashlib.sha1(raw.encode("utf-8", "replace")).hexdigest()[:20]

    def to_row(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "source": self.source,
            "board": self.board,
            "external_id": self.external_id,
            "company": self.company,
            "title": self.title,
            "location": self.location,
            "url": self.url,
            "description": self.description,
            "description_hash": self.description_sha,
            "posted_at": self.posted_at,
            "posted_at_raw": self.posted_at_raw,
            "posted_at_estimated": 1 if self.posted_at_estimated else 0,
            "employment_type": self.employment_type,
            "location_source": self.location_source,
            "detected_lag_minutes": self.detected_lag_minutes,
            "dedupe_key": self.dedupe_key,
            "remote": 1 if self.remote else 0,
        }


@dataclass
class FetchResult:
    source: str
    board: str
    company: str
    jobs: list[Job] = field(default_factory=list)
    total: int | None = None
    pages: int = 0
    exhausted: bool = False
    error: str = ""
    notes: list[str] = field(default_factory=list)
    duration_ms: int = 0

    @property
    def ok(self) -> bool:
        return not self.error and self.exhausted

    @property
    def status(self) -> str:
        if self.error:
            return "error"
        if not self.exhausted:
            return "partial"
        return "ok"

    def fail(self, message: str) -> "FetchResult":
        self.error = message
        return self
