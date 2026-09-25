#!/usr/bin/env python3
"""Phase 2A/2B static HTTP fetcher. Saves raw HTML to RUN_DIR/raw/.
Externally sourced URLs are read from a JSON config file, never shell-interpolated."""
import json, os, re, sys, time, urllib.request, urllib.error

RUN = sys.argv[1]
cfg = json.load(open(sys.argv[2]))
raw = os.path.join(RUN, "raw")
os.makedirs(raw, exist_ok=True)

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")
results = []


def fetch(url, extra=None):
    h = {"User-Agent": UA, "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
         "Accept-Language": "en-US,en;q=0.9"}
    if extra:
        h.update(extra)
    req = urllib.request.Request(url, headers=h)
    try:
        r = urllib.request.urlopen(req, timeout=45)
        return r.status, r.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore")[:200000]
    except Exception as e:
        return None, f"EXC {type(e).__name__}: {e}"


for item in cfg:
    name, url = item["name"], item["url"]
    status, body = fetch(url, item.get("headers"))
    safe = re.sub(r"[^a-z0-9_.-]", "_", name.lower())
    ext = "json" if url.rstrip("/").endswith("json") or "api" in url else "html"
    path = os.path.join(raw, f"{safe}.{ext}")
    with open(path, "w") as f:
        f.write(body if isinstance(body, str) else str(body))
    # crude link extraction
    links = re.findall(r'href="([^"]*(?:/job/|/jobs/|/position|/careers/|requisition|jobId)[^"]*)"', body, re.I)
    title = re.search(r"<title[^>]*>(.*?)</title>", body, re.S | re.I)
    print(json.dumps({
        "name": name, "url": url, "status": status, "bytes": len(body),
        "title": (title.group(1).strip()[:120] if title else ""),
        "job_links": len(set(links)), "file": path,
    }))
    results.append({"name": name, "url": url, "status": status, "bytes": len(body)})
    time.sleep(1.0)

json.dump(results, open(os.path.join(RUN, "fetch_static.json"), "w"), indent=1)
