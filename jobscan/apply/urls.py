"""URL normalisation shared by the queue, intake and evidence checks."""

from __future__ import annotations

import urllib.parse

TRACKING_QUERY_PREFIXES = ("utm_",)
TRACKING_QUERY_KEYS = {"trk", "trackingid", "ref", "source"}


def normalize_url(url: str) -> str:
    """Stable URL for dedupe: lowercase host, no fragment/tracking params."""
    parsed = urllib.parse.urlsplit(str(url or ""))
    query = [
        (key, value)
        for key, value in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in TRACKING_QUERY_KEYS
        and not key.lower().startswith(TRACKING_QUERY_PREFIXES)
    ]
    return urllib.parse.urlunsplit((
        parsed.scheme.lower() or "https",
        parsed.netloc.lower(),
        parsed.path.rstrip("/") or "/",
        urllib.parse.urlencode(sorted(query)),
        "",
    ))


def url_origin(url: str) -> tuple[str, str, int]:
    parsed = urllib.parse.urlsplit(str(url or ""))
    port = parsed.port or (443 if parsed.scheme.lower() == "https" else 80)
    return parsed.scheme.lower(), (parsed.hostname or "").lower(), port
