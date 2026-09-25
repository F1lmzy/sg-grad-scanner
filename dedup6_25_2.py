import pathlib
V = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in V.rglob('*.md')}
for t in ["process module", "hybrid bonding", "apm, ime", "wafer-to-wafer", "wafer bonding",
          "semiconductor process development", "robotics software engineer (ros-i", "ros-i embodied"]:
    hits = [str(p.relative_to(V)) for p, b in blobs.items() if t in b]
    print(f"{t!r}: {len(hits)} -> {hits[:6]}")
ml = (V / "Master_List.md").read_text(errors='ignore')
print("\n=== Master_List A*STAR rows ===")
for line in ml.splitlines():
    low = line.lower()
    if "a*star" in low and ("|" in line) and ("apply" in low or "careers.a-star" in low):
        print(line[:300])
