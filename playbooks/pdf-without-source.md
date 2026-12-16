---
name: pdf-without-source
description: Make a PDF accessible when its source is gone - repair the tags of a tagged PDF, or re-typeset an untagged, scanned or publisher PDF faithfully - and replace it without breaking links.
applies_to: PDFs with no LaTeX, Word or HTML source - untagged slide decks, dvips/Distiller output, scans, publisher excerpts, browser- or Word-printed PDFs with broken tags
tools: tools/pdf/check_pdf.py, tools/pdf/structdump.py, tools/pdf/fix_tags.py, tools/pdf/fidelity.py, templates/latex/
---
# PDF without source

## When to use

Only the PDF exists, or the source cannot be rebuilt. First ask whether the source really is
gone: an old repository, Overleaf, an e-mail, a colleague who wrote it. With a source, use
[latex-to-tagged-pdf](latex-to-tagged-pdf.md) or [word-documents](word-documents.md).

### Choose the route

Run `python tools/pdf/check_pdf.py FILE.pdf --pages` and
`python tools/pdf/structdump.py FILE.pdf | head -40`, then:

| What the check shows | Route |
| --- | --- |
| Tagged; the problems are language, title, missing descriptions, math Figures, extra H1s | **Repair** with `fix_tags.py` (Steps A). Minutes per file |
| Tagged, but the structure is wrong (no headings, wrong order, tables as images) | **Re-export** from the program that made it, if it exists. Otherwise **re-typeset** |
| Untagged with real text (beamer, dvips, Distiller, "Tagged: no") | **Re-typeset** (Steps B). Or the instructor tags it in Acrobat Pro (Autotag, then the Reading Order tool). That is manual work no agent here can do or verify fully |
| No text, or image-only pages (a scan) | **Re-typeset**. OCR adds a text layer but no structure, and its errors in math and names need proofreading |
| Third-party (publisher chapter, paper) | **Ask the instructor** first (Ask the instructor) |
| Slide deck whose exact look matters | Re-typeset as an `ltx-talk` deck, or as notes with the slide numbers kept (Steps B) |

An untagged PDF cannot be "fixed" by adding a title and language. It stays untagged, and Ally
scored such files at 6–7%.

## Done means

For a repaired PDF:
1. `check_pdf.py` PASS on the output file.
2. `fix_tags.py` reported "page content unchanged": nothing visible changed.
3. Every new description was read against the rendered page.

For a re-typeset PDF:
1. The build prints `ok: pdf/NAME.pdf` ([latex-to-tagged-pdf](latex-to-tagged-pdf.md), Done
   means 1–7).
2. `fidelity.py` shows no missing runs that are not explained, and no added runs that are not
   explained, for every page range. The explanations (running heads, margin notes, formula
   glyphs) are written in the register.
3. First and last prose lines of every original page are found (`page edges: N of N found`).
4. Equation, figure and table numbers match the original, one by one.
5. Every page of the new PDF was looked at next to the original pages it replaces.
6. An "About this document" note says it is a re-typeset copy, what was left out on purpose
   (running heads, page numbers, index terms), and the citation for third-party material.

For both: the original is kept until the instructor approves the replacement, and the Canvas
copy is replaced in place ([canvas-publishing](canvas-publishing.md)).

## Steps

### A. Repair a tagged PDF

1. **Baseline:** `python tools/pdf/check_pdf.py IN.pdf --json > IN.check.json`.
2. **Properties:** `python tools/pdf/fix_tags.py IN.pdf --lang en-US --title "Week 4: Trees"`.
   Read the dry-run lines, then add `-o OUT.pdf --go`.
3. **Browser-printed PDFs** (Chrome, Edge, Playwright). Add the options that apply:
   - `--formula-prefix "Mathematical expression: "`: math labelled that way in the HTML becomes
     Formula tags ([math](math.md));
   - `--single-h1`: a deck printed with an H1 per slide keeps the first H1, the rest become H2.
     Ally marked a deck down on heading sequence for this;
   - `--unwrap-figures`: an HTML `<figure>` prints as an empty Figure around the described
     image, which counts as a figure without a description.
