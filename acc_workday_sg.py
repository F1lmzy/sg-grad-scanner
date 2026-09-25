import json, sys, urllib.request, urllib.error, time

host, tenant, site = sys.argv[1], sys.argv[2], sys.argv[3]
outpath = sys.argv[4]
base = f"https://{host}.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
HDRS = {"Content-Type": "application/json", "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/128 Safari/537.36",
        "Referer": f"https://{host}.myworkdayjobs.com/en-US/{site}"}


def post(payload):
    req = urllib.request.Request(base + "/jobs", data=json.dumps(payload).encode(), headers=HDRS)
    try:
        return json.loads(urllib.request.urlopen(req, timeout=40).read().decode())
    except urllib.error.HTTPError as e:
        return {"_http_error": e.code, "_body": e.read().decode(errors="ignore")[:200]}
    except Exception as e:
        return {"_err": str(e)[:200]}


d0 = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
sg = []
def walk(facets):
    for f in facets:
        fp = f.get("facetParameter")
        for v in f.get("values", []):
            if isinstance(v, dict) and "values" in v:
                walk([v])
            elif fp == "locations" and "Singapore" in str(v.get("descriptor", "")):
                sg.append(v.get("id"))
walk(d0.get("facets", []))

seen = {}
for kw in ["associate", "graduate", "junior", "entry level", "analyst", "engineer", "developer", "software", "data", "AI"]:
    d = post({"appliedFacets": {"locations": sg}, "limit": 20, "offset": 0, "searchText": kw})
    ps = d.get("jobPostings", []) or []
    print(f"-- {kw}: total={d.get('total')} got={len(ps)}")
    for j in ps:
        p = j.get("externalPath")
        if p and p not in seen:
            seen[p] = {"title": j.get("title"), "loc": j.get("locationsText"), "posted": j.get("postedOn"), "path": p}
    time.sleep(0.3)

json.dump(list(seen.values()), open(outpath, "w"), indent=1)
print("unique", len(seen))
for v in seen.values():
    print(v["title"], "|", v["posted"], "|", v["path"])
