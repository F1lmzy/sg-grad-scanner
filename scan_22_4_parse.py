#!/usr/bin/env python3
"""Parse SF/phenom/augmentus/bit raw HTML saved by scan_22_4_fetch.py (argv[1]=run dir)."""
import html as H
import json
import os
import re
import sys

RUN = sys.argv[1]
RAW = os.path.join(RUN, "raw")
out = {}


def load(name):
    p = os.path.join(RAW, name)
    if not os.path.exists(p):
        return ""
    return open(p, encoding="utf-8", errors="ignore").read()


def clean(t):
    return re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", t))).strip()


def sf_rows(name, host):
    h = load(name)
    rows = []
    # SF job tiles: <li class="job-tile job-id-123"> ... <a href="/job/Title/123/"> ...
    for m in re.finditer(r'<a[^>]+class="[^"]*jobTitle-link[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                         h, re.S):
        rows.append({"url": "https://" + host + m.group(1), "title": clean(m.group(2))})
    if not rows:
        for m in re.finditer(r'<a[^>]+href="(/job/[^"]+)"[^>]*>(.*?)</a>', h, re.S):
            rows.append({"url": "https://" + host + m.group(1), "title": clean(m.group(2))})
    # locations/dates from tile blocks
    locs = re.findall(r'class="[^"]*jobLocation[^"]*"[^>]*>(.*?)<', h, re.S)
    dates = re.findall(r'class="[^"]*jobDate[^"]*"[^>]*>(.*?)<', h, re.S)
    seen = []
    for r in rows:
        if r["title"] and r not in seen:
            seen.append(r)
    return {"n": len(seen), "rows": seen[:100],
            "locs": [clean(x) for x in locs][:60],
            "dates": [clean(x) for x in dates][:60]}


out["singtel_sf"] = sf_rows("singtel_sf_sg.html", "groupcareers.singtel.com")
out["synapxe_sf"] = sf_rows("synapxe_sf_sg.html", "careers-public-healthtech-jobs.synapxe.sg")
out["ey_sf"] = sf_rows("ey_sf_sg.html", "careers.ey.com")

# augmentus careers links
h = load("augmentus_index.html")
out["augmentus_links"] = sorted(set(re.findall(r'href="(/careers/[^"#]+)"', h))) or \
    sorted(set(re.findall(r'href="(https://www\.augmentus\.tech/careers/[^"#]+)"', h)))
# job titles/JSON-LD maybe
out["augmentus_titles"] = sorted(set(re.findall(r'"title"\s*:\s*"([^"]{4,80})"', h)))[:40]

# bit.com students text
h = load("bit_careers_students.html")
t = clean(re.sub(r"<script.*?</script>", " ", h, flags=re.S | re.I))
i = t.lower().find("graduate")
out["bit_text"] = t[:2500]
out["bit_grad_ctx"] = t[max(0, i - 300): i + 1500] if i >= 0 else ""

# hcltech phenom: look for embedded JSON job data
h = load("hcltech_phenom_sg.html")
out["hcltech_embedded"] = sorted(set(re.findall(r'"jobTitle"\s*:\s*"([^"]+)"', h)))[:60]
out["hcltech_links"] = sorted(set(re.findall(r'href="(/job/[^"]+)"', h)))[:60]

h = load("exyte_phenom_sg.html")
out["exyte_embedded"] = sorted(set(re.findall(r'"jobTitle"\s*:\s*"([^"]+)"', h)))[:60]
out["exyte_links"] = sorted(set(re.findall(r'href="(/job/[^"]+)"', h)))[:60]

json.dump(out, open(os.path.join(RUN, "parsed2.json"), "w"), indent=1)
for k, v in out.items():
    if isinstance(v, dict):
        print("==", k, "n=", v["n"])
        for r in v["rows"][:50]:
            print("   ", r["title"], "|", r["url"])
        if v.get("locs"):
            print("    locs:", v["locs"][:10])
    else:
        print("==", k, "->", str(v)[:600])
