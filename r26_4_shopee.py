import json, re, sys, urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0', 'Accept': 'application/json',
      'Origin': 'https://careers.shopee.sg', 'Referer': 'https://careers.shopee.sg/'}
RUN = sys.argv[1]
rows, tot, off = [], None, 0
while off < 3000:
    u = f'https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=100&offset={off}'
    d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=40).read()).get('data', {})
    tot = d.get('total_count')
    jl = d.get('job_list', [])
    if not jl:
        break
    for j in jl:
        if j.get('city_id') == 25:
            rows.append({'n': j.get('job_name'), 'id': j.get('job_id'), 'emp': j.get('employment_id'),
                         'post': j.get('post_type'), 'dept': j.get('department_id')})
    off += 100
    if off >= (tot or 0):
        break
print('SG rows', len(rows))
kw = re.compile(r'analyst|associate|graduate|junior|engineer|developer|scientist|2027|campus|entry', re.I)
sel = [r for r in rows if kw.search(r['n'] or '')]
print('selected', len(sel))
for r in sel:
    print('  ', r['n'], '|', r['id'], '|', r['post'], '|', r['emp'])
json.dump(rows, open(f'{RUN}/shopee_sg.json', 'w'), indent=1)
