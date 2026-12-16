"""Tests for tools/html: run each tool on small good and bad samples and on templates/html.

Usage: python tools/html/tests/run.py

Needs Node 18+, Playwright and axe-core: either `npm install` in tools/html, or set
PLAYWRIGHT_MODULE (a playwright folder) and AXE_PATH (axe.min.js). Set NODE to the node
executable if it is not on PATH, and BROWSER_CHANNEL (chrome or msedge) if Playwright's own
Chromium is not installed. Prints PASS/FAIL per case; exit 0 only if all pass, 2 if the
tools cannot run here.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
REPO = os.path.dirname(os.path.dirname(TOOLS))
SAMPLES = os.path.join(HERE, 'samples')
TEMPLATES = os.path.join(REPO, 'templates', 'html')
NODE = os.environ.get('NODE') or shutil.which('node')
results = []


def node(script, *args):
    proc = subprocess.run([NODE, os.path.join(TOOLS, script), *args], cwd=TOOLS, capture_output=True,
                          text=True, encoding='utf-8', errors='replace', timeout=600)
    return proc.returncode, proc.stdout, proc.stderr


def python(script, *args):
    proc = subprocess.run([sys.executable, os.path.join(TOOLS, script), *args], cwd=TOOLS, capture_output=True,
                          text=True, encoding='utf-8', errors='replace', timeout=120)
    return proc.returncode, proc.stdout, proc.stderr


def check(name, condition, detail=''):
    results.append(bool(condition))
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + ('' if condition or not detail else f'\n      {detail[:1500]}'))


def ids(report_text):
    try:
        report = json.loads(report_text)
    except json.JSONDecodeError:
        return set()
    return {i['id'] for f in report['files'] for i in f.get('issues', [])}


def sample(name):
    return os.path.join(SAMPLES, name)


def main():
    if not NODE:
        print('Cannot run: node not found. Install Node 18+ or set NODE.')
        return 2
    probe = subprocess.run([NODE, '-e', "require(process.env.PLAYWRIGHT_MODULE||'playwright');"
                            "if(!process.env.AXE_PATH)require.resolve('axe-core/axe.min.js')"],
                           cwd=TOOLS, capture_output=True, text=True)
    if probe.returncode:
        print('Cannot run: Playwright or axe-core is missing. Run "npm install" in tools/html, '
              'or set PLAYWRIGHT_MODULE and AXE_PATH.\n' + probe.stderr[-400:])
        return 2
    tmp = tempfile.mkdtemp(prefix='html-tools-test-')
    try:
        run_cases(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{sum(results)} of {len(results)} passed')
    return 0 if all(results) else 1


def run_cases(tmp):
    # ---- audit.cjs ----
    code, out, err = node('audit.cjs', sample('good-notes.html'))
    check('audit: good notes pass', code == 0, out + err)

    code, out, err = node('audit.cjs', '--json', sample('bad-notes.html'))
    found = ids(out)
    expected = {'image-alt', 'heading-order', 'color-contrast', 'button-name', 'scrollable-region-focusable',
                'duplicate-id', 'missing-id-reference', 'broken-anchor', 'suspect-alt', 'reflow'}
    check('audit: bad notes fail with exit 1', code == 1, out[-800:] + err)
    check('audit: bad notes report every planted problem', expected <= found, f'missing {sorted(expected - found)}')

    code, out, err = node('audit.cjs', '--viewports', '1280x900,390x844,320x900', os.path.join(TEMPLATES, 'notes.html'))
    check('audit: notes template passes at 1280, 390 and 320 px', code == 0, out + err)

    code, out, err = node('audit.cjs', '--json', '--deck', '--reveal', 'button.reveal[aria-expanded="false"]',
                          '--state', 'reading=click:[data-deck="reading"]', os.path.join(TEMPLATES, 'deck.html'))
    report = json.loads(out) if out.strip().startswith('{') else {'files': [{}]}
    deck = report['files'][0]
    check('audit: deck template passes on every slide, revealed and in reading view', code == 0, out[-1500:] + err)
    check('audit: deck walk visits all 5 slides', (deck.get('deck') or {}).get('slides') == 5, str(deck.get('deck')))
    check('audit: deck report lists the stylesheet and script it loaded',
          {os.path.basename(r['path']) for r in deck.get('resources', [])} >= {'deck.css', 'deck.js'})

    code, out, err = node('audit.cjs', '--fragment', sample('fragment-good.html'))
    check('audit: Canvas-style fragment starting at h2 passes', code == 0, out + err)
    code, out, err = node('audit.cjs', '--json', '--fragment', sample('fragment-bad.html'))
    found = ids(out)
    check('audit: fragment starting at h4 with a file-name alt fails', code == 1 and {'heading-order', 'suspect-alt'} <= found, str(found))

    code, out, err = node('audit.cjs', os.path.join(tmp, 'missing.html'))
    check('audit: missing file is a usage error (exit 2)', code == 2, out + err)

    # ---- keyboard.cjs ----
    code, out, err = node('keyboard.cjs', '--deck', '--each-slide', os.path.join(TEMPLATES, 'deck.html'))
    check('keyboard: deck template passes on every slide', code == 0, out + err)

    code, out, err = node('keyboard.cjs', os.path.join(TEMPLATES, 'notes.html'), sample('good-notes.html'))
    check('keyboard: notes template and good notes pass', code == 0, out + err)

    code, out, err = node('keyboard.cjs', '--json', '--deck', sample('bad-deck.html'))
    found = ids(out)
    expected = {'not-focusable', 'focus-not-visible', 'dialog-focus', 'dialog-focus-escapes', 'dialog-escape',
                'deck-announce', 'single-key-shortcuts', 'space-turns-slide', 'no-keyboard-action'}
    check('keyboard: bad deck fails with exit 1', code == 1, out[-800:] + err)
    check('keyboard: bad deck reports every planted problem', expected <= found, f'missing {sorted(expected - found)}')

    code, out, err = node('keyboard.cjs', '--json', sample('trap.html'))
    found = ids(out)
    check('keyboard: a text area that keeps Tab is reported as a trap', code == 1 and {'focus-trap', 'not-reachable'} <= found, str(found))

    code, out, err = node('keyboard.cjs', '--json', '--deck', sample('shortcut-deck.html'))
    check('keyboard: letter shortcuts without a tested off switch fail', code == 1 and 'single-key-shortcuts' in ids(out), out[-800:])
    code, out, err = node('keyboard.cjs', '--deck', '--shortcut-off', 'uncheck:#letter-keys', sample('shortcut-deck.html'))
    check('keyboard: letter shortcuts pass when the off switch works', code == 0, out + err)

    # ---- print_pdf.cjs ----
    pdf = os.path.join(tmp, 'notes.pdf')
    code, out, err = node('print_pdf.cjs', '--json', os.path.join(TEMPLATES, 'notes.html'), pdf)
    report = json.loads(out) if out.strip().startswith('{') else {}
    p = report.get('pdf', {})
    check('print_pdf: notes template prints a tagged PDF with title, language and bookmarks',
          code == 0 and p.get('tagged') and p.get('lang') == 'en' and p.get('title') == 'Lecture 3 notes: Sorting' and p.get('bookmarks'),
          out[-1200:] + err)
    check('print_pdf: heading tags start at H1 and do not skip', p.get('headings', [None])[0] == 1 and not report.get('issues'), str(p.get('headings')))
    with open(pdf, 'rb') as handle:
        check('print_pdf: output is a PDF file', handle.read(5) == b'%PDF-')
    check('print_pdf: labelled MathML is carried as alternate text', any('T of n' in a for a in p.get('figureAlts', [])), str(p.get('figureAlts')))

    check('print_pdf: math labels carry the prefix tools/pdf/fix_tags.py looks for',
          any(a.startswith('Mathematical expression: ') for a in p.get('figureAlts', [])), str(p.get('figureAlts')))

    # The whole HTML-to-PDF route: print, retag math as Formula, pass the PDF checker.
    pdf_tools = os.path.join(REPO, 'tools', 'pdf')
    if subprocess.run([sys.executable, '-c', 'import pypdf'], capture_output=True).returncode or \
            not os.path.exists(os.path.join(pdf_tools, 'fix_tags.py')):
        print('SKIP  print_pdf + tools/pdf route (pypdf or tools/pdf not available)')
    else:
        fixed = os.path.join(tmp, 'notes-fixed.pdf')
        proc = subprocess.run([sys.executable, os.path.join(pdf_tools, 'fix_tags.py'), pdf, '--formula-prefix',
                               'Mathematical expression: ', '-o', fixed, '--go'], capture_output=True, text=True,
                              encoding='utf-8', errors='replace')
        check('fix_tags.py retags the printed math as Formula', proc.returncode == 0 and 'formulas: 1' in proc.stdout,
              proc.stdout + proc.stderr)
        proc = subprocess.run([sys.executable, os.path.join(pdf_tools, 'check_pdf.py'), '--json', fixed], capture_output=True,
                              text=True, encoding='utf-8', errors='replace')
        check('check_pdf.py passes the printed and retagged notes PDF', proc.returncode == 0, proc.stdout[-1500:] + proc.stderr)

    deck_pdf = os.path.join(tmp, 'deck.pdf')
    code, out, err = node('print_pdf.cjs', '--json', os.path.join(TEMPLATES, 'deck.html'), deck_pdf)
    report = json.loads(out) if out.strip().startswith('{') else {}
    check('print_pdf: deck template prints one page per slide', code == 0 and report.get('pdf', {}).get('pages') == 5, out[-800:] + err)

    code, out, err = node('print_pdf.cjs', '--json', '--keep-figure-role', sample('good-notes.html'), os.path.join(tmp, 'figure.pdf'))
    report = json.loads(out) if out.strip().startswith('{') else {}
    check('print_pdf: a bare <figure> becomes a Figure with no alt (why the default role="group" matters)',
          code == 1 and report.get('pdf', {}).get('figuresWithoutAlt') == 1, out[-800:])

    refused = os.path.join(tmp, 'refused.pdf')
    code, out, err = node('print_pdf.cjs', sample('no-title.html'), refused)
    check('print_pdf: refuses a page with no title or language, writes nothing', code == 1 and not os.path.exists(refused), out + err)
    code, out, err = node('print_pdf.cjs', '--title', 'Sample', '--lang', 'en', sample('no-title.html'), refused)
    check('print_pdf: prints it when --title and --lang are given', code == 0 and os.path.exists(refused), out + err)
    code, out, err = node('print_pdf.cjs', sample('no-title.html'))
    check('print_pdf: missing output path is a usage error (exit 2)', code == 2, out + err)

    # ---- release_gate.py ----
    page = os.path.join(tmp, 'page.html')
    shutil.copy(sample('good-notes.html'), page)
    audit_json = os.path.join(tmp, 'audit.json')
    code, out, err = node('audit.cjs', '--out', audit_json, page)
    check('gate: audit writes a report with --out', code == 0 and os.path.exists(audit_json), out + err)
    manifest = os.path.join(tmp, 'release', 'manifest.json')
    code, out, err = python('release_gate.py', '--report', audit_json, '--manifest', manifest, page)
    check('gate: passes for a file with a current, passing report, and writes the manifest', code == 0 and os.path.exists(manifest), out + err)
    code, out, err = python('release_gate.py', '--report', audit_json, '--keyboard', page, page)
    check('gate: blocks when a required keyboard report is missing', code == 1 and 'keyboard.cjs' in out, out + err)
    with open(page, 'a', encoding='utf-8') as handle:
        handle.write('<!-- edited after the check -->\n')
    code, out, err = python('release_gate.py', '--report', audit_json, page)
    check('gate: blocks when the file changed after the check', code == 1 and 'stale' in out, out + err)

    bad = os.path.join(tmp, 'bad.html')
    shutil.copy(sample('bad-notes.html'), bad)
    bad_json = os.path.join(tmp, 'bad.json')
    node('audit.cjs', '--out', bad_json, bad)
    code, out, err = python('release_gate.py', '--report', bad_json, bad)
    check('gate: blocks a file whose audit failed', code == 1 and 'found issues' in out, out + err)

    deck_copy = os.path.join(tmp, 'deck')
    shutil.copytree(TEMPLATES, deck_copy)
    deck_html = os.path.join(deck_copy, 'deck.html')
    kb_json = os.path.join(tmp, 'kb.json')
    deck_audit = os.path.join(tmp, 'deck-audit.json')
    node('audit.cjs', '--deck', '--out', deck_audit, deck_html)
    node('keyboard.cjs', '--deck', '--out', kb_json, deck_html)
    code, out, err = python('release_gate.py', '--report', deck_audit, '--report', kb_json, '--keyboard', deck_html, deck_html)
    check('gate: deck with audit and keyboard reports passes', code == 0, out + err)
    with open(os.path.join(deck_copy, 'deck.js'), 'a', encoding='utf-8') as handle:
        handle.write('\n// edited after the check\n')
    code, out, err = python('release_gate.py', '--report', deck_audit, '--report', kb_json, '--keyboard', deck_html, deck_html)
    check('gate: blocks when a script the page loads changed after the check', code == 1 and 'deck.js changed' in out, out + err)

    code, out, err = python('release_gate.py', page)
    check('gate: no --report is a usage error (exit 2)', code == 2, out + err)


if __name__ == '__main__':
    sys.exit(main())
