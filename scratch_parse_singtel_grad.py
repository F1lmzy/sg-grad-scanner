import re, html, sys
p = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-hvdp9t87/raw/singtel_sf_ncs_grad.html"
h = open(p, encoding="utf-8", errors="ignore").read()
rows = []
for m in re.finditer(r'<a[^>]+href="(/job/[^"]+)"[^>]*>(.*?)</a>', h, re.S):
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", m.group(2)))).strip()
    if t:
        rows.append((t, "https://groupcareers.singtel.com" + m.group(1)))
seen = []
for t, u in rows:
    if u not in seen:
        seen.append(u)
        print(t, "|", u)
