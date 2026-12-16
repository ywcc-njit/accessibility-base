---
name: jupyter-notebooks
description: Give Jupyter notebooks and their HTML exports real text alternatives for plots and images, proper headings and tables, and exports that pass the HTML checks, without changing code or results.
applies_to: .ipynb notebooks students open or download (Jupyter, Colab, VS Code), HTML exports made with nbconvert, notes sites built from notebooks
tools: tools/notebooks/check_notebooks.py, tools/notebooks/apply_alt.py, tools/notebooks/lab-alt.html.j2, tools/html/audit.cjs, tools/html/keyboard.cjs, tools/contrast/contrast.py
---
# Jupyter notebooks

## When to use

- The course gives students notebooks (`.ipynb`), or HTML pages exported from notebooks.
- Ally or a reviewer flags an image in notebook-based notes, or a checker reports
  "No description has been provided for this image".
- Writing the alt text itself: [images-and-alt-text](images-and-alt-text.md). Plot colours:
  [color-and-contrast](color-and-contrast.md). Equations: [math](math.md).

## Done means

1. `python tools/notebooks/check_notebooks.py` exits 0 on every notebook and every HTML export,
   and each warning it prints has been looked at.
2. Every output plot and Markdown image has alt text that someone has read next to the image.
   Plots a reader must study have a visible description (a Markdown cell or text beside them).
3. HTML exports are made with `--no-prompt --template-file tools/notebooks/lab-alt.html.j2` (or
   `--template classic`) and pass `node tools/html/audit.cjs` at 1280 and 320 px.
4. Code, outputs and numbers are unchanged: `apply_alt.py` asserts this, and `git diff` shows
   only output metadata, Markdown and description cells.
5. Each notebook starts with one `# Title` and uses `##`, `###` in order; table outputs have
   header text; no plot relies on colour alone.
6. The register records the checks, the date, and what was not checked.

## Steps

1. **Find the source and the export route.** The `.ipynb` is the source. Note how HTML is made
   (an `nbconvert` command, a build script, a site generator) so the fix survives the next
   export. Patch exported HTML directly only when no notebook exists.
2. **Measure the baseline:**
   ```sh
   python tools/notebooks/check_notebooks.py --json notebooks/ site/ > qa/notebooks-baseline.json
   ```
3. **List what needs describing, with the images:**
   ```sh
   python tools/notebooks/check_notebooks.py --template qa/alt-map.json --extract qa/alt-images notebooks/
   ```
   Each entry in `qa/alt-map.json` has an empty `"alt"`, the nearest heading, and for plots the
   code that drew them. `qa/alt-images/` holds each flagged image.
4. **Write the descriptions.** Open each image (an agent can read the PNG) and its code. For
   each, fill in `"alt"`: the kind of chart, what the axes show with units, and what the data
   does (trend, extremes, the values the text refers to), in one or two sentences. Put longer
   detail in `"description"`. Describe what the image shows, checked against the picture, not
   what the code was meant to draw. For a purely decorative Markdown image use
   `"decorative": true`. Never leave a placeholder; `apply_alt.py` refuses one.
5. **Apply, dry run first:**
   ```sh
   python tools/notebooks/apply_alt.py qa/alt-map.json
   python tools/notebooks/apply_alt.py qa/alt-map.json --write --visible-descriptions
   ```
   Without `--visible-descriptions` only the alt text changes. With it, each `"description"`
   becomes a "Figure description." Markdown cell after its plot (ask first: students see it).
6. **Make the alt text survive re-running.** Re-executing a cell replaces its outputs and drops
   their metadata. For notebooks that students or the instructor will re-run, set the alt text in
   the code that draws the plot:
   ```python
   from IPython.display import display
   fig, ax = plt.subplots()
   ax.plot(epochs, loss)
   display(fig, metadata={"image/png": {"alt": "Line chart of training loss falling from 2.3 to 0.4 over 10 epochs."}})
   plt.close(fig)
   ```
   This is a code change: ask the instructor first. Otherwise re-apply the map after each run
   (keys use cell ids, so they still match unless cells were added or deleted).
7. **Headings.** One `# Title` in the first Markdown cell, `##` for sections, no skipped levels.
   Do not fake headings with bold text or coloured symbols.
8. **Tables.** pandas puts an empty header cell in the corner of a DataFrame, which axe reports
   (`empty-table-header`). Show tables with `df.rename_axis(columns="Row")` (names the corner) or
   `df.style.hide(axis="index")` (drops a meaningless 0, 1, 2 index). Flatten MultiIndex
   column headers for display. These change what students see: ask first.
