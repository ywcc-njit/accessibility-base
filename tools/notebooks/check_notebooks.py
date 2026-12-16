"""check_notebooks.py: find images without a real text alternative in Jupyter notebooks and their HTML exports.

Usage:
    python check_notebooks.py [--json] [--template MAP.json] [--extract DIR] PATH...

PATH is a .ipynb or .html file, or a folder (searched recursively; checkpoints skipped).

What it checks
  In .ipynb files:
    - output images (PNG, JPEG, GIF, SVG) with no alt text in the output's metadata
      ("alt" under the image type, or at the top of the output metadata) or the cell's metadata.
      nbconvert's HTML export then writes alt="No description has been provided for this image",
      which passes "has alt" checks (Ally's too) and tells a reader nothing; its Markdown
      export writes ![png](...);
    - alt text that is a placeholder ("png", "image", "figure 1"), a file name, or empty;
    - images in Markdown cells, ![alt](src) and <img alt="...">, by the same rules
      (Jupyter names pasted images "image.png");
    - SVG outputs with no <title>;
    - headings in Markdown cells: none, the first not a level-1 "# Title", or a skipped level;
    - (warnings, which do not fail) alt text under 20 characters, and table outputs with an
      empty header cell (the pandas index corner).
  In .html files (nbconvert exports, or any page):
    - <img> with no alt, a placeholder or file-name alt, or an empty alt on a notebook output image;
    - <html lang> and <title> present; headings start at h1 and do not skip levels.

What it cannot check: whether a description is correct or complete, meaning carried by colour
in a plot, contrast inside images, or tables and keyboard use in the export (run
tools/html/audit.cjs on the HTML for those).

--template writes a JSON map of every flagged image with an empty "alt" to fill in, plus the
nearby heading and code, for apply_alt.py. --extract writes the flagged images to a folder so
they can be looked at before describing them.

Exit codes: 0 no issues, 1 issues found, 2 usage or input error.
"""
import argparse
import base64
import hashlib
import html
import json
import os
import re
import sys
from html.parser import HTMLParser

IMAGE_TYPES = ('image/png', 'image/jpeg', 'image/gif', 'image/svg+xml')
NBCONVERT_PLACEHOLDER = 'no description has been provided for this image'
PLACEHOLDER = re.compile(
    r'^(no description has been provided for this image|png|jpe?g|gif|svg|svg\+xml|webp|image|img|picture|photo|'
    r'graphic|figure|fig\.?|diagram|chart|plot|graph|icon|output|screenshot|untitled|alt|alt text|placeholder|'
    r'todo|tbd)(\s*\d+)?\.?$', re.I)
FILE_NAME = re.compile(r'^[\w\-. ]+\.(png|jpe?g|gif|svg|webp|bmp|tiff?)$', re.I)
SHORT = 20  # an output plot described in fewer characters is probably not described


class UsageError(Exception):
    pass


def alt_problem(alt, output_image=True):
    """Return why this alt text is not a description, or None."""
    if alt is None:
        return 'no alt text'
    text = ' '.join(alt.split())
    if not text:
        return 'empty alt on an output image (plots carry information)' if output_image else None
    if text.lower() == NBCONVERT_PLACEHOLDER:
        return "nbconvert's placeholder text"
    if PLACEHOLDER.match(text):
        return f'placeholder "{text}"'
    if FILE_NAME.match(text):
        return f'a file name ("{text}")'
    return None


def source_text(value):
    return ''.join(value) if isinstance(value, list) else (value or '')


def cell_key(cell, index):
    return f"cell:{cell.get('id') or '#' + str(index)}"


# ---------- notebooks ----------

MD_IMAGE = re.compile(r'!\[(?P<alt>[^\]]*)\]\((?P<src>[^)\s]+)(?:\s+"[^"]*")?\)')
HTML_IMG = re.compile(r'<img\b[^>]*>', re.I)
ALT_ATTR = re.compile(r'\balt\s*=\s*("([^"]*)"|\'([^\']*)\'|([^\s>]+))', re.I)
SRC_ATTR = re.compile(r'\bsrc\s*=\s*("([^"]*)"|\'([^\']*)\'|([^\s>]+))', re.I)
FENCE = re.compile(r'^\s*(```|~~~)')
ATX = re.compile(r'^\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$')
HTML_HEADING = re.compile(r'<h([1-6])\b[^>]*>(.*?)</h\1>', re.I | re.S)


def attr_value(match):
    if not match:
        return None
    return html.unescape(next(g for g in match.groups()[1:] if g is not None))


