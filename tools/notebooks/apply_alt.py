"""apply_alt.py: write alt text from a JSON map into notebooks (.ipynb) or their HTML exports.

Usage:
    python apply_alt.py MAP.json [--write] [--visible-descriptions] [--json]

MAP.json is the file check_notebooks.py --template writes, with each "alt" filled in:
    {"notes/week1.ipynb": {"cell:4f2a/output:0": {"alt": "Line chart of ...", "description": "..."}},
     "site/week1.html":   {"img:3@1a2b3c4d": "Scatter plot of ..."}}
A value may be the alt string itself, or an object with "alt", optional "description" and
optional "decorative": true (Markdown and HTML images only; nbconvert cannot export an empty
alt for an output image).

What it does
  .ipynb output images: sets metadata[<image type>]["alt"] on the output, which nbconvert
    (version 7 or later) writes into the exported <img alt>. Code, outputs' data and
    execution counts are checked to be unchanged before anything is written.
    With --visible-descriptions, an entry's "description" becomes a Markdown cell
    ("Figure description. ...") right after the code cell, so every reader sees it;
    running again replaces that cell rather than adding another.
  .ipynb Markdown images: rewrites the alt of the k-th image in the cell (![alt](src) or <img alt>).
  .html: sets the alt attribute of the n-th <img>, after checking that its src still hashes
    to the value in the key (so a re-exported page with different images is not mislabelled).

It is a dry run unless --write is given: it prints what would change and changes nothing.
It refuses alt text that is empty (unless decorative) or itself a placeholder.

What it cannot do: judge the descriptions. Read each one next to its image before writing.

Exit codes: 0 every entry applies (or would apply), 1 some entry could not be applied, 2 usage error.
"""
import argparse
import copy
import hashlib
import html
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_notebooks import (UsageError, alt_problem, find_cell, load_notebook, markdown_images,  # noqa: E402
                             output_images, scan_html, source_text)


def normalise(value):
    if isinstance(value, str):
        return {'alt': value}
    if isinstance(value, dict):
        return value
    raise UsageError(f'map values must be strings or objects, got {type(value).__name__}')


def refuse(entry, allow_decorative):
    alt = entry.get('alt')
    if entry.get('decorative'):
        return None if allow_decorative else 'decorative output images cannot be exported by nbconvert; describe the image or remove the output'
    if not isinstance(alt, str) or not alt.strip():
        return 'no alt text given (fill in "alt", or set "decorative": true for a purely decorative image)'
    problem = alt_problem(alt)
    return f'the given alt text is itself {problem}' if problem else None


def code_fingerprint(nb):
    """Everything an alt-text change must not touch: code, outputs' data, counts."""
    return json.dumps([[c.get('cell_type'), source_text(c.get('source')), c.get('execution_count'),
                        [[o.get('output_type'), o.get('data'), o.get('text'), o.get('execution_count')] for o in c.get('outputs') or []]]
                       for c in nb['cells'] if not str(c.get('id', '')).startswith('a11y-desc-') and c.get('cell_type') == 'code'],
                      sort_keys=True)


def set_markdown_alt(text, k, alt):
    images = markdown_images(text)
    if k >= len(images):
        return None
    image = images[k]
    original = text[image['start']:image['end']]
    if image['kind'] == 'markdown':
        safe = alt.replace('[', '(').replace(']', ')')
        replaced = re.sub(r'^!\[[^\]]*\]', lambda _: '![' + safe + ']', original, count=1)
    else:
        quoted = 'alt="' + html.escape(alt, quote=True) + '"'
        if re.search(r'\balt\s*=', original, re.I):
            replaced = re.sub(r'\balt\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', lambda _: quoted, original, count=1, flags=re.I)
        else:
            replaced = re.sub(r'^<img\b', lambda _: '<img ' + quoted, original, count=1, flags=re.I)
    return text[:image['start']] + replaced + text[image['end']:]


def apply_notebook(path, entries, visible):
    nb = load_notebook(path)
    before = code_fingerprint(nb)
    original = copy.deepcopy(nb)
    changes, failures = [], []
    for key, raw in entries.items():
        entry = normalise(raw)
        m = re.match(r'cell:(.+)/(output|markdown-image):(\d+)$', key)
        if not m:
            failures.append((key, 'not a notebook image key'))
            continue
        cell = find_cell(nb, m.group(1))
        if cell is None:
            failures.append((key, 'no cell with this id (was the notebook changed since the check?)'))
            continue
        k = int(m.group(3))
        why = refuse(entry, allow_decorative=m.group(2) == 'markdown-image')
        if why:
            failures.append((key, why))
            continue
        alt = '' if entry.get('decorative') else ' '.join(entry['alt'].split())
        if m.group(2) == 'output':
            found = {i: (o, t) for i, o, t in output_images(cell)}
            if k not in found:
                failures.append((key, 'this output holds no image'))
                continue
            output, types = found[k]
            meta = output.setdefault('metadata', {})
            for t in types:
                if not isinstance(meta.get(t), dict):
                    meta[t] = {}
                meta[t]['alt'] = alt
            changes.append((key, alt))
            if visible and entry.get('description'):
                insert_description(nb, cell, k, entry['description'])
                changes.append((key + ' (description cell)', entry['description']))
        else:
            if cell.get('cell_type') != 'markdown':
                failures.append((key, 'not a Markdown cell'))
                continue
            text = set_markdown_alt(source_text(cell.get('source')), k, alt)
            if text is None:
                failures.append((key, 'no such image in the cell'))
                continue
            cell['source'] = text.splitlines(keepends=True) if isinstance(cell.get('source'), list) else text
            changes.append((key, alt))
    if code_fingerprint(nb) != before:
        raise RuntimeError(f'{path}: code or saved outputs would change; nothing written')
    return nb, original, changes, failures


