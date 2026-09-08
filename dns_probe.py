import socket, json, sys

hosts = [
 # Rakuten Viki
 "jobs.viki.com","careers.viki.com","boards.greenhouse.io","apply.workable.com",
 # MBS
 "jobs.marinabaysands.com","careers.marinabaysands.com","sgcareers.marinabaysands.com",
 "talents.marinabaysands.com","wd3.myworkdayjobs.com",
 # VIS
 "careers.vis.com.tw","www.vis.com.tw","hrm.vis.com.tw","job.vis.com.tw",
 # Accenture
 "careers.accenture.com","www.accenture.com",
 # Element Materials
 "jobs.element.com","careers.element.com",
]

for h in hosts:
    try:
        ip = socket.gethostbyname(h)
        print("OK", h, ip)
    except Exception as e:
        print("NO", h)