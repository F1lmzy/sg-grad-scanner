#!/usr/bin/env python3
"""Fetch A*STAR candidate JDs (req 3186, 3300, 2887, 2644) and extract eligibility signals."""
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
    "3186": "/default/job/Electrical-&amp;-Embedded-Engineer-Diagnostics-Development-Hub-%28DxD%29-ASTAR/3186-en_GB",
    "3300": "/default/job/Mechanical-Engineer-Diagnostics-Development-Hub-%28DxD%29-ASTAR/3300-en_GB",
    "2887": "/default/job/Research-Engineer%2C-Equipment%2C-FAB%2C-IME/2887-en_GB",
    "2644": "/default/job/Manufacturing-AI-Systems-Architect/2644-en_GB",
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
        r"[^.]*?(?:years?|fresh|graduate|entry[- ]level|no experience|citizen|PR|permanent resident|diploma|bachelor|master|degree|junior)[^.]*\.",
        t, re.I)][:30]
    out[rid] = {"url": url, "http": code, "len": len(t), "text": t[:6000], "signals": sig}
    print("\n######## req", rid, code, "len", len(t))
    print("URL", url)
    for s in sig[:22]:
        print("   -", s[:240])

json.dump(out, open(RUN + "/astar_jds.json", "w"), indent=1)
print("\nWROTE astar_jds.json")
