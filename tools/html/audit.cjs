#!/usr/bin/env node
'use strict';
/*
audit.cjs: check HTML pages, notes and slide decks with axe-core in a real browser.

Usage: node audit.cjs [options] FILE_OR_URL...

What it checks, in every state it visits (initial page, each viewport, each slide of a
deck, revealed answers, named states such as a reading view):
  - axe-core rules tagged WCAG 2.0/2.1/2.2 A and AA, plus axe best-practice rules
    (heading order, one h1, unique landmarks); "needs review" results are counted, not passed;
  - horizontal page overflow at each viewport (WCAG 1.4.10 reflow; use 320 px wide);
  - aria-labelledby / aria-describedby pointing at ids that do not exist;
  - duplicate ids, in-page links to missing targets, images that fail to load;
  - alt text or labels that are placeholders ("png", "image", "No description has been
    provided for this image"), file names, or a copy of the nearest heading;
  - JavaScript errors, and (with --offline) requests to other hosts.
It also records the heading outline, image names and MathML counts for a person to read.

What it cannot check: whether alt text is correct, whether reading order makes sense,
contrast that axe marks "needs review", math speech, or screen-reader behaviour.
A pass here is not WCAG conformance.

Exit codes: 0 all files pass, 1 issues found, 2 usage or setup error.
*/
const fs = require('fs');
const os = require('os');
const path = require('path');
const { parseArgs } = require('util');
const { pathToFileURL } = require('url');
const C = require('./common.cjs');

const USAGE = `Usage: node audit.cjs [options] FILE_OR_URL...
  --viewports LIST       widths x heights, first one is the main one (default 1280x900,320x900)
  --deck                 walk a slide deck: scan, press --next, scan, ... until the slide stops changing
  --next SPEC            how to go to the next slide: key:ArrowRight (default) or click:SELECTOR
  --max-slides N         stop the deck walk after N slides (default 300)
  --reveal SELECTOR      click every visible match (e.g. 'button[aria-expanded="false"]'), then scan again;
                         in a deck, on every slide
  --state NAME=STEPS     also scan a named state reached by steps, e.g.
                         --state "reading=click:#reading-view" (repeatable; steps: click, press, focus,
                         check, uncheck, fill, select, wait, waitfor, separated by ;)
  --wait-for SELECTOR    wait for this selector after loading (e.g. 'html[data-ready]')
  --keep-details-closed  do not open <details> before scanning (default: open them all)
  --fragment             the file is an HTML fragment (e.g. a Canvas page body); wrap it in a page with an h1
  --offline              block requests to other hosts and report them as issues
  --require-math-labels  fail when a <math> element has no alttext or aria-label
  --ignore RULE          waive an axe rule id (repeatable; recorded in the report)
  --no-best-practice     only WCAG-tagged axe rules
  --axe PATH             axe.min.js (default: AXE_PATH, else node_modules/axe-core)
  --browser-channel CH   chrome, msedge or bundled (default: try bundled, chrome, msedge)
  --browser-path PATH    browser executable
  --out FILE             write the JSON report (with SHA-256 of each file) for release_gate.py
  --json                 print the JSON report instead of the summary
  -h, --help`;

const PLACEHOLDER = '^(no description has been provided for this image|png|jpe?g|gif|svg|svg\\+xml|webp|' +
  'image|img|picture|photo|graphic|figure|fig\\.?|diagram|chart|plot|graph|icon|output|screenshot|' +
  'untitled|alt|alt text|placeholder|todo|tbd|lecture illustration|interactive diagram)(\\s*\\d+)?\\.?$';

