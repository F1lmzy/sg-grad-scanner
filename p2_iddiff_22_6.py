#!/usr/bin/env python3
"""ID-based diff for run 2026-09-22-6: check every enumerated SG grad-band row
against the Obsidian vault by posting ID and by title; print untracked rows."""
import json
import re
import subprocess
import sys

RUN = sys.argv[1]
d = json.load(open(RUN + "/phase2_api.json"))["sources"]
OBS = "/home/kavin/obsidian-vault"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

GRAD = re.compile(r"graduate|fresh grad|entry[- ]level|junior|associate|no experience|"
                  r"new college|early career|trainee", re.I)
BAD = re.compile(r"intern|co-?op|attachment|part[- ]time|temporary|casual|senior|"
                  r"principal|staff|lead\b|director|manager|head of|\bvp\b|fellow|"
                  r"distinguished", re.I)
TARGETS = re.compile(r"software|engineer|developer|data|machine learning|\bml\b|\bai\b|"
                     r"algorithm|robot|embedded|electrical|electronic|quant|research|"
                     r"computer|cyber|security|cloud|devops|automation|firmware|"
                     r"mechatronic|control|informat|network|optical", re.I)


def rg(term):
    try:
        r = subprocess.run(["rg", "-c", "-i", "-F", term, OBS],
                           capture_output=True, text=True, timeout=40)
        s = r.stdout.strip()
        return sum(int(x.split(":")[-1]) for x in s.splitlines() if x) if s else 0
    except Exception:  # noqa
        return -1


def jobid(src, j):
    """Extract a stable posting id for vault lookup."""
    p = j.get("path") or ""
    m = re.search(r"/(\d{6,})(?:/)?$", p)
    if m:
        return m.group(1)
    if j.get("id"):
        return str(j["id"])
    return ""


def url(src, j):
    p = j.get("path") or ""
    bases = {
        "rockwell_workday": "https://rockwellautomation.wd1.myworkdayjobs.com/en-US/External_Rockwell_Automation",
        "kla_workday": "https://kla.wd1.myworkdayjobs.com/en-US/Search",
        "alcon_workday": "https://alcon.wd5.myworkdayjobs.com/en-US/careers_alcon",
        "equinix_workday": "https://equinix.wd1.myworkdayjobs.com/External",
        "gunvor_workday": "https://gunvor.wd3.myworkdayjobs.com/en-US/Gunvor_Careers",
        "harbourvest_workday": "https://harbourvest.wd5.myworkdayjobs.com/en-US/HVP",
        "singtel_sf": "https://groupcareers.singtel.com",
        "synapxe_sf": "https://careers-public-healthtech-jobs.synapxe.sg",
        "arup_sf": "https://jobs.arup.com",
    }
    if src in bases:
        return bases[src] + p
    if src == "ncs_leads":
        return "https://www.ncs.co/careers/job-details/?jobSource=sm&jobId=" + str(j.get("id"))
    if src == "shopee":
        return "https://careers.shopee.sg/job-detail/" + str(j.get("id")) + "/1"
    if src == "rtx_phenom":
        return "https://careers.rtx.com/global/en/job/" + str(j.get("id"))
    if src == "cisco_phenom":
        return "https://careers.cisco.com/global/en/job/" + str(j.get("id"))
    if src == "exyte_phenom":
        return "https://careers.exyte.net/global/en/job/" + str(j.get("id"))
    return ""


rows = []
seen = set()
for src, rec in d.items():
    for j in jobs_iter if False else (rec.get("jobs") or []):
        t = (j.get("title") or "").strip()
        if not t:
            continue
        jid = jobid(src, j)
        dk = (src, jid, t)
        if dk in seen:
            continue
        seen.add(dk)
        if not GRAD.search(t) or BAD.search(t) or not TARGETS.search(t):
            continue
        rows.append({"src": src, "title": t, "jid": jid, "url": url(src, j),
                     "posted": j.get("posted"), "loc": j.get("loc") or j.get("city"),
                     "type": j.get("type")})

new = []
for r in rows:
    id_hits = rg(r["jid"]) if r["jid"] else 0
    title_hits = rg(r["title"][:52])
    r["id_hits"] = id_hits
    r["title_hits"] = title_hits
    if id_hits == 0:
        new.append(r)

print("grad-band rows enumerated:", len(rows))
print("rows whose posting ID is NOT in the vault:", len(new))
for r in sorted(new, key=lambda x: (x["src"], x["title"])):
    print(f"  [{r['src']}] {r['title'][:88]} | id={r['jid']} | titlehits={r['title_hits']} "
          f"| {r['loc']} | {r['type']} | {r['posted']}")
json.dump({"rows": rows, "untracked_ids": new},
          open(RUN + "/diff.json", "w"), indent=1)
