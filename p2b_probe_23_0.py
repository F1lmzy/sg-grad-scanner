#!/usr/bin/env python3
"""Phase 2B manual-lead probes: DNS + careers page reachability + listing counts."""
import json
import re
import socket
import sys
import urllib.error
import urllib.request

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
TARGETS = [
    ("Xiaomi Technology", "careers.xiaomi.com", "https://careers.xiaomi.com/"),
    ("Xiaomi Technology", "xiaomi.com", "https://www.mi.com/global/careers"),
    ("Amphenol FCI", "amphenol-cs.com", "https://www.amphenol-cs.com/careers"),
    ("AIPER GLOBAL", "aiper.com", "https://aiper.com/pages/careers"),
    ("AIRETEC", "airetec.com", "https://www.airetec.com/careers"),
    ("ILASER", "ilaser.com.sg", "https://ilaser.com.sg/careers"),
    ("Bigpoint GmbH", "bigpoint.net", "https://bigpoint.net/jobs"),
    ("House of Amber Nectar", "ambernectar.com.sg", "https://ambernectar.com.sg/careers"),
    ("Interfood Group", "interfood.com", "https://www.interfood.com/careers"),
    ("ABeam Consulting", "abeamconsulting.com", "https://www.abeamconsulting.com/careers/"),
    ("Applied Materials", "jobs.appliedmaterials.com", "https://jobs.appliedmaterials.com/"),
    ("A*STAR", "careers.a-star.edu.sg", "https://careers.a-star.edu.sg/search/?q=junior"),
    ("DXC Technology SG", "dxctechnology.wd1.myworkdayjobs.com",
     "https://dxctechnology.wd1.myworkdayjobs.com/en-US/DXCJobs"),
    ("JUST TALENT", None, None),
    ("SEARCH PERSONNEL", None, None),
    ("RECRUITFLASH", None, None),
]


def dns(host):
    if not host:
        return "no-domain"
    try:
        return socket.gethostbyname(host)
    except Exception as e:  # noqa
        return f"DNS-FAIL {type(e).__name__}"


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                              "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
                                              "Accept-Language": "en-SG,en;q=0.9"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:200]
    except Exception as e:  # noqa
        return None, f"{type(e).__name__}: {e}"[:180]


out = []
for company, host, url in TARGETS:
    rec = {"company": company, "host": host, "url": url, "dns": dns(host)}
    if url:
        st, body = get(url)
        rec["status"] = st
        links = re.findall(r'href="([^"]*(?:job|position|career)[^"]*)"', body, re.I)
        rec["bodylen"] = len(body)
        rec["job_links"] = len(set(links))
        rec["sample"] = sorted(set(links))[:8]
        rec["body_head"] = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))[:300]
    out.append(rec)
    print(f"{company:26} dns={rec['dns'][:26]:26} status={rec.get('status')} len={rec.get('bodylen')} "
          f"joblinks={rec.get('job_links')}")

json.dump(out, open(sys.argv[1] + "/p2b_probe.json", "w"), indent=1)
print("wrote p2b_probe.json")
