// jobform_fill.mjs — execute a fill plan on an application page.
// Usage: node jobform_fill.mjs <url> <plan.json> [--submit] [--outdir DIR]
// plan.json: { "actions": [
//   {"action":"fill","target":"#email","value":"x"},
//   {"action":"fill","target":"input[name=phone]","value":"6593737009","clear":true},
//   {"action":"select","target":"#country","value":"Singapore"},
//   {"action":"check","target":"input[name=consent]"},
//   {"action":"radio","target":"text=Yes"},           // clicks label containing text
//   {"action":"react_select","target":"[class*=placeholder]","value":"Python"},
//   {"action":"upload","target":"input[type=file]","value":"/path/resume.pdf"},
//   {"action":"click","target":"button:has-text('Next')"},
//   {"action":"wait","ms":2000},
//   {"action":"dump"}                                  // re-dump fields to stdout
// ]}
// Refuses final submit buttons unless --submit. Screenshots each step boundary + final state.

import { firefox } from 'playwright';
import { execFileSync } from 'child_process';
import fs from 'fs';
import path from 'path';

const [url, planFile] = process.argv.slice(2);
const doSubmit = process.argv.includes('--submit');
const outIdx = process.argv.indexOf('--outdir');
const outdir = outIdx > -1 ? process.argv[outIdx + 1] : '/tmp/jobapp';
if (!url || !planFile) { console.error('usage: node jobform_fill.mjs <url> <plan.json> [--submit] [--outdir D]'); process.exit(1); }
fs.mkdirSync(outdir, { recursive: true });
const plan = JSON.parse(fs.readFileSync(planFile, 'utf8'));
const allowedActions = new Set(['wait', 'reload', 'fill', 'type', 'select', 'check', 'upload', 'click', 'pick_option', 'probe', 'textdump', 'dump', 'create_account', 'verify_code']);
if (!Array.isArray(plan.actions) || plan.actions.some(step => !allowedActions.has(step.action) || 'nth' in step)) {
  throw new Error('plan contains an unsupported or positional action');
}

const log = [];
const proxy = process.env.JOBFORM_PROXY;
// Optional persistent session: JOBFORM_STORAGE names a storage-state file that is
// loaded when it exists and rewritten on exit, so a multi-step portal (Workday) can be
// completed by several runs sharing one authenticated session instead of one mega-plan.
const storagePath = String(process.env.JOBFORM_STORAGE || '').trim();
const storageSeed = storagePath && fs.existsSync(storagePath) ? { storageState: storagePath } : {};
const browser = await firefox.launch({ headless: true, proxy: proxy ? { server: proxy } : undefined });
const ctx = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  userAgent: 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36',
  acceptDownloads: true,
  ...storageSeed,
});
const page = await ctx.newPage();
page.setDefaultTimeout(15000);

// React 16-18 controlled-input bypass
async function reactFill(loc, value) {
  await loc.scrollIntoViewIfNeeded({ timeout: 8000 }).catch(() => {});
  // A label can resolve to a wrapper, a Workday prompt button or a contenteditable
  // instead of a value-bearing field; setting .value on those throws. Detect that and
  // fall back to real keystrokes, which those widgets understand.
  const info = await loc
    .evaluate((el) => ({ tag: el.tagName, editable: !!el.isContentEditable }))
    .catch(() => null);
  const isField = !!info && (info.tag === 'INPUT' || info.tag === 'TEXTAREA');
  if (!isField) {
    await loc.click({ force: true }).catch(async () => { await loc.dispatchEvent('click'); });
    await page.waitForTimeout(200);
    await page.keyboard.press('ControlOrMeta+a').catch(() => {});
    await page.keyboard.type(String(value ?? ''), { delay: 30 });
    return;
  }
  // focus by force: overlays (resume-parse panels, sticky headers) can block
  // natural clicks; force + dispatch keeps us moving
  await loc.fill('').catch(async () => {
    await loc.click({ force: true }).catch(() => loc.dispatchEvent('focus'));
    await page.keyboard.press('ControlOrMeta+a').catch(() => {});
    await page.keyboard.press('Delete').catch(() => {});
  });
  await loc.focus().catch(() => {});
  try {
    await loc.evaluate((el, v) => {
      const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
      const set = Object.getOwnPropertyDescriptor(proto, 'value').set;
      set.call(el, '');
      document.execCommand && document.execCommand('insertText', false, v);
      set.call(el, v);
      el.dispatchEvent(new Event('input', { bubbles: true }));
      el.dispatchEvent(new Event('change', { bubbles: true }));
      el.dispatchEvent(new Event('blur', { bubbles: true }));
    }, value);
  } catch {
    await page.keyboard.press('ControlOrMeta+a').catch(() => {});
    await page.keyboard.type(String(value ?? ''), { delay: 30 });
  }
}

