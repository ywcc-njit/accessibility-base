#!/usr/bin/env node
'use strict';
/*
print_pdf.cjs: print an HTML page to a tagged PDF with Chrome or Edge, then check the result.

Usage: node print_pdf.cjs [options] INPUT.html OUTPUT.pdf

Before printing it opens every <details>, fires the page's "beforeprint" handlers (decks use
them to show every slide and answer), switches to print media, gives each <figure> the
role "group" (otherwise Chrome tags the <figure> itself as a second Figure with no alt text),
and wraps each <math> that has alttext or aria-label in role="img" with the label
"Mathematical expression: <words>", so the PDF carries the words as alternate text and
tools/pdf/fix_tags.py --formula-prefix can retag them as Formula. It prints with tagged:true
and outline:true.

After printing it reads the PDF and reports: tagged (StructTreeRoot, MarkInfo), document
language, title, bookmarks, the heading sequence, Figure elements without /Alt, tables
and header cells, and page count.

What it cannot do: Chrome writes math as Figure, not Formula (see the note it prints and
playbooks/math.md). Table header scope, reading order and artifacts are not
checked; run tools/pdf and a PDF/UA validator (PAC or veraPDF) before claiming anything.
A tagged PDF is not the same as an accessible one.

Exit codes: 0 printed and the checks pass, 1 printed with issues (or refused: no title or
language), 2 usage or setup error.
*/
const fs = require('fs');
const path = require('path');
const { parseArgs } = require('util');
const C = require('./common.cjs');

const USAGE = `Usage: node print_pdf.cjs [options] INPUT.html OUTPUT.pdf
  --title TEXT           set the document title (default: the page's <title>; refused if none)
  --lang CODE            set the language (default: <html lang>; refused if none)
  --format NAME          paper size when the page has no @page size (default Letter)
  --landscape            landscape paper when the page has no @page size
  --css FILE             extra print CSS to inject (e.g. one slide per page for a deck)
  --wait-for SELECTOR    wait for this selector before printing
  --keep-details-closed  do not open <details> elements
  --no-before-print      do not fire "beforeprint" before printing
  --keep-figure-role     leave <figure> elements as they are
  --no-math-labels       do not turn labelled MathML into labelled images
  --math-prefix TEXT     start of each math label (default "Mathematical expression: ")
  --footer TEXT          footer with page numbers, e.g. "Lecture 3"; Chrome adds "page N of M"
  --browser-channel CH   chrome, msedge or bundled; --browser-path PATH
  --json                 print the JSON report
  -h, --help`;

function options() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: {
      title: { type: 'string' }, lang: { type: 'string' },
      format: { type: 'string', default: 'Letter' }, landscape: { type: 'boolean', default: false },
      css: { type: 'string' }, 'wait-for': { type: 'string' },
      'keep-details-closed': { type: 'boolean', default: false }, 'no-before-print': { type: 'boolean', default: false },
      'keep-figure-role': { type: 'boolean', default: false }, 'no-math-labels': { type: 'boolean', default: false },
      'math-prefix': { type: 'string', default: 'Mathematical expression: ' },
      footer: { type: 'string' }, 'browser-channel': { type: 'string' }, 'browser-path': { type: 'string' },
      json: { type: 'boolean', default: false }, help: { type: 'boolean', short: 'h', default: false },
    },
  });
  if (values.help) { console.log(USAGE); process.exit(0); }
  if (positionals.length !== 2) throw new C.UsageError('Give an input HTML file (or URL) and an output PDF path.');
  if (!/\.pdf$/i.test(positionals[1])) throw new C.UsageError('The output file must end in .pdf');
  if (values.css && !fs.existsSync(values.css)) throw new C.UsageError(`No such CSS file: ${values.css}`);
  return {
    input: positionals[0], output: path.resolve(positionals[1]), title: values.title, lang: values.lang,
    format: values.format, landscape: values.landscape, css: values.css, waitFor: values['wait-for'],
    openDetails: !values['keep-details-closed'], beforePrint: !values['no-before-print'],
    figureRole: !values['keep-figure-role'], mathLabels: !values['no-math-labels'], mathPrefix: values['math-prefix'], footer: values.footer,
    browserChannel: values['browser-channel'], browserPath: values['browser-path'], json: values.json,
  };
}

/* ---- A small reader for the uncompressed structure Chrome writes. ---- */
function decodePdfString(raw) {
  if (!raw) return null;
  raw = raw.trim();
  if (raw.startsWith('<')) {
    const hex = raw.slice(1, -1).replace(/\s+/g, '');
    const bytes = Buffer.from(hex, 'hex');
    if (bytes[0] === 0xfe && bytes[1] === 0xff) {
      let s = '';
      for (let i = 2; i + 1 < bytes.length; i += 2) s += String.fromCharCode((bytes[i] << 8) | bytes[i + 1]);
      return s;
    }
    return bytes.toString('latin1');
  }
  return raw.slice(1, -1).replace(/\\([nrtbf()\\])/g, (_, c) => ({ n: '\n', r: '\r', t: '\t', b: '\b', f: '\f' }[c] || c));
}

