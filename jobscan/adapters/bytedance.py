from __future__ import annotations

from ..config import SourceSpec
from ..http import HttpClient
from ..models import Job, clean_text
from ..normalize import strip_html
from .base import fail, result


def fetch(spec: SourceSpec, client: HttpClient, known: set[str] | None = None):
    host = spec.board or str(spec.param("host", "careers.tiktok.com"))
    if host == "tiktok":
        host = "careers.tiktok.com"
    if host == "bytedance":
        host = "jobs.bytedance.com"
    base = f"https://{host}"
    headers = {
        "Origin": base,
        "Referer": base + "/",
    }
    body = {
        "keyword": "",
        "limit": 100,
        "offset": 0,
        "job_category_id_list": [],
        "location_code_list": ["CT_163"],
        "portal_type": 6,
    }
    rows: list[dict] = []
    total: int | None = None
    offset = 0
    pages = 0
    max_pages = int(spec.param("max_pages", 40))
    exhausted = False
    while pages < max_pages:
        payload = dict(body, offset=offset)
        data, error = client.post_json(f"{base}/api/v1/search/job/posts", payload, headers=headers)
        if error:
            return fail(spec, f"bytedance {host}: {error}")
        node = data.get("data") if isinstance(data, dict) else None
        if not isinstance(node, dict):
            return fail(spec, f"bytedance {host}: response is missing data")
        batch = node.get("job_post_list") or node.get("jobs") or []
        if total is None and isinstance(node.get("count"), int):
            total = node["count"]
        rows.extend(batch)
        pages += 1
        if not batch:
            exhausted = True
            break
        offset += len(batch)
        if total is not None and offset >= total:
            exhausted = True
            break
    if pages >= max_pages and not exhausted:
        exhausted = False

    jobs = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        jid = str(row.get("id") or row.get("code") or "")
        if not jid:
            continue
        city = row.get("city_info") or {}
        location = city.get("name") if isinstance(city, dict) else row.get("city")
        recruit = row.get("recruit_type") or {}
        employment = recruit.get("name") if isinstance(recruit, dict) else row.get("recruit_type")
        jobs.append(Job(
            source="bytedance",
            board=host,
            external_id=jid,
            company=spec.company,
            title=clean_text(row.get("title")),
            location=clean_text(location),
            url=f"{base}/position/{jid}/detail",
            description=strip_html((row.get("description") or "") + "\n" + (row.get("requirement") or "")),
            posted_at=clean_text(row.get("publish_time")),
            employment_type=clean_text(employment),
            raw=row,
        ))
    return result(spec, jobs, total=total, pages=pages, exhausted=exhausted)
