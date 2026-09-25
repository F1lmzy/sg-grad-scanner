import pathlib, re
VAULT = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in VAULT.rglob('*.md')}
terms = ["ref1866h", "ref1867b", "service now developer", "servicenow developer",
         "j02189101", "j02044436", "technical product manager, marketplace",
         "r00356361", "strategy analyst", "rq26-01781", "tenable",
         "r00284407", "full stack developers (analyst"]
for t in terms:
    hits = [str(p.relative_to(VAULT)) for p, b in blobs.items() if t in b]
    print(f"{t!r}: {len(hits)} -> {hits[:5]}")