4. **Missing or weak descriptions:**
   ```sh
   python tools/pdf/fix_tags.py IN.pdf --export-alts IN.alts.json
   pdftoppm -r 80 -png IN.pdf pages/p        # look at each page that has a figure
   ```
   Fill in `new_alt` for each Figure (see [images-and-alt-text](images-and-alt-text.md)), then
   `python tools/pdf/fix_tags.py IN.pdf --alts IN.alts.json -o OUT.pdf --go`.
5. **Problems fix_tags.py does not handle:** tables without header cells, reading order, wrong
   heading levels inside the tree, content outside the tags. Fix them in the source program and
   export again. If that is impossible, a one-off pypdf script can retag the elements. It must:
   - change only structure elements;
   - assert that every page's content stream is unchanged, as `fix_tags.py` does;
   - render every page before and after (`pdftoppm`) and compare the images pixel by pixel.
   In one course this turned a practice exam from 66% to 100% in Ally (answer tables retagged as
   lists, duplicate figure wrappers removed). Prefer re-export.
6. **Re-check:** `check_pdf.py OUT.pdf`, `structdump.py OUT.pdf --roles Figure,Formula`.

### B. Re-typeset faithfully

The goal is the same text, in the same order, with the same numbers. Only the structure and
the descriptions are new. Use LaTeX with `templates/latex/` (best for math). Use HTML or Word
if the instructor prefers them.

1. **Prepare the sources** in a work folder, outside the course folder:
   ```sh
   pdftoppm -r 120 -png ORIGINAL.pdf pages/p        # page images to read from
   pdftotext -layout ORIGINAL.pdf text/layout.txt   # keeps columns and code
   pdftotext ORIGINAL.pdf text/reading.txt          # reading order; pages split by form feeds
   ```
   The text layer is exact for ordinary words. Greek letters, math, and old dvips symbol fonts
   come out garbled or missing; read those from the page images (render a page at 220 dpi when
   a formula is small).
