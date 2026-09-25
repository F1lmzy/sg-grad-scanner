#!/usr/bin/env python3
"""Fetch A*STAR q=graduate candidate JDs and extract eligibility signals."""
import json
import re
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

REQS = {
    "688": "/default/job/Robotics-Software-Engineer-%28ROS-I-Embodied-AI%29%2C-ARTC/688-en_GB",
    "822": "/default/job/Research-Engineer-%28ARDATI%29%2C-SIMTech/822-en_GB",
    "2862": "/default/job/Research-Engineer%2C-Process-Module-Development%2C-APM%2C-IME/2862-en_GB",
    "1749": "/default/job/Biophysical-Engineer-Diagnostics-Development-Hub-%28DxD%29-ASTAR/1749-en_GB",
    "3210": "/default/job/Senior-Research-Engineer-%28AIC%29%2C-SIMTech/3210-en_GB",
    "3211": "/default/job/Associate-Senior-Associate%2C-Digitalisation/3211-en_GB",
    "2955": "/default/job/Research-Officer%2C-BTI/2955-en_GB",
    "3220": "/default/job/Associate%2C-Scholar-Development-and-Deployment/3220-en_GB",
}


def clean(s):
    t = re.sub(r"<script.*?</script>", " ", s, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("&amp;", "&").replace("&nbsp;", " ").replace("&#39;", "'")
    return re.sub(r"\s+", " ", t).strip()


out = {}
for rid, path in REQS.items():
    url = "https://careers.a-star.edu.sg" + path
    try:
        resp = urllib.request.urlopen(urllib.request.Request(
            url, headers={"User-Agent": UA, "Accept": "text/html"}), timeout=45, context=CTX)
        code, body = resp.getcode(), resp.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        code, body = 0, f"{type(e).__name__}: {e}"
    t = clean(body if isinstance(body, str) else "")
    sig = [s.strip() for s in re.findall(
        r"[^.]*?(?:years?|fresh|graduate|entry[- ]level|no experience|citizen|PR|permanent resident|diploma|bachelor|master|phd|degree|junior|fresher)[^.]*\.",
        t, re.I)][:30]
    out[rid] = {"url": url, "http": code, "len": len(t), "text": t[:5000], "signals": sig}
    print("\n######## req", rid, code, "len", len(t))
    for s in sig[:18]:
        print("   -", s[:230])

json.dump(out, open(RUN + "/astar_jds2.json", "w"), indent=1)
print("\nWROTE astar_jds2.json")