function readStringAfter(body, key) {
  const i = body.indexOf(key);
  if (i < 0) return null;
  let j = i + key.length;
  while (body[j] === ' ' || body[j] === '\n' || body[j] === '\r') j++;
  if (body[j] === '<') return decodePdfString(body.slice(j, body.indexOf('>', j) + 1));
  if (body[j] !== '(') return null;
  let depth = 0, k = j;
  for (; k < body.length; k++) {
    if (body[k] === '\\') { k++; continue; }
    if (body[k] === '(') depth++;
    if (body[k] === ')' && --depth === 0) break;
  }
  return decodePdfString(body.slice(j, k + 1));
}

function inspectPdf(file) {
  const text = fs.readFileSync(file).toString('latin1');
  const objects = new Map();
  for (const m of text.matchAll(/(?:^|\n)(\d+) 0 obj\s*([\s\S]*?)endobj/g)) objects.set(Number(m[1]), m[2]);
  let catalog = null, info = null;
  for (const body of objects.values()) {
    if (/\/Type\s*\/Catalog\b/.test(body)) catalog = body;
  }
  const infoRef = text.match(/\/Info\s+(\d+)\s+0\s+R/);
  if (infoRef) info = objects.get(Number(infoRef[1]));
  const result = {
    tagged: !!catalog && /\/StructTreeRoot\s+\d+/.test(catalog) && /\/Marked\s+true/.test(catalog),
    lang: catalog ? readStringAfter(catalog, '/Lang') : null,
    title: info ? readStringAfter(info, '/Title') : null,
    displayDocTitle: !!catalog && /\/DisplayDocTitle\s+true/.test(catalog),
    bookmarks: !!catalog && /\/Outlines\s+\d+/.test(catalog),
    pages: [...text.matchAll(/\/Type\s*\/Page(?![s\w])/g)].length,
    compressedStructure: /\/ObjStm\b/.test(text),
    counts: {}, headings: [], figuresWithoutAlt: 0, figureAlts: [],
  };
  if (!result.tagged || !catalog) return result;
  const rootRef = catalog.match(/\/StructTreeRoot\s+(\d+)\s+0\s+R/);
  const visit = (num, depth) => {
    const body = objects.get(num);
    if (!body || depth > 200) return;
    const type = (body.match(/\/S\s*\/(\w+)/) || [])[1];
    if (type && /\/Type\s*\/StructElem/.test(body)) {
      result.counts[type] = (result.counts[type] || 0) + 1;
      if (/^H[1-6]$/.test(type)) result.headings.push(Number(type[1]));
      if (type === 'Figure' || type === 'Formula') {
        const alt = readStringAfter(body, '/Alt');
        if (!alt) result.figuresWithoutAlt++;
        else result.figureAlts.push(alt.slice(0, 120));
      }
    }
    const kids = body.match(/\/K\s*(\[[^\]]*\]|\d+\s+0\s+R)/);
    if (kids) for (const ref of kids[1].matchAll(/(\d+)\s+0\s+R/g)) visit(Number(ref[1]), depth + 1);
  };
  if (rootRef) visit(Number(rootRef[1]), 0);
  return result;
}

function problems(pdf, page) {
  const issues = [];
  if (pdf.compressedStructure) issues.push('The PDF keeps its structure in compressed object streams, which this reader cannot inspect; check it with tools/pdf.');
  if (!pdf.tagged) issues.push('The PDF is not tagged (no StructTreeRoot or MarkInfo).');
  if (!pdf.lang) issues.push('The PDF has no document language.');
  if (!pdf.title) issues.push('The PDF has no title.');
  if (pdf.tagged && !pdf.headings.length) issues.push('The PDF has no heading tags; use real <h1>-<h6> headings in the HTML.');
  if (pdf.headings.length && pdf.headings[0] !== 1) issues.push(`The first heading is H${pdf.headings[0]}, not H1.`);
  for (let i = 1; i < pdf.headings.length; i++) {
    if (pdf.headings[i] > pdf.headings[i - 1] + 1) { issues.push(`Heading levels skip from H${pdf.headings[i - 1]} to H${pdf.headings[i]}.`); break; }
  }
  if (pdf.figuresWithoutAlt) issues.push(`${pdf.figuresWithoutAlt} Figure element(s) have no alternate text.`);
  if (page.mathUnlabeled) issues.push(`${page.mathUnlabeled} <math> element(s) have no alttext or aria-label; in the PDF they are bare text.`);
  return issues;
}

