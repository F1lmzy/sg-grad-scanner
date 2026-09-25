#!/usr/bin/env node
/**
 * webfetch_browser.mjs — browser-backed page extraction for the SG job scanner.
 *
 * WHY THIS EXISTS
 * `web_extract` falls back to the SearXNG backend, which is search-only and
 * cannot return page content, so extraction was never available on this host.
 * A real browser also renders JS-only career portals (Workday, Phenom,
 * SuccessFactors, Radancy) that a static crawl sees as empty — and an empty
 * crawl is NOT evidence of zero roles.
 *
 * Safety: this fetches EXTERNALLY-SOURCED URLs, so it must be routed through the
 * DNS-pinning safe CONNECT proxy. Set WEBTOOL_PROXY (webtools.py does this) and
 * every connection is validated public-only; loopback, private, link-local,
 * reserved and rebinding destinations are refused by the proxy, not by us.
 * The proxy only tunnels port 443, so non-HTTPS targets are rejected up front
 * rather than silently failing at CONNECT.
 *
 * Usage:
 *   node webfetch_browser.mjs --url <https://...> [--out f.json] [--timeout ms]
 *                             [--wait ms] [--selector css] [--max-chars N]
 *
 * Exit: 0 = extracted | 3 = blocked/rejected | 2 = fetch failed | 1 = usage error
 */

import { firefox } from 'playwright';
import fs from 'node:fs';
import path from 'node:path';

function parseArgs(argv) {
  const out = { url: null, out: null, timeout: 45000, wait: 2500, selector: null, maxChars: 40000, headed: false };
  for (let i = 0; i < argv.length; i++) {
    switch (argv[i]) {
      case '--url': out.url = argv[++i]; break;
      case '--out': out.out = argv[++i]; break;
      case '--timeout': out.timeout = parseInt(argv[++i], 10) || 45000; break;
      case '--wait': out.wait = parseInt(argv[++i], 10) || 0; break;
      case '--selector': out.selector = argv[++i]; break;
      case '--max-chars': out.maxChars = parseInt(argv[++i], 10) || 40000; break;
      case '--headed': out.headed = true; break;
      default: if (!out.url && !argv[i].startsWith('--')) out.url = argv[i];
    }
  }
  return out;
}

const args = parseArgs(process.argv.slice(2));
if (!args.url) {
  process.stderr.write('usage: node webfetch_browser.mjs --url <https://...> [--out f.json]\n');
  process.exit(1);
}

