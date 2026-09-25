import os, re, json, pathlib

VAULT = pathlib.Path('/home/kavin/obsidian-vault')
files = []
for p in VAULT.rglob('*.md'):
    files.append(p)
blobs = {p: p.read_text(errors='ignore').lower() for p in files}
print("vault files:", len(files))

terms = [
 "IPNO", "Associate Engineer, IPNO",
 "rockwell", "firmware engineer",
 "exyte", "graduate engineer tool install",
 "bw offshore", "bwoffshore",
 "h2 games", "h2games",
 "talentsis", "aiper",
 "campaign analytics",
 "devops engineer / senior associate",
 "litho equipment",
 "junior algorithm engineer", "junior embedded engineer",
 "graduate engineer",
 "associate, access management developer",
 "operations engineering associate",
 "technical program manager, robotics",
 "golang engineer",
 "avetics",
 "full-stack engineer(2026/2027 graduate)",
 "junior mechanical engineer",
 "maybell",
 "search personnel",
 "infineon",
 "jpmorganchase", "quantitative trading & research",
 "abeam",
 "applied materials",
 "percept", "just talent", "avensys", "blackscore", "ilaser", "dxc",
 "a*star research entities", "junior software engineer (ddx)",
 "amphenol",
 "bigpoint",
]
for t in terms:
    hits = [str(p.relative_to(VAULT)) for p,b in blobs.items() if t.lower() in b]
    print(f"{t!r}: {len(hits)} -> {hits[:6]}")