let shot = 0;
let clickedSubmit = false;
const snap = async (tag) => {
  shot++;
  const p = path.join(outdir, `${String(shot).padStart(2, '0')}_${tag}.png`);
  await page.screenshot({ path: p, fullPage: true }).catch(() => {});
  log.push({ screenshot: p });
};

// resolve target on main page, else search all frames (Greenhouse embeds)
const pickWithin = async (scope, step) => {
  const target = step.target;
  let l;
    if (target.startsWith('@label|')) {
      const label = target.slice(7);
      const variants = [label, label + '*', label + ' *'];
      l = null;
      for (const v of variants) {
        const ctrl = scope.getByLabel(v, { exact: true }).and(scope.locator('input, textarea, select'));
        if (await ctrl.count() > 0) { l = ctrl; break; }
      }
      if (!l) {
        for (const v of variants) {
          const c = scope.getByLabel(v, { exact: true });
          if (await c.count() > 0) { l = c; break; }
        }
      }
      if (!l) {
        // tolerate trailing whitespace / optional required-asterisk: ^Label\s*\*?$
        const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const rx = new RegExp('^' + escaped + '\\s*\\*?$');
        const capped = scope.getByLabel(rx).and(scope.locator('input, textarea, select'));
        if (await capped.count() > 0) { l = capped; }
      }
      if (!l) {
        // Last resort: the real label can be longer than the accessible text a dump can
        // show (Workday appends the full terms sentence plus a policy link), so accept a
        // distinctive prefix of it. The plan author supplies the label text, so this is
        // still an explicit choice rather than a guess at page content.
        const loose = scope.getByLabel(label, { exact: false }).and(scope.locator('input, textarea, select'));
        if (await loose.count() > 0) { l = loose; }
      }
      if (!l) return null;
    } else if (target.startsWith('@button|')) {
      const label = target.slice(8);
      // exact:true name matching is CASE-SENSITIVE: a portal button that
      // says "Submit application" never matches a plan calling it "Submit
      // Application", and the submit step died resolving before any click.
      // Retry the whole-string name case-insensitively; the dangerous-control
      // guards still judge the RESOLVED element, so this loosens discovery,
      // never submission semantics.
      const nameRegex = (text) => {
        const esc = text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        return new RegExp('^\\s*' + esc + '\\s*$', 'i');
      };
      let buttons = scope.getByRole('button', { name: label, exact: true });
      if ((await buttons.count()) === 0) {
        buttons = scope.getByRole('button', { name: nameRegex(label) });
      }
      l = (await buttons.count()) > 0 ? buttons : scope.getByRole('link', { name: label, exact: true });
      if ((await l.count()) === 0) {
        l = scope.getByRole('link', { name: nameRegex(label) });
      }
    } else {
      l = scope.locator(target);
    }
    if ((await l.count()) > 0) {
      const n = await l.count();
      if (n === 1) return l.first();
      // Several controls share the label. Site chrome shadows the real control
      // (a header "Sign In" link ahead of the form's own, a nav "Apply" ahead of
      // the posting's), so prefer the first candidate outside header/nav/footer.
      for (let i = 0; i < n; i++) {
        const candidate = l.nth(i);
        const inChrome = await candidate
          .evaluate((el) => !!el.closest('header, nav, footer, [role=navigation], [role=banner]'))
          .catch(() => false);
        if (!inChrome) return candidate;
      }
      return l.first();
    }
  return null;
};

// One resolution pass: the main page, every frame, or a single scoping container when
// the plan names one (three Workday section "Add" buttons share a label, and positional
// nth selectors are forbidden). Returns null instead of throwing so callers can decide
// whether a miss is fatal.
const resolveBySection = async (step) => {
  // Semantic targeting: the control under a named section heading. Several Workday
  // sections each render their own "Add" button with identical markup, so the heading
  // is the only stable, non-positional handle. Walks up from the heading until the
  // container holding a matching control is found.
  const wanted = String(step.section || '').trim();
  const deadline = Date.now() + 20000;
  for (;;) {
    for (const fr of page.frames()) {
      try {
        const heading = fr.locator('h1,h2,h3,h4,h5,legend,[role=heading]')
          .filter({ hasText: wanted }).first();
        if ((await heading.count()) === 0) continue;
        let box = heading;
        for (let depth = 0; depth < 7; depth++) {
          const found = await pickWithin(box, step).catch(() => null);
          if (found) return { loc: found, scope: box, where: fr.url().slice(0, 60) };
          box = box.locator('xpath=..');
        }
      } catch { /* frame detached */ }
    }
    if (Date.now() >= deadline) return null;
    await page.waitForTimeout(1000);
  }
};

