#!/usr/bin/env node
'use strict';
/*
keyboard.cjs: operate a page, slide deck or widget with the keyboard alone.

Usage: node keyboard.cjs [options] FILE_OR_URL...

What it checks:
  - Tab reaches every visible control, in a cycle, with no trap (WCAG 2.1.1, 2.1.2);
  - each focused control shows a visible change when focused, found by comparing
    screenshots with and without focus (2.4.7), and is not hidden behind other content (2.4.11);
  - Enter (and Space for buttons, Space for check boxes, arrows for sliders) makes something
    happen; a slider keeps focus after its value changes;
  - a dialog opened from a control receives focus; a modal dialog keeps Tab inside, closes
    with Escape, and returns focus to the control that opened it;
  - with --deck: the next/previous keys change the slide, a live region announces the change,
    Space on a focused button does not also turn the slide, and single-character shortcuts
    can be turned off (2.1.4) and do not fire while typing in a text field.

What it cannot check: whether the focus order is sensible, whether a control does the
right thing (only that it does something), custom keyboard schemes inside composite widgets,
or screen-reader announcements beyond the presence of a live region update.

Exit codes: 0 all files pass, 1 issues found, 2 usage or setup error.
*/
const { parseArgs } = require('util');
const C = require('./common.cjs');

const USAGE = `Usage: node keyboard.cjs [options] FILE_OR_URL...
  --deck                 also check slide navigation, slide announcements and letter shortcuts
  --next-key KEY         key for the next slide (default ArrowRight)
  --prev-key KEY         key for the previous slide (default ArrowLeft)
  --slide SELECTOR       the visible current slide (default '[aria-roledescription="slide"], .slide')
  --each-slide           run the Tab and operation checks on every slide (default: first slide only)
  --max-slides N         default 100
  --scope SELECTOR       only check controls inside this element
  --skip SELECTOR        never operate controls matching this (e.g. print, download, reset buttons)
  --shortcut-off STEPS   steps that turn single-letter shortcuts off, e.g.
                         "click:#settings; uncheck:#letter-keys; press:Escape"
  --no-shortcut-check    skip the single-letter shortcut check
  --max-controls N       operate at most N controls per slide (default 40)
  --viewport WxH         default 1280x900
  --wait-for SELECTOR    wait for this selector after each load
  --browser-channel CH   chrome, msedge or bundled; --browser-path PATH
  --out FILE             write the JSON report for release_gate.py
  --json                 print JSON instead of the summary
  -h, --help`;

function options() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      deck: { type: 'boolean', default: false },
      'next-key': { type: 'string', default: 'ArrowRight' },
      'prev-key': { type: 'string', default: 'ArrowLeft' },
      slide: { type: 'string', default: '[aria-roledescription="slide"], .slide' },
      'each-slide': { type: 'boolean', default: false },
      'max-slides': { type: 'string', default: '100' },
      scope: { type: 'string' },
      skip: { type: 'string' },
      'shortcut-off': { type: 'string' },
      'no-shortcut-check': { type: 'boolean', default: false },
      'max-controls': { type: 'string', default: '40' },
      viewport: { type: 'string', default: '1280x900' },
      'wait-for': { type: 'string' },
      'browser-channel': { type: 'string' },
      'browser-path': { type: 'string' },
      out: { type: 'string' },
      json: { type: 'boolean', default: false },
      help: { type: 'boolean', short: 'h', default: false },
    },
  });
  if (values.help) { console.log(USAGE); process.exit(0); }
  if (!positionals.length) throw new C.UsageError('Give at least one HTML file or URL.');
  return {
    targets: positionals, deck: values.deck, nextKey: values['next-key'], prevKey: values['prev-key'],
    slide: values.slide, eachSlide: values['each-slide'], maxSlides: Number(values['max-slides']) || 100,
    scope: values.scope, skip: values.skip, shortcutOff: C.parseSteps(values['shortcut-off']),
    shortcutCheck: values.deck && !values['no-shortcut-check'], maxControls: Number(values['max-controls']) || 40,
    viewport: C.parseViewports(values.viewport)[0], waitFor: values['wait-for'],
    browserChannel: values['browser-channel'], browserPath: values['browser-path'], out: values.out, json: values.json,
  };
}

