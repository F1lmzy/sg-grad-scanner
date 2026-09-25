#!/usr/bin/env python3
"""Filter phase2_api.json to graduate-band candidates and diff against Obsidian.

Usage: python3 p2_filter_22_6.py <RUN_DIR>
Writes <RUN_DIR>/candidates.json, prints candidate + obsidian hit counts.
"""
import json
import os
import re
import subprocess
import sys

RUN = sys.argv[1]
d = json.load(open(os.path.join(RUN, "phase2_api.json")))["sources"]

GRAD = re.compile(r"graduate|fresh grad|entry[- ]level|junior|associate|no experience|"
                  r"new college|early career|trainee", re.I)
BAD = re.compile(r"intern|co-?op|attachment|part[- ]time|temporary|casual|"
                 r"senior|principal|staff|lead\b|director|manager|head of|"
                 r"\bvp\b|fellow|distinguished|technician\b", re.I)

OBS = "/home/kavin/obsidian-vault"
TARGETS = re.compile(r"software|engineer|developer|data|machine learning|ml\b|ai\b|"
                     r"algorithm|robot|embedded|electrical|electronic|quant|"
                     r"research|computer|cyber|security|cloud|devops|automation|"
                     r"firmware|mechatronic|control|informat", re.I)

URLBUILD = {
    "rockwell_workday": lambda j: ("https://rockwellautomation.wd1.myworkdayjobs.com"
                                   "/en-US/External_Rockwell_Automation" + (j.get("path") or "")),
    "kla_workday": lambda j: ("https://kla.wd1.myworkdayjobs.com/en-US/Search" + (j.get("path") or "")),
    "alcon_workday": lambda j: ("https://alcon.wd5.myworkdayjobs.com/en-US/careers_alcon" + (j.get("path") or "")),
    "equinix_workday": lambda j: ("https://equinix.wd1.myworkdayjobs.com/External" + (j.get("path") or "")),
    "gunvor_workday": lambda j: ("https://gunvor.wd3.myworkdayjobs.com/en-US/Gunvor_Careers" + (j.get("path") or "")),
    "harbourvest_workday": lambda j: ("https://harbourvest.wd5.myworkdayjobs.com/en-US/HVP" + (j.get("path") or "")),
    "ncs_leads": lambda j: ("https://www.ncs.co/careers/job-details/?jobSource=sm&jobId=" + str(j.get("id"))),
    "abbvie_sr": lambda j: ("https://careers.abbvie.com/en/job/" + str(j.get("id"))),
    "shopee": lambda j: ("https://careers.shopee.sg/job-detail/" + str(j.get("id")) + "/1"),
    "singtel_sf": lambda j: ("https://groupcareers.singtel.com" + (j.get("path") or "")),
    "synapxe_sf": lambda j: ("https://careers-public-healthtech-jobs.synapxe.sg" + (j.get("path") or "")),
    "arup_sf": lambda j: ("https://jobs.arup.com" + (j.get("path") or "")),
}


def obs_hits(term):
    try:
        r = subprocess.run(["rg", "-c", "-i", "-F", term, OBS],
                           capture_output=True, text=True, timeout=60)
        return sum(int(x.split(":")[-1]) for x in r.stdout.strip().splitlines() if x) \
            if r.stdout.strip() else 0
    except Exception:  # noqa
        return -1


cands = []
seen = set()
for src, rec in d.items():
    jobs = rec.get("jobs") or []
    for j in jobs:
        t = (j.get("title") or "").strip()
        if not t:
            continue
        dk = (src, j.get("path") or j.get("id") or t, j.get("loc") or j.get("city"))
        if dk in seen:
            continue
        seen.add(dk)
        if not GRAD.search(t) or BAD.search(t):
            continue
        if not TARGETS.search(t):
            continue
        url = ""
        if src in URLBUILD:
            try:
                url = URLBUILD[src](j)
            except Exception:  # noqa
                url = ""
        cands.append({"source": src, "title": t, "url": url,
                      "id": j.get("id"), "loc": j.get("loc") or j.get("city"),
                      "posted": j.get("posted"), "type": j.get("type"),
                      "cat": j.get("cat"), "raw": j})

json.dump(cands, open(os.path.join(RUN, "candidates.json"), "w"), indent=1)
print("total candidates:", len(cands))
for c in cands:
    key = c["title"][:60]
    h = obs_hits(key)
    print(f"{h:>3} | {c['source']:<18} | {c['title'][:90]} | {c.get('id')} | {c.get('posted')}")
