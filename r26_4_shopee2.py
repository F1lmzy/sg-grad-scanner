#!/usr/bin/env python3
"""Shopee SG full enumeration with requirements; candidate filter + vault dedup."""
import json, pathlib, re, sys, urllib.request

UA = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) Chrome/124.0', 'Accept': 'application/json',
      'Origin': 'https://careers.shopee.sg', 'Referer': 'https://careers.shopee.sg/'}
RUN = sys.argv[1]
rows, tot, off = [], None, 0
while off < 3000:
    u = f'https://ats.workatsea.com/ats/api/v1/user/job/list/?limit=100&offset={off}'
    d = json.loads(urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=45).read()).get('data', {})
    tot = d.get('total_count')
    jl = d.get('job_list', [])
    if not jl:
        break
    for j in jl:
        if j.get('city_id') == 25:
            rows.append({'n': j.get('job_name'), 'id': j.get('job_id'), 'post': j.get('post_type'),
                         'req': re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', j.get('requirements') or ''))})
    off += 100
    if off >= (tot or 0):
        break
json.dump(rows, open(f'{RUN}/shopee_sg_full.json', 'w'), indent=1)
print('SG rows', len(rows))

VAULT = pathlib.Path('/home/kavin/obsidian-vault')
blobs = {p: p.read_text(errors='ignore').lower() for p in VAULT.rglob('*.md')}

pos = re.compile(r'analyst|associate|graduate|junior|engineer|developer|scientist|quant|robotics|embedded|software', re.I)
neg = re.compile(r'intern|warehouse|assistant|driver|cleaner|packer|manager|director|lead\b|senior|principal|head\b', re.I)
yrs = re.compile(r'\d+\s*(\+|to|-|–)?\s*\d*\s*(years|yrs)', re.I)

cands = []
for r in rows:
    n = r['n'] or ''
    if neg.search(n) or not pos.search(n):
        continue
    if r['post'] == 4:  # intern/attachment posting type
        continue
    if yrs.search(r['req']):
        continue
    hit = (r['id'].lower() in ' '.join(blobs.values())) or any(
        n.lower()[:40] in b for b in blobs.values())
    cands.append({'n': n, 'id': r['id'], 'tracked': bool(hit), 'req': r['req'][:260]})
print('candidates', len(cands), 'untracked', sum(1 for c in cands if not c['tracked']))
for c in cands:
    print(('T ' if c['tracked'] else 'NEW'), c['n'], '|', c['id'])
json.dump(cands, open(f'{RUN}/shopee_cands.json', 'w'), indent=1)
