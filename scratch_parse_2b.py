import re, html, json, os
raw = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-hvdp9t87/raw"

def links(f, pat=r'href="([^"]*(?:/job/|/jobs/|jobId|/position)[^"]*)"'):
    p = os.path.join(raw, f)
    if not os.path.exists(p):
        return []
    h = open(p, encoding="utf-8", errors="ignore").read()
    return sorted(set(re.findall(pat, h)))

print("ARUP:", links("arup_jobs.html")[:30])
print()
p = os.path.join(raw, "applied_materials_sg.html")
h = open(p, encoding="utf-8", errors="ignore").read()
names = re.findall(r'"name"\s*:\s*"([^"]{5,100})"', h)
print("AMAT names:", sorted(set(names))[:40])
locs = re.findall(r'"location"\s*:\s*"([^"]{3,60})"', h)
print("AMAT locs:", sorted(set(locs))[:20])
