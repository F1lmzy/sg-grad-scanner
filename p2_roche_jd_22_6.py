#!/usr/bin/env python3
"""Roche phenom jobDetail fetch for the two SG IT candidates (run 22-6)."""
import json
import re
import sys
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
IDS = {"customer_success_engineer": "202609-122827", "systems_process_specialist": "202608-121105"}
out = {}
for label, jid in IDS.items():
    payload = {"lang": "en_global", "deviceType": "desktop", "country": "global",
               "pageName": "job-details", "ddoKey": "jobDetail", "jobId": jid,
               "siteType": "external", "global": False}
    try:
        req = urllib.request.Request("https://careers.roche.com/widgets",
                                     data=json.dumps(payload).encode(),
                                     headers={"User-Agent": UA, "Content-Type": "application/json",
                                              "Accept": "application/json",
                                              "Referer": "https://careers.roche.com/"})
        with urllib.request.urlopen(req, timeout=40) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
    except Exception as e:  # noqa
        out[label] = {"error": str(e)[:200]}
        print(label, "ERR", e)
        continue
    job = ((d.get("jobDetail") or {}).get("data") or {}).get("job") or {}
    txt = " ".join(str(job.get(k) or "") for k in
                   ("jobDescription", "jobRequirements", "description", "qualifications", "title"))
    if len(txt) < 200:
        txt = json.dumps(job)[:6000]
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = re.sub(r"&nbsp;?", " ", txt)
    txt = re.sub(r"&amp;", "&", txt)
    txt = re.sub(r"\s+", " ", txt)
    out[label] = {"jobId": jid, "title": job.get("title"), "city": job.get("city"),
                  "country": job.get("country"), "type": job.get("type"),
                  "workerType": (job.get("additionalFields") or {}).get("workerType"),
                  "text": txt[:3000],
                  "years": re.findall(r"[^.]{0,120}(?:year|fresh grad|entry level|graduate)[^.]{0,120}\.", txt, re.I)[:10]}
    print("\n#####", label, out[label]["title"], "|", out[label]["city"], out[label]["country"],
          "|", out[label]["type"], "|", out[label]["workerType"])
    print(out[label]["text"][:1800])
    for y in out[label]["years"]:
        print("   -", y.strip()[:220])

json.dump(out, open(sys.argv[1] + "/roche_jd.json", "w"), indent=1)
print("\nwrote roche_jd.json")