function options() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      viewports: { type: 'string', default: '1280x900,320x900' },
      deck: { type: 'boolean', default: false },
      next: { type: 'string', default: 'key:ArrowRight' },
      'max-slides': { type: 'string', default: '300' },
      reveal: { type: 'string', multiple: true, default: [] },
      state: { type: 'string', multiple: true, default: [] },
      'wait-for': { type: 'string' },
      'keep-details-closed': { type: 'boolean', default: false },
      fragment: { type: 'boolean', default: false },
      offline: { type: 'boolean', default: false },
      'require-math-labels': { type: 'boolean', default: false },
      ignore: { type: 'string', multiple: true, default: [] },
      'no-best-practice': { type: 'boolean', default: false },
      axe: { type: 'string' },
      'browser-channel': { type: 'string' },
      'browser-path': { type: 'string' },
      out: { type: 'string' },
      json: { type: 'boolean', default: false },
      help: { type: 'boolean', short: 'h', default: false },
    },
  });
  if (values.help) { console.log(USAGE); process.exit(0); }
  if (!positionals.length) throw new C.UsageError('Give at least one HTML file or URL.');
  const states = values.state.map(s => {
    const i = s.indexOf('=');
    if (i < 1) throw new C.UsageError(`--state needs NAME=STEPS, got "${s}"`);
    return { name: s.slice(0, i).trim(), steps: C.parseSteps(s.slice(i + 1)) };
  });
  const next = values.next.match(/^(key|click):(.+)$/);
  if (!next) throw new C.UsageError('--next must be key:KEY or click:SELECTOR');
  const tags = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
  if (!values['no-best-practice']) tags.push('best-practice');
  return {
    targets: positionals, viewports: C.parseViewports(values.viewports), deck: values.deck,
    next: { kind: next[1], arg: next[2] }, maxSlides: Number(values['max-slides']) || 300,
    reveal: values.reveal, states, waitFor: values['wait-for'], keepDetailsClosed: values['keep-details-closed'],
    fragment: values.fragment, offline: values.offline, requireMathLabels: values['require-math-labels'],
    ignore: values.ignore, tags, axe: values.axe, browserChannel: values['browser-channel'],
    browserPath: values['browser-path'], out: values.out, json: values.json,
  };
}

