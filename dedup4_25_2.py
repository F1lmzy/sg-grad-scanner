import pathlib
V = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in V.rglob('*.md')}
terms = [
 "development engineer ai for robotic systems",
 "embodied ai & robotics",
 "embodied ai",
 "electrical & embedded engineer",
 "mechanical engineer | diagnostics",
 "research engineer, equipment",
 "manufacturing ai systems architect",
 "senior research engineer (afd",
 "research officer",
 "ai scientist, materials",
 "junior devops",
 "dxd hub",
]
for t in terms:
    hits = [str(p.relative_to(V)) for p, b in blobs.items() if t in b]
    print(f"{t!r}: {len(hits)} -> {hits[:6]}")
