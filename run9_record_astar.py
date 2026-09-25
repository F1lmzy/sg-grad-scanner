#!/usr/bin/env python3
import json
import subprocess
import sys

RUN = sys.argv[1]
payload = {"company": "a*star",
           "roles": ["Junior Systems Engineer (DxD Hub) 1079", "Junior Software Engineer (DDx) 1093",
                     "Junior Optics Engineer 1751", "Junior Mechanical Engineer 2184",
                     "Junior Electrical Engineer 2186", "Junior Scientist Immunology Diagnostics 2952"],
           "success": True, "error": None}
path = RUN + "/check.json"
json.dump(payload, open(path, "w"))
res = subprocess.run(["python3", "/home/kavin/jobscan/registry_cli.py", "record-check", path],
                     capture_output=True, text=True)
print(res.returncode)
print((res.stdout or res.stderr)[:400])