/* Installed in every page before its own scripts run. */
const PAGE_HELPERS = `(() => {
  if (window.__kb) return;
  const kb = {};
  kb.visible = e => {
    if (!e || !e.getClientRects || !e.getClientRects().length) return false;
    const s = getComputedStyle(e);
    return s.visibility !== 'hidden' && s.display !== 'none';
  };
  kb.cssPath = e => {
    if (!e || e.nodeType !== 1) return '';
    const parts = [];
    while (e && e.nodeType === 1 && e !== document.documentElement && e !== document.body) {
      if (e.id && document.querySelectorAll('#' + CSS.escape(e.id)).length === 1) { parts.unshift('#' + CSS.escape(e.id)); break; }
      const tag = e.tagName.toLowerCase();
      const same = e.parentElement ? [...e.parentElement.children].filter(c => c.tagName === e.tagName) : [e];
      parts.unshift(same.length > 1 ? tag + ':nth-of-type(' + (same.indexOf(e) + 1) + ')' : tag);
      e = e.parentElement;
    }
    return parts.join(' > ') || 'body';
  };
  kb.active = () => {
    let e = document.activeElement;
    while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
    return e && e !== document.body && e !== document.documentElement ? e : null;
  };
  kb.kind = e => {
    const tag = e.tagName.toLowerCase(), type = (e.getAttribute('type') || '').toLowerCase(), role = e.getAttribute('role') || '';
    if (role === 'slider' || (tag === 'input' && type === 'range')) return 'range';
    if (role === 'checkbox' || role === 'switch' || (tag === 'input' && type === 'checkbox')) return 'checkbox';
    if (tag === 'summary') return 'summary';
    if (tag === 'button' || role === 'button' || role === 'tab' || role === 'menuitem' || (tag === 'input' && ['button', 'submit', 'reset'].includes(type))) return 'button';
    if (tag === 'a' && (e.getAttribute('href') || '').startsWith('#') && e.getAttribute('href').length > 1) return 'anchor';
    if (tag === 'a') return 'link';
    if (tag === 'input' && ['text', 'search', 'email', 'number', 'url', 'tel', 'password', ''].includes(type) || tag === 'textarea' || e.isContentEditable) return 'text';
    return 'other';
  };
  kb.describe = e => {
    if (!e) return null;
    const name = (e.getAttribute('aria-label') || e.innerText || e.value || e.getAttribute('title') || e.getAttribute('alt') || '').replace(/\\s+/g, ' ').trim().slice(0, 60);
    return { selector: kb.cssPath(e), tag: e.tagName.toLowerCase(), kind: kb.kind(e), name };
  };
  kb.tabbable = scopeSelector => {
    const scope = scopeSelector ? document.querySelector(scopeSelector) : document;
    if (!scope) return [];
    const selector = 'a[href],area[href],button,input:not([type=hidden]),select,textarea,summary,iframe,audio[controls],video[controls],[tabindex],[contenteditable=""],[contenteditable="true"]';
    const out = [], radios = new Set();
    for (const e of scope.querySelectorAll(selector)) {
      if (e.tabIndex < 0 || e.disabled || !kb.visible(e) || e.closest('[inert]') || e.closest('dialog:not([open])')) continue;
      const closed = e.closest('details:not([open])');
      if (closed && !(e.tagName === 'SUMMARY' && e.parentElement === closed)) continue;
      if (e.type === 'radio' && e.name) {
        const key = e.name + '|' + (e.form ? kb.cssPath(e.form) : '');
        if (radios.has(key)) continue;
        radios.add(key);
      }
      out.push(e);
    }
    return out;
  };
  kb.mutations = 0;
  kb.watch = () => {
    kb.mutations = 0;
    if (kb.observer) kb.observer.disconnect();
    kb.observer = new MutationObserver(list => { kb.mutations += list.length; });
    kb.observer.observe(document, { subtree: true, childList: true, attributes: true, characterData: true });
  };
  kb.dialog = () => [...document.querySelectorAll('dialog[open], [role="dialog"], [role="alertdialog"]')].find(kb.visible) || null;
  kb.isModal = d => !!d && ((d.tagName === 'DIALOG' && d.matches(':modal')) || d.getAttribute('aria-modal') === 'true');
  kb.live = () => [...document.querySelectorAll('[aria-live]:not([aria-live="off"]), [role="status"], [role="alert"], [role="log"]')]
    .map(e => e.textContent.replace(/\\s+/g, ' ').trim()).join(' | ');
  kb.slide = selector => {
    const all = [...document.querySelectorAll(selector)];
    const s = all.find(kb.visible);
    return location.hash + '|' + (s ? (s.id || s.getAttribute('aria-label') || String(all.indexOf(s))) : '');
  };
  kb.snapshot = selector => {
    const e = kb.active();
    const text = location.href + '|' + document.documentElement.className + '|' + (document.body ? document.body.className + '|' + document.body.innerText : '');
    let h = 5381;
    for (let i = 0; i < text.length; i++) h = ((h << 5) + h + text.charCodeAt(i)) | 0;
    return {
      url: location.href, page: h + ':' + text.length, active: kb.cssPath(e), dialog: kb.cssPath(kb.dialog()),
      slide: selector ? kb.slide(selector) : '', live: kb.live(),
      state: e ? [e.value, e.checked, e.getAttribute('aria-expanded'), e.getAttribute('aria-pressed'), e.getAttribute('aria-checked'),
        e.parentElement && e.parentElement.tagName === 'DETAILS' ? e.parentElement.open : null].join('|') : '',
    };
  };
  kb.printed = false;
  window.print = () => { kb.printed = true; };
  window.__kb = kb;
})();`;

