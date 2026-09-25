import pathlib
V = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in V.rglob('*.md')}
for term in ["hcltech", "hcl tech", "graduate software engineer"]:
    hits = [str(p.relative_to(V)) for p, b in blobs.items() if term in b]
    print(f"{term!r}: {len(hits)} -> {hits[:8]}")
ml = blobs[V / "Master_List.md"]
import re
for line in ml.splitlines():
    if "hcltech" in line:
        print("\nML:", line[:900])
