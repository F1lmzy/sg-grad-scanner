from __future__ import annotations

import html
import json
import re
from typing import Any

from .models import clean_text

_TAG = re.compile(r"<[^>]+>")
_BLOCK = re.compile(r"<(br|/p|/div|/li|/tr|/h[1-6])\b[^>]*>", re.I)
_SCRIPT = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.I | re.S)
_WS = re.compile(r"[ \t\xa0]+")
_BLANKS = re.compile(r"\n{3,}")


def strip_html(value: str) -> str:
    if not value:
        return ""
    text = _SCRIPT.sub(" ", value)
    text = _BLOCK.sub("\n", text)
    text = _TAG.sub("", text)
    text = html.unescape(text)
    lines = [_WS.sub(" ", line).strip() for line in text.splitlines()]
    return _BLANKS.sub("\n\n", "\n".join(line for line in lines if line)).strip()


def json_ld_objects(html_text: str) -> list[dict[str, Any]]:
    """Return every JSON-LD object on a page, flattening @graph."""
    out: list[dict[str, Any]] = []

    def walk(item: Any) -> None:
        if isinstance(item, list):
            for child in item:
                walk(child)
        elif isinstance(item, dict):
            graph = item.get("@graph")
            if graph:
                walk(graph)
            out.append(item)

    for match in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html_text or "",
        re.I | re.S,
    ):
        raw = match.group(1).strip()
        try:
            walk(json.loads(raw))
        except (json.JSONDecodeError, TypeError):
            continue
    return out


def is_job_posting(obj: dict[str, Any]) -> bool:
    kind = obj.get("@type")
    if isinstance(kind, list):
        return "JobPosting" in kind
    return kind == "JobPosting"


def json_ld_location(obj: dict[str, Any]) -> str:
    locations = obj.get("jobLocation")
    if isinstance(locations, dict):
        locations = [locations]
    if not isinstance(locations, list):
        return ""
    parts: list[str] = []
    for entry in locations:
        if not isinstance(entry, dict):
            continue
        address = entry.get("address") if isinstance(entry.get("address"), dict) else entry
        if not isinstance(address, dict):
            continue
        for key in ("addressLocality", "addressRegion", "addressCountry"):
            value = address.get(key)
            if isinstance(value, dict):
                value = value.get("name") or value.get("@id")
            if value:
                parts.append(str(value))
    seen: list[str] = []
    for part in parts:
        if part not in seen:
            seen.append(part)
    return ", ".join(seen)


def json_ld_employment(obj: dict[str, Any]) -> str:
    value = obj.get("employmentType")
    if isinstance(value, list):
        return ", ".join(str(v) for v in value if v)
    return str(value or "")


def json_ld_id(obj: dict[str, Any]) -> str:
    identifier = obj.get("identifier")
    if isinstance(identifier, dict):
        value = identifier.get("value") or identifier.get("@id")
        if value:
            return str(value)
    if identifier:
        return str(identifier)
    url = str(obj.get("url") or "")
    match = re.search(r"(\d{4,})", url)
    return match.group(1) if match else ""


def json_ld_title(obj: dict[str, Any]) -> str:
    return str(obj.get("title") or obj.get("name") or "")


def json_ld_description(obj: dict[str, Any]) -> str:
    return strip_html(str(obj.get("description") or ""))


def first_nonempty(*values: Any) -> str:
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text
    return ""


def date_only(value: Any) -> str:
    text = str(value or "").strip()
    match = re.search(r"\d{4}-\d{2}-\d{2}", text)
    return match.group(0) if match else text[:10]


def uniq_by(items, key):
    seen = set()
    out = []
    for item in items:
        marker = key(item)
        if marker in seen:
            continue
        seen.add(marker)
        out.append(item)
    return out


_COUNTRY_CODES = {"sg": "Singapore", "singapore": "Singapore"}


def join_location(*parts) -> str:
    out = []
    for part in parts:
        text = clean_text(part)
        if not text:
            continue
        text = _COUNTRY_CODES.get(text.lower(), text)
        if text not in out:
            out.append(text)
    return ", ".join(out)


_RELATIVE_DATE = re.compile(
    r"(?:posted\s+)?(?:today|yesterday|(\d+)\s*\+?\s*(days?|hours?)\s+ago)",
    re.I,
)
_ISO_DATE = re.compile(r"(\d{4}-\d{2}-\d{2})")


def normalize_posted_at(value: Any, fetched_at: Any = None) -> tuple[str, bool]:
    """Return ``(YYYY-MM-DD, estimated)`` for absolute or relative dates.

    Workday and several career sites return strings such as "Posted 7 Days
    Ago".  Those are converted against the fetch time and marked estimated, so
    the scanner can report detection lag without pretending the date is exact.
    """
    text = clean_text(value)
    if not text:
        return "", False
    match = _ISO_DATE.search(text)
    if match:
        return match.group(1), False

    relative = _RELATIVE_DATE.search(text)
    if relative:
        from datetime import datetime, timedelta, timezone

        base = datetime.now(timezone.utc)
        if fetched_at:
            try:
                base = datetime.fromisoformat(str(fetched_at).replace("Z", "+00:00"))
                if base.tzinfo is None:
                    base = base.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                pass
        amount = int(relative.group(1) or 0)
        unit = (relative.group(2) or "days").lower()
        delta = timedelta(hours=amount) if unit.startswith("hour") else timedelta(days=amount)
        return (base - delta).date().isoformat(), True
    return text, False


def detection_lag_minutes(posted_at: str, first_seen_at: str) -> int | None:
    """Minutes between an ISO posted date and the first-seen timestamp."""
    if not posted_at or not first_seen_at:
        return None
    from datetime import datetime, timezone

    try:
        posted = datetime.fromisoformat(str(posted_at).replace("Z", "+00:00"))
        seen = datetime.fromisoformat(str(first_seen_at).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if posted.tzinfo is None:
        posted = posted.replace(tzinfo=timezone.utc)
    if seen.tzinfo is None:
        seen = seen.replace(tzinfo=timezone.utc)
    minutes = int((seen - posted).total_seconds() // 60)
    return max(0, minutes)
