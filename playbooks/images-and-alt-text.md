---
name: images-and-alt-text
description: Write and place text alternatives for course figures - informative, decorative, complex, text in images, equations, and figures in assessments - in every format.
applies_to: figures, charts, plots, diagrams, photos, screenshots, icons, logos, equation images in LaTeX, HTML, notebooks, Word, PowerPoint, PDF and Canvas
tools: tools/word/check_docx.py, tools/canvas/check_pages.py, tools/pdf/check_pdf.py, tools/pdf/structdump.py, tools/pdf/fix_tags.py, tools/html/audit.cjs
---
# Images and alt text

## When to use

Any time a material contains an image, or a checker reports missing, placeholder or file-name
alt text. WCAG 1.1.1: every non-text element that carries information has a text alternative
that serves the same purpose; purely decorative ones are marked so assistive technology skips them.

## Done means

1. Every image is classified (table below) and has the matching alternative: alt text, a
   decorative mark, a long description in the text, or its text repeated as real text.
2. The format's checker reports no missing, empty-but-informative, file-name or placeholder alt:
   `check_docx.py`, `check_pages.py`, `check_pdf.py`, `tools/html/audit.cjs`, or the notebook
   tool ([jupyter-notebooks.md](jupyter-notebooks.md)).
3. Someone read every alt text next to its image. Checkers cannot tell a wrong description from
   a right one.
4. Alt text for figures in quizzes and exams was approved by the instructor.
5. Descriptions live in the source (a data file or the source markup), so a rebuild keeps them.
6. Images uploaded to Canvas as files also have a description in Ally's feedback panel when they
   are used in quizzes or pages (alt text in the page HTML is not credited to the file).

## Decide what each image is

| The image is | Give it | Example |
| --- | --- | --- |
| Informative (a chart, diagram, photo that teaches) | Alt text: what it shows that matters here, 1–2 sentences | "Scatter plot of exam score against hours studied; scores rise with hours, from about 50 to 90." |
| Complex (a dense chart, a flowchart, a data figure) | Short alt text + a long description or data table in the text next to it | Alt: "Flowchart of the admission process; described below." Then a list of the steps. |
| Text in the image (a screenshot of code, a scanned table, a slide picture) | The text itself, as real text nearby or in the alt | Paste the code as a code block; rebuild the table as a table. |
| An equation as an image | Its TeX source or a spoken form as alt; better, real math ([math.md](math.md)) | `alt="\frac{a}{b}"` or "a over b" |
| A link or button that is only an image | Alt text naming the destination or action | "Course calendar" |
| Decorative (borders, icons next to text that says the same, stock art) | Marked decorative, no alt text | `alt="" role="presentation"`; Word "Mark as decorative" |
| A logo | Its name, once; decorative if repeated on every page next to the name | "New Jersey Institute of Technology" |
| In a quiz or exam | What a sighted student sees, no more: no interpretation that gives away the answer | below |

## Writing alt text

- Say what the image shows **for its purpose here**, not everything in it. Read the surrounding
  text first; do not repeat the caption.
- Start with the content, not "Image of" or "Picture of". Name the kind of graphic when it helps
  ("Bar chart of …").
- Charts: the axes, the variables, the trend or comparison that matters, key values. Diagrams:
  the parts and how they connect. Photos: the subject and what matters about it.
- Keep it short (about 150 characters for a simple image). Longer content goes into the text, a
  `<details>` block, a figure description paragraph, or a data table, and the alt points to it.
- Include any words in the image that matter (labels, titles, values).
- No line breaks, no file names, no "TODO", no placeholder text.

### Figures in assessments

Describe the figure so a student who cannot see it has the same information as one who can, and
no more.

- Describe what is drawn, not what it means or implies. A question asking where the maximum is
  gets "Graph of a smooth curve for x from 0 to 5; the plotted points are (0, 1), (1, 3), (2, 4),
  (3, 3.5), (4, 2), (5, 1)", not "a curve with its maximum at x = 2".
- Give values, labels and the state shown (which nodes are highlighted, which step of an
  algorithm), exactly as visible.
- For a figure revealed in stages, describe only the current stage.
- The instructor approves these descriptions before the assessment is published.

## Steps

1. **List the images and their current alt.** Use the format's checker or dump:
   `check_docx.py FILE.docx --json`, `check_pages.py --course ID --json`,
   `python tools/pdf/structdump.py FILE.pdf --roles Figure,Formula`, the HTML audit, or a grep of
   notebook Markdown for `![`.
