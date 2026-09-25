import fs from 'fs';
const d = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
for (const [k, v] of Object.entries(d)) {
  if (Array.isArray(v)) {
    console.log(`\n##### ${k} (array ${v.length})`);
    const seen = new Set();
    for (const r of v) {
      const key = (r.t || '') + '|' + (r.city || '');
      if (seen.has(key)) continue;
      seen.add(key);
      console.log('   ', (r.code || r.id || ''), '|', (r.t || '').slice(0, 90), '|', (r.city || '').slice(0, 60));
    }
    continue;
  }
  console.log(`\n##### ${k} status=${v.status} err=${v.error} links=${(v.links || []).length}`);
  const seen = new Set();
  for (const l of (v.links || [])) {
    const t = (l.t || '').slice(0, 100);
    if (seen.has(t)) continue;
    seen.add(t);
    console.log('    L', t, '->', (l.h || '').slice(0, 110));
  }
  if (v.text) console.log('    TEXT:', v.text.slice(0, 1200));
}