class Checker {
  constructor(browser, opts, info) {
    this.browser = browser; this.opts = opts; this.info = info;
    this.issues = []; this.seenIssue = new Set(); this.focusChecked = new Set(); this.operated = new Set();
    this.stats = { controls: 0, reached: 0, operated: 0, dialogs: 0, slides: 1 };
    this.resources = new Map();
  }

  issue(id, message, target, where) {
    const key = id + '|' + target;
    if (this.seenIssue.has(key)) return;
    this.seenIssue.add(key);
    this.issues.push({ id, message, target, where });
  }

  async open() {
    this.context = await this.browser.newContext({ viewport: this.opts.viewport, reducedMotion: 'reduce', bypassCSP: true });
    await this.context.addInitScript(PAGE_HELPERS);
    this.page = await this.context.newPage();
    this.page.setDefaultTimeout(5000);
    this.pageErrors = new Set();
    this.page.on('pageerror', e => this.pageErrors.add(String(e.message).split('\n')[0]));
    this.page.on('dialog', d => d.dismiss().catch(() => {}));
    this.page.on('popup', p => { this.popup = true; p.close().catch(() => {}); });
    this.page.on('download', () => { this.download = true; });
    this.getResources = C.trackResources(this.page, this.info.path);
    const local = /^file:/i.test(this.info.url);
    await this.page.route('**/*', route => {
      const request = route.request();
      // Never leave a local page: following a link elsewhere counts as "something happened".
      if (local && request.isNavigationRequest() && request.frame() === this.page.mainFrame() &&
          !request.url().startsWith(this.info.url.split('#')[0]) && !/^about:/.test(request.url())) {
        this.navigated = true;
        return route.abort();
      }
      return route.continue();
    });
  }

  async close() {
    for (const r of this.getResources()) this.resources.set(r.path, r.sha256);
    await this.context.close();
  }

  /* A clean load of the page on slide `slide` (1-based), with storage cleared. */
  async load(slide = 1) {
    const page = this.page;
    await page.evaluate(() => { try { localStorage.clear(); sessionStorage.clear(); } catch { /* opaque origin */ } }).catch(() => {});
    await page.goto('about:blank');
    await page.goto(this.info.url, { waitUntil: 'load', timeout: 30000 });
    await page.evaluate(() => { try { localStorage.clear(); sessionStorage.clear(); } catch { /* ignore */ } });
    await C.settle(page, this.opts.waitFor, 100);
    await page.evaluate(() => { const a = __kb.active(); if (a) a.blur(); });
    for (let i = 1; i < slide; i++) {
      await page.keyboard.press(this.opts.nextKey);
      await page.waitForTimeout(60);
    }
    if (slide > 1) await page.evaluate(() => { const a = __kb.active(); if (a) a.blur(); });
  }

  async snapshot() {
    return this.page.evaluate(s => __kb.snapshot(s), this.opts.deck ? this.opts.slide : null);
  }

