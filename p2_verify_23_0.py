#!/usr/bin/env python3
"""Verify NCS own-domain posting URL renders + Interfood vacancy locations."""
import re
import sys
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def get(url, timeout=45):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                              "Accept": "text/html;q=0.9,*/*;q=0.8"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:200]


st, body = get("https://www.ncs.co/careers/job-details/?jobSource=sm&jobId=6000000001428909")
txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))
print("NCS own-domain status:", st, "len:", len(body))
print("TEXT:", txt[:700])

st2, body2 = get("https://www.interfood.com/en/careers/all-vacancies/")
rows = re.findall(r'<a[^>]+href="(/en/careers/[^"]*vacanc[^"]*)"[^>]*>(.*?)</a>', body2, re.S | re.I)
print("\nInterfood vacancy links:", len(rows))
for h, t in rows[:20]:
    t2 = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()
    print("   ", t2[:110], "|", h[:90])
locs = sorted(set(re.findall(r"Interfood (Singapore|Russia|Netherlands|Poland)[^<]{0,40}", body2)))
print("locations flagged:", locs[:10])
