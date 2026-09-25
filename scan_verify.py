#!/usr/bin/env python3
"""Render a careers URL and report which lead-role keywords are live on the page.
Usage: python3 scan_verify.py <url> <kw1>|<kw2>|...  [wait_ms]
Outputs JSON: {url, ok, found:[...], not_found:[...]} to stdout.
"""
import sys, json, re
from playwright.sync_api import sync_playwright

CHROME = "/home/kavin/.cache/ms-playwright/chromium_headless_shell-1234/chrome-headless-shell-linux64/chrome-headless-shell"

def main():
    url = sys.argv[1]
    kws = [k.strip() for k in sys.argv[2].split("|") if k.strip()]
    wait = int(sys.argv[3]) if len(sys.argv) > 3 else 9000
    found, not_found = [], []
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(headless=True, executable_path=CHROME)
            ctx = b.new_context(user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36", viewport={"width": 1366, "height": 900})
            pg = ctx.new_page()
            try:
                pg.goto(url, wait_until="domcontentloaded", timeout=60000)
                pg.wait_for_timeout(wait)
                for sel in ["text=Accept", "text=Accept all", "text=I Accept", "#onetrust-accept-btn-handler", "button:has-text('Agree')"]:
                    try:
                        el = pg.locator(sel).first
                        if el.is_visible(timeout=800):
                            el.click(); pg.wait_for_timeout(800); break
                    except Exception:
                        pass
                body = pg.inner_text("body")
                body_l = body.lower()
                for kw in kws:
                    if kw.lower() in body_l:
                        found.append(kw)
                    else:
                        not_found.append(kw)
                # collect candidate job links containing a keyword
                hrefs = pg.eval_on_selector_all("a[href]", "els => els.map(e => e.getAttribute('href'))")
                matched_links = [h for h in hrefs if h and any(k.lower() in h.lower() for k in kws)]
            finally:
                b.close()
        out = {"url": url, "page_ok": True, "found": found, "not_found": not_found, "matched_links": matched_links[:40]}
    except Exception as e:
        out = {"url": url, "page_ok": False, "error": str(e)[:400], "found": [], "not_found": kws, "matched_links": []}
    print(json.dumps(out))

if __name__ == "__main__":
    main()