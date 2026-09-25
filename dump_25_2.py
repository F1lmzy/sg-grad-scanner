import json, sys
RUN = "/home/kavin/.hermes/cache/scratch/sg-grad-scanner-9gmc4ggb"
p = json.load(open(RUN + "/probes.json"))
which = sys.argv[1] if len(sys.argv) > 1 else "all"

if which in ("all", "singtel"):
    print("SINGTEL date rows:")
    for j in p['singtel_date']['jobs'][:30]:
        print("  ", j['id'], j['title'])
    print("TEXT:", p['singtel_date']['text_head'][:800])

if which in ("all", "ncs"):
    print("\nNCS shape:", p['ncs_shape']['sample'][:1000])

if which in ("all", "shopee"):
    print("\nSHOPEE raw:", p['shopee_raw']['http'], p['shopee_raw']['head'][:500])
    print("SHOPEE city:", p['shopee_city']['http'], p['shopee_city']['head'][:500])

if which in ("all", "tt"):
    print("\nTIKTOK careers:", p['tt_careers']['http'], p['tt_careers']['head'][:800])
    print("TIKTOK life:", p['tt_life']['http'], str(p['tt_life']['head'])[:200])

if which in ("all", "astar"):
    for k in ("astar_junior", "astar_graduate"):
        print("\n", k, p[k]['http'], "n=", p[k]['n'], "TEXT:", p[k]['text_head'][:300])
        for j in p[k]['jobs'][:20]:
            print("   ", j['id'], j['title'])

if which in ("all", "arup"):
    print("\nARUP:", p['arup']['http'], "n=", p['arup']['n'], p['arup']['text_head'][:400])
    for j in p['arup']['jobs'][:20]:
        print("   ", j['id'], j['title'])

if which in ("all", "hcl"):
    print("\nHCLTECH text:", p['hcltech']['text_head'][:800])
    print("HREFs:")
    for h in p['hcltech']['hrefs'][:40]:
        print("   ", h[:160])

if which in ("all", "exyte"):
    print("\nEXYTE text:", p['exyte2']['text_head'][:800])
    print("HREFs:")
    for h in p['exyte2']['hrefs'][:40]:
        print("   ", h[:160])

if which in ("all", "acc"):
    print("\nACCENTURE:", p['accenture']['http'], p['accenture']['head'][:600])
