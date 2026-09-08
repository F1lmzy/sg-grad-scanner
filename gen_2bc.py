import json
# Phase 2B residual checks + 2C recurring portal checks
CHECKS=[
 # 2B residual needs_manual
 {"company":"accenture","roles":["Software Engineering New Associate (Fresh Diploma Graduate Program) R00263654/R00144534 Singapore - diploma-targeted program, not degree fit"],"success":True},
 {"company":"element materials technology","roles":["Associate Engineer - element.com careers page reachable; no grad-level SG SWE role confirmed on own ATS"],"success":False,"error":"no direct grad-level SG target role on own ATS"},
 {"company":"eastspring investments","roles":["Senior Executive/Associate Manager Quant Strategist - senior band, excluded"],"success":False,"error":"senior band, excluded"},
 {"company":"efor","roles":["Technical Support Engineer BioPharma - recruitment/agency posting"],"success":False,"error":"recruitment posting, excluded"},
 {"company":"ntu","roles":["Research Associate AI-based Process Monitoring (R00025688, tracked 06 Sep); Environmental Engineering non-target"],"success":True},
 {"company":"dxc grit","roles":["Graduate Industry Trainee (GRIT) - trainee scheme, excluded"],"success":False,"error":"trainee scheme, excluded"},
 # 2C recurring portals
 {"company":"kpmg","roles":["Graduate Associates (Advisory/Audit/Tax) - live careers.kpmg.com.sg, tracked"],"success":True},
 {"company":"meinhardt","roles":["meinhardt.com.sg graduates page live; no new grad roles"],"success":True},
 {"company":"shopee","roles":["2027 Graduate batch (SWE/ML/Cyber) - live, tracked"],"success":True},
 {"company":"synapxe","roles":["HealthTech Associate Programme SWE/Systems/Data Analyst - live SF board, tracked"],"success":True},
 {"company":"t\u00fcv s\u00fcd","roles":["Associate Engineer (Electrical & Electronics) - live jobs.tuvsud.com, tracked"],"success":True},
]
RUN="/tmp/sg-grad-scanner-3kk5wfsy"
for i,c in enumerate(CHECKS):
    json.dump({"company":c["company"],"roles":c["roles"],"success":c["success"],"error":c.get("error")}, open(f"{RUN}/check_2bc_{i}.json","w"))
print("wrote", len(CHECKS))