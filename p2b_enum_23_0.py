#!/usr/bin/env python3
"""Enumerate ABeam SG board titles + Interfood vacancies list."""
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
        return e.code, e.read().decode("utf-8", "ignore")[:200]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:160]


st, body = get("https://abeamconsultingsingapore.applytojob.com/")
slugs = sorted(set(re.findall(r'/apply/[A-Za-z0-9]+/([^"\'#]+)', body)))
print(f"ABeam board status={st} titles={len(slugs)}")
for s in slugs:
    print("   ", s.replace("-", " ")[:110])

st2, body2 = get("https://www.interfood.com/en/careers/all-vacancies/")
txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body2))
print(f"\nInterfood vacancies status={st2} len={len(body2)}")
for m in re.finditer(r"(Junior|Graduate|Trainee|Singapore|Quant)[^|]{0,120}", txt):
    print("   ", m.group(0)[:150])
print("\nTEXT:", txt[:900])
