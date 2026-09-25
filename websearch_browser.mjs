#!/usr/bin/env node
/**
 * websearch_browser.mjs — browser-backed web search for the SG job scanner.
 *
 * WHY THIS EXISTS
 * The SearXNG backend cannot search from this host: every upstream general
 * engine (google/duckduckgo/brave/startpage) CAPTCHA-walls the shared NUS NAT
 * egress IP when it sees a plain HTTP client. A real browser fingerprint is
 * served normally from the same IP, so this drives Playwright Firefox instead.
 *
 * SearXNG's failure mode is also silent (HTTP 200 + empty results), so this
 * script FAILS LOUD: a blocked, captcha'd, or unparseable engine is an error,
 * never an empty result set. "No results" and "search is down" must never be
 * indistinguishable.
 *
 * Usage:
 *   node websearch_browser.mjs --query "<q>" [--engine auto|ddg|bing|mojeek|startpage]
 *                              [--limit 10] [--out results.json] [--timeout 30000]
 *
 * Exit codes: 0 = results obtained | 2 = all engines failed/blocked | 1 = usage error
 * Output: JSON on stdout (and to --out when given).
 *
 * Firefox, not Chromium: Chromium cannot be sandboxed on this host
 * (kernel.apparmor_restrict_unprivileged_userns=1), and Playwright would then
 * append --no-sandbox. Do not switch engines without solving that first.
 */

import { firefox } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

// ---------------------------------------------------------------- arg parsing