/* Runs inside the page. Must be self-contained. */
function pageChecks({ placeholderPattern }) {
  const placeholder = new RegExp(placeholderPattern, 'i');
  const shown = e => {
    if (!e.getClientRects().length) return false;
    const s = getComputedStyle(e);
    return s.visibility !== 'hidden' && s.display !== 'none' && !e.closest('[aria-hidden="true"]');
  };
  const cssPath = e => {
    const parts = [];
    while (e && e.nodeType === 1 && e !== document.documentElement && e !== document.body) {
      if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) { parts.unshift('#' + CSS.escape(e.id)); break; }
      const tag = e.tagName.toLowerCase();
      const same = e.parentElement ? [...e.parentElement.children].filter(c => c.tagName === e.tagName) : [e];
      parts.unshift(same.length > 1 ? `${tag}:nth-of-type(${same.indexOf(e) + 1})` : tag);
      e = e.parentElement;
    }
    return parts.join(' > ') || 'body';
  };
  const textOf = id => { const el = document.getElementById(id); return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; };
  const clean = s => (s || '').replace(/\s+/g, ' ').trim();

  const ids = [...document.querySelectorAll('[id]')].map(e => e.id).filter(Boolean);
  const seen = {};
  ids.forEach(id => { seen[id] = (seen[id] || 0) + 1; });
  const duplicateIds = Object.keys(seen).filter(id => seen[id] > 1);

  const missingIdRefs = [];
  for (const el of document.querySelectorAll('[aria-labelledby],[aria-describedby]')) {
    for (const attribute of ['aria-labelledby', 'aria-describedby']) {
      for (const id of (el.getAttribute(attribute) || '').split(/\s+/).filter(Boolean)) {
        if (!document.getElementById(id)) missingIdRefs.push({ target: cssPath(el), attribute, id });
      }
    }
  }
  const brokenAnchors = [...new Set([...document.querySelectorAll('a[href^="#"]')].map(a => a.getAttribute('href'))
    .filter(h => {
      if (h.length < 2 || h === '#top') return false;
      let id = h.slice(1);
      try { id = decodeURIComponent(id); } catch { /* keep raw */ }
      return !document.getElementById(id) && !document.getElementsByName(id).length;
    }))];
  const brokenImages = [...document.images].filter(i => i.getAttribute('src') && i.complete && i.naturalWidth === 0).map(cssPath);

  const headingEls = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"]')].filter(shown);
  const headings = headingEls.map(e => ({
    level: Number(e.getAttribute('aria-level') || (/^H\d$/.test(e.tagName) ? e.tagName[1] : 2)),
    text: clean(e.textContent).slice(0, 100),
  }));
  const nearestHeading = e => {
    let found = null;
    for (const h of headingEls) { if (h.compareDocumentPosition(e) & Node.DOCUMENT_POSITION_FOLLOWING) found = h; else break; }
    return found ? clean(found.textContent) : '';
  };
  const nameOf = e => clean(e.getAttribute('aria-label')) ||
    clean((e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean).map(textOf).join(' ')) ||
    (e.tagName === 'IMG' || e.tagName === 'INPUT' ? clean(e.getAttribute('alt')) : '') ||
    (e.tagName.toLowerCase() === 'svg' && e.querySelector(':scope > title') ? clean(e.querySelector(':scope > title').textContent) : '') ||
    (e.tagName === 'CANVAS' ? clean(e.textContent) : '');

  const images = [], suspectAlt = [];
  for (const e of document.querySelectorAll('img, svg[role="img"], [role="img"], canvas, input[type="image"]')) {
    if (!shown(e)) continue;
    if (e.tagName === 'IMG' && e.getAttribute('alt') === '') { images.push({ target: cssPath(e), name: '', decorative: true }); continue; }
    if (['presentation', 'none'].includes(e.getAttribute('role'))) continue;
    const name = nameOf(e);
    const description = clean((e.getAttribute('aria-describedby') || '').split(/\s+/).filter(Boolean).map(textOf).join(' '));
    images.push({ target: cssPath(e), name: name.slice(0, 300), description: description.slice(0, 300) });
    let reason = null;
    if (!name) reason = e.tagName === 'CANVAS' ? 'a canvas drawing with no text alternative' : null;
    else if (placeholder.test(name)) reason = 'placeholder text, not a description';
    else if (/^[\w\-. ]+\.(png|jpe?g|gif|svg|webp|bmp|tiff?)$/i.test(name)) reason = 'a file name, not a description';
    else if (name.toLowerCase() === nearestHeading(e).toLowerCase()) reason = 'a copy of the nearest heading, not a description';
    if (reason) suspectAlt.push({ target: cssPath(e), name: name.slice(0, 120), reason });
  }
  const maths = [...document.querySelectorAll('math')];
  const unlabeled = maths.filter(m => !(m.getAttribute('alttext') || m.getAttribute('aria-label') || m.closest('[role="img"][aria-label]')));
  return {
    duplicateIds, missingIdRefs, brokenAnchors, brokenImages, headings, images, suspectAlt,
    math: { count: maths.length, unlabeled: unlabeled.length, unlabeledTargets: unlabeled.slice(0, 20).map(cssPath) },
  };
}