  /* Is the focused element visibly different from the same element unfocused? */
  async focusIndicator(where, desc) {
    const page = this.page;
    const box = await page.evaluate(() => {
      const e = __kb.active();
      const r = e.getBoundingClientRect();
      const points = [[0.5, 0.5], [0.15, 0.15], [0.85, 0.15], [0.15, 0.85], [0.85, 0.85]].map(([a, b]) => [r.left + a * r.width, r.top + b * r.height]);
      const shown = points.some(([x, y]) => {
        if (x < 0 || y < 0 || x >= innerWidth || y >= innerHeight) return false;
        const hit = document.elementFromPoint(x, y);
        return hit && (hit === e || e.contains(hit) || hit.contains(e) || (e.labels && [...e.labels].some(l => l.contains(hit))));
      });
      return { x: r.left, y: r.top, w: r.width, h: r.height, vw: innerWidth, vh: innerHeight, shown };
    });
    if (box.w < 1 || box.h < 1) {
      this.issue('focus-invisible', 'The focused element has no size on screen, so focus cannot be seen.', desc.selector, where);
      return;
    }
    if (!box.shown) this.issue('focus-obscured', 'The focused control is off screen or covered by other content (WCAG 2.4.11).', desc.selector, where);
    const pad = 8;
    const x = Math.max(0, box.x - pad), y = Math.max(0, box.y - pad);
    const clip = { x, y, width: Math.min(box.vw, box.x + box.w + pad) - x, height: Math.min(box.vh, box.y + box.h + pad) - y };
    if (clip.width < 1 || clip.height < 1) return;
    const shot = () => page.screenshot({ clip, animations: 'disabled', caret: 'hide' });
    const focused = await shot();
    await page.evaluate(() => { window.__kbLast = __kb.active(); if (window.__kbLast) window.__kbLast.blur(); });
    const unfocused = await shot();
    await page.evaluate(() => { if (window.__kbLast) window.__kbLast.focus({ preventScroll: true }); });
    if (focused.equals(unfocused)) {
      this.issue('focus-not-visible', 'Nothing changes on screen when this control gets keyboard focus (WCAG 2.4.7). Add a :focus-visible outline.', desc.selector, where);
    }
  }

  /* Press Tab until focus comes back round; returns the controls reached, in order. */
  async tabWalk(where) {
    const page = this.page;
    const expected = await page.evaluate(s => { window.__kbExpected = __kb.tabbable(s); return window.__kbExpected.map(__kb.describe); }, this.opts.scope || null);
    this.stats.controls = Math.max(this.stats.controls, expected.length);
    const order = [], seen = new Set(), reachedIdx = new Set();
    let bodies = 0, previous = null, leftPage = false;
    for (let i = 0; i < expected.length * 2 + 20; i++) {
      await page.keyboard.press('Tab');
      const info = await page.evaluate(s => {
        const e = __kb.active();
        if (!e) return null;
        let index = window.__kbExpected.indexOf(e);
        if (index < 0 && e.type === 'radio' && e.name) index = window.__kbExpected.findIndex(x => x.type === 'radio' && x.name === e.name && x.form === e.form);
        const scope = s ? document.querySelector(s) : null;
        return { index, desc: __kb.describe(e), inScope: !s || (scope && scope.contains(e)) };
      }, this.opts.scope || null);
      if (!info) {
        bodies++;
        leftPage = true;
        if (bodies > 1 && !order.length) break;
        if (order.length && bodies > 2) break;
        continue;
      }
      const key = info.desc.selector;
      if (seen.has(key)) {
        // Back at the first control: the cycle is complete. Anything else is a loop or a
        // control that keeps focus, unless a modal dialog is meant to hold it.
        const sameAgain = key === previous && !leftPage;
        const trapped = sameAgain ? expected.length > 1 : key !== order[0];
        if (trapped && !(await page.evaluate(() => __kb.isModal(__kb.dialog())))) {
          this.issue('focus-trap', sameAgain ? 'Tab does not move focus away from this control (keyboard trap, WCAG 2.1.2).'
            : `Tab cycles among ${order.length - order.indexOf(key)} controls and never reaches the rest of the page (WCAG 2.1.2).`, key, where);
        }
        break;
      }
      previous = key; leftPage = false;
      seen.add(key); order.push(key);
      if (info.index >= 0) reachedIdx.add(info.index);
      if (info.inScope && !this.focusChecked.has(key)) {
        this.focusChecked.add(key);
        await this.focusIndicator(where, info.desc);
      }
    }
    expected.forEach((d, i) => {
      if (!reachedIdx.has(i)) this.issue('not-reachable', `Tab never reaches this ${d.kind} control${d.name ? ` ("${d.name}")` : ''} (WCAG 2.1.1).`, d.selector, where);
    });
    this.stats.reached = Math.max(this.stats.reached, reachedIdx.size);
    // Controls that look operable but are not focusable at all: click handlers on divs and spans.
    const fake = await page.evaluate(s => {
      const scope = s ? document.querySelector(s) : document;
      return [...(scope || document).querySelectorAll('[onclick],[role="button"],[role="link"],[role="tab"],[role="checkbox"],[role="slider"]')]
        .filter(e => __kb.visible(e) && e.tabIndex < 0 && !e.closest('a[href],button') && !['A', 'BUTTON', 'INPUT', 'SELECT', 'TEXTAREA', 'SUMMARY'].includes(e.tagName))
        .map(__kb.describe);
    }, this.opts.scope || null);
    for (const d of fake) this.issue('not-focusable', `This clickable ${d.tag}${d.name ? ` ("${d.name}")` : ''} cannot receive keyboard focus; use a <button> or <a href>.`, d.selector, where);
    return expected.map((d, i) => ({ ...d, reached: reachedIdx.has(i) }));
  }

