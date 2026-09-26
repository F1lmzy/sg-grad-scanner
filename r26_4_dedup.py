import json, pathlib, urllib.request, sys

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0",
      "Accept": "application/json", "Origin": "https://careers.shopee.sg",
      "Referer": "https://careers.shopee.sg/"}
u = "https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=2&offset=0"
with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40) as r:
    d = json.loads(r.read().decode())
print(json.dumps(d)[:1200])

VAULT = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in VAULT.rglob('*.md')}
terms = sys.argv[1:]
for t in terms:
    hits = [str(p.relative_to(VAULT)) for p, b in blobs.items() if t.lower() in b]
    print(f"{t!r}: {len(hits)} -> {hits[:6]}")
