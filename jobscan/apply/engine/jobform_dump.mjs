// jobform_dump.mjs — analyze any application page: dump all inputs, labels, options
// Usage: node jobform_dump.mjs <url> [timeout_ms]
// Output: JSON to stdout. Scans the current page and all iframes without clicking.

import { firefox } from 'playwright';
import fs from 'fs';

const url = process.argv[2];
if (!url) { console.error('usage: node jobform_dump.mjs <url>'); process.exit(1); }
const timeout = parseInt(process.argv[3] || '45000', 10);

const EXTRACT = () => {
  // Recursively traverse document and all open shadow roots so web-component
  // portals (e.g. SmartRecruiters spl-input / spl-dropzone) expose their real
  // inputs, labels, and buttons to the deterministic form inspector.
  const queryAllDeep = (root, selector, out = [], seen = new Set()) => {
    if (!root || seen.has(root)) return out;
    seen.add(root);
    try {
      root.querySelectorAll(selector).forEach((el) => out.push(el));
      root.querySelectorAll('*').forEach((el) => {
        if (el.shadowRoot) queryAllDeep(el.shadowRoot, selector, out, seen);
      });
    } catch { /* ignore inaccessible root */ }
    return out;
  };

  const labelFor = (el) => {
    const rootNode = el.getRootNode ? el.getRootNode() : document;
    if (el.id && rootNode && rootNode.querySelector) {
      const l = rootNode.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l && l.innerText?.trim()) return l.innerText.trim();
    }
    if (el.id) {
      const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
      if (l && l.innerText?.trim()) return l.innerText.trim();
    }
    const wrap = el.closest('label');
    if (wrap && wrap.innerText?.trim()) return wrap.innerText.trim();
    let sib = el.previousElementSibling;
    for (let i = 0; i < 4 && sib; i++) {
      if (sib.tagName === 'LABEL' || sib.tagName === 'LEGEND') return sib.innerText.trim();
      const cand = sib.querySelector?.('label');
      if (cand && cand.innerText?.trim()) return cand.innerText.trim();
      sib = sib.previousElementSibling;
    }
    const row = el.closest('div,section,li,fieldset');
    if (row) {
      const q = row.querySelector('label,.label,[class*=label i]');
      if (q && q.innerText?.trim()) return q.innerText.trim();
    }
    // Workday wraps many questions in a fieldset whose legend holds the question text,
    // and marks the label up via aria-labelledby rather than a for= association.
    const fieldset = el.closest('fieldset');
    if (fieldset) {
      const legend = fieldset.querySelector('legend');
      if (legend && legend.innerText.trim()) return legend.innerText.trim();
    }
    const labelledBy = el.getAttribute('aria-labelledby');
    if (labelledBy) {
      const lookup = (id) => (rootNode && rootNode.getElementById ? rootNode.getElementById(id) : null) || document.getElementById(id);
      const parts = labelledBy.split(/\s+/)
        .map(lookup)
        .filter(Boolean)
        .map((n) => (n.innerText || '').trim())
        .filter(Boolean);
      if (parts.length) return parts.join(' ').trim();
    }
    if (el.getAttribute('aria-label')) return el.getAttribute('aria-label');
    if (el.getAttribute('placeholder')) return el.getAttribute('placeholder');
    // Shadow-DOM host element often carries the label attribute (SmartRecruiters spl-input)
    if (rootNode && rootNode.host) {
      const host = rootNode.host;
      const hostLabel = host.getAttribute('label') || host.getAttribute('aria-label') || host.getAttribute('placeholder');
      if (hostLabel && hostLabel.trim()) return hostLabel.trim();
    }
    return '';
  };

  const sel = [
    'input:not([type=hidden]):not([disabled])',
    'textarea:not([disabled])',
    'select:not([disabled])',
    '[contenteditable="true"]',
    '[role=combobox]',
  ].join(',');

  const fields = [];
  queryAllDeep(document, sel).forEach((el) => {
    const r = el.getBoundingClientRect();
    const isFile = el.tagName === 'INPUT' && (el.type || '').toLowerCase() === 'file';
    if (!isFile && r.width === 0 && r.height === 0 && !el.offsetParent) return;
    const f = {
      tag: el.tagName.toLowerCase(),
      type: el.type || null,
      name: el.name || null,
      id: el.id || null,
      ph: el.getAttribute('placeholder') || null,
      req: !!(el.required || el.getAttribute('aria-required') === 'true'),
      val: (el.value || '').slice(0, 80),
      label: labelFor(el),
      near: (() => {
        let n = el.parentElement;
        for (let i = 0; i < 8 && n; i++) {
          const aid = n.getAttribute && n.getAttribute('data-automation-id');
          if (aid || n.id) return aid ? `[data-automation-id="${aid}"]` : `#${n.id}`;
          n = n.parentElement;
        }
        return null;
      })(),
      css: (() => {
        try {
          const p = [];
          let n = el;
          while (n && n.nodeType === 1 && p.length < 4) {
            let s = n.tagName.toLowerCase();
            if (n.id) s += '#' + n.id;
            else if (n.className && typeof n.className === 'string')
              s += '.' + n.className.trim().split(/\s+/).slice(0, 2).join('.');
            p.unshift(s);
            n = n.parentElement;
          }
          return p.join(' > ');
        } catch { return ''; }
      })(),
    };
    if (f.tag === 'select') {
      f.options = Array.from(el.options).map(o => o.text.trim()).filter(Boolean).slice(0, 80);
    }
    fields.push(f);
  });

  const html = document.documentElement.outerHTML;
  const fp = [];
  const marks = {
    greenhouse: /greenhouse\.io|grnhse/i,
    lever: /lever\.co|jobsapi-lever/i,
    workday: /myworkdayjobs|workday/i,
    smartrecruiters: /smartrecruiters|smartrecruit/i,
    workable: /workable/i,
    breezy: /breezy\.hr/i,
    manatal: /manatal/i,
    moka: /mokahr|moka\.hr/i,
    sap_successfactors: /successfactors/i,
    oracle_taleo: /taleo/i,
  };
  for (const [k, re] of Object.entries(marks)) if (re.test(html)) fp.push(k);

  // Navigation controls that open the real application form (Workday and other
  // SPA portals keep the form behind one of these). Reported with their href so a
  // run can navigate straight to the form instead of clicking a submit-labelled
  // opener, which the fill engine treats as a submission.
  const openers = [];
  queryAllDeep(document, 'a,button,[role=button],input[type=submit],input[type=button]').forEach((el) => {
    const text = ((el.getAttribute('aria-label') || el.innerText || el.value || '') + '')
      .trim().replace(/\s+/g, ' ');
    if (!text || text.length > 60) return;
    if (!/apply|begin application|start application|easy apply|submit application|sign in|log in/i.test(text)) return;
    if (openers.length >= 12) return;
    const href = el.getAttribute('href');
    openers.push({
      tag: el.tagName.toLowerCase(),
      type: el.getAttribute('type') || null,
      text,
      href: href ? href.slice(0, 300) : null,
    });
  });

  // Every button and link with its automation id, so a plan can target one specific
  // control when several share a label (Workday's My Experience has three "Add"s,
  // one per section) without ever using a positional nth selector.
  const controls = [];
  queryAllDeep(document, 'button,[role=button],a,input[type=submit],input[type=button]').forEach((el) => {
    const text = ((el.getAttribute('aria-label') || el.innerText || el.value || '') + '')
      .trim().replace(/\s+/g, ' ');
    if (!text || text.length > 60) return;
    if (controls.length >= 80) return;
    controls.push({
      tag: el.tagName.toLowerCase(),
      text,
      aid: el.getAttribute('data-automation-id') || null,
      id: el.id || null,
      href: el.getAttribute('href') ? el.getAttribute('href').slice(0, 220) : null,
      disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'),
      // Nearest ancestor with an id or automation id plus its heading: a plan uses this
      // as a scope when several controls share one label.
      near: (() => {
        let n = el.parentElement;
        for (let i = 0; i < 8 && n; i++) {
          const aid = n.getAttribute && n.getAttribute('data-automation-id');
          if (aid || n.id) {
            const head = n.querySelector ? n.querySelector('h1,h2,h3,h4,legend') : null;
            return {
              sel: aid ? `[data-automation-id="${aid}"]` : `#${n.id}`,
              head: head ? (head.innerText || '').trim().slice(0, 40) : '',
            };
          }
          n = n.parentElement;
        }
        return null;
      })(),
    });
  });

  return {
    portal_fingerprints: [...new Set(fp)],
    fields,
    openers,
    controls,
    dropzones: [...document.querySelectorAll('[class*=upload i],[class*=dropzone i],[class*=drop-zone i]')]
      .slice(0, 5)
      .map(d => ({ text: (d.innerText || '').trim().slice(0, 100), css: d.tagName.toLowerCase() })),
    body_snippet: document.body.innerText.slice(0, 1200),
  };
};