  async dialogChecks(opener, where) {
    const page = this.page;
    this.stats.dialogs++;
    const d = await page.evaluate(() => {
      const dialog = __kb.dialog();
      return dialog ? { selector: __kb.cssPath(dialog), modal: __kb.isModal(dialog), inside: dialog.contains(document.activeElement), count: __kb.tabbable(null).filter(e => dialog.contains(e)).length } : null;
    });
    if (!d) return;
    if (!d.inside) this.issue('dialog-focus', `Focus stays outside the dialog opened by "${opener.name || opener.selector}"; move focus into it.`, d.selector, where);
    if (!d.modal) return;
    for (let i = 0; i < d.count + 2; i++) {
      await page.keyboard.press('Tab');
      // Focus may leave the page for the browser's own controls (activeElement is then the
      // body); it must never land on page content behind the dialog.
      const inside = await page.evaluate(s => { const x = document.querySelector(s); const a = __kb.active(); return !a || (!!x && x.contains(a)); }, d.selector);
      if (!inside) { this.issue('dialog-focus-escapes', 'Tab leaves this modal dialog while it is open; keep focus inside until it closes.', d.selector, where); break; }
    }
    await page.keyboard.press('Escape');
    await page.waitForTimeout(150);
    const after = await page.evaluate(s => {
      const x = document.querySelector(s);
      const open = !!x && __kb.visible(x) && (x.tagName !== 'DIALOG' || x.open);
      return { open, active: __kb.cssPath(__kb.active()) };
    }, d.selector);
    if (after.open) this.issue('dialog-escape', 'Escape does not close this dialog.', d.selector, where);
    else if (after.active !== opener.selector) this.issue('dialog-focus-return', `When the dialog closes, focus does not return to "${opener.name || opener.selector}".`, d.selector, where);
  }

  /* Reload, focus one control, press one key, and see whether anything happened. */
  async operate(control, key, slide, where) {
    const page = this.page;
    await this.load(slide);
    const ready = await page.evaluate(sel => {
      const e = document.querySelector(sel);
      if (!e || !__kb.visible(e)) return false;
      e.focus();
      return __kb.active() === e;
    }, control.selector);
    if (!ready) return;
    const before = await this.snapshot();
    this.navigated = false; this.popup = false; this.download = false;
    await page.evaluate(() => { __kb.printed = false; __kb.watch(); });
    await page.keyboard.press(key);
    await page.waitForTimeout(150);
    let after, mutations = 0, printed = false;
    try {
      after = await this.snapshot();
      ({ mutations, printed } = await page.evaluate(() => ({ mutations: __kb.mutations, printed: __kb.printed })));
    } catch {
      this.navigated = true;
    }
    this.stats.operated++;
    const changed = this.navigated || this.popup || this.download || printed || mutations > 0 ||
      (after && (after.url !== before.url || after.active !== before.active || after.dialog !== before.dialog || after.state !== before.state || after.page !== before.page));
    const keyName = key === 'Space' ? 'Space' : key;
    if (!changed) {
      this.issue('no-keyboard-action', `${keyName} on this ${control.kind}${control.name ? ` ("${control.name}")` : ''} does nothing (WCAG 2.1.1).`, control.selector, where);
      return;
    }
    if (!after) return;
    if (control.kind === 'range') {
      if (after.active !== control.selector) this.issue('focus-lost', 'Changing this slider with the keyboard moves focus away from it; keep focus on the control.', control.selector, where);
      if (after.state === before.state) this.issue('no-keyboard-action', `${keyName} does not change this slider's value.`, control.selector, where);
    }
    if (this.opts.deck && control.kind === 'button' && key === 'Space' && after.slide !== before.slide &&
        !/next|prev|previous|forward|back|first|last|slide/i.test(control.name + ' ' + control.selector)) {
      this.issue('space-turns-slide', `Space on the focused button "${control.name}" also changes the slide; let a focused button handle its own Space.`, control.selector, where);
    }
    if (!before.dialog && after.dialog) await this.dialogChecks(control, where);
  }

