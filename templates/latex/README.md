# templates/latex

A starting point for tagged PDFs from LaTeX: notes, handouts, exams and slides. The playbook
[latex-to-tagged-pdf](../../playbooks/latex-to-tagged-pdf.md) says how to convert existing
documents; this folder is what it copies.

| File | What it is |
| --- | --- |
| `a11y-base.sty` | The package: figure and formula descriptions, table headers, tagged headings, decorations as artifacts, a contrast-safe palette, ltx-talk frame titles as H2. |
| `notes-example.tex` | Notes or a handout (`article`): sections, lists, a theorem-like block, formulas, a TikZ figure, a figure drawn by a macro, two tables, an included image, a writing line. |
| `slides-example.tex` | A slide deck with the `ltx-talk` class (beamer cannot be tagged): title frame, list, formula, table, figure, code. |
| `build.ps1`, `build.sh` | Build every document, check the log and the PDF, and copy only passing PDFs to `pdf/`. |

## Requirements

- **TeX Live 2025 or later.** Tested with TeX Live 2026: LaTeX 2026-06-01, tagpdf 1.0d
  (2026-07-25), ltx-talk 0.5.3 (2026-08-05), pdfTeX 1.40.29 and LuaHBTeX. Check yours:
  `pdflatex --version` and `kpsewhich ltx-talk.cls` (the class file's `\ProvidesExplClass`
  line has the version). MiKTeX works if its packages are current; it was not tested here.
- Python 3.10+ with `pypdf` for the check (`tools/pdf/requirements.txt`).

## Use it

1. Copy `a11y-base.sty` (and, if you like, `build.ps1` / `build.sh`) next to the `.tex` files.
2. Make the first line of each document
   `\DocumentMetadata{lang=en-US,pdfversion=1.7,tagging=on}` and add `\usepackage{a11y-base}`
   after the other packages, then `\documenttitle{...}` with a real title.
3. Build and check:
   - Windows: `.\build.ps1` (or `.\build.ps1 notes-example -Engine lualatex`)
   - macOS/Linux/Git Bash: `sh build.sh` (or `ENGINE=lualatex sh build.sh notes-example`)
   The scripts find `tools/pdf/check_pdf.py` at `../../tools/pdf/` when the folder sits in this
   repository; elsewhere pass `-Checker PATH` or set `A11Y_CHECK_PDF` (`CHECKER` for build.sh).

A document passes when the build prints `ok: pdf/NAME.pdf`. Results on 2026-12-16: both
examples build with pdfLaTeX and with LuaLaTeX, 0 log problems, and `check_pdf.py` PASS.

## The commands

| Command | Use |
| --- | --- |
| `\documenttitle{Week 3 -- Regression}` | Title of the document and of the PDF; viewers show it instead of the file name. `--` and `---` become an en dash (–) and an em dash (—) in the PDF title, as they do on the page. A later `\hypersetup{pdftitle=...}` replaces it and keeps `--` as two hyphens. |
| `\includegraphics[alt={...}]{file}` | LaTeX's own key: the image's description. |
| `\begin{tikzpicture}[alt={...}]` | LaTeX's own key: the picture's description. A picture with neither `alt` nor `artifact` is not tagged as a figure at all, and no checker can see that it lacks a description. |
| `\figalt{...}` | Description for the next picture drawn by a macro (`\dotplot{...}`) or included inside one. |
| `\mathalt{words}{$math$}` | A plain-language description for one formula instead of its TeX source. |
| `\headerrow`, `\headercol`, `\headerrowcol` | Inside the `center`/`table` around a `tabular`: first row, first column, or both are header cells. |
| `\taggedheading{H1}{text}` | A title line tagged as a heading (slide title card, exam header). |
| `\decorative{...}` | Rules, writing lines, logos: drawn, but skipped by screen readers. |
| `\parbeforeenvs{theorem,lemma,proof}` | Avoids "The structure ... can not be closed" when such a block follows a list or a display. |
| `a11yblue`, `a11yred`, ... | Colours that keep 4.5:1 contrast on white and on `a11ypaper`. |
| option `formula-alt=wrapped` / `off` | Keep LaTeX's own "LaTeX formula starts ... ends" description, or none (not recommended: Ally then counts every formula as an image without a description). |

## What to change and what must stay

- **Change freely:** the class, fonts, layout, colours (keep the contrast; check with
  `tools/contrast/`), the macros, the content.
- **Must stay:** the `\DocumentMetadata` line first, `pdfversion=1.7`, a real `\documenttitle`,
  a description on every picture, `\headerrow` (or `\headerrowcol`) on every data table.
- **Do not add:** `titlesec` (breaks tagged headings; use `\DeclareInstance{heading}`), beamer
  (use ltx-talk), `pdfversion=2.0` with `math/setup=mathml-SE` (tags an Ally-style checker cannot
  map), enumitem's `style=` key (an error under tagging).
- Command names here have no digits on purpose: TeX reads `\a11ytitle` as `\a` followed by text.

The package uses two internals of LaTeX's tagging code (for bare-source formula descriptions,
`\mathalt` and `\figalt` on images). After a TeX Live update, build the examples again: a
warning from `a11y-base` in the log means one of them moved.