const proxy = process.env.JOBFORM_PROXY;
const storagePath = String(process.env.JOBFORM_STORAGE || '').trim();
const storageSeed = storagePath && fs.existsSync(storagePath) ? { storageState: storagePath } : {};
const browser = await firefox.launch({ headless: true, proxy: proxy ? { server: proxy } : undefined });
const ctx = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  userAgent: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
  ...storageSeed,
});
const page = await ctx.newPage();

let navError = null;
const scanAll = async () => {
  const reports = [];
  let best = null;
  for (const fr of page.frames()) {
    try {
      const r = await fr.evaluate(EXTRACT);
      r.frame_url = fr.url();
      reports.push({ frame: fr.url().slice(0, 90), fields: r.fields.length });
      if (!best || r.fields.length > best.fields.length) best = r;
    } catch { /* cross-origin or detached */ }
  }
  return { best, reports };
};

try {
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout });
  // SPA portals (Workday, Phenom, SuccessFactors) render after domcontentloaded;
  // without waiting for network idle the dump catches a "Loading" shell with zero
  // fields. Bounded so a page that never goes idle still returns.
  await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});
  // Long forms render their lower sections lazily, so a Workday "My Experience"
  // step shows only its resume file input until the page is scrolled. Walk down and
  // back (bounded) so every section exists before the scan collects it.
  for (let pass = 0; pass < 3; pass++) {
    await page.evaluate(() => window.scrollBy(0, window.innerHeight)).catch(() => {});
    await page.waitForTimeout(700);
  }
  await page.evaluate(() => window.scrollTo(0, 0)).catch(() => {});
  await page.waitForTimeout(1500);
} catch (e) {
  navError = String(e).slice(0, 200);
}

let scan = await scanAll();

const best = scan.best;

console.log(JSON.stringify({
  title: await page.title(),
  url: page.url(),
  nav_error: navError,
  iframe_count: scan.reports.length - 1,
  frame_reports: scan.reports,
  ...(best || { portal_fingerprints: [], fields: [], openers: [], dropzones: [], body_snippet: '' }),
}, null, 1));

await browser.close();
