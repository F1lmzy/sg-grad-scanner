from __future__ import annotations

import re
import urllib.parse

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result, title_from_url

LINK = re.compile(r'<a[^>]+href=["\']([^"\']*/jobs/(\d+)[^"\']*)["\'][^>]*>(.*?)</a>', re.I | re.S)


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    host = spec.board
    base = f"https://{host}"
    default_location = str(spec.param("default_location", "") or "")
    max_pages = int(spec.param("max_pages", 20))
    seen: dict[str, dict] = {}
    pages = 0
    exhausted = False
    for page in range(1, max_pages + 1):
        url = f"{base}/jobs" + (f"?page={page}" if page > 1 else "")
        response = client.get(url, accept="text/html,application/xhtml+xml")
        if not response.ok:
            return fail(spec, f"teamtailor {host}: {response.error or response.status}")
        found = 0
        for href, jid, inner in LINK.findall(response.text):
            if jid in seen:
                continue
            found += 1
            full = urllib.parse.urljoin(base + "/", href)
            seen[jid] = {
                "id": jid,
                "url": full,
                "title": strip_html(inner) or title_from_url(full),
            }
        pages += 1
        if found == 0:
            exhausted = True
            break
    if pages >= max_pages and not exhausted:
        exhausted = False
    if not seen and pages == 1:
        return fail(spec, f"teamtailor {host}: no /jobs/<id> links found")
    jobs = [
        Job(
            source="teamtailor",
            board=host,
            external_id=row["id"],
            company=spec.company,
            title=row["title"],
            location=default_location,
            url=row["url"],
            raw=row,
        )
        for row in seen.values()
    ]
    return result(spec, jobs, total=len(jobs), pages=pages, exhausted=exhausted)
