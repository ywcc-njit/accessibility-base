---
name: syllabus
description: Bring a course syllabus to NJIT's standard - WCAG 2.1 AA, Word's Check Accessibility, and the 25-item syllabus checklist - as a Word document, keeping the instructor's wording.
applies_to: a syllabus in Word (.docx), or a PDF-only syllabus to be rebuilt in Word
tools: templates/word/NJIT_Accessible_Syllabus_Template.docx, tools/word/check_docx.py, tools/word/export_pdf.ps1, tools/pdf/fidelity.py, tools/canvas/replace_file.py
---
# Syllabus

## When to use

The instructor wants their syllabus to meet NJIT's syllabus requirements, or a reviewer flagged
it. This playbook adds NJIT's content checklist and template to
[word-documents.md](word-documents.md), which covers the Word mechanics. Read both.

**NJIT's standard for syllabi** (from Spring 2027):

- the syllabus meets **WCAG 2.1 Level AA** ([knowledge/standard.md](../knowledge/standard.md));
- it passes **Microsoft Word's Check Accessibility**. Treat Word's warnings (merged cells,
  floating objects, contrast) as failures: run `check_docx.py --strict`;
- it contains every item of NJIT's **25-item syllabus checklist** (below);
- the deliverable is a **Word document (.docx)**. Word's test cannot be applied to a PDF, so a
  PDF can never be shown compliant: a PDF-only syllabus is rebuilt in Word. A tagged PDF exported
  from the finished .docx is a convenience copy, not the syllabus of record.

NJIT publishes the checklist and the template through the "NJIT Syllabi Requirements, Template,
and Accessibility" article in its IST knowledge base; the Center for Excellence and Innovation in
Education (CEIE) helps with syllabi. A copy of the template is in
[templates/word/](../templates/word/README.md). Get the checklist from the instructor or that
article: its appendix holds the required integrity statement, which must be copied from there.

## The 25 checklist items, in short

| # | The syllabus gives | May be "not applicable" when |
| --- | --- | --- |
| 1 | Subject, course number and title | |
| 2 | Section number (a list of sections that includes this one counts) | |
| 3 | Meeting days, times, and place or online link | the course has no set meetings |
| 4 | Term and year | |
| 5 | Credits | |
| 6 | Modality (in person, online, hybrid, …) | |
| 7 | Course description matching the official catalog word for word | |
| 8 | Prerequisites | the course has none (say "None") |
| 9 | Co-requisites | the course has none (say "None") |
| 10 | Instructor's name | |
| 11 | Instructor's NJIT email **and** office phone (other contacts optional) | |
| 12 | Office location | no office (fully online) |
| 13 | Office-hour days and times | |
| 14 | Course-level learning outcomes (measurable) | |
| 15 | Required and optional materials: title, author, edition, publisher, ISBN | no materials at all |
| 16 | Every graded component, described, tied to outcomes, with its weight | |
| 17 | Grading scale | |
| 18 | Exam dates and times ("set by the Registrar" counts for a final) | no exams |
| 19 | Make-up exam policy | no exams |
| 20 | Schedule, meeting by meeting (a weekly outline if the course runs by week) | |
| 21 | NJIT's academic integrity statement, verbatim from the checklist's appendix | |
| 22 | The instructor's statement on student use of AI | |
| 23 | Other university, course and instructor policies | |
| 24 | Available to students in Canvas by the first day of classes | checked in Canvas, not in the file |
| 25 | Meets accessibility requirements (this whole playbook) | |

An item counts as present only if the syllabus states it; "TBD" or half of it ("email" without
"office phone") is missing. Items most often missing in practice: office phone, full book details
with ISBN, exam dates and times, and the verbatim integrity statement.

## Done means

1. A `.docx`. `python tools/word/check_docx.py SYLLABUS.docx --strict --quotes evidence.txt`
   reports no FAIL, and every WARN is fixed or recorded as a false alarm after looking at the page.
2. No `[Fill in`, `[added:`, `Please check:` or "Remove Before Posting" text and no yellow
   highlighting is left (the same command fails on them).
3. Word's Review > Check Accessibility: "no issues", run in Word by the instructor (or an agent
   with desktop access); date recorded.
4. `evidence.txt` has one line per present item, `N: quote`, with up to 25 consecutive words
   copied from the syllabus, and `--quotes` finds every one. Items 3, 8, 9, 12, 15, 18, 19, 24
   are marked not applicable only with a reason. Item 21 matches the appendix word for word.
5. The instructor's wording is intact: `tools/pdf/fidelity.py` between the original and the new
   version shows no lost text; every addition was confirmed by the instructor.
6. The exported PDF (if posted) prints the list numbers correctly.
7. The syllabus is in Canvas by the first day (item 24), checked in Student View.

## Steps

1. **Collect.** The instructor's syllabus (.docx if one exists), the template from
   `templates/word/`, the checklist. Confirm it is the syllabus of this course and term.
2. **Measure.** `python tools/word/check_docx.py SYLLABUS.docx --strict --json > reports/syllabus.before.json`.
   Then read the syllabus against the 25 items and write `evidence.txt` (quotes) and a list of
   missing items. A PDF-only syllabus counts as failing Word's test whatever it contains.
