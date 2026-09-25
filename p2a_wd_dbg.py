#!/usr/bin/env python3
import json, sys, urllib.request, urllib.error
host, tenant, site = sys.argv[1], sys.argv[2], sys.argv[3]
base = f"https://{host}/wday/cxs/{tenant}/{site}"
hdr = {"Content-Type": "application/json", "Accept": "application/json",
       "Referer": f"https://{host}/en-US/{site}"}
def post(p):
    req = urllib.request.Request(base + "/jobs", data=json.dumps(p).encode(), headers=hdr)
    try:
        r = urllib.request.urlopen(req, timeout=40)
        return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:
        return None, str(e)[:200]
st, body = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
print("STATUS", st, "len", len(body))
d = json.loads(body)
f = [x for x in d.get("facets", []) if x.get("facetParameter") == "locationMainGroup"]
print(json.dumps(f, indent=1)[:3000])
st2, body2 = post({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "Singapore"})
print("SEARCH STATUS", st2, body2[:600])
