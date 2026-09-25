#!/usr/bin/env python3
"""Fetch detail pages and dump readable text + detected years-of-experience."""
import json, os, re, sys, html, time, urllib.request, urllib.error

RUN = sys.argv[1]
cfg = json.load(open(sys.argv[2]))
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
out = {}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"})
    try:
        r = urllib.request.urlopen(req, timeout=45)
        return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:100000]
    except Exception as e:
        return None, f"EXC {type(e).__name__}: {e}"


YRS = re.compile(r"[^.]{0,80}(?:\d+\s*[-–+]?\s*\d*\s*(?:\+)?\s*(?:to\s*\d+\s*)?years?)[^.]{0,80}", re.I)
GRAD = re.compile(r"[^.]{0,100}(?:fresh grad|graduate|entry[- ]level|no experience|0\s*[-–]\s*1 year)[^.]{0,100}", re.I)

for item in cfg:
    name, url = item["name"], item["url"]
    st, body = fetch(url)
    txt = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.S | re.I)
    txt = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", txt)))
    yrs = [re.sub(r"\s+", " ", m).strip() for m in YRS.findall(txt)][:8]
    grads = [re.sub(r"\s+", " ", m).strip() for m in GRAD.findall(txt)][:8]
    title = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
    out[name] = {"url": url, "status": st, "title": title.group(1).strip() if title else "",
                 "years": yrs, "grad": grads, "len": len(txt),
                 "text": txt[:6000]}
    print("=====", name, "|", st, "|", (title.group(1).strip()[:100] if title else ""))
    for y in yrs:
        print("   YRS:", y[:160])
    for g in grads[:4]:
        print("   GRAD:", g[:160])
    time.sleep(0.8)

json.dump(out, open(os.path.join(RUN, "details_text.json"), "w"), indent=1)
