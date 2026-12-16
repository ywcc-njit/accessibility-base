# How Ally scores, as observed

Anthology Ally runs inside Canvas and scores every file and page of a course. It publishes its
checklist but no scoring formula. Everything below comes from real course remediation in Fall
2026. Treat the numbers as examples, not as rules Ally guarantees.

## What Ally checks

**PDFs** (Ally's checklist; severity as Ally gives it):

| Ally issue | Severity | Usual fix |
| --- | --- | --- |
| Malformed, encrypted or scanned (no real text) | Severe | Rebuild from source, or re-typeset; OCR only as a last resort |
| Untagged | Major | Build tagged (`\DocumentMetadata{... tagging=on}`, Word "Save as PDF" with tags, Chrome `tagged: true`) |
| No headings (documents of 3+ pages) | Major | Real heading tags (H1, H2, …), not bold text |
| Heading structure does not start at 1 | Major | First heading is H1 |
| Skipped heading levels | Minor | No H3 directly under H1 |
| More than six heading levels | Minor | Stay within three or four |
| Images without alternative descriptions | Major | `/Alt` on every Figure; **every Formula counts as an image** |
| Tables without headers | Major | First row (and column if it labels rows) tagged TH |
| No language, or the wrong one | Minor | `/Lang en-US` |
| No title | Minor | `/Title` set and DisplayDocTitle on |
| Contrast issues | Major | See [color-and-contrast](../playbooks/color-and-contrast.md) |

**Images** (uploaded as files): description present, decorative flag, contrast of the image,
text in the image (OCR).

**Pages, assignments, discussions, quizzes (HTML):** image alt, headings starting at the right
level, text colour contrast.

**Word files:** alt text, headings, table headers, title, language, contrast. "Library
reference" shows 0 on every PDF and Word file and did not stop files from scoring 100%.

## What the scores looked like

| Material | Ally score |
| --- | --- |
| Untagged PDF (textbook excerpt, beamer slide deck) | 6–7% |
| Tagged notes whose formulas had no `/Alt` | 53–57% |
| The same notes with each formula's TeX source as `/Alt` | no longer flagged for formulas |
| Word syllabus with a logo lacking alt text | 53% → 100% after adding it |
| Practice exam PDF with images and tables lacking alt and headers | 66% → 100% after retagging |
| Chrome-printed tagged slide PDF | 88% → 100% after fixing heading sequence, table headers and contrast |
| Diagram images in quizzes, alt text only in the quiz HTML | 25% → 100% after a file-level description in Ally |
| A whole course | 96% → 100% after the rounds above |

Uploaded files carry the same weight as pages. In the course above, rich content scored 99% and
files 94%: almost all the lost points were in files.

## Behaviour to know before relying on Ally

- **Formulas are images to Ally.** Every Formula structure element without `/Alt` is reported as
  an image without a description. TeX source as `/Alt` satisfies Ally. It is a poor reading for
  a screen-reader user: see [math](../playbooks/math.md).
- **Alt text in quiz or page HTML is not credited to the image file.** An uploaded image needs its
  own description, entered in Ally's feedback panel for that file.
- **A tagged PDF is not automatically a passing PDF.** Chrome's `tagged: true` output still lost
  points for heading sequence and table headers until the structure tree was fixed.
- **Contrast results are noisy.** Ally flagged a label measured at 4.53:1, which passes 4.5:1. It
  also flagged title slides that measured 5.3:1 or better. Treat an Ally contrast flag as a
  prompt to measure the actual colours (`tools/contrast/`). Change colours only where the
  measurement fails, or where the instructor decides a safer margin is worth it.
- **The course overview lags.** Items can stay flagged in the overview while their own feedback
  shows 100%. Re-saving the item in the Canvas editor refreshed it.
- **Ally needs an interactive sign-in.** An agent working from the API cannot read Ally scores.
  Ask the instructor to open the Ally course report and read the numbers, or to share a
  screenshot, before and after.
- **The Canvas accessibility checker is a different tool.** It checks rich content (pages,
  assignments, discussions, syllabus), not files. Run both.
- **Presence, not quality.** Ally checks that a title, alt text or heading exists. A PDF titled
  `all.dvi` passes the title test, and alt text reading "image" passes the alt test. The
  playbooks set a higher bar.

## Recording Ally results

Write down the date, the item, the score before and after, and who read it. Write "not checked
in Ally" when that is the case. Never estimate an Ally percentage from local checks; no local
tool predicts it.
