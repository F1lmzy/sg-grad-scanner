#!/usr/bin/env python3
"""Probe Interfood careers + ABeam Singapore board for SG entry roles."""
import json
import re
import sys
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
out = {}


def get(url, timeout=40):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                              "Accept": "text/html,application/json;q=0.9,*/*;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:200]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:160]


for label, url in {
    "interfood": "https://www.interfood.com/careers",
    "interfood_jobs": "https://www.interfood.com/vacancies",
    "abeam_sg": "https://abeamconsultingsingapore.applytojob.com/",
    "abeam_sg2": "https://abeamconsultingsingapore.applytojob.com/apply",
}.items():
    st, body = get(url)
    txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))
    links = sorted(set(re.findall(r'href="([^"]+)"', body)))
    jobs = [l for l in links if re.search(r"job|position|vacanc|apply", l, re.I)]
    out[label] = {"status": st, "len": len(body), "job_links": jobs[:15], "text": txt[:600]}
    print(f"\n[{label}] status={st} len={len(body)} joblinks={len(jobs)}")
    print("   ", txt[:400])
    for l in jobs[:12]:
        print("    L", l[:140])
    # SG + junior signals
    for m in re.finditer(r"(Singap|Junior|Graduate|Entry|Quant)", body, re.I):
        s = max(0, m.start() - 80)
        print("    HIT:", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body[s:m.end() + 120]))[:200])
        break

json.dump(out, open(sys.argv[1] + "/p2b_probe2.json", "w"), indent=1)
print("\nwrote p2b_probe2.json")
