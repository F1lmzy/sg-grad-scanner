#!/usr/bin/env python3
"""Phase-2A/2B raw fetches (argv[1]=run dir). Saves HTML/text for later parsing."""
import html as H
import json
import os
import re
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
RAW = os.path.join(RUN, "raw")
os.makedirs(RAW, exist_ok=True)
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

TARGETS = {
    "singtel_sf_sg.html": "https://groupcareers.singtel.com/search/?q=&locationsearch=Singapore",
    "synapxe_sf_sg.html": "https://careers-public-healthtech-jobs.synapxe.sg/search/?q=&locationsearch=Singapore",
    "ey_sf_sg.html": "https://careers.ey.com/ey/search/?q=&locationsearch=Singapore",
    "astar_sf_sg.html": "https://careers.a-star.edu.sg/search/?q=&locationsearch=Singapore",
    "hcltech_phenom_sg.html": ("https://careers.hcltech.com/search/?q=graduate&locationsearch="
                               "&searchResultView=LIST&facetFilters=%7B%22custCountryRegion%22"
                               "%3A%5B%22Singapore%22%5D%7D&pageNumber=0"),
    "exyte_phenom_sg.html": ("https://careers.exyte.net/search/?q=&locationsearch=Singapore"
                             "&searchResultView=LIST&pageNumber=0"),
    "augmentus_index.html": "https://www.augmentus.tech/careers/",
    "bit_careers_students.html": "https://www.bit.com/sg/careers-students",
    "amphenol_careers.html": "https://www.amphenol-cs.com/careers",
}
# GF Eightfold public search API
GF_API = ("https://careers.gf.com/api/apply/v2/jobs?domain=gf.com&start=0&num=100"
          "&location=Singapore&sort_by=relevance")

summary = {}


def fetch(url, timeout=45):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-SG,en;q=0.9",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


def text(t):
    t = re.sub(r"<script.*?</script>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", H.unescape(t)).strip()


for name, url in TARGETS.items():
    st, body = fetch(url)
    if st == 200:
        open(os.path.join(RAW, name), "w").write(body)
    summary[name] = {"status": st, "bytes": len(body)}
    n_rows = len(re.findall(r'href="[^"]*/job/[^"]*"', body)) if st == 200 else 0
    summary[name]["job_links"] = n_rows
    print(f"{name}: HTTP {st} bytes={len(body)} job_links={n_rows} :: {text(body)[:220] if st==200 else body[:160]}")

st, body = fetch(GF_API)
gf = {"status": st}
if st == 200:
    try:
        d = json.loads(body)
        gf["count"] = d.get("count")
        gf["positions"] = [{"name": p.get("name"), "id": p.get("id"),
                            "loc": p.get("location"), "t_create": p.get("t_create")}
                           for p in d.get("positions", [])]
    except Exception as e:  # noqa
        gf["error"] = f"parse: {e}"[:200]
        gf["head"] = body[:300]
else:
    gf["head"] = body[:300]
summary["gf_eightfold_api"] = gf
print("GF API:", st, gf.get("count"), gf.get("error") or "", gf.get("head", "")[:120])
if gf.get("positions"):
    for p in gf["positions"][:60]:
        print("   ", p["id"], "|", p["name"], "|", p["loc"])

json.dump(summary, open(os.path.join(RUN, "phase2_fetch_summary.json"), "w"), indent=1)
print("wrote", os.path.join(RUN, "phase2_fetch_summary.json"))
