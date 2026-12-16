"""Tests for tools/notebooks: build tiny notebooks and HTML exports, check them, fix them, check again.

Usage: python tools/notebooks/tests/run.py

Needs only Python 3.10+. If nbconvert 7+ is importable (or NBCONVERT_PYTHON names a Python
that has it), it also exports the notebooks to HTML and checks that the alt text arrives.
Prints PASS/FAIL per case; exit 0 only if all pass.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg=='
results = []


def run(script, *args):
    proc = subprocess.run([sys.executable, os.path.join(TOOLS, script), *args], capture_output=True, text=True,
                          encoding='utf-8', errors='replace', timeout=300)
    return proc.returncode, proc.stdout, proc.stderr


def check(name, condition, detail=''):
    results.append(bool(condition))
    print(f"{'PASS' if condition else 'FAIL'}  {name}" + ('' if condition or not detail else f'\n      {detail[:1500]}'))


def digest(path):
    with open(path, 'rb') as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def image_output(alt=None):
    output = {'output_type': 'display_data', 'data': {'image/png': PNG, 'text/plain': ['<Figure size 640x480 with 1 Axes>']},
              'metadata': {}}
    if alt is not None:
        output['metadata'] = {'image/png': {'alt': alt}}
    return output


def code(ident, source, outputs, count):
    return {'cell_type': 'code', 'id': ident, 'metadata': {}, 'source': source, 'execution_count': count, 'outputs': outputs}


def markdown(ident, source):
    return {'cell_type': 'markdown', 'id': ident, 'metadata': {}, 'source': source}


def notebook(cells):
    return {'cells': cells, 'metadata': {'kernelspec': {'name': 'python3', 'display_name': 'Python 3', 'language': 'python'},
                                         'language_info': {'name': 'python'}}, 'nbformat': 4, 'nbformat_minor': 5}


def write(path, nb):
    with open(path, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(json.dumps(nb, indent=1, ensure_ascii=False, sort_keys=True) + '\n')


def code_and_outputs(path):
    with open(path, encoding='utf-8') as handle:
        nb = json.load(handle)
    return [[c['source'], c.get('execution_count'), [[o.get('data'), o.get('text')] for o in c.get('outputs', [])]]
            for c in nb['cells'] if c['cell_type'] == 'code']


def keys(stdout):
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return set()
    return {(f['key'], f['severity']) for file in data['files'] for f in file['findings']}


def nbconvert_python():
    for candidate in [os.environ.get('NBCONVERT_PYTHON'), sys.executable]:
        if candidate and subprocess.run([candidate, '-c', 'import nbconvert, sys; sys.exit(int(nbconvert.__version__.split(".")[0]) < 7)'],
                                        capture_output=True).returncode == 0:
            return candidate
    return None


def main():
    tmp = tempfile.mkdtemp(prefix='notebook-tools-test-')
    try:
        cases(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f'{sum(results)} of {len(results)} passed')
    return 0 if all(results) else 1


def cases(tmp):
    good = os.path.join(tmp, 'good.ipynb')
    write(good, notebook([
        markdown('title', '# Sample notebook\n\nA short example.\n'),
        markdown('sec', '## Training\n\n![Diagram of a network with two inputs, three hidden units and one output.](net.png)\n'),
        code('loss', 'plt.plot(losses)', [image_output('Line chart of training loss, falling from 2.3 at epoch 1 to 0.4 at epoch 10.')], 1),
    ]))
    bad = os.path.join(tmp, 'bad.ipynb')
    write(bad, notebook([
        markdown('intro', '## Results\n\nThe setup: ![image.png](attachment:image.png)\n'),
        code('plot1', 'plt.scatter(x, y)', [image_output()], 1),
        code('plot2', 'plt.hist(x)', [image_output('png')], 2),
        code('plot3', 'plt.plot(acc)', [image_output('Line chart of accuracy rising from 0.5 to 0.9 over 10 epochs.')], 3),
        code('plot4', 'plt.plot(loss)', [image_output('Loss curve')], 4),
    ]))

    code_, out, err = run('check_notebooks.py', good)
    check('check: a described notebook with headings passes', code_ == 0, out + err)

    code_, out, err = run('check_notebooks.py', '--json', bad)
    found = keys(out)
    check('check: the bad notebook fails with exit 1', code_ == 1, out + err)
    expected = {('cell:plot1/output:0', 'issue'), ('cell:plot2/output:0', 'issue'),
                ('cell:intro/markdown-image:0', 'issue'), ('headings', 'issue'), ('cell:plot4/output:0', 'warning')}
    check('check: finds missing alt, placeholder alt, file-name alt, the heading problem, and warns on a short alt',
          expected <= found, f'missing {sorted(expected - found)}')
    check('check: a real description is not flagged', not any(k.startswith('cell:plot3') for k, _ in found), str(found))

    template = os.path.join(tmp, 'alt-map.json')
    images = os.path.join(tmp, 'images')
    code_, out, err = run('check_notebooks.py', '--template', template, '--extract', images, bad)
    with open(template, encoding='utf-8') as handle:
        mapping = json.load(handle)
    entries = mapping.get(bad, {})
    check('template: lists the three images to describe, with empty alt fields',
          set(entries) == {'cell:plot1/output:0', 'cell:plot2/output:0', 'cell:intro/markdown-image:0'}
          and all(e['alt'] == '' for e in entries.values()), json.dumps(mapping)[:800])
    check('template: gives the code of each plot as context', entries.get('cell:plot1/output:0', {}).get('code') == 'plt.scatter(x, y)')
    check('extract: saves the output images to look at', len([n for n in os.listdir(images) if n.endswith('.png')]) == 2, str(os.listdir(images)))

    entries['cell:plot1/output:0']['alt'] = 'Scatter plot of y against x: the points rise from lower left to upper right.'
    entries['cell:plot1/output:0']['description'] = 'The 50 points lie close to a straight line with slope about 2.'
    entries['cell:plot2/output:0']['alt'] = 'Histogram of x: one peak near 0, symmetric, from -3 to 3.'
    entries['cell:intro/markdown-image:0']['alt'] = 'Photo of the lab bench: a sensor wired to a small computer.'
    with open(template, 'w', encoding='utf-8') as handle:
        json.dump(mapping, handle)

    before_hash, before_code = digest(bad), code_and_outputs(bad)
    code_, out, err = run('apply_alt.py', template)
    check('apply: dry run reports 3 changes and leaves the file alone', code_ == 0 and digest(bad) == before_hash and '3 change' in out, out + err)

    code_, out, err = run('apply_alt.py', template, '--write', '--visible-descriptions')
    check('apply: --write applies the map', code_ == 0 and digest(bad) != before_hash, out + err)
    check('apply: code, outputs and execution counts are unchanged', code_and_outputs(bad) == before_code)
    with open(bad, encoding='utf-8') as handle:
        nb = json.load(handle)
    ids = [c.get('id') for c in nb['cells']]
    check('apply: the description becomes a Markdown cell right after its plot',
          ids.index('a11y-desc-plot1-0') == ids.index('plot1') + 1, str(ids))
    check('apply: the alt goes into the output metadata nbconvert reads',
          nb['cells'][ids.index('plot1')]['outputs'][0]['metadata']['image/png']['alt'].startswith('Scatter plot'))
    check('apply: the Markdown image alt is rewritten in place',
          '![Photo of the lab bench' in ''.join(nb['cells'][0]['source']) and 'attachment:image.png' in ''.join(nb['cells'][0]['source']))
    count = len(nb['cells'])
    run('apply_alt.py', template, '--write', '--visible-descriptions')
    with open(bad, encoding='utf-8') as handle:
        check('apply: running twice does not add a second description cell', len(json.load(handle)['cells']) == count)

    code_, out, err = run('check_notebooks.py', '--json', bad)
    remaining = {k for k, s in keys(out) if s == 'issue'}
    check('re-check: only the heading problem remains', remaining == {'headings'}, str(remaining))

    refused = os.path.join(tmp, 'refuse.json')
    with open(refused, 'w', encoding='utf-8') as handle:
        json.dump({bad: {'cell:plot2/output:0': 'image', 'cell:nosuch/output:0': 'A real description of something.'}}, handle)
    before_hash = digest(bad)
    code_, out, err = run('apply_alt.py', refused, '--write')
    check('apply: refuses placeholder alt text and unknown cells, exit 1', code_ == 1 and out.count('NOT APPLIED') == 2, out + err)
    check('apply: a refused entry changes nothing it should not', digest(bad) == before_hash or code_and_outputs(bad) == before_code)

    # HTML exports
    page = os.path.join(tmp, 'export.html')
    with open(page, 'w', encoding='utf-8') as handle:
        handle.write('<!DOCTYPE html>\n<html lang="en">\n<head><meta charset="utf-8"><title>Week 2: regression</title></head>\n<body>\n'
                     '<main><h1 id="Week-2">Week 2<a class="anchor-link" href="#Week-2">&#182;</a></h1>\n'
                     '<div class="jp-OutputArea-output"><img src="data:image/png;base64,' + PNG + '" '
                     'alt="No description has been provided for this image" class="">\n</div>\n'
                     '<p><img src="logo.png" alt=""></p>\n</main>\n</body>\n</html>\n')
    code_, out, err = run('check_notebooks.py', '--json', page)
    data = json.loads(out)
    problems = [f['problem'] for f in data['files'][0]['findings']]
    check("check: HTML with nbconvert's placeholder alt fails", code_ == 1 and any('nbconvert' in p for p in problems), str(problems))
    check('check: an empty alt outside notebook output (decoration) is accepted', len(problems) == 1, str(problems))
    html_map = os.path.join(tmp, 'html-map.json')
    run('check_notebooks.py', '--template', html_map, page)
    with open(html_map, encoding='utf-8') as handle:
        hmap = json.load(handle)
    key = next(iter(hmap[page]))
    hmap[page][key]['alt'] = 'Scatter plot of price against size: price rises with size, with more spread for large houses.'
    with open(html_map, 'w', encoding='utf-8') as handle:
        json.dump(hmap, handle)
    code_, out, err = run('apply_alt.py', html_map, '--write')
    with open(page, encoding='utf-8') as handle:
        text = handle.read()
    check('apply: writes the alt into the HTML export', code_ == 0 and 'alt="Scatter plot of price' in text and 'No description' not in text, out + err)
    code_, out, err = run('check_notebooks.py', page)
    check('re-check: the HTML export passes', code_ == 0, out + err)
    with open(page, 'w', encoding='utf-8') as handle:
        handle.write(text.replace(PNG, PNG[:-8] + 'AAAAAAA='))
    hmap[page][key]['alt'] = 'Something else entirely, describing a different picture.'
    with open(html_map, 'w', encoding='utf-8') as handle:
        json.dump(hmap, handle)
    code_, out, err = run('apply_alt.py', html_map, '--write')
    check('apply: refuses when the image changed since the check (src hash)', code_ == 1 and 'changed since the check' in out, out + err)

    nolang = os.path.join(tmp, 'nolang.html')
    with open(nolang, 'w', encoding='utf-8') as handle:
        handle.write('<html><head><title>Notebook</title></head><body><h2>Part</h2></body></html>')
    code_, out, err = run('check_notebooks.py', '--json', nolang)
    problems = ' '.join(f['problem'] for f in json.loads(out)['files'][0]['findings'])
    check('check: HTML without lang, with a generic title and starting at h2 fails',
          code_ == 1 and 'lang' in problems and 'title' in problems and 'first heading' in problems, problems)

    code_, out, err = run('check_notebooks.py', os.path.join(tmp, 'missing.ipynb'))
    check('check: a missing file is a usage error (exit 2)', code_ == 2, out + err)

    # nbconvert round trip, when available.
    py = nbconvert_python()
    if not py:
        print('SKIP  nbconvert round trip (nbconvert 7+ not found; set NBCONVERT_PYTHON to test it)')
        return
    fresh = os.path.join(tmp, 'fresh.ipynb')
    write(fresh, notebook([markdown('t', '# Plot\n'), code('p', 'plot()', [image_output()], 1)]))
    subprocess.run([py, '-m', 'nbconvert', '--to', 'html', fresh], capture_output=True, cwd=tmp)
    exported = os.path.join(tmp, 'fresh.html')
    with open(exported, encoding='utf-8') as handle:
        text = handle.read()
    check('nbconvert: an undescribed output is exported with the placeholder alt', 'No description has been provided for this image' in text)
    code_, out, err = run('check_notebooks.py', exported)
    check('nbconvert: the checker flags that export', code_ == 1, out)
    fmap = os.path.join(tmp, 'fresh-map.json')
    with open(fmap, 'w', encoding='utf-8') as handle:
        json.dump({fresh: {'cell:p/output:0': 'Bar chart of three groups: A 10, B 25, C 15.'}}, handle)
    run('apply_alt.py', fmap, '--write')
    alt = 'alt="Bar chart of three groups: A 10, B 25, C 15."'

    def export(*options):
        subprocess.run([py, '-m', 'nbconvert', '--to', 'html', *options, fresh], capture_output=True, cwd=tmp)
        with open(exported, encoding='utf-8') as handle:
            return handle.read()

    check("nbconvert: the default 'lab' template ignores the alt metadata (why lab-alt.html.j2 exists)",
          alt not in export() and 'No description has been provided' in export())
    check("nbconvert: the 'classic' template uses it", alt in export('--template', 'classic'))
    text = export('--template-file', os.path.join(TOOLS, 'lab-alt.html.j2'))
    check('nbconvert: lab-alt.html.j2 keeps the lab layout and writes the alt text', alt in text and 'jp-RenderedImage' in text)
    code_, out, err = run('check_notebooks.py', exported)
    check('nbconvert: that export passes the checker', code_ == 0, out)

if __name__ == '__main__':
    sys.exit(main())
