import json, os, subprocess, sys
RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-hvdp9t87"
fixes = [
 ("ncs", ["Own domain unreachable: ncs.co/en-sg/careers 403 Access Denied, careers.ncs.co unresolvable. NCS reqs are published on this registered Singtel Group SuccessFactors board; graduate-band reqs there are Fusion Poly Graduate Programme (diploma track) and Ignite ITE programme; Nucleus reqs closed/not open. No new eligible role"], True, None),
 ("a*star", ["Junior Software Engineer (DDx), DxD Hub tracked (added 20 Sep, req 1093). SF board SG search page 1 enumerated this run; no new eligible role"], True, None),
]
for i, (company, roles, success, error) in enumerate(fixes):
    p = os.path.join(RUN, f"check_fix_{i}.json")
    json.dump({"company": company, "roles": roles, "success": success, "error": error}, open(p, "w"))
    r = subprocess.run([sys.executable, "/home/kavin/jobscan/registry_cli.py", "record-check", p], capture_output=True, text=True)
    print(company, "->", r.returncode, (r.stdout or r.stderr).strip()[:160])