async function main() {
  let opts, info, launched;
  try {
    opts = options();
    info = C.resolveTarget(opts.input);
    fs.mkdirSync(path.dirname(opts.output), { recursive: true });
    launched = await C.launchBrowser(opts);
  } catch (error) {
    C.usageExit(error, USAGE);
  }
  const report = { tool: 'print_pdf.cjs', toolVersion: C.TOOL_VERSION, input: info.path || info.url, inputSha256: info.sha256, output: opts.output };
  let exitCode = 0;
  try {
    const context = await launched.browser.newContext({ viewport: { width: 1280, height: 900 }, reducedMotion: 'reduce' });
    const page = await context.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(String(e.message).split('\n')[0]));
    await page.goto(info.url, { waitUntil: 'load', timeout: 30000 });
    await C.settle(page, opts.waitFor);
    const prepared = await page.evaluate(o => {
      if (o.title) document.title = o.title;
      if (o.lang) document.documentElement.lang = o.lang;
      if (o.openDetails) document.querySelectorAll('details').forEach(d => { d.open = true; });
      if (o.beforePrint) window.dispatchEvent(new Event('beforeprint'));
      let figures = 0, math = 0, mathUnlabeled = 0;
      if (o.figureRole) {
        for (const f of document.querySelectorAll('figure:not([role])')) { f.setAttribute('role', 'group'); figures++; }
      }
      for (const m of document.querySelectorAll('math')) {
        const label = m.getAttribute('aria-label') || m.getAttribute('alttext');
        if (m.closest('[role="img"][aria-label]')) { math++; continue; }
        if (!label) { mathUnlabeled++; continue; }
        if (!o.mathLabels) continue;
        const wrap = document.createElement('span');
        wrap.setAttribute('role', 'img');
        wrap.setAttribute('aria-label', label.startsWith(o.mathPrefix) ? label : o.mathPrefix + label);
        if (m.getAttribute('display') === 'block') wrap.style.display = 'block';
        m.replaceWith(wrap);
        wrap.append(m);
        math++;
      }
      return { title: document.title.trim(), lang: document.documentElement.lang.trim(), figures, math, mathUnlabeled };
    }, { title: opts.title, lang: opts.lang, openDetails: opts.openDetails, beforePrint: opts.beforePrint, figureRole: opts.figureRole, mathLabels: opts.mathLabels, mathPrefix: opts.mathPrefix });
    report.page = prepared;
    if (!prepared.title || !prepared.lang) {
      report.refused = `The page has no ${!prepared.title ? 'title' : 'language'}. Add <title> and <html lang> to the source, or pass --title/--lang.`;
      exitCode = 1;
    } else {
      if (opts.css) await page.addStyleTag({ content: fs.readFileSync(opts.css, 'utf8') });
      await page.emulateMedia({ media: 'print' });
      await page.evaluate(async () => {
        if (document.fonts) await document.fonts.ready;
        await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
      });
      const footer = opts.footer ? `<div style="width:100%;text-align:center;font:9px Arial,sans-serif;color:#444">` +
        `${opts.footer.replace(/[<&]/g, c => ({ '<': '&lt;', '&': '&amp;' }[c]))} · page <span class="pageNumber"></span> of <span class="totalPages"></span></div>` : undefined;
      await page.pdf({
        path: opts.output, tagged: true, outline: true, printBackground: true, preferCSSPageSize: true,
        format: opts.format, landscape: opts.landscape,
        displayHeaderFooter: !!footer, headerTemplate: footer ? '<span></span>' : undefined, footerTemplate: footer,
        margin: footer ? { top: '0.6in', bottom: '0.7in', left: '0.6in', right: '0.6in' } : undefined,
      });
      report.pageErrors = errors;
      report.pdf = inspectPdf(opts.output);
      report.pdf.sha256 = C.fileSha(opts.output);
      report.issues = problems(report.pdf, prepared);
      if (prepared.math) {
        report.notes = [`${prepared.math} math expression(s) are tagged as Figure with their words as /Alt. Retag them as Formula: ` +
          `python tools/pdf/fix_tags.py "${opts.output}" --formula-prefix "${opts.mathPrefix}" --go (see playbooks/math.md).`];
      }
      exitCode = report.issues.length ? 1 : 0;
    }
    await context.close();
  } catch (error) {
    await launched.browser.close();
    C.usageExit(error, USAGE);
  }
  await launched.browser.close();
  if (opts.json) console.log(JSON.stringify(report, null, 2));
  else if (report.refused) console.log(`REFUSED  ${report.input}\n  ${report.refused}\n  No PDF was written.`);
  else {
    const p = report.pdf;
    const lines = [`${exitCode ? 'ISSUES' : 'OK'}  ${report.output}`,
      `  pages ${p.pages}; tagged ${p.tagged ? 'yes' : 'NO'}; language ${p.lang || 'none'}; title "${p.title || ''}"; bookmarks ${p.bookmarks ? 'yes' : 'no'}`,
      `  headings ${p.headings.map(h => 'H' + h).join(' ') || 'none'}`,
      `  structure: ${Object.entries(p.counts).filter(([k]) => k !== 'NonStruct').map(([k, n]) => `${k} ${n}`).join(', ')}`];
    for (const i of report.issues) lines.push(`  issue: ${i}`);
    for (const n of report.notes || []) lines.push(`  note: ${n}`);
    if (report.pageErrors.length) lines.push(`  JavaScript errors while printing: ${report.pageErrors.join('; ')}`);
    lines.push('  A tagged PDF is a start, not a result: run tools/pdf and look at the pages.');
    console.log(lines.join('\n'));
  }
  process.exit(exitCode);
}

main();
