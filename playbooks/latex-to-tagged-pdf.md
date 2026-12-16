---
name: latex-to-tagged-pdf
description: Turn LaTeX notes, handouts, exams and slide decks into tagged PDFs that pass Ally's PDF checks, using TeX Live's own tagging.
applies_to: .tex sources (article, book, exam-style classes, beamer decks, ltx-talk decks) that build PDFs students download
tools: templates/latex/a11y-base.sty, templates/latex/build.ps1, templates/latex/build.sh, tools/pdf/check_pdf.py, tools/pdf/structdump.py, tools/pdf/fix_tags.py
---
# LaTeX to tagged PDF

## When to use

The instructor has the LaTeX source of a PDF students use. Fix the source and rebuild; never
patch only the exported PDF, or the next build brings the problem back.

- No source, only the PDF: [pdf-without-source](pdf-without-source.md).
- Math descriptions (TeX source or words): [math](math.md). This playbook sets up the default.
- Alt text wording: [images-and-alt-text](images-and-alt-text.md).
- Uploading the result: [canvas-publishing](canvas-publishing.md).

The route is LaTeX's native tagging (TeX Live 2025 or later; tested on 2026). No commercial
tool is needed. What Ally checks and how it scored real files: [knowledge/ally.md](../knowledge/ally.md).

## Done means

For every PDF that will be posted:

1. The build script prints `ok: pdf/NAME.pdf`. That means 0 LaTeX errors, 0 "can not be closed",
   0 "Alternative text for graphic is missing", 0 "Missing character", tagging on, and
   `check_pdf.py` PASS.
2. The build prints no "tikzpicture(s) in the body without alt=" warning, or each one was checked
   and is decorative (`[artifact]`).
3. `python tools/pdf/check_pdf.py pdf/NAME.pdf --json` is saved next to the register, run on the
   file that will be uploaded.
4. Every Figure description was read next to its figure (`structdump.py --roles Figure`) and says
   what the figure shows. Figures in quizzes and exams give nothing away, and the instructor
   approved them.
5. The formula decision from [math](math.md) is applied and recorded.
6. The title is a real title (not `notes.dvi`), the language is right, and slides start with one
   H1 and have H2 frame titles.
7. Page renders were compared with the old PDF. Nothing moved that should not have; spills onto
   a new page were fixed or accepted by the instructor.
8. Each posted PDF is one compiled document. None is a merge of tagged PDFs.

## Steps

1. **Take stock.** List the documents and what they use:
   ```sh
   grep -rl --include='*.tex' 'documentclass' .
   grep -rn --include='*.tex' --include='*.sty' -E 'beamer|titlesec|style=|\\paragraph' .
   ```
   Note beamer decks (step 7), `titlesec` (step 4), enumitem `style=` keys (Pitfalls) and course
   style files. Shared `.sty` files are where most changes go.
2. **Baseline.** Build the current PDFs as they are. Run
   `python tools/pdf/check_pdf.py OLD.pdf --json > OLD.check.json`. Render pages for the later
   comparison: `pdftoppm -r 60 -png OLD.pdf before/NAME` (Poppler ships with TeX Live).
3. **Turn tagging on.**
   - Copy `templates/latex/a11y-base.sty` next to the sources, or load it from the course's own
     style file.
   - Make line 1 of every main file: `\DocumentMetadata{lang=en-US,pdfversion=1.7,tagging=on}`.
     Nothing may come before it.
   - After the other packages: `\usepackage{a11y-base}`, then `\documenttitle{A real title}`.
   - Keep `pdfversion=1.7`: it is the route that was checked against Ally. PDF 2.0 also builds,
     but Ally's handling of it is untested, and PDF 2.0 with MathML structure elements writes
     tags that an Ally-style checker cannot map (Pitfalls).
   - With LuaLaTeX, `pdfstandard=ua-1` may be added. It makes LaTeX aim at PDF/UA-1 and forces
     formula descriptions. It is a declaration, not a test result.
