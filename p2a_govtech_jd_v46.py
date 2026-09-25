#!/usr/bin/env python3
"""Fetch GovTech JD details for candidate entry-band roles; flag years/entry language."""
import html
import json
import re
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/128.0"}
IDS = {
    4004544201: "Software Engineer, Core Engineering Products",
    4004953201: "Software Engineer, Data Programme",
    4003804201: "Software Engineer (DevOps), TIC",
    4005962201: "Software Engineer (Digital Society Product)",
    4005573201: "Software Engineer, Elections Department Singapore",
    4005160201: "Software Engineer, Excellence & Performance",
    4006311201: "Software Engineer, Experimental Systems and Technology Lab",
    4005406201: "Software Engineer (GASP)",
    4005732201: "Software Engineer - Kubernetes Platform",
    4003973201: "Software Engineer, Ministry of Law",
    4001215201: "Software Engineer, Singpass",
    4005734201: "Software Engineer - Storage Infrastructure",
    4005077201: "Software Engineer, TradeNet",
    4006956201: "Software Engineer, Android, Singpass",
    4004918201: "Data Engineer (ACRA)",
    4003992201: "Data Engineer, Data Practice",
    4007032201: "Platform Infrastructure Engineer, AISO",
    4006922201: "Platform Infrastructure Engineer, STB",
    4006793201: "Cybersecurity Engineer, BCA",
    4004149201: "Systems Engineer, Physics & Simulation",
    4004352201: "Threat Intel Analyst",
}
PAT = re.compile(r"[^.]*\b(\d+\s*[-–to]{1,3}\s*\d*\s*\+?\s*year|\d+\+?\s*years?|fresh grad|entry[- ]level|recent graduate|no experience|internship experience)[^.]*\.", re.I)
OUT = {}
for jid, title in IDS.items():
    try:
        req = urllib.request.Request(
            f"https://boards-api.greenhouse.io/v1/boards/govtech/jobs/{jid}", headers=UA)
        with urllib.request.urlopen(req, timeout=25) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        text = html.unescape(re.sub(r"<[^>]+>", " ", j.get("content") or ""))
        text = re.sub(r"\s+", " ", text)
        hits = [m.group(0).strip()[:220] for m in PAT.finditer(text)]
        OUT[jid] = {"title": title, "live_title": j.get("title"),
                    "updated": j.get("updated_at"), "len": len(text), "hits": hits[:6]}
    except Exception as e:
        OUT[jid] = {"title": title, "error": f"{type(e).__name__}: {e}"}

with open("/home/kavin/.hermes/cache/scratch/sg-grad-scanner-k0khnhsn/govtech_jd.json", "w") as fh:
    json.dump(OUT, fh, indent=1)
for jid, v in OUT.items():
    print(jid, "|", v.get("live_title"), "| upd", v.get("updated"), "|", (v.get("error") or ""))
    for h in v.get("hits", []):
        print("    -", h)
