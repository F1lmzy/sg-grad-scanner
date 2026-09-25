#!/usr/bin/env python3
"""Fetch JPMorgan requisition details (correct endpoint) and extract years/grad signals."""
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
IDS = ["210738947", "210738948", "210788975", "210788998", "210789012", "210775735",
       "210780870", "210793867"]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE
BASE = "https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"


def req(url):
    r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        resp = urllib.request.urlopen(r, timeout=35, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:300]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


out = {}
for jid in IDS:
    code, body = req(f"{BASE}/{jid}?onlyData=true&expand=all")
    rec = {"http": code}
    if code == 200:
        d = json.loads(body)
        text = " ".join(str(d.get(k) or "") for k in
                        ("ExternalDescriptionStr", "ExternalQualificationsStr", "ShortDescriptionStr"))
        rec.update({
            "title": d.get("Title"),
            "req_type": d.get("RequisitionType"),
            "category": d.get("Category"),
            "posted": d.get("ExternalPostedStartDate"),
            "study_level": d.get("StudyLevel"),
            "url": f"https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/{jid}",
            "years_mentions": list(dict.fromkeys(re.findall(
                r"\d+\s*\+?\s*(?:-|to)?\s*\d*\s*(?:years|yrs)", text, re.I)))[:6],
            "grad_words": [w for w in ("graduate", "recent grad", "entry level", "bachelor",
                                       "no prior experience", "university") if w in text.lower()],
            "text": re.sub(r"\s+", " ", text)[:2500],
        })
    else:
        rec["error"] = str(body)[:200]
    out[jid] = rec
    print(jid, "|", rec.get("req_type"), "|", rec.get("title"), "| yrs", rec.get("years_mentions"),
          "|", rec.get("grad_words"), "|", rec.get("error") or "")

json.dump(out, open(os.path.join(RUN, "jpm-details.json"), "w"), indent=1)
