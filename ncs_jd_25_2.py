#!/usr/bin/env python3
"""Deep-dive JDs for the two NCS candidates + vault dedup for their ids."""
import json
import pathlib
import re
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def get(url, timeout=45):
    try:
        resp = urllib.request.urlopen(urllib.request.Request(
            url, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:300]
    except Exception as e:  # noqa
        return 0, f"{type(e).__name__}: {e}"


def clean(s):
    t = re.sub(r"<[^>]+>", " ", s)
    t = t.replace("&#xa0;", " ").replace("\\u202f", " ").replace("\\u2013", "-")
    return re.sub(r"\s+", " ", t).strip()


jobs, off = [], 0
while off < 600:
    code, body = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings?limit=100&offset={off}")
    if code != 200:
        break
    c = json.loads(body).get("content", [])
    if not c:
        break
    jobs += c
    off += 100

want = {}
for j in jobs:
    ref = j.get("refNumber") or ""
    nm = j.get("name") or ""
    if ref in ("REF1866H", "RQ26-01423-1-1", "REF1427K"):
        want[ref] = j
    elif "Tenable and Rapid7" in nm and "entry" not in want:
        want.setdefault("RQ26-01423-1-1", j)

out = {}
for ref, j in want.items():
    pid = j["id"]
    code, body = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings/{pid}")
    d = json.loads(body) if code == 200 else {}
    sections = (d.get("jobAd") or {}).get("sections") or {}
    txt = clean(json.dumps(sections))
    out[ref] = {
        "id": pid, "name": d.get("name") or j.get("name"), "ref": d.get("refNumber"),
        "released": d.get("releasedDate"),
        "location": (d.get("location") or {}).get("fullLocation"),
        "country": (d.get("location") or {}).get("country"),
        "type": (d.get("typeOfEmployment") or {}).get("label"),
        "exp": (d.get("experienceLevel") or {}).get("label"),
        "dept": (d.get("department") or {}).get("label"),
        "url": f"https://jobs.smartrecruiters.com/NCS3/{pid}",
        "own_url": f"https://www.ncs.co/careers/job-details/?jobSource=sm&jobId={pid}",
        "text": txt,
        "signals": [s.strip() for s in re.findall(
            r"[^.]*?(?:years?|fresh|graduate|entry[- ]level|no experience|citizen|PR|permanent resident|diploma|bachelor|degree)[^.]*\.",
            txt, re.I)][:25],
    }
    print("\n########", ref, out[ref]["name"], "|", out[ref]["released"], "|", out[ref]["type"], "|", out[ref]["exp"], "|", out[ref]["location"], "|", out[ref]["country"])
    print("URL:", out[ref]["url"])
    for s in out[ref]["signals"]:
        print("   -", s[:230])
    print("   TEXT TAIL:", txt[-1200:])

json.dump(out, open(RUN + "/ncs_jds.json", "w"), indent=1)

# vault dedup
V = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in V.rglob('*.md')}
for t in ["ref1866h", "rq26-01423", "tenable", "rapid7", "hrsd", "servicenow developer",
          "low-code engineer", "vulnerability management"]:
    hits = [str(p.relative_to(V)) for p, b in blobs.items() if t in b]
    print(f"DEDUP {t!r}: {len(hits)} -> {hits[:6]}")
