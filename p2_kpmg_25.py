#!/usr/bin/env python3
import re, sys, urllib.request, ssl
CTX = ssl.create_default_context(); CTX.check_hostname = False; CTX.verify_mode = ssl.CERT_NONE
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/126 Safari/537.36"
def get(u):
    r = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": UA}), timeout=40, context=CTX)
    return r.read().decode(errors="ignore")
def clean(h):
    t = re.sub(r"<script.*?</script>|<style.*?</style>", " ", h, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    for a, b in [("&amp;", "&"), ("&nbsp;", " "), ("&#39;", "'"), ("&quot;", '"')]:
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t)
for name, u in {
  "kpmg_ai_coe": "https://careers.kpmg.com.sg/job/AI-Centre-of-Excellence%2C-Full-Stack-Engineer-%28Generative-AI%29/45552144/",
  "kpmg_fs_tech_ga": "https://careers.kpmg.com.sg/job/Consulting%2C-Financial-Services-Technology-%7C-Graduate-Associate-2027/58748844/",
}.items():
    t = clean(get(u))
    i = t.find("Job Description")
    if i < 0: i = t.find("Description")
    print("=" * 20, name)
    print(t[i:i + 2600] if i >= 0 else t[:2000])
    print()