def markdown_images(text):
    """Images in Markdown source, in order: dicts with start, end, alt, src, kind."""
    found = []
    for m in MD_IMAGE.finditer(text):
        found.append({'start': m.start(), 'end': m.end(), 'alt': m.group('alt'), 'src': m.group('src'), 'kind': 'markdown'})
    for m in HTML_IMG.finditer(text):
        tag = m.group(0)
        found.append({'start': m.start(), 'end': m.end(), 'alt': attr_value(ALT_ATTR.search(tag)),
                      'src': attr_value(SRC_ATTR.search(tag)) or '', 'kind': 'html'})
    return sorted(found, key=lambda x: x['start'])


def markdown_headings(text):
    headings, fenced = [], False
    for line in text.splitlines():
        if FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
        m = ATX.match(line)
        if m:
            headings.append((len(m.group(1)), m.group(2)))
    for m in HTML_HEADING.finditer(text):
        headings.append((int(m.group(1)), re.sub(r'<[^>]+>', '', m.group(2)).strip()))
    return headings


def heading_issues(levels):
    issues = []
    if not levels:
        return ['no headings: start the notebook with a "# Title" Markdown cell and use ## for sections']
    if levels[0] != 1:
        issues.append(f'the first heading is level {levels[0]}, not 1')
    for a, b in zip(levels, levels[1:]):
        if b > a + 1:
            issues.append(f'heading levels skip from {a} to {b}')
            break
    return issues


def output_images(cell):
    """(output index, output, [image types]) for each output that holds an image."""
    for k, output in enumerate(cell.get('outputs') or []):
        types = [t for t in IMAGE_TYPES if t in (output.get('data') or {})]
        if types:
            yield k, output, types


def output_alt(output, types, cell):
    """The alt text nbconvert would use: output metadata per type, then top level, then cell."""
    meta = output.get('metadata') or {}
    for t in types:
        value = (meta.get(t) or {}).get('alt') if isinstance(meta.get(t), dict) else None
        if value:
            return value
    if meta.get('alt'):
        return meta['alt']
    return (cell.get('metadata') or {}).get('alt')


def load_notebook(path):
    try:
        with open(path, encoding='utf-8') as handle:
            nb = json.load(handle)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
        raise UsageError(f'cannot read notebook {path}: {error}')
    if not isinstance(nb, dict) or 'cells' not in nb:
        raise UsageError(f'{path} is not a Jupyter notebook (nbformat 4)')
    return nb


def check_notebook(path):
    nb = load_notebook(path)
    findings, levels, last_heading, last_markdown = [], [], '', ''
    for index, cell in enumerate(nb['cells']):
        text = source_text(cell.get('source'))
        key = cell_key(cell, index)
        if cell.get('cell_type') == 'markdown':
            for level, title in markdown_headings(text):
                levels.append(level)
                last_heading = title
            for k, image in enumerate(markdown_images(text)):
                problem = alt_problem(image['alt'], output_image=False)
                if problem:
                    findings.append({'key': f'{key}/markdown-image:{k}', 'problem': problem, 'current': image['alt'],
                                     'heading': last_heading, 'src': image['src'][:200], 'severity': 'issue'})
            last_markdown = ' '.join(text.split())[-300:]
        elif cell.get('cell_type') == 'code':
            for k, output, types in output_images(cell):
                alt = output_alt(output, types, cell)
                problem = alt_problem(alt)
                entry = {'key': f'{key}/output:{k}', 'current': alt, 'heading': last_heading, 'types': types,
                         'code': text[:400], 'before': last_markdown}
                if problem:
                    findings.append({**entry, 'problem': problem, 'severity': 'issue'})
                elif len(' '.join(alt.split())) < SHORT:
                    findings.append({**entry, 'problem': f'only {len(alt.strip())} characters; a plot description is rarely this short', 'severity': 'warning'})
                if 'image/svg+xml' in types and '<title' not in source_text(output['data']['image/svg+xml']):
                    findings.append({**entry, 'key': f'{key}/output:{k}', 'problem': 'SVG output has no <title>; the HTML export inlines it with no name',
                                     'severity': 'issue' if not alt else 'warning'})
            for k, output in enumerate(cell.get('outputs') or []):
                table = source_text((output.get('data') or {}).get('text/html'))
                if re.search(r'<th[^>]*>\s*</th>', table):
                    findings.append({'key': f'{key}/output:{k}', 'heading': last_heading, 'severity': 'warning',
                                     'problem': 'table output has an empty header cell (the pandas index corner); '
                                                'show it with df.rename_axis(columns="Row") or df.style.hide(axis="index")'})
    for message in heading_issues(levels):
        findings.append({'key': 'headings', 'problem': message, 'severity': 'issue'})
    return findings