  async deckChecks() {
    const page = this.page, o = this.opts;
    await this.load(1);
    const s0 = await this.snapshot();
    await page.keyboard.press(o.nextKey);
    await page.waitForTimeout(200);
    const s1 = await this.snapshot();
    if (s1.slide === s0.slide && s1.page === s0.page) {
      this.issue('deck-next-key', `${o.nextKey} does not move to the next slide (focus on the page, not in a control).`, 'page', 'slide 1');
      return 1;
    }
    if (!s1.live || s1.live === s0.live) {
      this.issue('deck-announce', 'Changing slides updates no live region (role="status" or aria-live); screen-reader users are not told the slide changed.', 'page', 'slide 2');
    }
    await page.keyboard.press(o.prevKey);
    await page.waitForTimeout(200);
    const s2 = await this.snapshot();
    if (s2.slide !== s0.slide) this.issue('deck-prev-key', `${o.prevKey} does not return to the previous slide.`, 'page', 'slide 2');
    // Count the slides.
    await this.load(1);
    let slides = 1, prev = await this.snapshot();
    while (slides < o.maxSlides) {
      await page.keyboard.press(o.nextKey);
      await page.waitForTimeout(60);
      const now = await this.snapshot();
      if (now.slide === prev.slide && now.page === prev.page) break;
      prev = now; slides++;
    }
    return slides;
  }

  async shortcutChecks() {
    const page = this.page, o = this.opts;
    await this.load(1);
    await page.evaluate(() => __kb.watch());
    await page.waitForTimeout(300);
    const busy = await page.evaluate(() => __kb.mutations > 0);
    const keys = 'abcdefghijklmnopqrstuvwxyz0123456789'.split('');
    const fires = async key => {
      const before = await this.snapshot();
      await page.evaluate(() => __kb.watch());
      await page.keyboard.press(key);
      await page.waitForTimeout(60);
      const after = await this.snapshot();
      const m = await page.evaluate(() => __kb.mutations);
      return (!busy && m > 0) || after.page !== before.page || after.dialog !== before.dialog || after.slide !== before.slide || after.url !== before.url;
    };
    const active = [];
    for (const key of keys) {
      if (await fires(key)) { active.push(key); await this.load(1); }
    }
    if (!active.length) return [];
    if (o.shortcutOff.length) {
      await this.load(1);
      await C.runSteps(page, o.shortcutOff);
      await page.evaluate(() => { const a = __kb.active(); if (a) a.blur(); });
      const still = [];
      for (const key of active) if (await fires(key)) still.push(key);
      if (still.length) this.issue('shortcut-off-fails', `After turning shortcuts off, the keys ${still.join(' ')} still act (WCAG 2.1.4).`, 'page', 'slide 1');
    } else {
      this.issue('single-key-shortcuts', `The single-character keys ${active.join(' ')} act on the page. WCAG 2.1.4 needs a way to turn them off or remap them; ` +
        'if the page has one, pass --shortcut-off STEPS so it is tested.', 'page', 'slide 1');
    }
    await this.load(1);
    const field = await page.evaluate(() => {
      const e = [...document.querySelectorAll('input:not([type]), input[type=text], input[type=search], textarea')].find(__kb.visible);
      return e ? __kb.cssPath(e) : null;
    });
    if (field) {
      await page.focus(field);
      const before = await this.snapshot();
      await page.keyboard.type(active.join(''));
      await page.waitForTimeout(100);
      const after = await this.snapshot();
      if (after.slide !== before.slide || after.dialog !== before.dialog) {
        this.issue('shortcut-in-text-field', 'Typing letters in a text field triggers page shortcuts.', field, 'slide 1');
      }
    }
    return active;
  }

