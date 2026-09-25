#!/usr/bin/env python3
"""Shopee workatsea list API (GET) enumeration for Singapore."""
import json, re, sys, urllib.request, urllib.error, ssl, glob, time
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
H = {"User-Agent": UA, "Accept": "application/json", "Referer": "https://careers.shopee.sg/jobs", "Origin": "https://careers.shopee.sg"}
def get(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=H), timeout=45, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, str(e)

c, b = get("https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=50&offset=0")
print("probe", c, b[:300])
jobs, offset, total = [], 0, None
while offset < 3000:
    c, b = get(f"https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=50&offset={offset}")
    if c != 200: print("ERR at", offset, c, b[:120]); break
    try:
        d = json.loads(b)
    except Exception:
        print("nonjson", b[:200]); break
    data = d.get("data") or {}
    lst = data.get("jobs") or data.get("list") or data.get("job_list") or []
    total = data.get("total")
    if offset == 0:
        print("keys", list(d.keys()), list(data.keys()), "total", total)
        print("sample", json.dumps(lst[:1])[:600])
    if not lst: break
    jobs += lst
    offset += 50
    if total and offset >= total: break
    time.sleep(0.2)
print("fetched", len(jobs))
json.dump({"total": total if jobs else None, "jobs": jobs}, open(sys.argv[1], "w"), indent=1)
vault = ""
for p in ["/home/kavin/obsidian-vault/Master_List.md"] + sorted(glob.glob("/home/kavin/obsidian-vault/Scans/*.md")):
    vault += open(p, encoding="utf-8", errors="ignore").read()
G = re.compile(r"graduate|entry|junior|associate", re.I)
B = re.compile(r"intern|senior|lead|manager|director|principal", re.I)
for j in jobs:
    nm = j.get("job_name") or j.get("name") or ""
    city = str(j.get("city_name") or j.get("city") or "")
    jid = str(j.get("job_id") or j.get("id") or "")
    if "Singapore" not in city: continue
    if G.search(nm) and not B.search(nm):
        print(f"{'TRK' if jid in vault else 'NEW'} {jid} | {nm} | {j.get('department_name')} | {j.get('level_name') or j.get('job_level')}")
