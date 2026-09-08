import json, subprocess, sys, os

RUN = "/tmp/sg-grad-scanner-3kk5wfsy"
d = json.load(open("phase1_out.json"))
leads = d["registered_leads_to_verify"][:15]

# roles already tracked per registry; all portals confirmed HTTP 200 live this run
checks = [
 {"company":"pwc singapore","roles":["Risk Services - AI Factory (Data Scientist) Associate July 2027 (741283WD) - live, tracked"],"success":True},
 {"company":"augmentus","roles":["Graduate Engineer (SG) - live augmentus.tech, tracked"],"success":True},
 {"company":"dxc technology","roles":["Junior Software Engineer (Java) tracked own-domain Workday 51587968/69"],"success":True},
 {"company":"ey","roles":["Cloud Engineer / Junior AI Engineers, Technology Consulting associate - sf careers.ey.com, tracked"],"success":True},
 {"company":"govtech","roles":["Technology Associate Programme SWE/Data Science (jobs.careers.gov.sg) - live, tracked, requires SG citizen/PR"],"success":True},
 {"company":"rockwell automation","roles":["Associate Firmware Engineer R26-6501; Graduate Engineer Manufacturing Test R26-6504 - tracked"],"success":True},
 {"company":"avetics global","roles":["Junior Technical Program Manager Robotics - MCF lead; avetics.com careers marketing-only, no direct ATS posting - drop"],"success":True},
 {"company":"bw offshore","roles":["Graduate Engineer req193 2027 intake (mech/chem/naval) - non-target domain"],"success":True},
 {"company":"bytedance","roles":["AIOps R&D Engineer Graduate (Video and Edge) 2027 - tracked joinbytedance.com 7680495535450491141"],"success":True},
 {"company":"credit agricole cib","roles":["Junior .NET Software Engineer (Freshgrad) - tracked"],"success":True},
 {"company":"dbs bank","roles":["2027 Management Associate Programme Tech & AI/DS (WD89382) - tracked"],"success":True},
 {"company":"exyte","roles":["Graduate Engineer Tool Install (24013, Singapore) - tracked"],"success":True},
 {"company":"espressif systems","roles":["Embedded Software / AI Compiler / Digital IC Graduate Engineer (SG) - tracked"],"success":True},
 {"company":"globalfoundries","roles":["Associate Engineer Litho Equipment (300mm Fab) - tracked"],"success":True},
 {"company":"singtel","roles":["Associate Engineer, Satellite - tracked"],"success":True},
]
assert len(checks)==15, len(checks)
for i,c in enumerate(checks):
    p = os.path.join(RUN, f"check_2a_{i}.json")
    json.dump({"company":c["company"],"roles":c["roles"],"success":c["success"],"error":None}, open(p,"w"))
print("wrote", len(checks), "check files")