3. **Choose the route with the instructor:**
   - **Own layout:** their document, made accessible, with missing items added. Least change for them.
   - **NJIT template:** their content moved into the template's sections. Most uniform; every item
     has a place. Fix the template's own defects (list in
     [templates/word/README.md](../templates/word/README.md)): Grading Scale, Final Exam Schedule
     and Make-Up Exam Policy become Heading 2; restart the materials list numbering; base List
     Paragraph on Normal; set table text to the body font; delete the notes.
   Both can be prepared, and the instructor picks.
4. **Write the new version** under a new file name, following
   [word-documents.md](word-documents.md) for structure. Content rules:
   - Keep the instructor's wording exactly. Do not reword, shorten, correct or reorder. Formatting
     may change where accessibility needs it.
   - Never invent a fact. Where only the instructor knows (office phone, office hours, exam dates,
     AI policy), insert a highlighted `[Fill in: office phone]`.
   - Highlight every fact added from elsewhere (catalog description, prerequisites, ISBN, publisher)
     and follow it with `[added: please confirm]`. Standard university text copied from the
     template or checklist gets one highlighted `[added: standard university text]` at its heading.
   - Where the syllabus contradicts itself or the checklist (weights not summing to 100, an exam
     date outside the term), leave it and add a highlighted `Please check: …` beside it.
   - Copy the integrity statement from the checklist's appendix, not from memory and not from the
     template (their wording differs slightly).
   - Catalog lookups carry no personal details. If the catalog site refuses the connection, an
     archived copy may be used, marked "please confirm".
5. **Check the draft.** `python tools/word/check_docx.py NEW.docx --strict --allow-markers`
   (markers become INFO). Export and look at every page:
   `powershell -NoProfile -ExecutionPolicy Bypass -File tools/word/export_pdf.ps1 NEW.docx -Json`.
   Check printed list numbers, table text size, that the title is a heading, and the language.
6. **Compare wording.** Export the original too (or use its PDF), then
   `python tools/pdf/fidelity.py original.pdf NEW.pdf`. Lost text: restore it. Added text: must be
   marked.
7. **Hand over** to the instructor: the new file, and a short list of every `[Fill in]`,
   `[added]` and `Please check` with what is needed. They fill in, confirm, and delete the marks
   and highlighting.
8. **Final check** on their returned file, without `--allow-markers`:
   `python tools/word/check_docx.py SYLLABUS.docx --strict --quotes evidence.txt` (update the
   quotes for the filled-in items). Ask them to run Word's Check Accessibility and report the result.
9. **Publish** the .docx in Canvas by the first day, replacing an older copy in place
   ([canvas-publishing.md](canvas-publishing.md)); a PDF copy only if they want one. Check it in
   Student View. Record everything in the register, including the Word checker result and date.

## Checks

- `check_docx.py --strict`: structure and Word's rules, plus leftover marks. The checker is a
  superset of Word's on its rules; Word's own run is still required by the standard.
- `--quotes evidence.txt`: every quoted piece of evidence is really in the file. A claim that an
  item is present without a quote that passes this does not count.
- `fidelity.py`: wording kept. `export_pdf.ps1` plus a look at the pages: list numbering, layout.

## Pitfalls

- **Word's checker found 2 of 11 planted problems** (alt text, contrast). Header rows, merged
  cells, a skipped heading level, "click here", an untitled content control, a floating picture
  and blank-paragraph spacing passed it. Run both checkers.
- **Typed bullets and numbers**, **blank paragraphs for spacing**, **merged table cells**,
  **"click here" links** and **mail-tracking links** (copied from announcements) are the usual
  findings in syllabi.
- **Default-font fallback:** list items added in the template came out in Times New Roman 10 pt
  because List Paragraph is not based on Normal. A run called it cosmetic and moved on; the
  checker now warns (`font-fallback`).
- **Leftover conversion notes print.** The yellow marks show on paper and in the PDF until removed.
- **Looked-up facts added without highlighting** happened once; every addition must be marked.
- **List numbering:** lists sharing one numbering definition printed "1." where "4." was meant,
  and the template's materials lists continue the outcomes numbering. Check the printed numbers.
- **Problems only a page review found:** the title not a heading, very small table text, the wrong
  document language.
- **A syllabus that says it is compliant proves nothing.** Credit only items with verified quotes.
- **Word automation hangs** (hidden Word stuck in export, long COM loops). Use `export_pdf.ps1`.
- **python-docx's blank document opens in Compatibility Mode**; start from the template or the
  instructor's file.

## Ask the instructor

- Every `[Fill in]`, every `[added: please confirm]`, every `Please check`.
- The route: own layout, NJIT template, or both to choose from.
- Their AI-use statement and their course policies: these are theirs to write.
- Any wording change at all, including typos and outdated dates.
- Grading and exam rules stated in the template's notes: show them; do not change the grading
  scheme to fit.
- Whether to post a PDF copy next to the Word file.

## What not to claim

- "Compliant" for a PDF, or for a .docx without all of: the 25 items with verified quotes,
  `check_docx.py --strict` clean, and Word's own checker run.
- That the course description matches the catalog unless it was compared with the current catalog.
- WCAG conformance from the checks alone: [knowledge/limits.md](../knowledge/limits.md).
