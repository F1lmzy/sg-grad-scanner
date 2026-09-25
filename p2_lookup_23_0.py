#!/usr/bin/env python3
"""Targeted corpus lookups for run 2026-09-23-0 candidate verification."""
import glob
import re
import sys

corpus = {}
for f in ["/home/kavin/obsidian-vault/Master_List.md"] + glob.glob("/home/kavin/obsidian-vault/Scans/*.md"):
    corpus[f] = open(f, encoding="utf-8", errors="ignore").read()

terms = sys.argv[1:]
for t in terms:
    print(f"\n### {t!r}")
    hits = 0
    for f, txt in corpus.items():
        for m in re.finditer(re.escape(t), txt, re.I):
            s = max(0, m.start() - 130)
            line = txt[s:m.end() + 160].replace("\n", " ")
            print(f"  {f.split('/')[-1]}: ...{line}...")
            hits += 1
            if hits > 6:
                break
        if hits > 6:
            break
    if not hits:
        print("  NO HITS")
