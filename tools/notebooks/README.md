# tools/notebooks

Checks and fixes text alternatives in Jupyter notebooks and their HTML exports. The playbook
that uses them is [playbooks/jupyter-notebooks.md](../../playbooks/jupyter-notebooks.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `check_notebooks.py` | Finds output plots and Markdown images with no alt text, a placeholder (`png`, `image`, nbconvert's "No description has been provided for this image"), a file name (`image.png`) or an empty alt on a plot; SVG outputs with no title; heading problems; `lang` and `<title>` in exports. Warns on very short alt text and on pandas tables with an empty header cell. `--template` writes a JSON map to fill in; `--extract` saves the flagged images so they can be looked at. | `python check_notebooks.py notebooks/ site/` / `python check_notebooks.py --template alt-map.json --extract alt-images notebooks/` | Python 3.10+ |
| `apply_alt.py` | Writes the filled-in map: alt text into the output metadata nbconvert reads, into Markdown images, or into `<img alt>` of an HTML export (only if the image still matches the hash in its key). Optional visible description cells. Dry run unless `--write`; refuses empty or placeholder alt; asserts code and outputs are unchanged. | `python apply_alt.py alt-map.json` then `python apply_alt.py alt-map.json --write [--visible-descriptions]` | Python 3.10+ |
| `lab-alt.html.j2` | nbconvert template: the default "lab" HTML layout, but output images carry the alt text from the notebook. | `jupyter nbconvert --to html --no-prompt --template-file tools/notebooks/lab-alt.html.j2 nb.ipynb` | nbconvert 7+ |

Exit codes: 0 no issues (or every map entry applies), 1 issues found (or some entry could not
be applied), 2 usage or input error. `--json` gives machine-readable output.

## Keys in the map

- `cell:<cell id>/output:<n>`: the n-th output (counting from 0) of a code cell. Notebooks in
  nbformat 4.5 or later have cell ids; older ones use `cell:#<cell index>`, which breaks if cells
  are added, so check and apply in one sitting.
- `cell:<cell id>/markdown-image:<n>`: the n-th image in a Markdown cell.
- `img:<n>@<hash>`: the n-th `<img>` in an HTML file; the hash is of its `src`, so a re-exported
  page with different images is refused rather than mislabelled.

A map value is the alt text, or `{"alt": "...", "description": "...", "decorative": true}`.
`decorative` gives `alt=""` and is accepted only for Markdown and HTML images.

## What the tools cannot tell you

A pass means every image has *some* description that is not a placeholder. Whether it says
what the image shows, at the right length, without giving away an answer, needs a person to
read it next to the image. The tools do not check colour-only meaning in plots, contrast inside
images, or keyboard use and tables in the export: run `tools/html/audit.cjs` on the HTML for those.

## Facts about nbconvert (version 7) that these tools rely on

- The HTML exporter gives every `<img>` without an alt the text "No description has been
  provided for this image", so "images without alt" counts are zero while nothing is described.
  The Markdown exporter writes `![png](...)`.
- Alt text lives in the output metadata: `outputs[n].metadata["image/png"]["alt"]` (or
  `metadata["alt"]`, or the cell's `metadata["alt"]`). Only the **classic** HTML template reads
  it; the default **lab** template ignores it. Export with `--template classic` or with
  `lab-alt.html.j2`.
- The lab template's `In [1]:` prompts are grey at 2.2:1 and fail contrast; `--no-prompt` removes them.

## Install and test

```sh
python -m pip install -r tools/notebooks/requirements.txt   # only for exporting with nbconvert
python tools/notebooks/tests/run.py
```

The tests need only Python. If nbconvert 7+ is importable, or `NBCONVERT_PYTHON` names a
Python that has it, they also export a notebook and confirm the alt text reaches the HTML.
