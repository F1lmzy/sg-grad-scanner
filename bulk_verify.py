#!/usr/bin/env python3
"""Fetch a list of pages and extract Location/Team/Job Code/Employment Type lines."""
import sys, re, json
from fetch_text import fetch, text

PATTERNS = [
    r"Location\s*:\s*([^\n]{0,60})",
    r"Team\s*:\s*([^\n]{0,60})",
    r"Employment Type\s*:\s*([^\n]{0,40})",
    r"Job Code\s*:\s*([^\n]{0,40})",
    r"Program\s*:\s*([^\n]{0,60})",
]

for url in sys.argv[1:]:
    try:
        raw = fetch(url)
        t = text(raw)
        fields = []
        for p in PATTERNS:
            m = re.search(p, t)
            if m:
                fields.append(m.group(0).strip())
        print("URL:", url)
        print("   ", " | ".join(fields) if fields else "(no fields found)")
        # fallback: look for singapore mentions near title
        if not fields:
            sg = "singapore" in t.lower()
            print("    SG-mention:", sg)
    except Exception as e:
        print("URL:", url)
        print("    FETCH_ERROR:", type(e).__name__, str(e)[:80])