def notebook_image_bytes(path, key):
    """Bytes and extension of the image an output key refers to, for --extract."""
    nb = load_notebook(path)
    m = re.match(r'cell:(.+)/output:(\d+)$', key)
    if not m:
        return None
    cell = find_cell(nb, m.group(1))
    if cell is None:
        return None
    outputs = cell.get('outputs') or []
    k = int(m.group(2))
    if k >= len(outputs):
        return None
    data = outputs[k].get('data') or {}
    for mime, ext in (('image/png', '.png'), ('image/jpeg', '.jpg'), ('image/gif', '.gif')):
        if mime in data:
            return base64.b64decode(source_text(data[mime])), ext
    if 'image/svg+xml' in data:
        return source_text(data['image/svg+xml']).encode('utf-8'), '.svg'
    return None


def find_cell(nb, ident):
    if ident.startswith('#'):
        i = int(ident[1:])
        return nb['cells'][i] if 0 <= i < len(nb['cells']) else None
    return next((c for c in nb['cells'] if c.get('id') == ident), None)


# ---------- HTML ----------

class ImageScanner(HTMLParser):
    """Collects <img> tags with their exact source position, headings, title and lang."""

    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.text = text
        self.line_starts = [0] + [m.end() for m in re.finditer(r'\n', text)]
        self.images, self.headings, self.lang, self.title = [], [], None, None
        self.stack, self._heading, self._title = [], None, None

    def position(self):
        line, col = self.getpos()
        return self.line_starts[line - 1] + col

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'html':
            self.lang = a.get('lang')
        elif tag == 'title':
            self._title = ''
        elif re.fullmatch(r'h[1-6]', tag):
            self._heading = [int(tag[1]), '']
        elif tag == 'img':
            raw = self.get_starttag_text()
            start = self.position()
            classes = ' '.join(c for _, c in self.stack)
            self.images.append({'start': start, 'end': start + len(raw), 'raw': raw, 'alt': a.get('alt'),
                                'src': a.get('src') or '', 'output': bool(re.search(r'OutputArea|output_', classes)),
                                'heading': self.headings[-1][1] if self.headings else ''})
        if tag not in ('img', 'br', 'hr', 'meta', 'link', 'input', 'source', 'wbr', 'area', 'col', 'embed', 'param', 'track'):
            self.stack.append((tag, a.get('class') or ''))

    def handle_endtag(self, tag):
        if tag == 'title' and self._title is not None:
            self.title, self._title = self._title.strip(), None
        if self._heading and tag == f'h{self._heading[0]}':
            self.headings.append((self._heading[0], ' '.join(self._heading[1].split()).replace('¶', '').strip()))
            self._heading = None
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        if self._title is not None:
            self._title += data
        if self._heading:
            self._heading[1] += data


def scan_html(path):
    try:
        with open(path, encoding='utf-8') as handle:
            text = handle.read()
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f'cannot read {path}: {error}')
    scanner = ImageScanner(text)
    scanner.feed(text)
    scanner.close()
    return text, scanner


def html_key(n, src):
    return f'img:{n}@{hashlib.sha1(src.encode("utf-8")).hexdigest()[:8]}'


def check_html(path):
    _, scanner = scan_html(path)
    findings = []
    for n, image in enumerate(scanner.images, 1):
        problem = alt_problem(image['alt'], output_image=image['output'])
        if problem:
            findings.append({'key': html_key(n, image['src']), 'problem': problem, 'current': image['alt'],
                             'heading': image['heading'], 'src': image['src'][:120] + ('...' if len(image['src']) > 120 else ''),
                             'severity': 'issue'})
    if not scanner.lang:
        findings.append({'key': 'page', 'problem': '<html> has no lang attribute', 'severity': 'issue'})
    if not scanner.title or scanner.title.lower() in ('notebook', 'untitled', 'untitled notebook'):
        findings.append({'key': 'page', 'problem': f'missing or generic <title> ("{scanner.title or ""}")', 'severity': 'issue'})
    for message in heading_issues([level for level, _ in scanner.headings]):
        findings.append({'key': 'headings', 'problem': message, 'severity': 'issue'})
    return findings


