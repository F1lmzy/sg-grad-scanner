import json
RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-9gmc4ggb"
d = json.load(open(RUN + "/parsed.json"))

print("=== SHOPEE SG sample row ===")
print(json.dumps(d["shopee_sg"]["rows"][0], indent=1))
print("total rows", d["shopee_sg"]["n"])

print("\n=== SHOPEE SG: graduate/associate/junior titles ===")
import re
pat = re.compile(r"graduate|associate|junior|fresh|entry|campus|2027|2026", re.I)
hits = [r for r in d["shopee_sg"]["rows"] if pat.search(str(r.get("name")))]
print(len(hits), "matches")
for r in hits[:80]:
    print("  ", r.get("job_id"), "|", r.get("name"), "|", r.get("dept"), "|", r.get("level"), "|", r.get("type"), "|", r.get("updated"))

print("\n=== ACCENTURE SG entry-ish titles ===")
p2 = re.compile(r"new associate|analyst|associate|junior|graduate|entry", re.I)
for r in d["accenture_sg"]["rows"]:
    if p2.search(r["t"] or ""):
        print("  ", r["posted"], "|", r["t"], "|", r["path"])
