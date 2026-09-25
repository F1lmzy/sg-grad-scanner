#!/usr/bin/env python3
"""Inspect saved Singtel SF HTML tile structure."""
import re
import sys

p = sys.argv[1]
h = open(p, encoding="utf-8", errors="ignore").read()
i = h.find("jobTitle-link")
print("idx", i, "len", len(h))
print(h[max(0, i - 1800): i + 2600])
