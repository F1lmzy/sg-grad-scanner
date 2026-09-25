#!/usr/bin/env python3
"""Fetch NCS SmartRecruiters posting details for candidate ids (argv[1]=out json)."""
import json
import re
import sys
import urllib.error
import urllib.request

OUT = sys.argv[1]
IDS = ["6000000001426250", "6000000001424463", "6000000001422161", "6000000001404059"]
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


def strip_html(h):
    t = re.sub(r"<(br|/p|/li|/div)[^>]*>", "\n", h or "", flags=re.I)
    t = re.sub(r"<li[^>]*>", "\n- ", t, flags=re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    import html as H
    t = H.unescape(t)
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


out = {}
for jid in IDS:
    st, body = get(f"https://api.smartrecruiters.com/v1/companies/NCS3/postings/{jid}")
    rec = {"status": st}
    if st == 200:
        d = json.loads(body)
        rec["title"] = d.get("name")
        rec["released"] = d.get("releasedDate")
        rec["location"] = d.get("location")
        rec["type"] = (d.get("typeOfEmployment") or {}).get("label")
        rec["exp"] = (d.get("experienceLevel") or {}).get("label")
        rec["apply"] = d.get("applyUrl")
        rec["ref"] = d.get("refNumber")
        secs = (d.get("jobAd") or {}).get("sections") or {}
        text = "\n\n".join(f"[{k}]\n{strip_html(v.get('text'))}" for k, v in secs.items())
        rec["text"] = text[:6000]
    else:
        rec["body"] = body
    out[jid] = rec
    print("==", jid, st, rec.get("title"), rec.get("location"), rec.get("exp"), rec.get("type"))

json.dump(out, open(OUT, "w"), indent=1)
print("wrote", OUT)