function parseArgs(argv) {
  const out = { engine: 'auto', limit: 10, timeout: 30000, out: null, query: null, headed: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    switch (a) {
      case '--query': out.query = argv[++i]; break;
      case '--engine': out.engine = (argv[++i] || 'auto').toLowerCase(); break;
      case '--limit': out.limit = Math.max(1, Math.min(50, parseInt(argv[++i], 10) || 10)); break;
      case '--timeout': out.timeout = Math.max(5000, parseInt(argv[++i], 10) || 30000); break;
      case '--out': out.out = argv[++i]; break;
      case '--headed': out.headed = true; break;
      default:
        if (!out.query && !a.startsWith('--')) out.query = a;
    }
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
if (!args.query) {
  process.stderr.write('usage: node websearch_browser.mjs --query "<q>" [--engine auto|ddg|bing|mojeek|startpage] [--limit N] [--out file.json]\n');
  process.exit(1);
}

// ------------------------------------------------------------ engine configs
// Selectors are literal and narrow. If a site changes markup the selector
// misses and the engine reports unparsed — which is an error, not a zero.

const ENGINES = {
  ddg: {
    name: 'duckduckgo-html',
    url: (q) => `https://html.duckduckgo.com/html/?q=${encodeURIComponent(q)}`,
    waitFor: '#links, .results, .no-results',
    itemSel: '.web-result, .result__body, .result',
    fields: {
      title: '.result__a, .result__title a',
      link: 'a.result__a, .result__title a, a[href]',
      snippet: '.result__snippet, .result-snippet',
    },
  },
  bing: {
    name: 'bing',
    url: (q) => `https://www.bing.com/search?q=${encodeURIComponent(q)}&count=20&setlang=en`,
    waitFor: '#b_results, #b_context',
    itemSel: '#b_results > li.b_algo',
    fields: { title: 'h2', link: 'h2 a', snippet: '.b_caption p, .b_lineclamp2, .b_algoSlug' },
  },
  mojeek: {
    name: 'mojeek',
    url: (q) => `https://www.mojeek.com/search?q=${encodeURIComponent(q)}`,
    waitFor: 'ul.results-standard, .results, body',
    itemSel: 'ul.results-standard li, .results li',
    fields: { title: 'a.title, h2 a', link: 'a.title, h2 a', snippet: 'p.s, .s' },
  },
  startpage: {
    name: 'startpage',
    url: (q) => `https://www.startpage.com/sp/search?query=${encodeURIComponent(q)}`,
    waitFor: '.w-gl__result, #main, body',
    itemSel: '.w-gl__result, .result',
    fields: { title: '.w-gl__result-title, h3, a', link: 'a.w-gl__result-url, a', snippet: '.w-gl__description, p' },
  },
};

const ENGINE_ORDER = ['ddg', 'bing', 'mojeek', 'startpage'];

// ------------------------------------------------------- block/captcha detect

const BLOCK_MARKERS = [
  'unusual traffic', 'are you a robot', 'verify you are human', 'captcha',
  'enable javascript and cookies', 'access denied', 'too many requests',
  'sorry/index', 'our systems have detected', 'automated queries', 'rate limit',
  'before you continue', 'checking your browser', 'just a moment',
];

function looksBlocked(text, resultCount) {
  const t = (text || '').toLowerCase();
  const hit = BLOCK_MARKERS.find((m) => t.includes(m));
  if (hit) return hit;
  // A page that is essentially empty is a failure, not zero results.
  if (resultCount === 0 && t.length < 400) return 'page-empty-or-consent-wall';
  return null;
}

// -------------------------------------------------------------- URL unwrapping

function unwrap(raw) {
  if (!raw) return '';
  let u = String(raw).trim();
  if (u.startsWith('//')) u = 'https:' + u;
  // DuckDuckGo wraps organic links: /l/?uddg=<encoded>&rut=...
  try {
    const parsed = new URL(u, 'https://duckduckgo.com');
    const uddg = parsed.searchParams.get('uddg');
    if (uddg) u = uddg;
  } catch { /* keep as-is */ }
  try {
    u = decodeURIComponent(u);
  } catch { /* keep as-is */ }
  // Drop advert/redirect noise: these are not organic results.
  if (/ad_provider=|ad_domain=|click_metadata=|aclick\?|y\.js\?|ad_type=/.test(u)) return '';
  if (!/^https?:\/\//i.test(u)) return '';
  return u;
}

function clean(s) {
  return String(s || '').replace(/\s+/g, ' ').trim();
}

function hostOf(u) {
  try { return new URL(u).hostname.replace(/^www\./, ''); } catch { return ''; }
}

// --------------------------------------------------------------- one engine

async function searchEngine(browser, key, query, opts) {
  const cfg = ENGINES[key];
  const started = Date.now();
  const res = { engine: key, label: cfg.name, ok: false, blocked: null, results: [], error: null, ms: 0 };
  let page;
  try {
    const ctx = await browser.newContext({
      locale: 'en-SG',
      timezoneId: 'Asia/Singapore',
      viewport: { width: 1366, height: 900 },
    });
    page = await ctx.newPage();
    page.setDefaultTimeout(opts.timeout);

    await page.goto(cfg.url(query), { waitUntil: 'domcontentloaded', timeout: opts.timeout });
    await page.locator(cfg.waitFor).first().waitFor({ timeout: Math.min(opts.timeout, 12000) }).catch(() => {});
    await page.waitForTimeout(1200);

    const bodyText = await page.locator('body').innerText().catch(() => '');
    const nodes = await page.locator(cfg.itemSel).all();

    for (const node of nodes) {
      if (res.results.length >= opts.limit) break;
      const title = clean(await node.locator(cfg.fields.title).first().innerText().catch(() => ''));
      const href = await node.locator(cfg.fields.link).first().getAttribute('href').catch(() => '');
      const snippet = clean(await node.locator(cfg.fields.snippet).first().innerText().catch(() => ''));
      const url = unwrap(href);
      if (!title || !url) continue;
      if (res.results.some((r) => r.url === url)) continue;
      res.results.push({ title, url, host: hostOf(url), snippet: snippet.slice(0, 300) });
    }

    const blocked = looksBlocked(bodyText, res.results.length);
    if (res.results.length === 0) {
      res.blocked = blocked || 'no-results-parsed';
      res.error = blocked ? `engine blocked: ${blocked}` : `parsed 0 results from ${nodes.length} candidate nodes (selectors may have drifted)`;
    } else {
      res.ok = true;
    }
  } catch (e) {
    res.error = String(e.message || e).slice(0, 200);
    res.blocked = 'navigation-error';
  } finally {
    if (page) await page.context().close().catch(() => {});
    res.ms = Date.now() - started;
  }
  return res;
}

// ------------------------------------------------------------------- run all

async function main() {
  const order = args.engine === 'auto' ? ENGINE_ORDER : [args.engine];
  for (const k of order) {
    if (!ENGINES[k]) {
      process.stderr.write(`unknown engine: ${k} (have: ${Object.keys(ENGINES).join(', ')})\n`);
      process.exit(1);
    }
  }

  const launchOpts = { headless: !args.headed };
  // Route through the DNS-pinning safe CONNECT proxy when asked to (webtools.py
  // sets WEBTOOL_PROXY). Destinations here are hardcoded engine URLs, so this is
  // belt-and-braces consistency rather than the load-bearing control it is for
  // webfetch_browser.mjs, which fetches externally-sourced URLs.
  const proxyServer = process.env.WEBTOOL_PROXY;
  if (proxyServer) launchOpts.proxy = { server: proxyServer };

  const browser = await firefox.launch(launchOpts);
  const attempts = [];
  let chosen = null;

  try {
    for (const key of order) {
      const attempt = await searchEngine(browser, key, args.query, { limit: args.limit, timeout: args.timeout });
      attempts.push(attempt);
      if (attempt.ok) { chosen = attempt; break; }
    }
  } finally {
    await browser.close().catch(() => {});
  }

  const payload = {
    query: args.query,
    engine_used: chosen ? chosen.engine : null,
    ok: Boolean(chosen),
    result_count: chosen ? chosen.results.length : 0,
    results: chosen ? chosen.results : [],
    attempts: attempts.map((a) => ({
      engine: a.engine, ok: a.ok, results: a.results.length, blocked: a.blocked, error: a.error, ms: a.ms,
    })),
    generated_at: new Date().toISOString(),
  };

  const json = JSON.stringify(payload, null, 2);
  process.stdout.write(json + '\n');
  if (args.out) {
    fs.mkdirSync(path.dirname(path.resolve(args.out)), { recursive: true });
    fs.writeFileSync(args.out, json);
  }

  if (!chosen) {
    process.stderr.write(`ALL ENGINES FAILED for query ${JSON.stringify(args.query)}: ` +
      attempts.map((a) => `${a.engine}=${a.blocked || 'error'}`).join('; ') + '\n');
    process.exit(2);
  }
}

main().catch((e) => {
  process.stderr.write('fatal: ' + String(e.stack || e.message || e) + '\n');
  process.exit(2);
});
