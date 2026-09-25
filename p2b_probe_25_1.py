#!/usr/bin/env python3
"""Phase-2B: own-portal reachability + enumerability checks for manual-lookup leads."""
import json
import os
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/126.0 Safari/537.36")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def req(url, headers=None, data=None, timeout=30):
    h = {"User-Agent": UA, "Accept": "text/html,application/json,*/*"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, data=data, headers=h)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


TARGETS = [
    ("Search Personnel", "https://www.searchpersonnel.com.sg/"),
    ("ABeam Consulting", "https://www.abeam.com/sg/en/careers/"),
    ("Infineon Technologies", "https://jobs.infineon.com/careers?location=Singapore"),
    ("Xiaomi Technology", "https://careers.xiaomi.com/"),
    ("Bigpoint GmbH", "https://www.bigpoint.net/jobs"),
    ("Amphenol FCI", "https://www.amphenol-cs.com/careers.html"),
    ("Accenture Southeast Asia", "https://www.accenture.com/sg-en/careers/jobsearch?jk=graduate"),
    ("Applied Materials South East Asia", "https://jobs.appliedmaterials.com/search-jobs?k=&l=Singapore"),
    ("Airetec", "https://www.airetec.com.sg/careers"),
    ("A*STAR Research Entities", "https://careers.a-star.edu.sg/search/?q=junior"),
    ("Interfood Group", "https://www.interfoodgroup.com/jobs/"),
    ("JPMorganChase", "https://careers.jpmorgan.com/global/en/students/programs"),
]

out = {}
for name, url in TARGETS:
    code, body = req(url)
    ok = code == 200 and len(body) > 3000
    low = (body or "").lower()
    out[name] = {"url": url, "http": code, "bytes": len(body or ""),
                 "has_job_words": any(w in low for w in ("apply", "vacanc", "job")),
                 "ok": ok}
    print(f"{name:34s} http={code} bytes={len(body or ''):>7} jobwords={out[name]['has_job_words']} ok={ok}")

json.dump(out, open(os.path.join(RUN, "p2b-probe.json"), "w"), indent=1, sort_keys=True)
