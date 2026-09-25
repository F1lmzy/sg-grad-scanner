import json, urllib.request
tenant, site = "dxctechnology", "DXCJobs"
base = f"https://{tenant}.wd1.myworkdayjobs.com/wday/cxs/{tenant}/{site}"
H = {"Content-Type": "application/json", "Accept": "application/json",
     "User-Agent": "Mozilla/5.0", "Referer": f"https://{tenant}.wd1.myworkdayjobs.com/en-US/{site}"}
req = urllib.request.Request(base + "/jobs", data=json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "Singapore"}).encode(), headers=H)
d = json.loads(urllib.request.urlopen(req, timeout=40).read().decode())
print("total", d.get("total"))
for j in d.get("jobPostings", [])[:25]:
    print(j.get("title"), "|", j.get("locationsText"), "|", j.get("externalPath"))
print("--- facets ---")
def show(fs, depth=0):
    for f in fs:
        print("  " * depth, f.get("facetParameter"), [v.get("descriptor") for v in f.get("values", [])][:12])
        for v in f.get("values", []):
            if "values" in v:
                show([v], depth + 1)
show(d.get("facets", []))