4. **Headings.**
   - In `article`, `\section` is H1, `\subsection` H2, `\subsubsection` H3, `\paragraph` H4.
     In `book`, `\chapter` is H1.
   - The `\maketitle` title is tagged as a paragraph, not a heading. That is fine: the first
     `\section` is the H1.
   - A custom title block or banner becomes a heading with `\taggedheading{H1}{...}`.
   - Replace `titlesec` with LaTeX's heading templates (tested; `level` is the heading level):
     ```latex
     \DeclareInstance{headformat}{mysection}{hang}{number-title-sep=0.7em}
     \DeclareInstance{heading}{section}{display}{
       name = section, level = 1,
       before-vspace = 5mm plus 1mm, after-vspace = 2mm,
       heading-decls = \Large\sffamily\bfseries\color{a11yblue},
       headformat-instance = mysection}
     ```
   - Never skip a level. `\paragraph` directly under `\section` is an H1→H4 skip; use
     `\subsection*` or `\subsubsection*` as the hierarchy needs.
   - Math in a heading needs `\texorpdfstring{$A\cup B$}{A union B}`.
5. **Figures.** Every picture gets a description, or is marked decorative:
   - `\includegraphics[width=..,alt={...}]{file}` and `\begin{tikzpicture}[alt={...}]`;
   - `\figalt{...}` on the line before a macro that draws its own picture;
   - decorative: `\includegraphics[artifact]{logo}`, `\begin{tikzpicture}[artifact]`,
     `\decorative{\rule{\textwidth}{1pt}}`;
   - descriptions in plain text: no `$`, `\`, `#` or `%`. Write "epsilon" and "q1".
   - Write them from the rendered page, not from the code. For quizzes and exams, describe what
     is shown without answering the question.
6. **Tables.**
   - Put `\headerrow` (first row), `\headercol` or `\headerrowcol` inside the `center` or `table`
     environment of every data table.
   - Re-type tables that were images.
   - Tables used only for layout get `\tagpdfsetup{table/tagging=presentation}` in their group,
     or are replaced by `minipage`s.
7. **Slides.** Beamer refuses `\DocumentMetadata`. Port decks to the `ltx-talk` class (see
   `templates/latex/slides-example.tex`):
   - `\documentclass[aspect-ratio=16:9,11pt,frame-title-arg]{ltx-talk}`; 11pt on ltx-talk's
     100 mm page matches beamer's 10pt on 90 mm;
   - every frame has a braced title, `{}` if none;
   - `[fragile]` frames become `frame*`;
   - the deck title goes on the first frame as `\taggedheading{H1}{...}`. a11y-base makes frame
     titles H2; ltx-talk's own default is H4, which fails "headings start at H1";
   - `columns`, `block`, `\alert`, `\pause`, `\only`, `\uncover` and `<2->` overlays work.
     ltx-talk tags only the last step of a frame, so a screen reader hears each frame once;
   - beamer themes do not load. Reproduce the look with ltx-talk's templates (frametitle,
     footer) and the palette, or accept the plain look (ask the instructor).
8. **Formulas.** a11y-base gives every formula its bare TeX source as `/Alt` (Ally counts an
   undescribed Formula as an image without a description). Decide with the instructor whether
   that is enough: [math](math.md).
9. **Combined PDFs.** To post several decks or sections as one PDF, combine the sources (one
   preamble, the bodies `\input` in order) and compile once. Merging tagged PDFs with pypdf or
   similar drops the tag tree.
10. **Build.** Copy `build.ps1` / `build.sh` next to the sources (or run them from
    `templates/latex/` after copying the `.tex` there):
    ```powershell
    .\build.ps1                       # all documents; -Engine lualatex for LuaLaTeX
    ```
    ```sh
    sh build.sh notes-03              # macOS, Linux, Git Bash; ENGINE=lualatex for LuaLaTeX
    ```
    Fix every counted log problem. The scripts copy a PDF to `pdf/` only when everything passes,
    and delete a stale copy when it does not.
11. **Review.** `python tools/pdf/structdump.py pdf/NAME.pdf --roles Figure,Formula --text`:
    read each description next to the page. `structdump.py pdf/NAME.pdf --text` shows the
    reading order. Render the new PDF (`pdftoppm -r 60 -png pdf/NAME.pdf after/NAME`) and
    compare it with `before/`.
12. **Record and publish.** Save the `--json` check in the register. Upload with the
    instructor's approval: [canvas-publishing](canvas-publishing.md).

## Checks

| Command | Pass looks like | What it means |
| --- | --- | --- |
| `build.ps1` / `build.sh` | `ok: pdf/NAME.pdf` | Clean log, tagging on, checker PASS |
| `python tools/pdf/check_pdf.py pdf/NAME.pdf` | `PASS`, no `fail` lines | Structure present: tags, language, title, headings, alt on figures and formulas, table headers |
| `python tools/pdf/structdump.py pdf/NAME.pdf --roles Figure,Formula` | A list you have read | The descriptions exist; only a person can judge them |
| `pdfinfo pdf/NAME.pdf` | `Tagged: yes`, a real `Title:` | Quick sanity check (Poppler) |
| `show-pdf-tags pdf/NAME.pdf` | A tree with H1, H2, Figure, Table | TeX Live's own dump, an alternative to `structdump.py` |

