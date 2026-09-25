import json, sys, re
RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-9gmc4ggb"
d = json.load(open(RUN + "/boards.json"))

print("=== GLOBALFOUNDRIES newest SG ===")
for r in d["globalfoundries"]["rows"][:25]:
    print(" ", r["posted"], "|", r["id"], "|", r["t"], "|", r["loc"])

print("\n=== INFINEON SG ===")
for r in d["infineon"]["rows"][:30]:
    print(" ", r["posted"], "|", r["id"], "|", r["t"])

print("\n=== NCS SG newest (by released) ===")
sg = [j for j in d["ncs"]["jobs"] if (j.get("country") or "").lower().startswith("singapore")]
sg.sort(key=lambda j: (j.get("released") or ""), reverse=True)
print("ncs sg rows:", len(sg), "total", d["ncs"]["totalFound"])
for j in sg[:25]:
    print(" ", j["released"], "|", j["id"], "|", j["name"], "|", j["type"], "|", j["exp"], "|", j["dept"])

for lab in ["singtel", "synapxe", "ey", "kpmg"]:
    print(f"\n=== {lab} ({d[lab]['n']} parsed) ===")
    for j in d[lab]["jobs"][:50]:
        print("   ", j["id"], "|", j["title"])

for lab in ["rockwell", "dbs", "mbs", "pwc", "accenture", "ntu"]:
    print(f"\n=== {lab} rows ===")
    for r in d[lab].get("rows", [])[:40]:
        print("   ", r.get("posted"), "|", r.get("t"), "|", r.get("path"), "|", r.get("loc"))

for lab in ["exyte", "hcltech", "rtx", "applied"]:
    print(f"\n=== {lab} phenom ===")
    v = d[lab]
    print("   http", v.get("http"), "n", v.get("n"))
    for j in (v.get("jobs") or [])[:25]:
        print("    -", j["title"], j["path"])
    if v.get("head"):
        print("   HEAD:", v["head"][:300])

print("\n=== SHOPEE ===")
print(json.dumps({k: v for k, v in d["shopee"].items() if k != "rows"}, indent=1)[:500])
for r in (d["shopee"].get("rows") or [])[:20]:
    print("   ", r)

print("\n=== TIKTOK/BD/GOLDMAN ===")
for k in ["tiktok", "bytedance", "goldman"]:
    print(k, d[k]["http"], str(d[k].get("head"))[:300])

for lab in ["h2games", "talentsis", "aiper", "avetics", "bwoffshore", "bit", "augmentus", "amphenol", "arup", "astar"]:
    v = d.get(lab, {})
    print(f"\n=== {lab} http={v.get('http')} len={v.get('len')} ===")
    print("   text:", str(v.get("text"))[:600])
    if v.get("links"):
        print("   links:", v["links"][:12])
