#!/usr/bin/env python3
"""Probe Oracle CE requisition detail endpoint variants."""
import json
import ssl
import sys
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
JID = "210788975"

def req(url):
    r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        resp = urllib.request.urlopen(r, timeout=35, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"

base = "https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest"
cands = [
    f"{base}/recruitingCEJobRequisitionDetails/{JID}?onlyData=true&expand=all",
    f"{base}/recruitingCEJobRequisitionDetails/{JID}",
    f"{base}/recruitingCEJobRequisitions/{JID}?onlyData=true",
    (f"{base}/recruitingCEJobRequisitions?onlyData=true&expand=all&finder=findReqs;siteNumber=CX_1001,"
     f"limit=25,keyword=Quantitative%20Systematic,sortBy=POSTING_DATES_DESC"),
]
for u in cands:
    c, b = req(u)
    print("HTTP", c, "|", u[:130])
    print("   ", b[:600].replace("\n", " "))
    print()