2. **Classify** each image with the table above. Ask the instructor when the purpose is unclear.
3. **Write the descriptions** in a data file next to the source when there are many
   (`figure-descriptions.json`: id → alt, long description), and have the build insert them. Look
   at each image while writing; do not describe from the file name or caption.
4. **Put them where the format keeps alt text** (next section), rebuild, and run the checker.
5. **Read every description next to its image** on the rendered output (contact sheet of page
   images, or the HTML). Fix wrong ones.
6. **Canvas file images:** for images uploaded as files and used in quizzes or pages, add the
   description in Ally's feedback panel for that file (the instructor, signed in), as Ally scores
   the file separately.
7. **Record** counts and what was approved by the instructor.

## Where alt text lives, by format

| Format | Informative | Decorative | Details |
| --- | --- | --- | --- |
| LaTeX (tagged PDF) | `\includegraphics[alt={...}]{file}`; TikZ via the tagging `alt` key | `artifact` | [latex-to-tagged-pdf.md](latex-to-tagged-pdf.md) |
| HTML notes and slides | `<img alt="...">`; inline SVG `role="img"` with `<title>`/`<desc>`; `<figure>` + `<figcaption>` | `alt=""` (+ `role="presentation"`) | [html-notes-and-slides.md](html-notes-and-slides.md) |
| Jupyter notebooks | `![alt text](file.png)` in Markdown; plot outputs need a description cell | | [jupyter-notebooks.md](jupyter-notebooks.md) |
| Word | right-click > View Alt Text | "Mark as decorative" | [word-documents.md](word-documents.md) |
| PowerPoint | right-click > View Alt Text, the same as Word | "Mark as decorative" | Save as PDF with Options > "Document structure tags for accessibility"; check with `check_pdf.py` |
| PDF without source | `/Alt` on each Figure: `python tools/pdf/fix_tags.py IN.pdf --export-alts alts.json`, fill in `new_alt`, then `python tools/pdf/fix_tags.py IN.pdf --alts alts.json --go` | Artifact | [pdf-without-source.md](pdf-without-source.md) |
| Canvas page (editor) | Image options > Alt text | Image options > "Decorative image" | `check_pages.py`; [canvas-publishing.md](canvas-publishing.md) |
| Canvas math | the editor's equation tool makes an image with the TeX as alt | | [math.md](math.md) |
| Canvas file (Ally) | Ally > the file > description field | Ally "decorative" option | needs the instructor's sign-in |

## Checks

- `check_docx.py` `alt-text`: missing, file name, placeholder; `alt-text-review` for Word's
  automatic descriptions and alt kept in the Title field.
- `check_pages.py` `img-alt-missing`, `img-alt-filename`, `img-alt-placeholder` (FAIL),
  `img-alt-long` (WARN), `decorative` (INFO).
- `check_pdf.py`: Figures without `/Alt`, placeholder or file-name `/Alt`, Formulas without description.
- None of them can say whether a description is correct.

## Pitfalls

- **Placeholder alt text counts as alt text.** Jupyter's nbconvert writes "No description has been
  provided for this image" for every Markdown image; a site of 21 chapters reported 0 images
  without alt while 23 images had only that placeholder, and a reviewer found one. Grep for the
  placeholder, not only for missing `alt`.
- **Generic alt** ("Lecture illustration", "Chart for slide 7", one sentence reused for every
  slide image) passes checkers and tells the reader nothing.
- **One wrong description in 189 reviewed pages** (a contour map described as something else) was
  found only by looking. Automated checks cannot catch wrong alt text.
- **Alt text in quiz HTML is not credited to the image file** by Ally: 11 quiz diagram images scored
  25% until each got a file-level description.
- **Formulas count as images** for Ally: every Formula needs a description ([math.md](math.md)).
- **A table drawn inside a figure** is swallowed by the figure's alt text; keep tables as real
  tables beside the figure. A write-in blank inside a formula is read out as part of it.
- **Cropped figure PDFs keep the whole page's hidden text**, which screen readers read; strip it
  when reusing figures from a publisher's pages.
- **Word's automatic alt text** ("A picture containing text, Description automatically
  generated") is usually wrong or useless; rewrite it.
- **Pictures of text**: screenshots of code, tables or slides need the real text as well.

## Ask the instructor

- Approval of every description for quiz and exam figures.
- Whether an image is decorative or teaches something.
- What a complex figure is meant to show, when the text around it does not say.
- Replacing an image of text with real text when that changes the look.

## What not to claim

- "All images have alt text" as proof of quality: say the descriptions were read and by whom.
- That Ally will credit alt text written in a page to the uploaded image file.
