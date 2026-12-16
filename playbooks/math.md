---
name: math
description: Make formulas readable in PDFs (Formula tags with descriptions) and in HTML (MathML), and decide when TeX source is an acceptable description.
applies_to: any material with mathematics - LaTeX PDFs, PDFs printed from HTML, HTML notes and slides
tools: templates/latex/a11y-base.sty, tools/pdf/check_pdf.py, tools/pdf/structdump.py, tools/pdf/fix_tags.py
---
# Math

## When to use

The material has formulas: notes, slides, problem sets, exams. Use this playbook to decide how
formulas are described, and with the format's own playbook to build:
[latex-to-tagged-pdf](latex-to-tagged-pdf.md) for LaTeX PDFs,
[html-notes-and-slides](html-notes-and-slides.md) for web pages and PDFs printed from them,
[pdf-without-source](pdf-without-source.md) when only a PDF exists.

### What the reader and Ally need

- **In a tagged PDF**, each formula is a `Formula` structure element. A screen reader reads its
  `/Alt` text, or its `/ActualText`. Without either, it reads the glyphs, if any are tagged.
  Glyph text such as "x? = 1 n n?? i=1" is useless.
- **Ally counts every Formula as an image.** A Formula without `/Alt` is reported as "an image
  without a description". Tagged notes whose formulas had no description scored 53–57% in Ally.
- **Any non-empty `/Alt` satisfies Ally**, including the TeX source. Ally checks presence, not
  meaning.
- **In HTML**, MathML is read by screen readers and can be navigated; see the HTML playbook.

### The three kinds of description

| Kind | Example for `\bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i` | Cost | Reads aloud |
| --- | --- | --- | --- |
| TeX source (a11y-base default) | `\bar {x} = \frac {1}{n}\sum _{i=1}^{n} x_i` | none | poorly: "backslash bar brace x..." |
| Spoken notation | "x bar equals 1 over n times the sum from i equals 1 to n of x sub i" | one per distinct formula | well, if checked |
| Meaning | "the mean of the x i" | one per formula, needs the context | well, but hides the notation |

Use **spoken notation** when students must follow the notation. Use **meaning** only where the
notation does not matter, and never in an exam question about the notation itself.

## Done means

1. `check_pdf.py` shows `formula-alt` pass: every Formula has `/Alt` or `/ActualText`.
2. The instructor's decision is recorded in the register: TeX source, or words, and for which
   documents or formulas.
3. Where words were chosen, `structdump.py --roles Formula` lists no TeX commands for those
   formulas. `check_pdf.py`'s `formula-speech` line gives the count of descriptions with TeX
   commands left.
4. A sample of at least 20 descriptions (or all, if fewer) was read against the rendered
   formulas, and every one matched what is printed.
5. Descriptions in quizzes and exams describe the expression as written and give no answer away.
6. No formula is an image without a description, in PDF or HTML.

## Steps

1. **Find the math.** In LaTeX, count displays and inline math:
   `grep -cE '\$|\\\[|\\begin\{(equation|align)' *.tex`. In a PDF, run
   `python tools/pdf/check_pdf.py FILE.pdf` and read the `formula-alt` and `formula-speech` lines,
   or `python tools/pdf/structdump.py FILE.pdf --roles Formula` for the list.
2. **Make sure every formula has a description.** For LaTeX, build with
   `templates/latex/a11y-base.sty`: every formula gets its bare TeX source as `/Alt`. This is the
   minimum. Ally no longer counts the formulas as undescribed images.
3. **Decide with the instructor** (see Ask the instructor). Use this table:

   | Situation | TeX source acceptable? |
   | --- | --- |
   | Single symbols, numbers, short expressions that read the same (`n`, `2.8`, `a + b = c`) | Yes |
   | Upper-level course whose students read and write LaTeX, and the instructor accepts it | Yes, recorded as the instructor's decision |
   | `\frac`, `\sum`, `\int`, `\sqrt`, `\bar`, matrices, `cases`, `align` blocks | Prefer words |
   | Custom macros (`\enc{M}`, `\Sig`): the description shows the macro name, not its meaning | No: words, or expand the macro |
   | Definitions, numbered key equations, anything a student must work with | Words |
   | Quiz and exam questions | Words, describing the expression literally |

4. **Write descriptions in the source when the document is still edited.** Wrap the formula:
   ```latex
   \mathalt{x bar equals 1 over n times the sum from i equals 1 to n of x sub i}{%
   \[ \bar{x} = \frac{1}{n}\sum_{i=1}^{n} x_i \]}
   ```
   It works for inline math, displays and `align` blocks. An `align` is one Formula, so one
   description covers all its lines. The description lives with the formula and survives every
   rebuild.
5. **Or describe in bulk after the build** (many formulas, or a PDF you will not rebuild often):
   ```sh
   python tools/pdf/fix_tags.py notes.pdf --export-alts notes.alts.json
   ```
   Each distinct formula appears once, with its count and pages. Fill in `new_alt` for each, then:
   ```sh
   python tools/pdf/fix_tags.py notes.pdf --alts notes.alts.json -o notes-described.pdf --go
   ```
   The file is keyed by the formula's current text (its TeX source). After a rebuild, apply the
   same file again. Formulas that changed are reported as "not found" and need new entries.
   Keep the JSON beside the source.