/* Runs inside the page: does the page scroll sideways, and which elements stick out? */
function overflowCheck() {
  const width = innerWidth, scrollWidth = document.documentElement.scrollWidth;
  if (scrollWidth <= width + 1) return null;
  const cssPath = e => {
    const parts = [];
    while (e && e.nodeType === 1 && e !== document.documentElement && e !== document.body) {
      if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) { parts.unshift('#' + CSS.escape(e.id)); break; }
      const tag = e.tagName.toLowerCase();
      const same = e.parentElement ? [...e.parentElement.children].filter(c => c.tagName === e.tagName) : [e];
      parts.unshift(same.length > 1 ? `${tag}:nth-of-type(${same.indexOf(e) + 1})` : tag);
      e = e.parentElement;
    }
    return parts.join(' > ') || 'body';
  };
  // An element sticks out if it ends past the viewport and no scrolling or clipping
  // ancestor holds it in. Report the outermost such elements.
  const contained = e => {
    for (let a = e.parentElement; a && a !== document.body; a = a.parentElement) {
      if (getComputedStyle(a).overflowX !== 'visible' && a.getBoundingClientRect().right <= width + 1) return true;
    }
    return false;
  };
  // 1: the box itself ends past the viewport; 2: the box fits but its content spills out.
  const sticks = e => {
    const r = e.getBoundingClientRect();
    if (r.width === 0) return 0;
    if (r.right > width + 1) return 1;
    if (getComputedStyle(e).overflowX === 'visible' && e.scrollWidth > e.clientWidth + 1 && r.left + e.scrollWidth > width + 1) return 2;
    return 0;
  };
  const offenders = [];
  for (const e of document.body.querySelectorAll('*')) {
    const kind = sticks(e);
    if (!kind || contained(e)) continue;
    const parent = e.parentElement;
    if (kind === 1 && parent && parent !== document.body && parent.getBoundingClientRect().right > width + 1 && !contained(parent)) continue;
    if (kind === 2 && [...e.children].some(c => sticks(c))) continue;
    offenders.push({ target: cssPath(e), right: Math.round(Math.max(e.getBoundingClientRect().right, e.getBoundingClientRect().left + e.scrollWidth)) });
    if (offenders.length >= 5) break;
  }
  return { width, scrollWidth, offenders };
}

function fingerprint() {
  const text = location.hash + '|' + (document.body ? document.body.innerText : '');
  let h = 5381;
  for (let i = 0; i < text.length; i++) h = ((h << 5) + h + text.charCodeAt(i)) | 0;
  return h + ':' + text.length;
}

async function runAxe(page, axe, tags) {
  const present = await page.evaluate(() => typeof window.axe !== 'undefined' && typeof window.axe.run === 'function');
  // Hide AMD/CommonJS loaders (nbconvert pages load require.js) so axe sets window.axe.
  if (!present) await page.addScriptTag({ content: '(function(define,module,exports){\n' + axe.source + '\n}).call(window);' });
  return page.evaluate(async t => {
    const r = await window.axe.run(document, { runOnly: { type: 'tag', values: t }, resultTypes: ['violations', 'incomplete'] });
    const nodes = (v, n) => v.nodes.slice(0, n).map(x => ({ target: x.target.join(' '), summary: (x.failureSummary || '').slice(0, 400) }));
    return {
      violations: r.violations.map(v => ({ id: v.id, impact: v.impact, help: v.help, helpUrl: v.helpUrl, nodes: nodes(v, 50) })),
      needsReview: r.incomplete.map(v => ({ id: v.id, help: v.help, nodes: nodes(v, 50) })),
      passes: r.passes.length,
    };
  }, tags);
}

async function clickReveals(page, selectors, max = 60) {
  let clicked = 0;
  for (const selector of selectors) {
    let last = null, repeats = 0;
    while (clicked < max) {
      const handle = await page.evaluateHandle(sel => [...document.querySelectorAll(sel)]
        .find(e => e.getClientRects().length && !e.disabled && getComputedStyle(e).visibility !== 'hidden') || null, selector);
      const element = handle.asElement();
      if (!element) break;
      const id = await element.evaluate(e => e.outerHTML.slice(0, 200));
      repeats = id === last ? repeats + 1 : 0;
      if (repeats >= 20) break;
      last = id;
      try { await element.click({ timeout: 2000 }); clicked++; } catch { break; }
      await page.waitForTimeout(60);
    }
  }
  return clicked;
}