// Reject non-HTTPS / credential-bearing / non-global-literal targets before we
// open anything. The proxy is the real enforcement; this is fail-fast clarity.
function preflight(raw) {
  let u;
  try { u = new URL(raw); } catch { return 'unparseable URL'; }
  if (u.protocol !== 'https:') return `only https is supported (proxy tunnels 443 only), got ${u.protocol}`;
  if (u.username || u.password) return 'credential-bearing URL rejected';
  const host = u.hostname;
  if (/^(localhost|.*\.local|.*\.internal)$/i.test(host)) return `non-public hostname rejected: ${host}`;
  if (/^\[/.test(host) || /^\d+\.\d+\.\d+\.\d+$/.test(host)) {
    // Literal addresses: let the proxy reject non-global ones, but refuse the
    // obviously-private ranges here so the error is legible.
    if (/^(127\.|10\.|192\.168\.|169\.254\.|0\.|::1)/.test(host) || /^172\.(1[6-9]|2\d|3[01])\./.test(host)) {
      return `private/loopback address rejected: ${host}`;
    }
  }
  return null;
}

const preErr = preflight(args.url);
if (preErr) {
  process.stdout.write(JSON.stringify({ ok: false, url: args.url, error: preErr, blocked: 'preflight-rejected' }, null, 2) + '\n');
  process.stderr.write('preflight rejected: ' + preErr + '\n');
  process.exit(3);
}

const BLOCK_MARKERS = [
  'unusual traffic', 'are you a robot', 'verify you are human', 'captcha',
  'access denied', 'too many requests', 'checking your browser', 'just a moment',
  'enable javascript and cookies', 'request blocked', 'attention required',
];

// Error pages serve HTTP 200 with real body text, so length alone must never be
// treated as success. A soft-404 that reads as valid output is worse than a hard
// failure: it looks like evidence.
const ERROR_URL_MARKERS = ['errorpage', 'errortype=', '/error', '/404', 'notfound', 'not-found', 'page-not-found'];
const ERROR_TEXT_MARKERS = ['page not found', 'no longer available', 'cannot be found',
  'doesn\u2019t exist', "doesn't exist", 'temporarily unavailable', 'something went wrong',
  'we are unable to find', 'error 404'];

function detectBlock(text, finalUrl, requestedUrl) {
  const t = (text || '').toLowerCase();
  if (t.length < 200) return 'page-empty-or-consent-wall';

  const fu = String(finalUrl || '').toLowerCase();
  const hit = ERROR_URL_MARKERS.find((m) => fu.includes(m));
  if (hit) return `redirected to an error page (${hit})`;

  // A redirect that leaves the requested path entirely is a failure signal too.
  try {
    const req = new URL(requestedUrl);
    const fin = new URL(finalUrl);
    if (req.hostname === fin.hostname && req.pathname !== fin.pathname &&
        /error|404|notfound/i.test(fin.pathname)) {
      return 'redirected to an error path';
    }
  } catch { /* ignore */ }

  const blockHit = BLOCK_MARKERS.find((m) => t.includes(m));
  if (blockHit) return blockHit;

  // Only consult error text when the page is small — real listings can contain
  // the word "error" legitimately.
  if (t.length < 3000) {
    const errHit = ERROR_TEXT_MARKERS.find((m) => t.includes(m));
    if (errHit) return `error text on page (${errHit})`;
  }
  return null;
}

// Job postings frequently carry structured data; prefer it when present.
async function extractStructured(page) {
  return page.evaluate(() => {
    const out = { jobPosting: null, jsonLdCount: 0 };
    try {
      const nodes = Array.from(document.querySelectorAll('script[type="application/ld+json"]'));
      out.jsonLdCount = nodes.length;
      for (const n of nodes) {
        try {
          const parsed = JSON.parse(n.textContent || '{}');
          const items = Array.isArray(parsed) ? parsed : [parsed];
          for (const it of items) {
            const t = it && it['@type'];
            const isJob = t === 'JobPosting' || (Array.isArray(t) && t.includes('JobPosting'));
            if (isJob && !out.jobPosting) {
              out.jobPosting = {
                title: it.title || null,
                company: (it.hiringOrganization && it.hiringOrganization.name) || null,
                datePosted: it.datePosted || null,
                validThrough: it.validThrough || null,
                employmentType: it.employmentType || null,
                experienceRequirements: it.experienceRequirements || null,
              };
            }
          }
        } catch { /* ignore malformed block */ }
      }
    } catch { /* ignore */ }
    return out;
  });
}

async function run() {
  const started = Date.now();
  const result = {
    url: args.url,
    final_url: null,
    http_status: null,
    title: null,
    ok: false,
    blocked: null,
    error: null,
    text_length: 0,
    text: '',
    structured: null,
    ms: 0,
  };

  const launch = { headless: !args.headed };
  const proxyServer = process.env.WEBTOOL_PROXY;
  if (proxyServer) {
    launch.proxy = { server: proxyServer };
    result.proxied = true;
  } else {
    result.proxied = false;
  }

  const browser = await firefox.launch(launch);
  let ctx;
  try {
    ctx = await browser.newContext({
      locale: 'en-SG',
      timezoneId: 'Asia/Singapore',
      viewport: { width: 1366, height: 900 },
    });
    const page = await ctx.newPage();
    page.setDefaultTimeout(args.timeout);

    const resp = await page.goto(args.url, { waitUntil: 'domcontentloaded', timeout: args.timeout });
    result.http_status = resp ? resp.status() : null;
    result.final_url = page.url();
    result.title = await page.title().catch(() => '');

    // Give JS-rendered portals a chance to populate.
    await page.waitForTimeout(Math.max(0, args.wait));
    // Nudge lazy-loaded listings.
    await page.evaluate(() => window.scrollBy(0, 1200)).catch(() => {});
    await page.waitForTimeout(600);

    if (args.selector) {
      const t = await page.locator(args.selector).first().innerText({ timeout: 8000 }).catch(() => '');
      result.text = t || '';
    } else {
      result.text = await page.locator('body').innerText().catch(() => '');
    }

    result.structured = await extractStructured(page).catch(() => null);
    result.text = String(result.text || '').replace(/\n{3,}/g, '\n\n').trim();
    result.text_length = result.text.length;

    const blocked = detectBlock(result.text, result.final_url, result.url);
    if (blocked) {
      result.blocked = blocked;
      result.error = `blocked or empty page: ${blocked}`;
    } else if (result.structured && result.structured.jobPosting) {
      result.ok = true;
    } else if (result.text_length >= 200) {
      result.ok = true;
    } else {
      result.error = 'extracted text too short to trust';
    }

    if (result.ok && result.text.length > args.maxChars) {
      result.text = result.text.slice(0, args.maxChars);
      result.truncated = true;
    }
    if (!result.ok) result.text = result.text.slice(0, 500);
  } catch (e) {
    result.error = String(e.message || e).slice(0, 300);
  } finally {
    if (ctx) await ctx.close().catch(() => {});
    await browser.close().catch(() => {});
    result.ms = Date.now() - started;
  }

  const json = JSON.stringify(result, null, 2);
  process.stdout.write(json + '\n');
  if (args.out) {
    fs.mkdirSync(path.dirname(path.resolve(args.out)), { recursive: true });
    fs.writeFileSync(args.out, json);
  }
  if (result.ok) process.exit(0);
  process.exit(result.blocked ? 3 : 2);
}

run().catch((e) => {
  process.stderr.write('fatal: ' + String(e.stack || e.message || e) + '\n');
  process.exit(2);
});
