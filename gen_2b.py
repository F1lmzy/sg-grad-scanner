import json
LEADS=[
 {"company":"search personnel","roles":["Junior Electrical Technician/Engineer (AutoCAD) - recruitment agency posting"],"success":False,"error":"recruitment agency, no own-domain ATS; dropped"},
 {"company":"amphenol fci connectors","roles":["GRADUATE ENGINEER TRAINEE - trainee scheme, excluded"],"success":False,"error":"trainee scheme, excluded"},
 {"company":"rakuten viki","roles":["Associate/Software Engineer Data Platform (1033642); Associate Engineer/Engineer SRE (1036735) - live, registered"],"success":True},
 {"company":"ntu","roles":["Research Associate AI-based Process Monitoring + Environmental Engineering - see prior run R00025688 tracked / env engineering non-target"],"success":True},
 {"company":"marina bay sands","roles":["Associate Analyst Campaign Analytics (JR10006262); Associate Analyst Customer Analytics (JR10007821) - live, registered"],"success":True},
 {"company":"recruitflash","roles":["Assistant/Project Engineer entry - recruitment agency posting"],"success":False,"error":"recruitment agency, no own-domain ATS; dropped"},
 {"company":"vanguard international semiconductor","roles":["Snr/Associate Engineer Furnace/Etch Equipment - probe careers.vis.com.tw; to verify live"],"success":False,"error":"need own-domain verification"},
 {"company":"airetec","roles":["Junior Electrical & Electronic Engineer - recruitment agency posting"],"success":False,"error":"recruitment agency, no own-domain ATS; dropped"},
 {"company":"aiper","roles":["Junior Embedded Engineer - aiper.com careers page marketing-only, no direct ATS listing confirmed"],"success":False,"error":"no accessible own-domain ATS; dropped"},
 {"company":"dl resources","roles":["Software Test Analyst - recruitment agency posting"],"success":False,"error":"recruitment agency, no own-domain ATS; dropped"},
]
RUN="/tmp/sg-grad-scanner-3kk5wfsy"
for i,c in enumerate(LEADS):
    json.dump({"company":c["company"],"roles":c["roles"],"success":c["success"],"error":c.get("error")}, open(f"{RUN}/check_2b_{i}.json","w"))
print("wrote", len(LEADS))