2. **Set up the document:** one main `.tex` (`\DocumentMetadata` line, `a11y-base`, a small
   style file with the document's own conventions) that `\input`s one fragment per page range.
   Add a `frag-test.tex` that builds a single fragment, so errors are found per fragment.
3. **Write a brief before any transcription.** One page, given to every agent or session:
   - exact transcription: every heading, sentence, equation, list, table, footnote and code line,
     in the original order and wording. No summarizing, correcting, modernizing or adding;
   - what is left out on purpose: running heads, page numbers, margin index terms, publisher
     footers. Join sentences across page breaks and rejoin hyphenated words;
   - conventions: heading commands per level; numbered equations with the original number as
     `\tag{3.1}`; figure and table macros that keep the original numbers; code in `verbatim`;
     names in `\texttt`;
   - figures: reuse the original vector figure (next step) or redraw it. Always add a
     description of what the picture shows, not the caption again;
   - tables re-typed as tables, first row as header (`\headerrow`), every number copied exactly;
   - uncertain readings: transcribe the best reading and add a comment on its own line,
     `%% CHECK: what and where (page N)`. `check_pdf.py` flags any that reach the PDF;
   - build the fragment, fix every `!` line, look at two rendered pages, then report: pages
     covered, counts of equations, figures, tables and code blocks, every CHECK note.
   - Write `.tex` files with the file-writing tool, never through shell heredocs (backslashes).
4. **Figures from the original:**
   - Crop a figure by setting the page's MediaBox/CropBox with pypdf. Find the ink box with
     TeX Live's Ghostscript: `rungs -q -dNOPAUSE -dBATCH -sDEVICE=bbox fig.pdf`. `pdfcrop` needs
     symlink rights on Windows and failed.
   - **A crop only hides the rest of the page.** All the page's text is still inside, and text
     extraction (and a screen reader) interleaves it with the document. Remove the text
     operators drawn in the body fonts, or rasterize the figure, then confirm with
     `pdftotext fig.pdf -` that only the figure's own labels remain.
   - `pdfimages` returns an image and its transparency mask separately. Composite them onto
     white, or the image comes out black.
5. **Transcribe in batches.** Give each agent 5–10 pages. Keep a row per fragment in the
   register (assigned, written, built, checked), so any session can resume. Parallel agents hit
   usage limits: eight at once ran out in about twenty minutes and left half-done fragments.
   Run a few at a time.
6. **Assemble and build:** normalize what the agents did differently (for example a
   `\paragraph` that would skip a heading level), then build with `build.ps1` / `build.sh`
   until it prints `ok`.
7. **Check fidelity** for every page range against the original:
   ```sh
   python tools/pdf/fidelity.py ORIGINAL.pdf pdf/NEW.pdf --pages 3-40 --new-pages 2- \
       --ignore '^\s*\d+\s*$' --ignore '^\d+ +[0-9.]+ [A-Z]' --phrases must-keep.txt
   ```
   - `--pages` / `--new-pages` select the matching ranges. Skip the new cover or "about" page.
   - `--ignore` drops running heads and page numbers. Write the patterns for this document.
   - `must-keep.txt`: one line per number, name or sentence that must survive exactly
     (table values, definitions).
   - Every **missing** run is either a deliberate omission or lost text: restore lost text.
     Formula glyph text always shows up as short runs; check those by eye.
   - Every **added** run is either your own note (the "About" page) or invented text: remove
     invented text.
   - `page edges` finds paragraphs lost at page breaks, the most common transcription loss.
8. **Check numbering:** list `\tag{...}`, figure and table numbers in order (`grep -o`) and
   compare them with the original's.
9. **Look at every page** of the new PDF next to the original
   (`pdftoppm -r 60 -png pdf/NEW.pdf new/p`). Check tables, equations, figure placement.
10. **Add the "About this document" note**, run `check_pdf.py`, review the descriptions with
    `structdump.py --roles Figure,Formula`, and record everything in the register.

### C. Replace the file without breaking links

Upload the new PDF under the same display name into the same Canvas folder, overwriting the
old one. Old links then resolve to the new file. Canvas may give the file a new id, so check
items that link by id: [canvas-publishing](canvas-publishing.md). Keep the original outside
Canvas until the instructor approves.

## Checks

| Command | Pass looks like |
| --- | --- |
| `python tools/pdf/check_pdf.py NEW.pdf` | `PASS` |
| `python tools/pdf/fix_tags.py ... --go` | `wrote OUT.pdf (N pages, page content unchanged)` |
| `python tools/pdf/fidelity.py ORIG.pdf NEW.pdf --pages A-B` | `PASS`, or `REVIEW` with every run explained in the register |
| `python tools/pdf/structdump.py NEW.pdf --text` | Headings, paragraphs and figures in reading order |

## Pitfalls

- **Untagged in, untagged out.** Title and language on an untagged PDF do not tag it.
- **"Tagged: yes" is not enough.** A Word export with one heading was flagged for missing
  headings. A browser-printed deck lost points for heading sequence and table headers.
- **Hidden text in cropped figures** (Steps B, step 4).
- **Agents add text.** Transcribers "clarify", restore what they think is missing, or reorder.
  `fidelity.py` lists added runs; read them all.
- **Agents drop text at page breaks.** The edge check catches it.
- **Margin terms leak into the prose** from the text layer. The brief must name them.
- **Ligatures and hyphens** (ﬁ, ﬂ, "sin-\ngle") break naive word comparisons. `fidelity.py`
  normalizes them.
- **The agent's file viewer may call a Chrome-printed PDF "password-protected".** pypdf opens it
  normally. Render pages with `pdftoppm` to look at them.
- **A reading layer over the original pages** (the pages kept as artifacts, plus invisible
  tagged text written by hand) kept one deck pixel-identical. It was never screen-reader tested
  or scored in Ally, it doubles the text to maintain, and no tool here builds it. Prefer
  re-typesetting.

## Ask the instructor

- Third-party material: an accessible edition from the publisher or the library, a link to an
  accessible web version, a re-typeset copy for the course (a copyright question for the
  instructor and the library), or a different reading. The agent does not decide.
- Whether a re-typeset may differ in look (fonts, page breaks, figure placement).
- What may be left out (running heads, index terms) and whether margin terms should return as an
  index.
- Whether to replace the posted file or post the new one beside it, and when.
- Approval of descriptions for figures in quizzes and exams.

## What not to claim

- Not that the re-typeset is identical to the original. Say which checks compared it (word
  comparison, edge check, numbering, page-by-page look) and what was left out on purpose.
- Not PDF/UA conformance or an Ally score without a validator report or an Ally reading.
- Not that a repaired PDF is fully accessible: `fix_tags.py` changes descriptions and
  properties, not reading order or table structure.