async function auditTarget(browser, axe, opts, target) {
  const info = C.resolveTarget(target);
  let url = info.url;
  let temp = null;
  if (opts.fragment) {
    if (!info.path) throw new C.UsageError('--fragment needs a local file');
    const title = path.basename(info.path).replace(/\.[^.]+$/, '').replace(/[-_]+/g, ' ');
    const body = fs.readFileSync(info.path, 'utf8');
    temp = path.join(os.tmpdir(), `audit-fragment-${process.pid}-${Date.now()}.html`);
    fs.writeFileSync(temp, `<!doctype html><html lang="en"><head><meta charset="utf-8">` +
      `<meta name="viewport" content="width=device-width,initial-scale=1">` +
      `<base href="${pathToFileURL(path.dirname(info.path)).href}/"><title>${title}</title></head>` +
      `<body><main><h1>${title}</h1>\n${body}\n</main></body></html>`);
    url = pathToFileURL(temp).href;
  }
  const result = {
    target, path: info.path, url: info.url, sha256: info.sha256, pass: true, issues: [],
    needsReview: {}, waived: opts.ignore, states: [], headings: [], images: [], math: null,
    deck: opts.deck ? { slides: 0 } : undefined, fragmentWrapped: opts.fragment || undefined,
  };
  const violations = new Map(), review = new Map(), extra = {
    duplicateIds: new Set(), missingIdRefs: new Map(), brokenAnchors: new Set(), brokenImages: new Set(),
    suspectAlt: new Map(), overflow: [], pageErrors: new Set(), externalRequests: new Set(), unlabeledMath: new Set(),
  };
  const resources = new Map();

  async function record(page, state, viewport) {
    const scan = await runAxe(page, axe, opts.tags);
    const checks = await page.evaluate(pageChecks, { placeholderPattern: PLACEHOLDER });
    const overflow = await page.evaluate(overflowCheck);
    const vp = `${viewport.width}x${viewport.height}`;
    for (const v of scan.violations) {
      if (opts.ignore.includes(v.id)) continue;
      const entry = violations.get(v.id) || { id: v.id, impact: v.impact, help: v.help, helpUrl: v.helpUrl, states: new Set(), nodes: new Map() };
      entry.states.add(`${state}@${vp}`);
      for (const n of v.nodes) if (!entry.nodes.has(n.target)) entry.nodes.set(n.target, n.summary);
      violations.set(v.id, entry);
    }
    for (const v of scan.needsReview) {
      const entry = review.get(v.id) || { id: v.id, help: v.help, nodes: new Set() };
      v.nodes.forEach(n => entry.nodes.add(n.target));
      review.set(v.id, entry);
    }
    checks.duplicateIds.forEach(x => extra.duplicateIds.add(x));
    checks.missingIdRefs.forEach(x => extra.missingIdRefs.set(x.target + x.id, x));
    checks.brokenAnchors.forEach(x => extra.brokenAnchors.add(x));
    checks.brokenImages.forEach(x => extra.brokenImages.add(x));
    checks.suspectAlt.forEach(x => extra.suspectAlt.set(x.target + '|' + x.name, x));
    if (opts.requireMathLabels) checks.math.unlabeledTargets.forEach(x => extra.unlabeledMath.add(x));
    if (overflow) extra.overflow.push({ state, viewport: vp, ...overflow });
    if (!result.math || checks.math.count > result.math.count) result.math = checks.math;
    if (state === 'initial' && viewport === opts.viewports[0]) { result.headings = checks.headings; result.images = checks.images; }
    result.states.push({
      state, viewport: vp, violations: scan.violations.filter(v => !opts.ignore.includes(v.id)).map(v => v.id),
      needsReview: scan.needsReview.map(v => `${v.id} (${v.nodes.length})`), rulesPassed: scan.passes,
      headings: opts.deck ? checks.headings : undefined, overflow: overflow ? overflow.scrollWidth : undefined,
    });
  }

  try {
    for (const [vi, viewport] of opts.viewports.entries()) {
      for (const named of [{ name: 'initial', steps: [] }, ...opts.states]) {
        const context = await browser.newContext({ viewport, reducedMotion: 'reduce', bypassCSP: true });
        const page = await context.newPage();
        page.on('pageerror', e => extra.pageErrors.add(String(e.message).split('\n')[0]));
        page.on('dialog', d => d.dismiss().catch(() => {}));
        const local = /^file:/i.test(info.url);
        await page.route('**/*', route => {
          const u = route.request().url();
          if (/^(file|data|blob|about):/i.test(u) || !local) return route.continue();
          extra.externalRequests.add(u);
          return opts.offline ? route.abort() : route.continue();
        });
        const getResources = C.trackResources(page, info.path);
        try {
          await page.goto(url, { waitUntil: 'load', timeout: 30000 });
          await C.settle(page, opts.waitFor);
          await C.runSteps(page, named.steps);
          if (named.steps.length) await C.settle(page);
          if (!opts.keepDetailsClosed) await page.evaluate(() => document.querySelectorAll('details').forEach(d => { d.open = true; }));
          await record(page, named.name, viewport);
          if (vi === 0 && named.name === 'initial') {
            if (opts.reveal.length && await clickReveals(page, opts.reveal)) await record(page, 'revealed', viewport);
            if (opts.deck) {
              let slides = 1, previous = await page.evaluate(fingerprint);
              while (slides < opts.maxSlides) {
                if (opts.next.kind === 'key') await page.keyboard.press(opts.next.arg);
                else {
                  const next = page.locator(opts.next.arg).first();
                  if (!(await next.count()) || !(await next.isEnabled()) || !(await next.isVisible())) break;
                  await next.click();
                }
                await page.waitForTimeout(120);
                const current = await page.evaluate(fingerprint);
                if (current === previous) break;
                previous = current;
                slides++;
                if (!opts.keepDetailsClosed) await page.evaluate(() => document.querySelectorAll('details').forEach(d => { d.open = true; }));
                await record(page, `slide-${slides}`, viewport);
                if (opts.reveal.length && await clickReveals(page, opts.reveal)) {
                  await record(page, `slide-${slides}-revealed`, viewport);
                  previous = await page.evaluate(fingerprint);
                }
              }
              result.deck.slides = slides;
            }
          }
        } finally {
          for (const r of getResources()) resources.set(r.path, r.sha256);
          await context.close();
        }
      }
    }
  } finally {
    if (temp) fs.rmSync(temp, { force: true });
  }

  result.resources = [...resources].map(([p, s]) => ({ path: p, sha256: s }));
  for (const v of violations.values()) {
    result.issues.push({
      kind: 'axe', id: v.id, impact: v.impact, message: v.help, helpUrl: v.helpUrl, count: v.nodes.size,
      states: [...v.states].slice(0, 10), stateCount: v.states.size,
      nodes: [...v.nodes].slice(0, 10).map(([target, summary]) => ({ target, summary })),
    });
  }
  const add = (id, message, items) => { if (items.length) result.issues.push({ kind: 'check', id, message, count: items.length, nodes: items.slice(0, 10) }); };
  add('duplicate-id', 'Several elements share an id; labels and links that use it may point at the wrong one.', [...extra.duplicateIds].map(x => ({ target: '#' + x })));
  add('missing-id-reference', 'aria-labelledby or aria-describedby names an id that does not exist, so the label or description is lost.',
    [...extra.missingIdRefs.values()].map(x => ({ target: x.target, summary: `${x.attribute} -> #${x.id}` })));
  add('broken-anchor', 'In-page link to an id that does not exist.', [...extra.brokenAnchors].map(x => ({ target: `a[href="${x}"]` })));
  add('broken-image', 'Image failed to load.', [...extra.brokenImages].map(x => ({ target: x })));
  add('suspect-alt', 'Text alternative is a placeholder, a file name or a copy of the heading; write a real description.',
    [...extra.suspectAlt.values()].map(x => ({ target: x.target, summary: `"${x.name}": ${x.reason}` })));
  add('reflow', 'The page scrolls sideways at this width (WCAG 1.4.10). Make the widest element wrap, or put it in a keyboard-focusable scroll region.',
    extra.overflow.map(o => ({ target: o.offenders.map(x => x.target).join(', ') || 'page', summary: `${o.state}@${o.viewport}: page is ${o.scrollWidth}px wide in a ${o.width}px viewport` })));
  add('page-error', 'JavaScript error while loading or operating the page.', [...extra.pageErrors].map(x => ({ target: 'page', summary: x })));
  if (opts.offline) add('external-request', 'The page requests files from another host; it will not work offline or in a locked-down Canvas.', [...extra.externalRequests].map(x => ({ target: x })));
  else result.externalRequests = [...extra.externalRequests];
  add('unlabeled-math', '<math> without alttext or aria-label (needed for the tagged PDF route; see playbooks/math.md).', [...extra.unlabeledMath].map(x => ({ target: x })));
  for (const v of review.values()) result.needsReview[v.id] = v.nodes.size;
  result.needsReviewHelp = Object.fromEntries([...review.values()].map(v => [v.id, v.help]));
  result.pass = result.issues.length === 0;
  return result;
}

