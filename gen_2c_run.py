import json, os
RUN = "/tmp/sg-grad-scanner-jpmcvnnh"
checks = [
 {"company":"collins aerospace","roles":["Operations Engineering Associate (2-Yr Graduate Dev Program) - live careers.rtx.com tracked; no new SG grad target roles"],"success":True},
 {"company":"flex","roles":["Flextronics Workday Careers board - no new grad-level SG target roles (verified live)"],"success":True},
 {"company":"hcltech","roles":["109 SG roles live on own careers portal, none graduate-level target; MCF 'Junior Software Engineer AI/ML' lead not present on own-domain board"],"success":True},
 {"company":"vsmc","roles":["vsmc.applyourjobs.com careers board - no new SG grad target roles this check"],"success":True},
]
for i,c in enumerate(checks):
    p = os.path.join(RUN, f"check_2c_{i}.json")
    json.dump({"company":c["company"],"roles":c["roles"],"success":c["success"],"error":None}, open(p,"w"))
    print("wrote", p)
print("total", len(checks))