`check_pdf.py` lines marked `warn` need a look, not necessarily a fix. A short description
("A circle.") may be right. `formula-speech` is information for the [math](math.md) decision.

## Pitfalls

Seen in real course conversions in 2026, with TeX Live 2026:

- **Beamer cannot be tagged.** It stops at `\DocumentMetadata`. Untagged decks scored about 7% in
  Ally. Use `ltx-talk`.
- **A tikzpicture without `alt` is silently untagged.** Its text becomes loose text and no Figure
  is made, so no checker reports a missing description. The build scripts warn; `\figalt` covers
  macros.
- **An `\includegraphics` without `alt` gets the file name as its description.** Ally accepts it.
  The build scripts fail on the log message, and `check_pdf.py` warns on file-name descriptions.
- **A theorem-like block straight after a list or a display** gives "The structure Sect can not
  be closed" and a tagging error. Fix: `\parbeforeenvs{theorem,lemma,definition,proof}`.
- **`titlesec` breaks tagged headings.** Custom heading macros need `\taggedheading`.
- **enumitem's `style=` key** (e.g. `style=sameline`) is an error under tagging. Use `label=`,
  `leftmargin=`, `itemsep=`, `nosep`, `start=`, `resume`.
- **`\includegraphics` cannot be hooked** (it is a protected command). `\figalt` sets latex-lab's
  variable instead.
- **Material inside a figure is read as part of the figure.** A fill-in table drawn inside a TikZ
  node disappears into the Figure's description. A write-in line inside a formula is read out
  with the formula. Keep tables and answer blanks outside pictures and math.
- **Tagged builds run a few millimetres longer.** A page full to its last line spills over.
  Compare renders.
- **Command names cannot contain digits.** `\a11ytitle` is `\a` followed by "11ytitle".
- **Errors hidden from `grep '^!'`.** `latexmk -file-line-error` prints package errors as
  `file:line:`, so check for `Error:` too. The build scripts do.
- **pdfTeX needs two to four runs** before the tag tree settles. The build scripts rerun while
  the log asks for it.
- **Explicit equation numbers.** A conversion that kept a book's numbers with `\tag{3.1}` needed
  `\hypersetup{hypertexnames=false}` to build cleanly.
- **Captions and verbatim.** latex-lab redefines `\@makecaption`, so a custom caption format may
  need redoing. A `\newenvironment` wrapping `verbatim` fails; redefine `\verbatim@font` instead.
- **PDF 2.0 with MathML structure elements** (`math/setup=mathml-SE`) writes `math`, `mi`, `mo`
  tags with no standard mapping and no formula description. `check_pdf.py` reports them under
  `rolemap`.
- **Colour.** A gold accent that looked fine failed Ally's contrast check. Use the palette or
  measure (`tools/contrast/`).
- **Writing `.tex` through a shell.** On Windows the agent's shell tool can collapse `\\` to `\`
  in heredocs and inline scripts. Write LaTeX with the file-editing tools.
- **Replacing a file in Canvas.** A re-upload can get a new file id. Follow
  [canvas-publishing](canvas-publishing.md) so module links keep working.
- **Harmless log lines.** LuaLaTeX prints "Neither unicode-math nor lua-unicode-math has been
  loaded"; it only means no MathML file is written. Read other tagpdf warnings, but the build
  does not fail on them.

## Ask the instructor

- Approval of descriptions for figures in quizzes and exams, and how much they may reveal.
- Whether formulas keep their TeX source as description or get words, and for which documents
  ([math](math.md)).
- Whether a ported slide deck may look different from the beamer original (fonts, theme,
  spacing), and whether page breaks in notes may move.
- The title of each document as students will see it in the viewer.
- Whether and when to replace the posted files.

## What not to claim

- Not "PDF/UA compliant", even with `pdfstandard=ua-1`: that line is a declaration. Only a
  validator (veraPDF, PAC) report supports the claim.
- Not an Ally score, until someone reads it in Ally after the upload.
- Not "accessible" without qualification. Say what passed, with which tool, on which date
  ([knowledge/limits.md](../knowledge/limits.md)).