function summary(report) {
  const lines = [];
  for (const f of report.files) {
    lines.push(`${f.pass ? 'PASS' : 'FAIL'}  ${f.target}`);
    if (f.error) lines.push(`  error: ${f.error}`);
    lines.push(`  states scanned: ${f.states ? f.states.length : 0}${f.deck ? `; slides walked: ${f.deck.slides}` : ''}` +
      `; headings: ${f.headings ? f.headings.length : 0}; images: ${f.images ? f.images.length : 0}; math: ${f.math ? f.math.count : 0}`);
    for (const i of f.issues || []) {
      lines.push(`  ${i.kind === 'axe' ? 'axe ' + i.id + ' (' + i.impact + ')' : i.id}: ${i.message} [${i.count}]`);
      for (const n of i.nodes.slice(0, 3)) lines.push(`      ${n.target}${n.summary ? '  ' + String(n.summary).split('\n').slice(-1)[0].slice(0, 140) : ''}`);
      if (i.stateCount > 1) lines.push(`      in ${i.stateCount} states, e.g. ${i.states.slice(0, 3).join(', ')}`);
    }
    const review = Object.entries(f.needsReview || {});
    if (review.length) lines.push(`  needs review (not a pass; check by hand): ${review.map(([k, n]) => `${k} ${n}`).join(', ')}`);
    if (f.waived && f.waived.length) lines.push(`  waived rules: ${f.waived.join(', ')}`);
    if (f.externalRequests && f.externalRequests.length) lines.push(`  note: ${f.externalRequests.length} request(s) to other hosts (use --offline to forbid)`);
  }
  const failed = report.files.filter(f => !f.pass).length;
  lines.push(`${report.files.length - failed} of ${report.files.length} passed (axe ${report.axeVersion}, ${report.browser}). ` +
    'Automated checks only: read the alt text and test with a keyboard and a screen reader before claiming conformance.');
  return lines.join('\n');
}

