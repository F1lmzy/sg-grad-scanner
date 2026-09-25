#!/usr/bin/env python3
"""Dump GIC SG job links and Espressif graduate job titles."""
import re
import ssl
import urllib.request

CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def get(u):
    r = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    return urllib.request.urlopen(r, timeout=35, context=CTX).read().decode("utf-8", "ignore")


b = get("https://careers.gic.com.sg/search/?q=&locationsearch=Singapore")
seen = []
for m in re.finditer(r'href="(/job/[^"]+)"', b):
    if m.group(1) not in seen:
        seen.append(m.group(1))
print("GIC SG jobs:", len(seen))
for s in seen:
    print("  ", s)

e = get("https://www.espressif.com/en/join-us/job-search?field_job_classification_tid%5B0%5D=2563")
print("\nEspressif graduate-classification titles:")
for m in re.finditer(r'href="(/en/join-us/job-search/[^"]+)"[^>]*>([^<]{0,90})', e):
    print("  ", m.group(2).strip(), "|", m.group(1))
print("  (raw detail links):", sorted(set(re.findall(r"/job-detail/[A-Za-z0-9]+", e)))[:20])