def html_image_bytes(path, key):
    _, scanner = scan_html(path)
    m = re.match(r'img:(\d+)@', key)
    if not m or int(m.group(1)) > len(scanner.images):
        return None
    src = scanner.images[int(m.group(1)) - 1]['src']
    data = re.match(r'data:image/([\w.+-]+)(;base64)?,(.*)', src, re.S)
    if data:
        ext = {'svg+xml': '.svg', 'jpeg': '.jpg'}.get(data.group(1), '.' + data.group(1))
        payload = data.group(3)
        if data.group(2):
            return base64.b64decode(payload), ext
        from urllib.parse import unquote
        return unquote(payload).encode('utf-8'), ext
    local = os.path.join(os.path.dirname(path), src.split('?')[0].split('#')[0])
    if src and not re.match(r'^[a-z]+:', src, re.I) and os.path.isfile(local):
        with open(local, 'rb') as handle:
            return handle.read(), os.path.splitext(local)[1]
    return None


# ---------- driver ----------

def collect(paths):
    files = []
    for path in paths:
        if os.path.isdir(path):
            for root, dirs, names in os.walk(path):
                dirs[:] = sorted(d for d in dirs if d not in ('.ipynb_checkpoints', '.git', 'node_modules'))
                files += [os.path.join(root, n) for n in sorted(names) if n.endswith(('.ipynb', '.html', '.htm'))]
        elif os.path.isfile(path) and path.endswith(('.ipynb', '.html', '.htm')):
            files.append(path)
        else:
            raise UsageError(f'not a .ipynb or .html file or a folder: {path}')
    return files


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('paths', nargs='+', metavar='PATH', help='.ipynb or .html files, or folders')
    parser.add_argument('--json', action='store_true', help='print the findings as JSON')
    parser.add_argument('--template', metavar='MAP.json', help='write a map of flagged images with empty "alt" fields for apply_alt.py')
    parser.add_argument('--extract', metavar='DIR', help='save each flagged image to DIR so it can be looked at')
    args = parser.parse_args(argv)
    try:
        files = collect(args.paths)
        if not files:
            raise UsageError('no .ipynb or .html files found')
        report = {}
        for path in files:
            report[path] = check_notebook(path) if path.endswith('.ipynb') else check_html(path)
    except UsageError as error:
        print(f'error: {error}', file=sys.stderr)
        return 2

    if args.extract:
        os.makedirs(args.extract, exist_ok=True)
        for path, findings in report.items():
            stem = re.sub(r'[^\w.-]+', '_', os.path.splitext(os.path.basename(path))[0])
            for f in findings:
                if f['key'] in ('page', 'headings') or f['severity'] != 'issue':
                    continue
                got = (notebook_image_bytes if path.endswith('.ipynb') else html_image_bytes)(path, f['key'])
                if got:
                    target = os.path.join(args.extract, f"{stem}__{re.sub(r'[^\w.-]+', '_', f['key'])}{got[1]}")
                    with open(target, 'wb') as handle:
                        handle.write(got[0])
                    f['extracted'] = target

    if args.template:
        template = {}
        for path, findings in report.items():
            entries = {}
            for f in findings:
                if f['key'] in ('page', 'headings') or f['severity'] != 'issue' or f['key'] in entries:
                    continue
                entries[f['key']] = {'alt': '', 'problem': f['problem'], 'current': f.get('current'),
                                     'heading': f.get('heading', ''), **({'code': f['code']} if f.get('code') else {}),
                                     **({'image': f['extracted']} if f.get('extracted') else {})}
            if entries:
                template[path] = entries
        os.makedirs(os.path.dirname(os.path.abspath(args.template)), exist_ok=True)
        with open(args.template, 'w', encoding='utf-8') as handle:
            json.dump(template, handle, indent=2, ensure_ascii=False)
            handle.write('\n')

    issues = sum(1 for fs in report.values() for f in fs if f['severity'] == 'issue')
    if args.json:
        print(json.dumps({'files': [{'path': p, 'pass': not any(f['severity'] == 'issue' for f in fs), 'findings': fs}
                                    for p, fs in report.items()]}, indent=2, ensure_ascii=False))
    else:
        for path, findings in report.items():
            bad = [f for f in findings if f['severity'] == 'issue']
            print(f"{'FAIL' if bad else 'PASS'}  {path}")
            for f in findings:
                where = f" (under \"{f['heading'][:50]}\")" if f.get('heading') else ''
                print(f"  {f['severity']}: {f['key']}: {f['problem']}{where}")
        print(f'{issues} issue(s) in {sum(1 for fs in report.values() if any(f["severity"] == "issue" for f in fs))} of {len(report)} file(s).'
              + (f' Map written to {args.template}; fill in each "alt", then run apply_alt.py.' if args.template else '')
              + ' A pass means every image has some description, not that the descriptions are right.')
    return 1 if issues else 0


if __name__ == '__main__':
    sys.exit(main())
