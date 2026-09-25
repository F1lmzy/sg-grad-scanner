#!/usr/bin/env python3
"""Analyse sweep1.json: SG + graduate/entry rows, diffed against Obsidian vault text."""
import json, re, sys, glob, os

RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-ry5pckgn"
d = json.load(open(f"{RUN}/sweep1.json"))

vault = ""
for p in ["/home/kavin/obsidian-vault/Master_List.md"] + sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")):
    vault += open(p, encoding="utf-8", errors="ignore").read()
vlow = vault.lower()

GRAD = re.compile(r"graduate|grad\b|entry[- ]level|junior|associate|fresh|trainee|campus|new college", re.I)
BAD = re.compile(r"intern|internship|contract|temporary|part[- ]time|apprentice|attachment|co-?op|casual|senior|lead\b|principal|manager|director|staff\b|architect", re.I)
SG = re.compile(r"singapore|\bsg\b", re.I)

def tracked(*tokens):
    return any(t and t.lower() in vlow for t in tokens)

print("=" * 20, "GREENHOUSE maybellquantum")
for j in d["greenhouse:maybellquantum"]["jobs"]:
    print(f"- {j['title']} | {j['loc']} | upd {j['updated']} | {j['url']}")
print()
print("=" * 20, "GREENHOUSE govtech (SG/grad rows)")
for j in d["greenhouse:govtech"]["jobs"]:
    if SG.search(j["loc"]) and GRAD.search(j["title"]):
        tr = tracked(str(j["id"]), j["title"])
        print(f"- [{'TRACKED' if tr else 'NEW?'}] {j['title']} | {j['loc']} | {j['url']}")
print()
print("=" * 20, "SmartRecruiters NCS3 (SG rows, non-tracked)")
for j in d["smartrecruiters:NCS3"]["jobs"]:
    if (j["country"] or "").lower() in ("sg", "singapore") or SG.search(j["city"] or ""):
        if GRAD.search(j["name"]) and not BAD.search(j["name"]):
            tr = tracked(j["id"], j["name"])
            print(f"- [{'TRACKED' if tr else 'NEW?'}] {j['name']} | {j['city']} | {j['released']} | {j['exp']} | {j['id']}")
print()
print("=" * 20, "GlobalFoundries SG")
for p in d["globalfoundries"]["positions"]:
    if any("Singapore" in x for x in p["loc"]):
        if GRAD.search(p["name"]) and not BAD.search(p["name"]):
            print(f"- [{'TRACKED' if tracked(p['name']) else 'NEW?'}] {p['name']} | {p['id']} | {p['url']}")
print()
for k in ["meinhardt", "circles", "bit_official", "avetics", "h2games", "talentsis", "aiper",
          "augmentus_index", "augmentus_grad", "bwoffshore"]:
    v = d[k]
    print("=" * 20, k, "http", v["http"], "len", v["len"])
    print("  TEXT:", v["text"][:900])
    if v["links"]:
        print("  LINKS:", v["links"][:20])