  async run() {
    const o = this.opts;
    await this.open();
    try {
      let slides = 1;
      if (o.deck) { slides = await this.deckChecks(); this.stats.slides = slides; }
      const which = o.deck && o.eachSlide ? Array.from({ length: slides }, (_, i) => i + 1) : [1];
      for (const slide of which) {
        const where = o.deck ? `slide ${slide}` : 'page';
        await this.load(slide);
        const controls = await this.tabWalk(where);
        let count = 0;
        for (const control of controls) {
          if (!control.reached || this.operated.has(control.selector) || count >= o.maxControls) continue;
          if (o.skip && await this.page.evaluate(([sel, skip]) => { const e = document.querySelector(sel); return !!e && e.matches(skip); }, [control.selector, o.skip])) continue;
          const keys = { button: ['Enter', 'Space'], summary: ['Enter'], checkbox: ['Space'], range: ['ArrowRight'], anchor: ['Enter'] }[control.kind];
          if (!keys) continue;
          this.operated.add(control.selector);
          count++;
          for (const key of keys) await this.operate(control, key, slide, where);
        }
      }
      if (o.shortcutCheck) this.shortcuts = await this.shortcutChecks();
      for (const e of this.pageErrors) this.issue('page-error', `JavaScript error: ${e}`, 'page', 'page');
    } finally {
      await this.close();
    }
  }
}

function summary(report) {
  const lines = [];
  for (const f of report.files) {
    lines.push(`${f.pass ? 'PASS' : 'FAIL'}  ${f.target}`);
    if (f.error) lines.push(`  error: ${f.error}`);
    if (f.stats) {
      lines.push(`  controls: ${f.stats.controls}, reached by Tab: ${f.stats.reached}, key presses tried: ${f.stats.operated}, ` +
        `dialogs checked: ${f.stats.dialogs}${f.deck ? `, slides: ${f.stats.slides}` : ''}` +
        (f.shortcuts && f.shortcuts.length ? `, letter shortcuts: ${f.shortcuts.join(' ')}` : ''));
    }
    for (const i of f.issues || []) lines.push(`  ${i.id} [${i.where}] ${i.target}\n      ${i.message}`);
  }
  const failed = report.files.filter(f => !f.pass).length;
  lines.push(`${report.files.length - failed} of ${report.files.length} passed (${report.browser}). ` +
    'This checks that keys do something, not that they do the right thing: also try the page by hand.');
  return lines.join('\n');
}

async function main() {
  let opts, launched;
  try {
    opts = options();
    opts.targets.forEach(t => C.resolveTarget(t));
    launched = await C.launchBrowser(opts);
  } catch (error) {
    C.usageExit(error, USAGE);
  }
  const report = {
    tool: 'keyboard.cjs', toolVersion: C.TOOL_VERSION, generatedAt: new Date().toISOString(),
    browser: `${launched.how} ${launched.browser.version()}`, viewport: `${opts.viewport.width}x${opts.viewport.height}`, files: [],
  };
  for (const target of opts.targets) {
    const info = C.resolveTarget(target);
    const checker = new Checker(launched.browser, opts, info);
    const entry = { target, path: info.path, url: info.url, sha256: info.sha256, deck: opts.deck || undefined };
    try {
      await checker.run();
    } catch (error) {
      entry.error = String(error.message).split('\n')[0];
    }
    Object.assign(entry, {
      pass: !entry.error && checker.issues.length === 0, issues: checker.issues, stats: checker.stats,
      shortcuts: checker.shortcuts, resources: [...checker.resources].map(([p, s]) => ({ path: p, sha256: s })),
    });
    report.files.push(entry);
  }
  await launched.browser.close();
  if (opts.out) C.writeReport(opts.out, report);
  console.log(opts.json ? JSON.stringify(report, null, 2) : summary(report));
  process.exit(report.files.every(f => f.pass) ? 0 : 1);
}

main();