const tryResolve = async (step) => {
  if (String(step.section || '').trim()) return resolveBySection(step);
  const scopeSel = String(step.scope || '').trim();
  if (scopeSel) {
    for (const fr of page.frames()) {
      try {
        const box = fr.locator(scopeSel).first();
        if ((await box.count()) === 0) continue;
        const found = await pickWithin(box, step);
        if (found) return { loc: found, scope: box, where: fr.url().slice(0, 60) };
      } catch { /* detached or cross-origin frame */ }
    }
    return null;
  }
  const onMain = await pickWithin(page, step).catch(() => null);
  if (onMain) return { loc: onMain, scope: page, where: 'main' };
  for (const fr of page.frames()) {
    if (fr === page.mainFrame()) continue;
    try {
      const found = await pickWithin(fr, step);
      if (found) return { loc: found, scope: fr, where: fr.url().slice(0, 60) };
    } catch { /* detached or cross-origin frame */ }
  }
  return null;
};

const resolveWithRetry = async (step) => {
  // SPA portals (Workday, Phenom) render fields after navigation and between
  // steps, so a single resolve attempt fails on a page that is still loading.
  const deadline = Date.now() + (step.optional ? 4000 : 20000);
  let lastError = null;
  let reloaded = false;
  for (;;) {
    try {
      const found = await tryResolve(step);
      if (found) return found;
      lastError = new Error(`target not found in any frame: ${step.target}`);
    } catch (error) {
      lastError = error;
    }
    if (Date.now() >= deadline) throw lastError;
    if (!step.optional && !reloaded && Date.now() > deadline - 12000) {
      // Transient portal error page ("Something went wrong", please refresh):
      // one bounded reload, then keep looking for the target.
      reloaded = true;
      await page.reload({ waitUntil: 'domcontentloaded' }).catch(() => {});
      await page.waitForLoadState('networkidle', { timeout: 10000 }).catch(() => {});
      await page.waitForTimeout(2000);
    } else {
      await page.waitForTimeout(1000);
    }
  }
};

