import json
RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-9gmc4ggb"
d = json.load(open(RUN + "/astar_jds2.json"))
print(d["688"]["url"])
print(d["688"]["text"])
