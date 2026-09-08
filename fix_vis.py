import json
# VIS recorded earlier as pending; finalize as drop (no verifiable own-domain SG posting this run)
RUN="/tmp/sg-grad-scanner-3kk5wfsy"
c={"company":"vanguard international semiconductor","roles":["Snr/Associate Engineer Furnace/Etch Equipment - VIS careers page live but no direct SG ATS posting verified this run"],"success":False,"error":"no verifiable own-domain SG posting"}
json.dump(c, open(f"{RUN}/check_2b_6.json","w"))
print("ok")