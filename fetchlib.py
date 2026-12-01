#!/usr/bin/env python3
"""Shared fetch helpers for the sg-grad-scanner cron run.

Direct HTTP where the source is an API; browser (webtools.py) only where the
source is a JS SPA or blocks plain clients. Nothing here interpolates external
text into a shell.
"""
import json
import re
import subprocess
import sys
import time
import urllib.parse
from pathlib import Path

import requests

JOBSCAN = Path("/home/kavin/jobscan")
UA = ("Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0")
HEADERS = {
    "User-Agent": UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

TAG_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
BR_RE = re.compile(r"<(br|/p|/div|/li|/tr|/h[1-6])[^>]*>", re.I)
ANY_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"[ \t\xa0]+")


def strip_html(html: str) -> str:
    """HTML -> visible-ish text. Good enough for reading JD bodies."""
    if not html:
        return ""
    html = TAG_RE.sub(" ", html)
    html = BR_RE.sub("\n", html)
    html = ANY_RE.sub("", html)
    import html as _h
    html = _h.unescape(html)
    lines = [WS_RE.sub(" ", l).strip() for l in html.split("\n")]
    return "\n".join(l for l in lines if l)


def get(url, headers=None, timeout=30, method="GET", json_body=None, data=None):
    h = dict(HEADERS)
    if headers:
        h.update(headers)
    try:
        r = requests.request(method, url, headers=h, timeout=timeout,
                             json=json_body, data=data, allow_redirects=True)
        return r.status_code, r.text
    except Exception as e:  # noqa: BLE001
        return None, f"ERROR {type(e).__name__}: {e}"


def get_json(url, headers=None, timeout=30):
    st, tx = get(url, headers=headers, timeout=timeout)
    if st != 200:
        return st, None, tx[:400] if tx else ""
    try:
        return st, json.loads(tx), ""
    except Exception as e:  # noqa: BLE001
        return st, None, f"JSONDecodeError {e}: {tx[:200]}"


def browser_fetch(url, out_path, timeout=180):
    """Render with the browser tool. Returns (ok, note)."""
    cmd = [sys.executable, str(JOBSCAN / "webtools.py"), "--timeout", str(timeout),
           "fetch", "--url", url, "--out", str(out_path)]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 60)
    except subprocess.TimeoutExpired:
        return False, "browser timeout"
    if p.returncode != 0:
        return False, f"browser rc={p.returncode} {(p.stderr or '')[:200]}"
    return True, "ok"


def workday_jobs(host, tenant, site, search_text="Singapore", limit=20, offset=0,
                 applied_facets=None):
    """Workday CXS search. Returns (status, payload_dict_or_None, note)."""
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    body = {"appliedFacets": applied_facets or {}, "limit": limit,
            "offset": offset, "searchText": search_text}
    try:
        r = requests.post(url, headers={
            "User-Agent": UA,
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Referer": f"https://{host}/en-US/{site}",
        }, json=body, timeout=40)
    except Exception as e:  # noqa: BLE001
        return None, None, f"ERROR {type(e).__name__}: {e}"
    if r.status_code != 200:
        return r.status_code, None, r.text[:300]
    try:
        return 200, r.json(), ""
    except Exception as e:  # noqa: BLE001
        return 200, None, f"JSONDecodeError {e}: {r.text[:200]}"


def workday_all(host, tenant, site, search_text="Singapore", cap=1200, page=20):
    """Page through a Workday CXS search. Returns (rows, notes).

    Workday reports total=0 on pages after the first for several tenants, so the
    first non-zero total is kept as the authority; pages are walked until the
    batch comes back empty or that total is reached.
    """
    rows, notes, off = [], [], 0
    total = None
    while off < cap:
        st, js, note = workday_jobs(host, tenant, site, search_text, page, off)
        if st != 200 or js is None:
            notes.append(f"offset {off}: HTTP {st} {note}")
            break
        batch = js.get("jobPostings") or []
        rows.extend(batch)
        reported = js.get("total")
        if total is None and isinstance(reported, int) and reported > 0:
            total = reported
        if not batch:
            break
        if total is not None and len(rows) >= total:
            break
        off += page
        time.sleep(0.2)
    return rows, notes


def greenhouse_board(slug):
    return get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")


def greenhouse_job(slug, job_id):
    return get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs/{job_id}")


def lever_board(slug):
    return get_json(f"https://api.lever.co/v0/postings/{slug}?mode=json")


def workable_board(slug):
    return get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")


def breezy_board(slug):
    return get_json(f"https://{slug}.breezy.hr/json")


SG_RE = re.compile(r"singapore|\bSG\b|\bSGP\b", re.I)


def is_sg(text):
    return bool(SG_RE.search(text or ""))


def write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    print(json.dumps({"helpers": ["get", "get_json", "strip_html", "browser_fetch",
                                  "workday_all", "greenhouse_board", "greenhouse_job",
                                  "lever_board", "workable_board", "breezy_board"]}))
