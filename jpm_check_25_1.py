#!/usr/bin/env python3
"""Fetch JPMorgan SG requisition details for candidate ids."""
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request

RUN = sys.argv[1]
IDS = ["210738947", "210738948", "210788975", "210788998", "210789012", "210775735"]
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def req(url, headers=None, timeout=35):
    h = {"User-Agent": UA, "Accept": "text/html,application/json"}
    if headers:
        h.update(headers)
    r = urllib.request.Request(url, headers=h)
    try:
        resp = urllib.request.urlopen(r, timeout=timeout, context=CTX)
        return resp.getcode(), resp.read().decode(errors="ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="ignore")[:400]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"


out = {}
for jid in IDS:
    url = (f"https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails"
           f"?expand=all&onlyData=true&finder=ByRequisitionId;Id={jid},siteNumber=CX_1001")
    code, body = req(url, headers={"Accept": "application/json"})
    rec = {"http": code}
    if code == 200:
        try:
            d = json.loads(body)
            item = (d.get("items") or [{}])[0]
            text = " ".join(str(item.get(k) or "") for k in
                            ("Title", "ExternalDescriptionStr", "ExternalQualificationsStr",
                             "ShortDescriptionStr", "JobFamily", "JobFunction", "StudyLevel"))
            rec["title"] = item.get("Title")
            rec["url"] = f"https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/{jid}"
            yrs = re.findall(r"(\d+\s*\+?\s*(?:-|to)?\s*\d*\s*years)", text, re.I)
            rec["years_mentions"] = list(dict.fromkeys(yrs))[:8]
            rec["grad_words"] = [w for w in ("graduate", "bachelor", "recent grad", "entry level",
                                             "no prior experience", "internship")
                                 if w in text.lower()]
            rec["text_len"] = len(text)
            rec["excerpt"] = re.sub(r"\s+", " ", text)[:1200]
        except Exception as e:  # noqa
            rec["error"] = f"parse {e} raw={str(body)[:200]}"
    else:
        rec["error"] = str(body)[:200]
    out[jid] = rec
    print(jid, rec.get("title"), rec.get("years_mentions"), rec.get("grad_words"), rec.get("error") or "")

json.dump(out, open(os.path.join(RUN, "jpm-details.json"), "w"), indent=1)
