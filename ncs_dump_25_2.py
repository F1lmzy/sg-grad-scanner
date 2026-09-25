import json, pathlib, re
RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-9gmc4ggb"
d = json.load(open(RUN + "/ncs_jds.json"))
t = d["RQ26-01423-1-1"]["text"]
t = t.replace("&#xa0;", " ").replace("\\u202f", " ").replace("\\u2019", "'")
print("ID", d["RQ26-01423-1-1"]["id"])
print("URL", d["RQ26-01423-1-1"]["url"])
print("OWN", d["RQ26-01423-1-1"]["own_url"])
print(re.sub(r"\s+", " ", t))
print("\n\n=== vault dedup for this candidate ===")
V = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in V.rglob('*.md')}
for term in ["6000000001287638", "cyber security development engineer", "day 1 role",
             "day1", "vulnerability", "insightvm", "nexpose", "cspm"]:
    hits = [str(p.relative_to(V)) for p, b in blobs.items() if term in b]
    print(f"{term!r}: {len(hits)} -> {hits[:6]}")
