# What the checks cannot tell you

Every checker in this repository, and Ally, tests for the **presence** of structure: a tag, a
title, alt text, a header cell, a caption track. None of them knows whether that structure is
right for a student who relies on it.

## Checks no tool here does

| Question | How to answer it | Who |
| --- | --- | --- |
| Does the alt text say what the figure shows, at the right length, without giving away an answer? | Read every description next to its figure | Agent drafts; instructor approves for assessments |
| Is the reading order the order a reader needs? | Screen reader, or a tag-tree dump (`tools/pdf/structdump.py`) read page by page | Agent, spot checks |
| Does the math read sensibly aloud? | Listen to a sample with a screen reader | Instructor or a tester |
| Are captions accurate (terms, names, numbers)? | Listen while reading the captions | Agent flags; a person confirms |
| Is the PDF conformant to PDF/UA? | A validator: [PAC](https://pac.pdf-accessibility.org/) (free, Windows) or [veraPDF](https://verapdf.org/) (open source) | Anyone; record the report |
| Does a deck or widget work with a keyboard alone? | Try it: Tab, Shift+Tab, Enter, Space, arrows, Escape | Agent (`tools/html/keyboard.cjs`) plus a person |
| Does contrast pass inside images and charts? | Measure the actual colours (`tools/contrast/`), not just Ally's flag | Agent |
| Is the material understandable without colour? | Look at it in greyscale | Agent |

Screen readers for testing: **NVDA** (free, Windows), **Narrator** (built into Windows),
**VoiceOver** (built into macOS and iOS). Acrobat Pro's Full Check and its Reading Order tool
are also useful where available.

## How automated results mislead

- **axe reports 0 violations while content is broken.** Diagram labels pointed at element ids
  that did not exist, and pages overflowed at 320 px, in notes that axe passed. axe also leaves
  many contrast cases as "needs review"; those are unknown, not passes.
- **A tagged PDF can be badly tagged.** A Chrome-printed PDF was "tagged" yet lost points for
  heading sequence and table headers.
- **A PDF/UA flag is a declaration, not a result.** LaTeX's `pdfstandard=ua-1` asks the engine
  to aim for PDF/UA. It does not prove the file conforms.
- **TeX source as formula alt text passes every presence check** and reads poorly aloud.
  Automatic math speech (MathJax with speech-rule-engine) also misreads course notation. `|w|`
  became "absolute value", set-builder `|` became "divides", and `S^*` became "S raised to the
  asterisk power".
- **Visual review of an exported PDF says nothing about its tags.**
- **Ally's contrast flags are noisy** in both directions ([ally.md](ally.md)).

## Wording for reports and READMEs

Say what was checked, with what tool, on which files, on what date. For example:

> The 12 PDFs are tagged, titled, in English, with headings, alt text on every figure and
> formula, and header cells on every table, according to `tools/pdf/check_pdf.py` (run
> 2026-12-01 on the uploaded files). They have not been checked with a PDF/UA validator or a
> screen reader. Ally scores: not yet read.

Never write:

- "100% in Ally" unless someone read it in Ally (give the date);
- "PDF/UA compliant" or "WCAG conformant" from local checks;
- "fully accessible";
- "re-implements Ally's checks". The local checkers cover part of Ally's checklist and none of
  its scoring.

Claims like these crept into READMEs and tool docstrings during real work and had to be removed.
