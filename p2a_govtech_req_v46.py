#!/usr/bin/env python3
"""Clean requirements-section extraction for selected GovTech postings."""
import html
import json
import re
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/128.0"}
IDS = {
    4004918201: "Data Engineer (ACRA)",
    4003992201: "Data Engineer, Data Practice",
    4004953201: "Software Engineer, Data Programme",
    4005962201: "Software Engineer (Digital Society Product)",
    4005573201: "Software Engineer, Elections Department Singapore",
    4005160201: "Software Engineer, Excellence & Performance",
    4004544201: "Software Engineer, Core Engineering Products",
    4006956201: "Software Engineer, Android, Singpass",
    4004352201: "Threat Intel Analyst",
    4005732201: "Software Engineer - Kubernetes Platform",
}
OUT = {}
for jid, title in IDS.items():
    try:
        req = urllib.request.Request(
            f"https://boards-api.greenhouse.io/v1/boards/govtech/jobs/{jid}", headers=UA)
        with urllib.request.urlopen(req, timeout=25) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        text = html.unescape(re.sub(r"<[^>]+>", " ", j.get("content") or ""))
        text = html.unescape(text)
        text = re.sub(r"\s+", " ", text)
        text = re.sub(r'(?:&nbsp;|&quot;|data-ccp-props="[^"]*")', " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        idx = text.lower().find("what we are looking for")
        tail = text[idx: idx + 900] if idx >= 0 else text[-1200:]
        OUT[jid] = {"title": title, "updated": j.get("updated_at"), "reqs": tail}
    except Exception as e:
        OUT[jid] = {"title": title, "error": f"{type(e).__name__}: {e}"}

with open("/home/kavin/.hermes/cache/scratch/sg-grad-scanner-k0khnhsn/govtech_req.json", "w") as fh:
    json.dump(OUT, fh, indent=1)
for jid, v in OUT.items():
    print("###", jid, v.get("title"), "| upd", v.get("updated"), "|", v.get("error") or "")
    print((v.get("reqs") or "")[:900])
    print()
