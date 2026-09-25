import pathlib, re
V = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in V.rglob('*.md')}
ids = ["688-en_gb", "/688", "822-en_gb", "2862-en_gb", "1749", "3211", "2955", "3210",
       "3237", "3307", "3308", "3220", "3188", "3267"]
for t in ids:
    hits = [str(p.relative_to(V)) for p, b in blobs.items() if t in b]
    print(f"{t!r}: {len(hits)} -> {hits[:5]}")
print("---- titles ----")
for t in ["robotics software engineer (ros-i", "ros-i", "research engineer (ard/ati)",
          "process module development, apm", "biophysical engineer", "digitalisation",
          "research officer, bti"]:
    hits = [str(p.relative_to(V)) for p, b in blobs.items() if t in b]
    print(f"{t!r}: {len(hits)} -> {hits[:5]}")
ml = blobs[V / "Master_List.md"]
for line in ml.splitlines():
    if "ros-i" in line or "robotics software engineer" in line:
        print("ML:", line[:400])
