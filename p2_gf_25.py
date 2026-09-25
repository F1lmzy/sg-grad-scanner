#!/usr/bin/env python3
"""GlobalFoundries SG full enumeration + vault diff by id."""
import json, re, sys, urllib.request, urllib.error, ssl, glob, datetime
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=45, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except Exception as e:
        return 0, str(e)

vault = ""
for p in ["/home/kavin/obsidian-vault/Master_List.md"] + sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")):
    vault += open(p, encoding="utf-8", errors="ignore").read()

rows, start = [], 0
while start < 400:
    c, b = get(f"https://careers.gf.com/api/pcsx/search?domain=globalfoundries.com&query=&start={start}&location=Singapore&sort_by=timestamp")
    if c != 200 or not b.strip().startswith("{"): print("ERR", c, b[:150]); break
    d = json.loads(b)
    ps = d.get("data", {}).get("positions", [])
    if not ps: break
    rows += ps
    if len(ps) < 10: break
    start += 10
print("GF SG positions:", len(rows))
G = re.compile(r"graduate|entry|junior|associate|fresh|trainee|analyst", re.I)
B = re.compile(r"senior|sr\.|snr|lead|manager|director|principal|staff", re.I)
for p in rows:
    nm, pid, ts = p.get("name"), p.get("id"), p.get("postedTs")
    dt = datetime.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d") if ts else "?"
    fresh = dt >= "2026-09-10"
    if G.search(nm) and not B.search(nm):
        tracked = str(pid) in vault
        print(f"{'TRK' if tracked else 'NEW'} {dt} | {nm} | {pid} | {p.get('positionUrl')}")
print("--- newest 12 by date ---")
for p in sorted(rows, key=lambda x: -(x.get("postedTs") or 0))[:12]:
    dt = datetime.datetime.utcfromtimestamp(p["postedTs"]).strftime("%Y-%m-%d") if p.get("postedTs") else "?"
    print(dt, "|", p.get("name"), "|", p.get("id"))
