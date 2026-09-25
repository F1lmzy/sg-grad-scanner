#!/usr/bin/env python3
import json
import sys
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
U = "https://api.lifeattiktok.com/api/v1/public/supplier/search/job/posts"

variants = [
    {"keyword": "graduate", "limit": 50, "offset": 0, "job_category_id_list": [],
     "location_code_list": ["CT_163"], "subject_id_list": [], "recruitment_id_list": []},
    {"keyword": "graduate", "limit": 50, "offset": 0, "location_code_list": ["CT_163"]},
    {"keywords": "graduate", "limit": 50, "offset": 0, "location_code_list": ["CT_163"]},
]
for i, v in enumerate(variants):
    r = urllib.request.Request(U, data=json.dumps(v).encode(),
                               headers={"User-Agent": UA, "Content-Type": "application/json",
                                        "Accept": "application/json",
                                        "Referer": "https://lifeattiktok.com/search?keywords=graduate"})
    try:
        with urllib.request.urlopen(r, timeout=40) as resp:
            body = resp.read().decode("utf-8", "ignore")
        d = json.loads(body)
        data = d.get("data") or {}
        posts = data.get("job_post_list") or data.get("job_list") or []
        print(f"variant {i}: n={len(posts)} count={data.get('count')}")
        for p in posts:
            print("   ", p.get("code"), "|", p.get("title"))
    except urllib.error.HTTPError as e:
        print(f"variant {i}: HTTP {e.code} {e.read().decode('utf-8','ignore')[:150]}")
    except Exception as e:  # noqa
        print(f"variant {i}: {type(e).__name__} {e}")
