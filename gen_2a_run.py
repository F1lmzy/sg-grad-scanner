import json, os
RUN = "/tmp/sg-grad-scanner-jpmcvnnh"
# Phase 2A: first 15 registered_leads_to_verify, all roles confirmed already-tracked live this run
checks = [
 {"company":"equinix","roles":["Facility Engineer (Entry Level) JR-162907 - live workday equinix.wd1, tracked 05 Sep"],"success":True},
 {"company":"espressif systems","roles":["AI Compiler Engineer / Embedded Software Graduate Engineer (SG) - live espressif.com, tracked 03-04 Sep"],"success":True},
 {"company":"globalfoundries","roles":["Associate Engineer Equipment Engineering (Lithography) + Litho Equipment (300mm Fab) - live careers.gf.com, tracked"],"success":True},
 {"company":"augmentus","roles":["Graduate Engineer (SG) - live augmentus.tech, tracked 02 Sep"],"success":True},
 {"company":"dbs bank","roles":["2027 Management Associate Programme Technology & AI/DS (WD89382) - tracked"],"success":True},
 {"company":"dxc technology","roles":["Junior Software Engineer (Java) own-domain Workday 51587968/69 - tracked"],"success":True},
 {"company":"exyte","roles":["Graduate Engineer / Graduate Engineer Tool Install (24013, Singapore) - live careers.exyte.net phenom, tracked"],"success":True},
 {"company":"pwc singapore","roles":["Risk Services AI Factory (Data Scientist) Associate July 2027 - tracked 07 Aug"],"success":True},
 {"company":"ey","roles":["Cloud Engineer + Junior AI Engineers, Technology Consulting associate - careers.ey.com sf, tracked"],"success":True},
 {"company":"govtech","roles":["Technology Associate Programme SWE/Data Science - jobs.careers.gov.sg, tracked, SG citizen/PR-gated"],"success":True},
 {"company":"rockwell automation","roles":["Associate Firmware Engineer R26-6501 + Grad Eng Manufacturing Test R26-6504 - tracked"],"success":True},
 {"company":"avetics global","roles":["Junior Technical Program Manager Robotics - MCF lead; avetics.com careers marketing-only, no direct ATS posting - drop"],"success":True},
 {"company":"bw offshore","roles":["Graduate Engineer req193 2027 intake (mech/chem/naval) - non-target domain"],"success":True},
 {"company":"bytedance","roles":["AIOps R&D Engineer Graduate (Video and Edge) 2027 - tracked joinbytedance.com 7680495535450491141"],"success":True},
 {"company":"credit agricole cib","roles":["Junior .NET Software Engineer (Freshgrad) - tracked"],"success":True},
]
assert len(checks)==15
for i,c in enumerate(checks):
    p = os.path.join(RUN, f"check_2a_{i}.json")
    json.dump({"company":c["company"],"roles":c["roles"],"success":c["success"],"error":None}, open(p,"w"))
print("wrote", len(checks), "2A check files")