try {
  await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 });
  await page.waitForLoadState('networkidle', { timeout: 15000 }).catch(() => {});
  await page.waitForTimeout(3500);


  let stepNo = 0;
  for (const step of plan.actions) {
    stepNo++;
    let sel = null;
    if (!(step.action === 'wait' || step.action === 'reload' || step.action === 'dump' || step.action === 'textdump' || step.action === 'verify_code' || step.action === 'probe')) {
      try {
        sel = await resolveWithRetry(step);
      } catch (error) {
        if (!step.optional) throw error;
        // The landing step of a multi-step application varies between loads, so a plan
        // may mark actions optional: a miss skips the action instead of failing the run.
        log.push({ skipped: `${step.action}:${step.target}` });
        await snap(`${String(stepNo).padStart(2, '0')}-${step.action}-skipped`);
        continue;
      }
    }
    const loc = sel ? sel.loc : null;
    const scope = sel ? sel.scope : page;

    let actionError = null;
    try {
    switch (step.action) {
      case 'wait':
        await page.waitForTimeout(step.ms || 1000);
        break;

      case 'reload': {
        // Recovery primitive: Workday serves a transient "Something went wrong" page
        // after sign-in or a step transition. Reloading clears it. Not destructive.
        await page.reload({ waitUntil: 'domcontentloaded' }).catch(() => {});
        await page.waitForLoadState('networkidle', { timeout: 12000 }).catch(() => {});
        await page.waitForTimeout(2500);
        break;
      }

      case 'type': {
        // Real keystrokes, for widgets that ignore a synthetic value setter (Workday date
        // inputs reset to a default when the value is set programmatically).
        await loc.click({ force: true }).catch(async () => { await loc.dispatchEvent('click'); });
        await page.waitForTimeout(200);
        await page.keyboard.press('Control+a').catch(() => {});
        const typed = String(step.value ?? '');
        if (typed === '') {
          // An empty value means clear: Delete empties a selected text field, and for a
          // tag/chip input (Workday's Field of Study) a further Backspace removes the
          // trailing chip, which has no remove control the policy would allow clicking.
          await page.keyboard.press('Delete').catch(() => {});
          await page.waitForTimeout(150);
          await page.keyboard.press('Backspace').catch(() => {});
          await page.waitForTimeout(150);
          await page.keyboard.press('Backspace').catch(() => {});
        } else {
          await page.keyboard.type(typed, { delay: 60 });
        }
        await page.waitForTimeout(300);
        break;
      }

      case 'fill':
        await reactFill(loc, step.value);
        break;

      case 'select': {
        // try matching by label text first, fall back to value
        try {
          await loc.selectOption({ label: step.value });
        } catch {
          await loc.selectOption(step.value);
        }
        break;
      }

      case 'check': {
        const checkType = await loc.evaluate(el => ({ tag: el.tagName.toLowerCase(), type: (el.getAttribute('type') || '').toLowerCase() }));
        if (checkType.tag !== 'input' || !['checkbox', 'radio'].includes(checkType.type)) {
          throw new Error('check target is not a checkbox or radio input');
        }
        await loc.check({ force: true });
        break;
      }

      case 'upload': {
        await loc.setInputFiles(step.value);
        // resume parsers rewrite fields after upload — wait for spinner to clear
        await page.waitForTimeout(3000);
        await page.locator('[class*=spinner i],[class*=loading i]').waitFor({ state: 'hidden', timeout: 12000 }).catch(() => {});
        break;
      }

      case 'probe': {
        // Diagnose a stubborn widget: log its HTML, the interactive elements around it,
        // and, when a value is given, the option panel that typing produces.
        // A failed probe is diagnostic only: it must never abort an exploration run.
        try {
        const sel = await resolveWithRetry(step);
        const typedValue = String(step.value ?? '').trim();
        if (typedValue) {
          await sel.loc.click({ force: true }).catch(async () => { await sel.loc.dispatchEvent('click'); });
          await page.waitForTimeout(500);
          await page.keyboard.type(typedValue, { delay: 40 }).catch(() => {});
          await page.waitForTimeout(1800);
        }
        const panel = await page
          .locator('[role=option],[role=listitem],[data-automation-id*=promptOption i],[data-automation-id*=menuItem i],[data-automation-id*=searchResult i]')
          .allInnerTexts()
          .catch(() => []);
        const info = await sel.loc.evaluate((el) => {
          const near = el.closest('div,fieldset,section') || el.parentElement;
          const elements = Array.from((near || document).querySelectorAll('[data-automation-id],[aria-haspopup],[role]'))
            .slice(0, 25)
            .map((n) => ({
              t: n.tagName.toLowerCase(), role: n.getAttribute('role') || null,
              aid: n.getAttribute('data-automation-id') || null,
              pop: n.getAttribute('aria-haspopup') || null,
              txt: (n.innerText || '').trim().slice(0, 30),
            }));
          return { outer: el.outerHTML.slice(0, 700), near: near ? near.outerHTML.slice(0, 900) : '', elements };
        });
        console.log(JSON.stringify({
          event: 'probe', target: step.target, typed: typedValue,
          panel_options: panel.map((t) => t.trim().replace(/\s+/g, ' ')).filter(Boolean).slice(0, 40),
          ...info,
        }));
        } catch (error) {
          console.log(JSON.stringify({ event: 'probe_error', target: step.target, error: String((error && error.message) || error).slice(0, 200) }));
        }
        break;
      }

      case 'pick_option': {
        // Workday and friends render dropdowns as custom widgets: a text input or
        // button that opens a listbox. Click the control, type to filter when it is an
        // input, then click the matching option. Plain `select` never matches these.
        const value = String(step.value ?? '').trim();
        if (!value) throw new Error('pick_option requires a value');
        const ctrl = await resolveWithRetry(step);
        // react-select (Greenhouse/Remix and similar): the control is a
        // .select__input combobox whose selected value renders as a
        // [class*=single-value] element in the same container. Workday-shaped
        // verification (promptSelectionLabel) reads nothing here, which used to
        // trigger a retry that reopened and re-typed menus, leaving them open
        // for every later step to read as the wrong dropdown.
        const reactSelect = /select__input/.test(await ctrl.loc.getAttribute('class').catch(() => '') || '');
        const reactSelected = () => ctrl.loc.evaluate((el) => {
          // react-select DOM: .select__control > .select__value-container >
          // (.select__single-value, .select__input-container > input). The
          // selected label is the single-value element, a SIBLING of the
          // input's own wrapper - climb to the value container first.
          let root =
            el.closest('[class*=value-container]') ||
            el.closest('[class*=control]') ||
            el.closest('[class*=container]');
          if (!root || !root.querySelector('[class*=single-value]')) {
            root = root && root.parentElement;
          }
          const single = root && root.querySelector('[class*=single-value]');
          return single ? (single.textContent || '').trim().replace(/\s+/g, ' ') : '';
        }).catch(() => '');
        await ctrl.loc.scrollIntoViewIfNeeded({ timeout: 8000 }).catch(() => {});
        const openList = async () => {
          await ctrl.loc.click({ force: true }).catch(async () => { await ctrl.loc.dispatchEvent('click'); });
          await page.waitForTimeout(600);
          const seen = await page.locator('[role=option],[role=listitem],[data-automation-id*=promptOption i]')
            .count().catch(() => 0);
          if (seen === 0) {
            // Some widgets need the chevron button, not the field itself.
            const chevron = page.locator('[aria-haspopup=listbox],[data-automation-id*=promptIcon i],[class*=chevron i]').first();
            await chevron.click({ force: true, timeout: 3000 }).catch(() => {});
            await page.waitForTimeout(600);
          }
        };
        const optionSel = '[role=option],[role=listitem],[data-automation-id*=promptOption i],[data-automation-id*=menuItem i],[data-automation-id*=searchResult i],[class*=option i]';
        const escapedVal = value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        const exact = new RegExp('^\\s*' + escapedVal + '\\s*$', 'i');
        const prefix = new RegExp('^\\s*' + escapedVal, 'i');
        const pickFrom = async (filter) => {
          const opts = page.locator(optionSel).filter({ hasText: filter });
          const count = await opts.count().catch(() => 0);
          for (let i = 0; i < count; i++) {
            const candidate = opts.nth(i);
            if (!(await candidate.isVisible().catch(() => false))) continue;
            await candidate.click({ force: true }).catch(async () => { await candidate.dispatchEvent('click'); });
            return true;
          }
          return false;
        };
        const waitMenuReady = async (maxMs = 4000) => {
          const deadline = Date.now() + maxMs;
          while (Date.now() < deadline) {
            const loading = await page
              .locator('[class*=loading-message i],[class*=menu-notice--loading i]')
              .filter({ hasText: /loading/i })
              .first()
              .isVisible()
              .catch(() => false);
            if (!loading) {
              const hasMatch = await page.locator(optionSel).filter({ hasText: prefix }).first().isVisible().catch(() => false);
              if (hasMatch) return;
            }
            await page.waitForTimeout(300);
          }
        };
        const clearAndType = async () => {
          await ctrl.loc.click({ force: true }).catch(async () => { await ctrl.loc.dispatchEvent('click'); });
          await page.waitForTimeout(350);
          // Clear any pre-existing text (e.g. from a preceding `type` step or failed attempt)
          // so repeated typing never concatenates into garbled strings.
          await page.keyboard.press('ControlOrMeta+a').catch(() => {});
          await page.keyboard.press('Backspace').catch(() => {});
          await page.waitForTimeout(150);
          await page.keyboard.type(value, { delay: 40 }).catch(() => {});
          await page.waitForTimeout(800);
          await waitMenuReady(4000);
        };

        let picked = false;
        let strategy = 'none';
        let typed = await ctrl.loc.inputValue().catch(() => '');
        // If a preceding step already opened and loaded the matching option, click it directly.
        if (await pickFrom(exact)) {
          picked = true;
          strategy = 'already-open-exact';
        }
        if (!picked) {
          // Strategy order matters: the chevron TOGGLES the panel, so opening must not
          // happen before typing; a widget closed by a stray chevron click keeps the typed
          // text but never registers a selection, and the step then fails validation.
          await clearAndType();
          typed = await ctrl.loc.inputValue().catch(() => '');
          if (!typed) {
            await ctrl.loc.evaluate((el, v) => {
              if (el.tagName === 'INPUT') {
                const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
                setter.call(el, v);
                el.dispatchEvent(new Event('input', { bubbles: true }));
              }
            }, value).catch(() => {});
            await page.waitForTimeout(900);
            await waitMenuReady(3000);
            typed = await ctrl.loc.inputValue().catch(() => '');
          }
        }
        let seenTexts = [];
        try {
          seenTexts = (await page.locator(optionSel).allInnerTexts())
            .map((t) => t.trim().replace(/\s+/g, ' ')).filter(Boolean).slice(0, 8);
        } catch { /* panel not rendered */ }
        if (!picked && await pickFrom(exact)) { picked = true; strategy = 'option-exact'; }
        if (!picked && await pickFrom(prefix)) {
          picked = true; strategy = 'option-prefix';
        }
        if (!picked) {
          // A prompt whose panel is closed by the typing click needs its own opener.
          // Clicking the chevron / prompt icon is safe; pressing Enter on whatever the
          // panel highlights is not, so only a matched option is ever committed.
          const chevron = page.locator('[aria-haspopup=listbox],[data-automation-id*=promptIcon i],[data-automation-id*=promptContainer i],button[aria-expanded]').first();
          await chevron.click({ force: true, timeout: 3000 }).catch(() => {});
          await page.waitForTimeout(900);
          await waitMenuReady(2500);
          if (await pickFrom(exact) || await pickFrom(prefix)) {
            picked = true;
            strategy = 'panel-option';
          }
        }
        if (!picked) {
          // Do NOT fall back to a blind ArrowDown+Enter: the highlighted option is
          // whatever the panel lists first, which silently writes an unrelated value
          // (measured: Field of Study became "Accounting" although Electrical
          // Engineering was requested). Commit to nothing unless a visible option
          // actually matches the requested value.
          strategy = 'no-match';
        }
        await page.waitForTimeout(700);
        // The widget clears its search box after a real selection, so an empty input
        // proves nothing. Workday reports the truth in promptSelectionLabel /
        // promptAriaInstruction; verify there and retry once with the keyboard.
        const selectionState = async () => {
          const parts = await Promise.all([
            page.locator('[data-automation-id=promptSelectionLabel]').first().innerText().catch(() => ''),
            page.locator('[data-automation-id=promptAriaInstruction]').first().innerText().catch(() => ''),
          ]);
          return parts.map((t) => t.trim()).filter(Boolean).join(' / ');
        };
        const isSelected = (state) => /[1-9]\d*\s+items?\s+selected/i.test(state) || /[1-9]\d*\s+selected/i.test(state);
        let state = await selectionState();
        let verified = isSelected(state);
        let settled = '';
        const valueNorm = value.replace(/\s+/g, ' ').trim().toLowerCase();
        if (reactSelect) {
          settled = await reactSelected();
          // The list option can carry more than the plan value (a country list
          // shows "Singapore +65" or settles to "+65"), so a matched click that
          // populated single-value is verified.
          verified = settled !== '' && (settled.toLowerCase().startsWith(valueNorm) || picked);
          state = settled ? 'single-value: ' + settled : '';
        }
        if (!verified) {
          await clearAndType();
          // Same rule as above: click the option that matches, never Enter on whatever
          // the panel happens to highlight.
          if (await pickFrom(exact) || await pickFrom(prefix)) {
            picked = true;
            await page.waitForTimeout(900);
            if (reactSelect) {
              settled = await reactSelected();
              verified = settled !== '' && (settled.toLowerCase().startsWith(valueNorm) || picked);
              if (settled) state = 'single-value: ' + settled;
              strategy += verified ? '+matched-retry' : '+matched-retry-unverified';
            } else {
              state = await selectionState();
              verified = isSelected(state);
              strategy += verified ? '+matched-retry' : '+matched-retry-unverified';
            }
          } else {
            strategy += '+no-match';
          }
        }
        if (!settled) settled = await ctrl.loc.inputValue().catch(() => '');
        // Leave no menu open behind this step: react-select keeps the last
        // menu mounted while it is open, and a stale menu is exactly what later
        // steps would read as their own option list.
        if (reactSelect) {
          await page.keyboard.press('Escape').catch(() => {});
          await page.waitForTimeout(250);
        }
        log.push({ pick_option: value, picked, verified, strategy, typed: typed !== '', settled_value: settled, selection_state: state, options_seen: seenTexts });
        break;
      }

      case 'click': {
        const semantics = await loc.evaluate(el => ({
          tag: el.tagName.toLowerCase(), type: (el.getAttribute('type') || '').toLowerCase(),
          role: (el.getAttribute('role') || '').toLowerCase(),
          text: ((el.getAttribute('aria-label') || el.textContent || '')).trim().toLowerCase(),
        }));
        const dangerous = semantics.type === 'submit' || /^(submit|submit application|send application|apply|apply now)$/.test(semantics.text);
        if (dangerous && !doSubmit) {
          log.push({ skipped_dangerous_click: step.target });
          continue;
        }
        if (doSubmit && /submit|apply/.test(step.target.toLowerCase()) && !dangerous) {
          throw new Error('resolved element is not an actual submit control');
        }
        if (dangerous) {
          const auth = process.env.JOBFORM_AUTHORIZATION;
          const queueCli = process.env.JOBFORM_QUEUE_CLI;
          if (!auth || !queueCli) throw new Error('submission authorization environment missing');
          execFileSync('python3', [queueCli, 'verify-authorization', auth, url], { stdio: 'ignore' });
        }
        await loc.scrollIntoViewIfNeeded({ timeout: 8000 }).catch(() => {});
        await loc.click({ force: true }).catch(async () => { await loc.dispatchEvent('click'); });
        if (dangerous) clickedSubmit = true;
        // The dangerous click is the one real submission: it POSTs and swaps
        // the form region for a confirmation, which the following textdump step
        // must actually see.
        await page.waitForTimeout(dangerous ? 3000 : 1500);
        break;
      }

      case 'create_account': {
        const ctxt = String(step.target).replace(/^@button\|/, '');
        if (!/create account|sign up|register|sign in/i.test(ctxt)) {
          throw new Error('create_account target is not an account-creation control');
        }
        const csel = await resolveWithRetry(step);
        await csel.loc.scrollIntoViewIfNeeded({ timeout: 8000 }).catch(() => {});
        await csel.loc.click({ force: true }).catch(async () => { await csel.loc.dispatchEvent('click'); });
        await page.waitForTimeout(step.wait_ms || 2500);
        break;
      }

      case 'verify_code': {
        const fetcher = String(process.env.JOBFORM_CODE_FETCH || '').trim();
        if (!fetcher) throw new Error('verification code fetch helper is not configured');
        const query = String(step.gmail_query || '').trim();
        if (!query) throw new Error('verification step requires a gmail_query');
        if (step.code || step.code_file || step.value !== undefined) {
          throw new Error('verification code must be fetched, never embedded in the plan');
        }
        // Codes arrive ~60-100s after the click through the forward chain;
        // 120s cut it too close in the live run.
        const maxWait = Math.min(step.max_wait_ms || 90000, 240000);
        const fargv = fetcher.split(/\s+/);
        // The helper's default regex matches any 6-10 char word, so prose in the
        // email ("IMPORTANT", "Security") can be typed in as the code. Require a
        // digit by default: portal codes are digits-only or mixed, prose is not.
        // A plan may override with gmail_regex / gmail_index when a portal differs.
        const codeRegex = String(step.gmail_regex || '\\b(?=[A-Za-z0-9]{6,10}\\b)[A-Za-z0-9]*[0-9][A-Za-z0-9]*\\b');
        const codeIndex = Number.isInteger(step.gmail_index) ? String(step.gmail_index) : '0';
        // Every code the portal sent for EARLIER gate clicks is still in the
        // mailbox and would be fetched as fresh; scope every fetch to mail
        // that arrived after this step started (minus clock-slack), so only
        // the code issued for THIS click can match.
        const afterEpoch = Math.max(0, Math.floor(Date.now() / 1000) - 60);
        const scopedQuery = `${query} after:${afterEpoch}`;
        const runFetch = () => {
          try {
            const out = execFileSync(fargv[0], [...fargv.slice(1), '--query', scopedQuery, '--regex', codeRegex, '--index', codeIndex], { encoding: 'utf8' });
            return String(out || '').trim();
          } catch { return ''; }
        };
        let code = '';
        const deadline = Date.now() + maxWait;
        while (Date.now() < deadline) {
          code = runFetch();
          if (/^[A-Za-z0-9]{1,12}$/.test(code)) break;
          code = '';
          await page.waitForTimeout(10000);
        }
        if (!code) throw new Error('verification code not received within the time limit');
        const fieldSel = await resolveWithRetry({ target: step.field });
        // A human-check gate often splits the code across sibling
        // single-char inputs (Greenhouse: security-input-0..7). A value set
        // on one box cannot distribute; real keystrokes let the widget's
        // own auto-advance handlers place every character.
        const widget = await fieldSel.loc.evaluate((el) => {
          const match = (el.id || '').match(/^(.*\D)(\d+)$/);
          if (!match) return null;
          const base = match[1];
          const boxes = [];
          for (let i = 0; i < 12; i++) {
            const box = document.getElementById(base + i);
            if (!box || box.tagName !== 'INPUT') break;
            boxes.push(box);
          }
          return boxes.length >= 4 ? { base, count: boxes.length } : null;
        }).catch(() => null);
        if (widget) {
          await fieldSel.loc.scrollIntoViewIfNeeded({ timeout: 8000 }).catch(() => {});
          await fieldSel.loc.click({ force: true }).catch(() => {});
          await page.waitForTimeout(300);
          await page.keyboard.type(code, { delay: 60 });
          await page.waitForTimeout(500);
          log.push({ ok: 'verify_code_entered', field: String(step.field), widget_boxes: widget.count });
        } else {
          await reactFill(fieldSel.loc, code);
          log.push({ ok: 'verify_code_entered', field: String(step.field) });
        }
        const confirmTxt = String(step.confirm || '').replace(/^@button\|/, '');
        if (!confirmTxt) throw new Error('verification step requires a confirm button');
        const confirmSel = await resolveWithRetry({ target: String(step.confirm) });
        // The confirm click is a full click with all the same guards as the
        // click action: a portal whose code gate ends in a submit-labeled
        // button (Greenhouse's second "Submit application") must never fire
        // in a preview run, and must pass the runtime authorization exactly
        // like the gate-revealing click did.
        const confirmSemantics = await confirmSel.loc.evaluate(el => ({
          type: (el.getAttribute('type') || '').toLowerCase(),
          text: ((el.getAttribute('aria-label') || el.textContent || '')).trim().toLowerCase(),
        }));
        const confirmDangerous =
          confirmSemantics.type === 'submit' ||
          /^(submit|submit application|send application|apply|apply now)$/.test(confirmSemantics.text);
        if (confirmDangerous) {
          if (!doSubmit) {
            log.push({ skipped_dangerous_click: `verify_code confirm: ${confirmTxt}` });
            break;
          }
          const auth = process.env.JOBFORM_AUTHORIZATION;
          const queueCli = process.env.JOBFORM_QUEUE_CLI;
          if (!auth || !queueCli) throw new Error('submission authorization environment missing');
          execFileSync('python3', [queueCli, 'verify-authorization', auth, url], { stdio: 'ignore' });
        }
        await confirmSel.loc.scrollIntoViewIfNeeded({ timeout: 8000 }).catch(() => {});
        await confirmSel.loc.click({ force: true }).catch(async () => { await confirmSel.loc.dispatchEvent('click'); });
        await page.waitForTimeout(2500);
        // clear the code field so a later dump never leaks it
        await fieldSel.loc.fill('').catch(() => {});
        break;
      }

      case 'textdump': {
        // Confirmation evidence is main-frame-only; cross-origin frame text is never trusted.
        // Greenhouse renders the post-submit confirmation where the form was -
        // BELOW the job description, which alone runs ~6.7k chars. The old
        // 1200-char clip ended inside the JD and the receipt gate could never
        // see the confirmation; 12000 covers the full page plus the swap.
        const btxt = ((await page.locator('body').innerText().catch(() => '')) || '').trim();
        console.log(JSON.stringify({ event: 'text_after_submit', url: page.url(), text: btxt.replace(/\n+/g, ' | ').slice(0, 12000) }));
        break;
      }


      case 'dump': {
        // read field values from whichever frame has the most inputs
        let best = null;
        for (const fr of page.frames()) {
          try {
            const n = await fr.locator('input,textarea,select').count();
            if (n > (best?.n || 0)) {
              best = { fr, n };
            }
          } catch { /* empty frame */ }
        }
        if (!best) break;
        const fields = await best.fr.evaluate(() =>
          Array.from(document.querySelectorAll('input:not([type=hidden]),textarea,select')).map((el, i) => ({
            idx: i, tag: el.tagName.toLowerCase(), type: el.type || null, name: el.name || null, id: el.id || null,
            label: (() => {
              try {
                if (el.id) {
                  const l = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
                  if (l && l.innerText.trim()) return l.innerText.trim().slice(0, 90);
                }
                const wrap = el.closest('label');
                if (wrap && wrap.innerText.trim()) return wrap.innerText.trim().slice(0, 90);
                const fieldset = el.closest('fieldset');
                const legend = fieldset ? fieldset.querySelector('legend') : null;
                if (legend && legend.innerText.trim()) return legend.innerText.trim().slice(0, 90);
                return (el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().slice(0, 90);
              } catch { return ''; }
            })(),
            // select option lists, so the next plan can pick the right value
            options: el.tagName === 'SELECT'
              ? Array.from(el.options).map((o) => o.text.trim()).slice(0, 40)
              : undefined,
            val: (el.value || '').slice(0, 60), req: el.required || null,
            checked: (el.type === 'checkbox' || el.type === 'radio') ? !!el.checked : undefined,
            // Container automation id, so a field whose label is not machine-readable (a
            // Workday prompt inside a formField wrapper) can still be targeted by scope.
            near: (() => {
              let n = el.parentElement;
              for (let i = 0; i < 8 && n; i++) {
                const aid = n.getAttribute && n.getAttribute('data-automation-id');
                if (aid || n.id) return aid ? `[data-automation-id="${aid}"]` : `#${n.id}`;
                n = n.parentElement;
              }
              return null;
            })(),
          }))
        );
        console.log(JSON.stringify({ event: 'mid_dump', url: page.url(), frame: best.fr.url().slice(0, 70), fields }));
        // Buttons and links with their automation ids, so the next plan can target one
        // specific control when several share a label (three Workday section "Add"s).
        const controls = await best.fr.evaluate(() =>
          Array.from(document.querySelectorAll('button,[role=button],a,input[type=submit],input[type=button]'))
            .map((el) => ({
              text: ((el.getAttribute('aria-label') || el.innerText || el.value || '') + '').trim().replace(/\s+/g, ' ').slice(0, 60),
              aid: el.getAttribute('data-automation-id') || null,
              id: el.id || null,
              href: el.getAttribute('href') ? el.getAttribute('href').slice(0, 220) : null,
              disabled: !!(el.disabled || el.getAttribute('aria-disabled') === 'true'),
              // Nearest ancestor carrying an id or automation id, plus that container's
              // heading: this is what a plan uses as a scope when several controls share
              // one label (three Workday section "Add"s share data-automation-id=add-button).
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
            }))
            .filter((c) => c.text)
            .slice(0, 80)
        ).catch(() => []);
        if (controls.length) console.log(JSON.stringify({ event: 'controls', frame: best.fr.url().slice(0, 70), controls }));
        break;
      }
    }
    } catch (error) {
      // An optional step is best effort: a miss is skipped, and so is an action that
      // resolved but then failed (a label pointing at a widget the action cannot drive).
      if (!step.optional) throw error;
      actionError = String((error && error.message) || error).slice(0, 160);
      log.push({ failed: `${step.action}:${step.target}`, reason: actionError });
    }
    log.push({ ok: `${step.action}:${step.target}` });
    // Review checkpoint: a screenshot after every action, so each filled form can be
    // inspected before the plan is allowed to advance or submit.
    await snap(`${String(stepNo).padStart(2, '0')}-${step.action}`);
  }

  await snap('final');
  // validation errors check
  const errors = await page.evaluate(() =>
    Array.from(document.querySelectorAll('[class*=error i], [role=alert], .invalid-feedback'))
      .map(e => (e.innerText || '').trim()).filter(Boolean).slice(0, 10)
  );
  console.log(JSON.stringify({ status: 'done', submitted: clickedSubmit, submit_allowed: doSubmit, errors, log, final_url: page.url() }, null, 1));
} catch (e) {
  await snap('error');
  // The runner's failure message tails stdout, where the error field drowns
  // at the head of a multi-thousand-char log dump and is cut off. Print the
  // error compactly to stderr too: stderr is preferred whole, so failures
  // become legible ('verification code not received', 'target not found')
  // instead of an options list.
  console.error(String(e).slice(0, 400));
  console.log(JSON.stringify({ status: 'failed', error: String(e).slice(0, 400), log }, null, 1));
  process.exitCode = 2;
} finally {
  if (storagePath) {
    try {
      await ctx.storageState({ path: storagePath });
      fs.chmodSync(storagePath, 0o600);
    } catch { /* session state is best effort */ }
  }
  await browser.close();
}
