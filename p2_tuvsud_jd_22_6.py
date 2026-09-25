#!/usr/bin/env python3
"""TUV SUD candidate JDs (run 22-6)."""
import json
import re
import sys
import urllib.error
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/124.0 Safari/537.36"
TARGETS = {
    "fire_lab_7275": "/job/Associate-Engineer-%28Fire-Lab%29/7275-en_US/",
    "polymer_5514": "/job/Engineer-%28Polymer-Testing%29/5514-en_US/",
    "civil_6862": "/job/Higher-Associate-Engineer-%28Civil%29/6862-en_US/",
    "battery_6146": "/job/Associate-Engineer%2C-Battery-Lab/6146-en_US/",
}
out = {}
for label, path in TARGETS.items():
    u = "https://jobs.tuvsud.com" + path
    try:
        with urllib.request.urlopen(urllib.request.Request(
                u, headers={"User-Agent": UA}), timeout=45) as r:
            b = r.read().decode("utf-8", "ignore")
    except Exception as e:  # noqa
        out[label] = {"error": str(e)[:150]}
        print(label, "ERR", e)
        continue
    t = re.sub(r"<script.*?</script>", " ", b, flags=re.S | re.I)
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"&amp;", "&", t)
    t = re.sub(r"&nbsp;?", " ", t)
    t = re.sub(r"&rsquo;", "'", t)
    t = re.sub(r"\s+", " ", t)
    i = t.find("Job Details")
    core = t[i:] if i > 0 else t
    j = core.find("Apply now")
    core2 = core[j:] if j > 0 else core
    out[label] = {"url": u, "len": len(core2),
                  "text": core2[:3000],
                  "years": re.findall(r"[^.]{0,110}(?:year|fresh grad|entry|experience)[^.]{0,110}\.", core2, re.I)[:8],
                  "temp": bool(re.search(r"part time|part-time|temporary|contract", core2, re.I))}
    print("\n#####", label, out[label]["len"], "temp/part:", out[label]["temp"])
    print(core2[:1400])
    for y in out[label]["years"]:
        print("   -", y.strip()[:200])

json.dump(out, open(sys.argv[1] + "/tuvsud_jd.json", "w"), indent=1)
print("\nwrote tuvsud_jd.json")