6. **Write good spoken descriptions.**
   - Read in the order a person reads aloud: "the fraction with numerator a plus b and
     denominator 2", or "a plus b, over 2" for short ones.
   - Name what is written: "x sub i", "x bar", "e to the minus t", "the square root of n".
   - Mark grouping: "the quantity a plus b, squared".
   - Spell out the course's notation the way the instructor says it in class: "the length of
     string w", not "the absolute value of w".
   - Plain text only: no `$`, `\`, `^` or `_`.
   - Describe what is printed. Never complete a derivation or state a result the text does not.
7. **Use automatic speech only as a draft.** MathJax with speech-rule-engine (ClearSpeak)
   drafts spoken text from TeX. In one course it misread the notation:
   - `|w|` became "absolute value" (it was the length of a string);
   - set-builder `|` became "divides";
   - `S^*` became "S raised to the asterisk power";
   - `\equiv_k` became "is identical to sub k";
   - one formula did not convert at all.
   120 of 373 distinct formulas needed hand-written text. Review every drafted line.
8. **Math in PDFs printed from HTML** (Chrome, Edge, Playwright `page.pdf({tagged: true})`):
   - The browser has no Formula tag. Mark each formula in the page as
     `<span role="img" aria-label="Mathematical expression: x squared plus 1">` (or put that
     label on the `<math>` wrapper). The PDF then has a Figure with that description.
   - Turn those Figures into Formulas:
     ```sh
     python tools/pdf/fix_tags.py deck.pdf --formula-prefix "Mathematical expression: " -o deck-fixed.pdf --go
     ```
     The prefix is removed. The rest becomes the Formula's `/Alt` and `/ActualText`. The tool
     fails if no formula carried the prefix, which catches a page printed without its labels.
9. **Math in HTML:** MathML with an `alttext` or `aria-label`, or the HTML playbook's own method.
   Never an image of a formula without alt text: [html-notes-and-slides](html-notes-and-slides.md).
10. **Check and record.** Re-run `check_pdf.py`. Read the sample (Done means 4). Record the
    decision and the counts in the register.

## Checks

| Command | What to look for |
| --- | --- |
| `python tools/pdf/check_pdf.py FILE.pdf` | `formula-alt` pass. `formula-speech`: "N of M formula descriptions contain TeX commands". A `warn` there means LaTeX's "LaTeX formula starts ... ends" wrapper is still present |
| `python tools/pdf/structdump.py FILE.pdf --roles Formula --text` | Each description next to the formula's glyph text: compare with the page |
| `fix_tags.py ... --alts` output | `descriptions set: {'Formula': N}`, and no "not found" lines unless a formula really changed |
| A screen reader on a few pages (for example NVDA with Acrobat Reader) | Listen to five or so formulas. Record who listened, with which reader, and when |

## Pitfalls

- **LaTeX's default description is wrapped:** "LaTeX formula starts \begin{math} x^2 \end{math}
  LaTeX formula ends". a11y-base removes the wrapper. `check_pdf.py` warns if it is still there.
- **Undescribed formulas are invisible failures in TeX alone.** Without `math/alt/use=true`
  (a11y-base sets it; `pdfstandard=ua-1` also forces it), formulas have no `/Alt`. Ally scored
  such notes at 53–57%.
- **TeX source keeps everything in the source:** `\label{eq:one}`, `\\` line breaks, `&`
  alignment marks, `\qedhere`, custom macro names. A screen reader reads them all.
- **An `align` is one Formula.** Its description must cover every line. Equation numbers are
  tagged separately (as labels).
- **Answer blanks inside math are read as part of the formula.** Put write-in lines outside
  `$...$` in worksheets and exams.
- **PDF 2.0 MathML structure elements** (`pdfversion=2.0`, `math/setup=mathml-SE`) produce `math`,
  `mi`, `mo` tags that Ally-style readers cannot map, and no `/Alt`. Stay on PDF 1.7.
- **Automatic speech is confident and wrong** on course notation (Step 7).
- **Descriptions that reveal answers.** A description of a plot or a formula in a question must
  not simplify, evaluate or interpret it.
- **pdfTeX cannot embed MathML.** MathML in a PDF needs LuaLaTeX and PDF 2.0, and Ally-style
  readers do not use it. For MathML, publish HTML.

## Ask the instructor

- TeX source or words, and for which documents. Words cost time, so pick the documents students
  rely on most: notes and exams first.
- How each piece of notation is said in class: "x bar", "the length of w", "S star".
- Whether descriptions may interpret ("the mean of x") or must read the notation literally.
- Approval of every description in a quiz or exam.

## What not to claim

- Not "math is accessible" when the descriptions are TeX source. Say "every formula has its TeX
  source as alternative text; this satisfies Ally's check and reads poorly aloud".
- Not that descriptions are correct, unless a person compared them with the formulas. Say how
  many were sampled.
- Not that a screen reader reads the math well, unless someone listened. Say who, with which
  reader, on what date.