9. **Plots.** Do not rely on colour alone: add markers or line styles, label lines directly,
   use a colour-blind-safe palette; keep text in figures large enough to read. Check colours
   with `tools/contrast/contrast.py`.
10. **Equations.** Keep math as Markdown LaTeX (rendered by MathJax) or MathML, not images of
    formulas. Where equation images exist, add the MathML or words beside them ([math](math.md)).
11. **Export and check the HTML:**
    ```sh
    jupyter nbconvert --to html --no-prompt --template-file tools/notebooks/lab-alt.html.j2 notebooks/week3.ipynb
    python tools/notebooks/check_notebooks.py notebooks/week3.html
    node tools/html/audit.cjs --viewports 1280x900,320x900 notebooks/week3.html
    ```
    Add `--offline` to the audit to list what the export loads from the web (nbconvert pages load
    MathJax and require.js from a CDN; equations do not render offline). Run
    `node tools/html/keyboard.cjs` if outputs contain interactive widgets.
12. **Release.** Re-run steps 2 and 11 on the final files; gate HTML with
    `tools/html/release_gate.py` ([html-notes-and-slides](html-notes-and-slides.md) step 14).
    If notebooks are also distributed in a ZIP, rebuild it and compare its file list and bytes
    with the notebook folder.

## Checks

| Output of `check_notebooks.py` | Meaning |
| --- | --- |
| `cell:<id>/output:<n>: no alt text` | a plot with nothing in its metadata; the default export will carry nbconvert's placeholder |
| `nbconvert's placeholder text`, `placeholder "png"` | the export or a Markdown export wrote a stand-in, not a description |
| `a file name ("image.png")` | Jupyter named a pasted image; describe it |
| `empty alt on an output image` | a plot marked as decorative; plots carry information |
| `SVG output has no <title>` | the export inlines the SVG with no name; prefer PNG with alt, or add a title |
| `headings: ...` | no `# Title`, first heading not level 1, or a skipped level |
| warning `only N characters` | probably a label, not a description; read it |
| warning `empty header cell` | the pandas index corner; see step 8 |
| `page: <html> has no lang`, `generic <title>` | an export or page without language or a real title |

`apply_alt.py` prints each change; `NOT APPLIED` lines say why an entry was refused (unknown
cell, image changed since the check, placeholder or empty alt). Exit 1 if any was refused.

## Pitfalls

- **The placeholder passes the counters.** nbconvert writes "No description has been provided
  for this image" on every image without alt, so "images without alt" was 0 across a whole notes
  site while 23 images in 9 chapters had no description. Search for the placeholder string,
  not just for missing `alt`.
- **The default export ignores the notebook's alt text.** nbconvert 7's `lab` template does not
  read the output metadata; only `classic` does. Use `lab-alt.html.j2`, and confirm with
  `check_notebooks.py` on the export.
- **Re-running cells deletes alt metadata** (step 6).
- **The lab template's `In [1]:` prompts fail contrast** (grey at about 2.2:1). `--no-prompt`
  removes them.
- **Changing results by accident.** An accessibility pass must not re-run cells or touch outputs.
  `apply_alt.py` compares code, outputs and execution counts before writing.
- **Older notebooks have no cell ids.** Keys fall back to cell positions (`cell:#12`), which shift
  when cells are added. Check and apply in one sitting, or upgrade the notebook format first.
- **Meaning in colour.** Coloured dots in section headings, yellow at 1.51:1, carried meaning by
  colour alone. Use words.
- **Front ends differ.** Whether JupyterLab, Colab or VS Code read the alt metadata was not
  verified; the nbconvert export is the route these tools confirm.

## Ask the instructor

- Adding visible description cells, renaming table axes, or changing plotting code (step 6):
  each changes what students see or run.
- Whether to re-execute notebooks (numbers may change). Default: do not.
- Alt text for graded notebooks: describe without giving away the answer; the instructor approves.
- Whether exports must work offline (CDN MathJax) and where they are published.

## What not to claim

- Not "accessible notebooks": the checks find missing and placeholder descriptions and heading
  problems, not wrong descriptions, and say nothing about Jupyter, Colab or Canvas themselves.
- Not "all images described" unless every description was read next to its image.
- Say instead: "`check_notebooks.py` and `audit.cjs` passed on these notebooks and exports on
  <date>; descriptions reviewed by <who>; not tested with a screen reader."
