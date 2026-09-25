#!/usr/bin/env python3
"""Phase-2B manual-lookup probes: reachability of each employer's own site +
DXC Workday enumeration (run 22-6)."""
import json
import re
import socket
import sys
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
SITES = {
    "search personnel (agency)": "https://www.searchpersonnel.com.sg/",
    "xiaomi": "https://careers.xiaomi.com/",
    "abeam consulting": "https://www.abeam.com/sg/en/",
    "amphenol fci": "https://www.amphenol-cs.com/careers",
    "aiper global": "https://aiper.com/",
    "bigpoint gmbh": "https://www.bigpoint.net/jobs",
    "recruitflash (agency)": "https://www.recruitflash.com.sg/",
    "airetec": "https://www.airetec.com.sg/",
    "ilaser": "https://www.ilaser.com.sg/",
    "just talent (agency)": "https://justtalent.com.sg/",
    "k2 strategic": "https://www.k2strategic.com/",
    "h2 games": "https://www.h2games.com/jobs",
}
out = {}
for k, u in SITES.items():
    host = re.sub(r"^https?://", "", u).split("/")[0]
    rec = {"url": u, "dns": None, "status": None, "note": None}
    try:
        rec["dns"] = socket.gethostbyname(host)
    except Exception as e:  # noqa
        rec["dns"] = f"FAIL {type(e).__name__}"
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}),
                                    timeout=30) as r:
            b = r.read().decode("utf-8", "ignore")
        rec["status"] = 200
        t = re.sub(r"<script.*?</script>", " ", b, flags=re.S | re.I)
        t = re.sub(r"<[^>]+>", " ", t)
        t = re.sub(r"\s+", " ", t)
        hits = re.findall(r"[A-Za-z][A-Za-z /&-]{4,60}(?:Engineer|Developer|Graduate|Analyst|Scientist)",
                          t, re.I)
        rec["note"] = f"bodylen={len(b)} joblike={list(dict.fromkeys(hits))[:8]}"
    except urllib.error.HTTPError as e:
        rec["status"] = e.code
        rec["note"] = f"HTTP {e.code}"
    except Exception as e:  # noqa
        rec["status"] = None
        rec["note"] = f"{type(e).__name__}: {e}"[:120]
    out[k] = rec
    print(f"{k:<28} dns={rec['dns']} status={rec['status']} {rec['note']}")

# DXC Workday walk (own ATS, SG)
def cxswalk(host, tenant, site, label):
    base = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    rec = {"host": host, "site": site, "total": None, "sg": [], "error": None}
    offset = 0
    while offset < 600:
        payload = {"appliedFacets": {}, "limit": 20, "offset": offset, "searchText": "Singapore"}
        req = urllib.request.Request(base, data=json.dumps(payload).encode(),
                                     headers={"User-Agent": UA, "Content-Type": "application/json",
                                              "Referer": f"https://{host}/en-US/{site}"})
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                d = json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:  # noqa
            rec["error"] = f"{type(e).__name__}: {e}"[:150]
            break
        rec["total"] = d.get("total")
        jp = d.get("jobPostings", [])
        if not jp:
            break
        for j in jp:
            loc = (j.get("locationsText") or "")
            if "singapore" in loc.lower():
                rec["sg"].append({"title": j.get("title"), "loc": loc,
                                  "path": j.get("externalPath"), "posted": j.get("postedOn")})
        offset += 20
        if offset >= (rec["total"] or 0):
            break
    out[label] = rec
    print(f"\n[{label}] total={rec['total']} sg={len(rec['sg'])} err={rec['error']}")
    for j in rec["sg"]:
        print("   ", j["title"][:80], "|", j["posted"])


cxswalk("dxctechnology.wd1.myworkdayjobs.com", "dxctechnology", "DXCJobs", "dxc_sg")
json.dump(out, open(sys.argv[1] + "/p2b_probe.json", "w"), indent=1)
print("\nwrote p2b_probe.json")