async function main() {
  let opts, axe, launched;
  try {
    opts = options();
    axe = C.loadAxe(opts.axe);
    opts.targets.forEach(t => C.resolveTarget(t));
    launched = await C.launchBrowser(opts);
  } catch (error) {
    C.usageExit(error, USAGE);
  }
  const report = {
    tool: 'audit.cjs', toolVersion: C.TOOL_VERSION, generatedAt: new Date().toISOString(),
    axeVersion: axe.version, browser: `${launched.how} ${launched.browser.version()}`, tags: opts.tags,
    viewports: opts.viewports.map(v => `${v.width}x${v.height}`), files: [],
  };
  try {
    for (const target of opts.targets) {
      try {
        report.files.push(await auditTarget(launched.browser, axe, opts, target));
      } catch (error) {
        if (error instanceof C.UsageError) throw error;
        report.files.push({ target, pass: false, error: String(error.message).split('\n')[0], issues: [] });
      }
    }
  } catch (error) {
    await launched.browser.close();
    C.usageExit(error, USAGE);
  }
  await launched.browser.close();
  if (opts.out) C.writeReport(opts.out, report);
  console.log(opts.json ? JSON.stringify(report, null, 2) : summary(report));
  process.exit(report.files.every(f => f.pass) ? 0 : 1);
}

main();
