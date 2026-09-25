import sys
sys.path.insert(0, "/home/kavin/jobscan")
import careers_registry as cr
names = ["SEARCH PERSONNEL PRIVATE LIMITED", "Bigpoint GmbH",
         "AMPHENOL FCI CONNECTORS SINGAPORE PTE. LTD.", "ABeam Consulting",
         "Infineon Technologies", "A*STAR RESEARCH ENTITIES",
         "DXC TECHNOLOGY SERVICES SINGAPORE PTE. LTD.", "AVENSYS CONSULTING PTE. LTD.",
         "Applied Materials South East Asia", "BLACKSCORE PTE. LTD.", "JPMorganChase",
         "JUST TALENT PTE. LTD.", "PERCEPT SOLUTIONS PTE. LTD.", "ILASER PTE. LTD.",
         "Bigpoint", "A*STAR", "astar", "search personnel", "avensys consulting"]
reg = cr.load()
keys = sorted(reg)
for n in names:
    k, e = cr.find_company(n, registry=reg)
    print(f"{n!r:55s} -> key={k}")
print()
print("registry keys containing star/astar/infineon/dxc/applied/abeam/amph/jpm/percept/ilaser/just/avensys/bigpoint/search:")
for k in keys:
    if any(s in k for s in ["star", "infineon", "dxc", "applied", "abeam", "amphenol", "jpm", "percept", "ilaser", "just", "avensys", "bigpoint", "search", "talentsis", "avetics", "bw offshore", "h2", "aiper", "bit "]):
        print("   ", k, "|", reg[k].get("portal"), "|", reg[k].get("last_verified"))
