#!/usr/bin/env python3
import json, re, sys, urllib.request, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u):
    try:
        r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA, "Accept": "application/json"}), timeout=45, context=CTX)
        return r.getcode(), r.read().decode(errors="ignore")
    except Exception as e:
        return 0, str(e)
def txt(h):
    t = re.sub(r"<[^>]+>", " ", h); t = t.replace("&amp;", "&").replace("&nbsp;", " ").replace("&#39;", "'")
    return re.sub(r"\s+", " ", t)

IDS = ["563980768903362", "563980770459433", "563980770601252", "563980770744441", "563980770744493", "563980770744439"]
out = {}
for i in IDS:
    c, b = get(f"https://careers.gf.com/api/pcsx/position_details?position_id={i}&domain=globalfoundries.com&hl=en")
    if c == 200:
        d = json.loads(b).get("data", {})
        out[i] = {"title": d.get("name"), "posted": d.get("postedTs"), "url": d.get("publicUrl") or d.get("positionUrl"),
                  "type": d.get("efcustomTextTimeType"), "jd": txt(str(d.get("jobDescription")))[:2600]}
    else:
        out[i] = {"http": c, "raw": b[:200]}
    print("=" * 10, i, out[i].get("title"), "|", (out[i].get("url") or ""))
    print(out[i].get("jd", out[i].get("raw")))
    print()
json.dump(out, open(sys.argv[1], "w"), indent=1)