def insert_description(nb, cell, k, description):
    ident = f"a11y-desc-{cell.get('id') or nb['cells'].index(cell)}-{k}"
    text = f'**Figure description.** {" ".join(description.split())}\n'
    existing = next((c for c in nb['cells'] if c.get('id') == ident), None)
    if existing:
        existing['source'] = [text]
        return
    new = {'cell_type': 'markdown', 'metadata': {}, 'source': [text]}
    if 'id' in cell or nb.get('nbformat_minor', 0) >= 5:
        new['id'] = ident
    else:
        new['metadata']['a11y_description'] = ident
    position = nb['cells'].index(cell) + 1
    while position < len(nb['cells']) and str(nb['cells'][position].get('id', '')).startswith(f"a11y-desc-{cell.get('id')}-"):
        position += 1
    nb['cells'].insert(position, new)


def write_notebook(path, nb):
    with open(path, encoding='utf-8') as handle:
        raw = handle.read()
    text = json.dumps(nb, indent=1, ensure_ascii=False, sort_keys=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text + ('\n' if raw.endswith('\n') else ''))


def apply_html(path, entries):
    text, scanner = scan_html(path)
    edits, changes, failures = [], [], []
    for key, raw in entries.items():
        entry = normalise(raw)
        m = re.match(r'img:(\d+)@([0-9a-f]{8})$', key)
        if not m:
            failures.append((key, 'not an HTML image key'))
            continue
        n = int(m.group(1))
        if n > len(scanner.images):
            failures.append((key, 'the page has fewer images than this key expects'))
            continue
        image = scanner.images[n - 1]
        if hashlib.sha1(image['src'].encode('utf-8')).hexdigest()[:8] != m.group(2):
            failures.append((key, 'this image changed since the check (src hash differs); run check_notebooks.py again'))
            continue
        why = refuse(entry, allow_decorative=True)
        if why:
            failures.append((key, why))
            continue
        alt = '' if entry.get('decorative') else ' '.join(entry['alt'].split())
        quoted = 'alt="' + html.escape(alt, quote=True) + '"'
        tag = image['raw']
        if re.search(r'\salt\s*=', tag, re.I):
            new = re.sub(r'(\s)alt\s*=\s*("[^"]*"|\'[^\']*\'|[^\s>]+)', lambda mm: mm.group(1) + quoted, tag, count=1, flags=re.I)
        else:
            new = re.sub(r'^<img\b', lambda _: '<img ' + quoted, tag, count=1, flags=re.I)
        if text[image['start']:image['end']] != tag:
            failures.append((key, 'could not locate the tag in the file text'))
            continue
        edits.append((image['start'], image['end'], new))
        changes.append((key, alt))
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    return text, changes, failures


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('map', metavar='MAP.json', help='alt text map (from check_notebooks.py --template, filled in)')
    parser.add_argument('--write', action='store_true', help='change the files (default: dry run)')
    parser.add_argument('--visible-descriptions', action='store_true', help='add each "description" as a Markdown cell after its plot')
    parser.add_argument('--json', action='store_true', help='print the result as JSON')
    args = parser.parse_args(argv)
    try:
        with open(args.map, encoding='utf-8') as handle:
            mapping = json.load(handle)
        if not isinstance(mapping, dict):
            raise UsageError('the map must be a JSON object keyed by file path')
        base = os.path.dirname(os.path.abspath(args.map))
        files = {}
        for name, entries in mapping.items():
            path = name if os.path.isfile(name) else os.path.join(base, name)
            if not os.path.isfile(path):
                raise UsageError(f'file in the map not found: {name}')
            if not isinstance(entries, dict):
                raise UsageError(f'entries for {name} must be an object keyed by image key')
            files[path] = entries
    except (OSError, json.JSONDecodeError, UsageError) as error:
        print(f'error: {error}', file=sys.stderr)
        return 2

    result = []
    for path, entries in files.items():
        try:
            if path.endswith('.ipynb'):
                nb, original, changes, failures = apply_notebook(path, entries, args.visible_descriptions)
                if args.write and changes and nb != original:
                    write_notebook(path, nb)
            else:
                text, changes, failures = apply_html(path, entries)
                if args.write and changes:
                    with open(path, 'w', encoding='utf-8', newline='') as handle:
                        handle.write(text)
        except (UsageError, RuntimeError) as error:
            changes, failures = [], [('file', str(error))]
        result.append({'path': path, 'changes': changes, 'failures': failures})

    failed = any(r['failures'] for r in result)
    if args.json:
        print(json.dumps({'written': args.write, 'files': [{'path': r['path'], 'changes': [{'key': k, 'alt': a} for k, a in r['changes']],
                                                            'failures': [{'key': k, 'reason': w} for k, w in r['failures']]} for r in result]},
                         indent=2, ensure_ascii=False))
    else:
        for r in result:
            print(f"{r['path']}: {len(r['changes'])} change(s){' written' if args.write and r['changes'] else ''}, {len(r['failures'])} problem(s)")
            for key, alt in r['changes']:
                print(f'  {key}: "{alt[:100]}{"..." if len(alt) > 100 else ""}"')
            for key, why in r['failures']:
                print(f'  NOT APPLIED {key}: {why}')
        if not args.write:
            print('Dry run: nothing was changed. Add --write to apply.')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
