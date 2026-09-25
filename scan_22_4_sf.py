#!/usr/bin/env python3
"""Paginate SuccessFactors boards (Singtel, Synapxe, EY) and dump all rows.

argv[1] = run dir. Writes sf_rows.json and prints titles+dates+ids.
"""
import html as H
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

BOARDS = {
    "singtel": ("groupcareers.singtel.com", "https://groupcareers.singtel.com/search/?q=&locationsearch=Singapore"),
    "synapxe": ("careers-public-healthtech-jobs.synapxe.sg",
                "https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore"),
    "ey": ("careers.ey.com", "https://careers.ey.com/ey/search/?q=&locationsearch=Singapore"),
}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept-Language": "en-SG,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


def clean(t):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def parse(html_text, host):
    rows = []
    for m in re.finditer(r'<tr class="data-row">(.*?)</tr>', html_text, re.S):
        blk = m.group(1)
        a = re.search(r'<a[^>]+href="(/job/[^"]+)"[^>]*class="jobTitle-link"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            a = re.search(r'<a[^>]+class="jobTitle-link"[^>]+href="(/job/[^"]+)"[^>]*>(.*?)</a>', blk, re.S)
        if not a:
            continue
        url, title = a.group(1), clean(a.group(2))
        loc = re.search(r'<span class="jobLocation">(.*?)</span>', blk, re.S)
        dept = re.search(r'<span class="jobDepartment">(.*?)</span>', blk, re.S)
        date = re.search(r'<span class="jobDate">(.*?)</span>', blk, re.S)
        jid = re.search(r'/(\d+)/?$', url)
        rows.append({"title": title, "id": jid.group(1) if jid else None,
                     "url": "https://" + host + url,
                     "loc": clean(loc.group(1)) if loc else "",
                     "dept": clean(dept.group(1)) if dept else "",
                     "date": clean(date.group(1)) if date else ""})
    return rows


out = {}
for label, (host, base) in BOARDS.items():
    all_rows = []
    seen_ids = set()
    for start in range(0, 600, 25):
        url = base + (f"&startrow={start}" if start else "")
        st, body = fetch(url)
        if st != 200:
            out[label + "_error"] = f"HTTP {st} startrow={start}: {body[:150]}"
            break
        rows = parse(body, host)
        if not rows:
            break
        new = [r for r in rows if r["id"] not in seen_ids]
        for r in new:
            seen_ids.add(r["id"])
        all_rows.extend(new)
        if len(rows) < 25:
            break
    out[label] = all_rows
    print(f"== {label}: {len(all_rows)} rows", out.get(label + "_error", ""))
    for r in all_rows:
        print(f"   {r['id']} | {r['date']} | {r['loc'][:18]} | {r['dept'][:12]} | {r['title'][:95]}")

json.dump(out, open(os.path.join(RUN, "sf_rows.json"), "w"), indent=1)
print("wrote sf_rows.json")
