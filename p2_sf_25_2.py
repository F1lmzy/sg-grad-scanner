#!/usr/bin/env python3
"""Enumerate SF boards (broad link regex, paginated) + Infineon Eightfold + SocGen probe."""
import json, re, sys, urllib.request, urllib.error, ssl, time
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u, hdr=None):
    h = {"User-Agent": UA, "Accept": "text/html,application/json"}
    if hdr: h.update(hdr)
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers=h), timeout=40, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:200]
    except Exception as e:
        return 0, str(e)

def sf_rows(host, extra=""):
    rows, seen = [], set()
    for start in (0, 25, 50, 75):
        u = f"{host}/search/?q={extra}&locationsearch=Singapore&sortColumn=referencedate&sortDirection=desc&startrow={start}"
        c, b = get(u)
        if c != 200: return c, rows
        found = 0
        for m in re.finditer(r'href="([^"]*?/job/[^"]+?)"[^>]*>\s*([^<]{3,140}?)\s*<', b):
            href, title = m.group(1), m.group(2).strip()
            jid = re.search(r'/(\d{6,})/?$', href)
            key = jid.group(1) if jid else href
            if key in seen: continue
            seen.add(key); found += 1
            rows.append({"title": re.sub(r'\s+', ' ', title), "id": key, "url": href if href.startswith("http") else host + href})
        if found == 0: break
        time.sleep(0.3)
    return 200, rows

out = {}
for name, host in [("singtel", "https://groupcareers.singtel.com"),
                   ("synapxe", "https://careers-public-healthtech-jobs.synapxe.sg"),
                   ("ey", "https://careers.ey.com/ey"),
                   ("ey_global", "https://careers.ey.com/ey-global/en"),
                   ("astar", "https://careers.a-star.edu.sg"),
                   ("kpmg", "https://careers.kpmg.com.sg"),
                   ("tuvsud_sf", "https://jobs.tuvsud.com")]:
    c, rows = sf_rows(host)
    out[name] = {"http": c, "n": len(rows), "rows": rows}
    print(f"=== {name} http={c} n={len(rows)}")
    for r in rows[:60]:
        print("   ", r["title"], "|", r["id"])

# Infineon Eightfold
for dom in ["infineon.com", "jobs.infineon.com"]:
    c, b = get(f"https://jobs.infineon.com/api/pcsx/search?domain={dom}&query=graduate&start=0&location=Singapore&sort_by=timestamp")
    print("infineon pcsx", dom, c, b[:160])
    if c == 200 and b.strip().startswith("{"):
        d = json.loads(b)
        out["infineon"] = {"domain": dom, "count": d.get("data", {}).get("count"),
                           "positions": [{"name": p.get("name"), "id": p.get("id"), "posted": p.get("postedTs"),
                                          "loc": [x.get("name") if isinstance(x, dict) else x for x in (p.get("locations") or [])],
                                          "url": p.get("publicUrl") or p.get("positionUrl")} for p in d.get("data", {}).get("positions", [])]}
        for p in out["infineon"]["positions"][:40]:
            print("   INFINEON:", p["name"], "|", p["loc"], "|", p["posted"], "|", p["url"])
        break

# SocGen JSON probe
for u in ["https://careers.societegenerale.com/api/v1/jobs?country=Singapore",
          "https://careers.societegenerale.com/api/jobs?country=Singapore",
          "https://careers.societegenerale.com/en/job-offers?country=Singapore"]:
    c, b = get(u)
    print("socgen", u, c, b[:120].replace("\n", " "))
json.dump(out, open(sys.argv[1], "w"), indent=1)
