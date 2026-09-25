#!/usr/bin/env python3
"""Parse saved raw HTML from Phase 2A fetches into structured job rows."""
import json, os, re, sys, html

RUN = sys.argv[1]
raw = os.path.join(RUN, "raw")
out = {}

# --- SuccessFactors style boards ---
def parse_sf(fname, host):
    p = os.path.join(raw, fname)
    if not os.path.exists(p):
        return None
    h = open(p, encoding="utf-8", errors="ignore").read()
    rows = []
    # job rows: <a href="/job/Title/12345/" ...>title</a> often with location in sibling
    for m in re.finditer(r'<a[^>]+href="(/job/[^"]+)"[^>]*>(.*?)</a>', h, re.S):
        url, body = m.group(1), m.group(2)
        t = re.sub(r"<[^>]+>", " ", body)
        t = html.unescape(re.sub(r"\s+", " ", t)).strip()
        if t:
            rows.append({"title": t, "url": "https://" + host + url})
    # dates/locations from table cells
    cells = re.findall(r'<td[^>]*>(.*?)</td>', h, re.S)
    cells = [html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c))).strip() for c in cells]
    return {"rows": rows, "cells": cells[:200]}


for fname, host in [("singtel_sf_sg.html", "groupcareers.singtel.com"),
                    ("synapxe_sf_sg.html", "careers-public-healthtech-jobs.synapxe.sg"),
                    ("ey_sf_sg.html", "careers.ey.com"),
                    ("astar_sf_grad.html", "careers.a-star.edu.sg")]:
    out[fname] = parse_sf(fname, host)

# --- Augmentus careers index ---
p = os.path.join(raw, "augmentus_index.html")
if os.path.exists(p):
    h = open(p, encoding="utf-8", errors="ignore").read()
    links = sorted(set(re.findall(r'href="(https://www\.augmentus\.tech/careers/[^"#]+)"', h)))
    out["augmentus_links"] = links

# --- blocktech ---
p = os.path.join(raw, "blocktech_careers.html")
if os.path.exists(p):
    h = open(p, encoding="utf-8", errors="ignore").read()
    links = sorted(set(re.findall(r'href="([^"]*(?:careers|jobs|job|position)[^"]*)"', h, re.I)))
    out["blocktech_links"] = [l for l in links if len(l) < 200][:60]

# --- bit.com students ---
p = os.path.join(raw, "bit_careers_students.html")
if os.path.exists(p):
    h = open(p, encoding="utf-8", errors="ignore").read()
    txt = re.sub(r"<script.*?</script>", " ", h, flags=re.S | re.I)
    txt = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", txt)))
    i = txt.lower().find("graduate")
    out["bit_text"] = txt[:4000]
    out["bit_grad_ctx"] = txt[max(0, i - 200): i + 2000] if i >= 0 else ""

# --- exyte phenom embedded state ---
p = os.path.join(raw, "exyte_phenom_search.html")
if os.path.exists(p):
    h = open(p, encoding="utf-8", errors="ignore").read()
    out["exyte_hits"] = sorted(set(re.findall(r'"jobTitle"\s*:\s*"([^"]+)"', h)))[:50]
    out["exyte_locs"] = sorted(set(re.findall(r'"location"\s*:\s*"([^"]+)"', h)))[:50]

# --- gf eightfold ---
p = os.path.join(raw, "gf_eightfold_sg.html")
if os.path.exists(p):
    h = open(p, encoding="utf-8", errors="ignore").read()
    out["gf_titles"] = sorted(set(re.findall(r'"name"\s*:\s*"([^"]{5,120})"', h)))[:60]

json.dump(out, open(os.path.join(RUN, "parsed_static.json"), "w"), indent=1)
for k, v in out.items():
    if isinstance(v, dict):
        print("==", k, "rows:", len(v.get("rows", [])), "cells:", len(v.get("cells", [])))
        for r in v.get("rows", [])[:40]:
            print("   ", r["title"], "|", r["url"])
    else:
        print("==", k, "->", str(v)[:800])
