# templates/word

| File | What it is |
| --- | --- |
| `NJIT_Accessible_Syllabus_Template.docx` | NJIT's accessible syllabus template, unchanged (sha256 `0a01da72…08005c`, last modified by NJIT 2026-11-10). One section per item of NJIT's 25-item syllabus checklist, real heading styles, real lists, tables with header rows, a logo with alt text, title and language set. |

How to use it for a syllabus: [playbooks/syllabus.md](../../playbooks/syllabus.md). Where NJIT
publishes the template and the checklist: the checklist points to the "NJIT Syllabi Requirements,
Template, and Accessibility" article in NJIT's IST knowledge base (ServiceNow), with a training
video; the Center for Excellence and Innovation in Education ([CEIE](https://www.njit.edu/ceie/))
offers help with syllabi. Use the copy from there if it is newer than this one, and run the
checker on it before relying on the notes below.

## What to change

- Every bracketed placeholder (`[Course Title]`, `[replace this text]`, `[##]`, …): 61 of them.
- Every amber "Remove Before Posting" note: 12 in the body, plus the closing one.
- File > Info > Properties > Title: it says "NJIT Syllabus Template"; set it to the course, for
  example "ABC 123-001 Sample Course, Spring 2027 Syllabus" (made up).

## What must stay

- The heading styles (Title, Heading 1–3), the real bulleted and numbered lists, the table header
  rows ("Repeat as header row"), the logo's alt text, the document language (en-US).
- The required university text, word for word. The academic integrity statement must match the
  checklist's appendix; the template's wording differs slightly from it, so compare the two and
  use the appendix text.

## What the checker says about the template as distributed

`python tools/word/check_docx.py templates/word/NJIT_Accessible_Syllabus_Template.docx --strict`
fails it, and that is expected: it is a form to fill in. With `--allow-markers` (draft mode) two
findings remain, and both are defects of the template itself:

| Finding | Fix when filling it in |
| --- | --- |
| `headings` FAIL: "Grading Scale:" and "Final Exam Schedule:" (also "Make-Up Exam Policy:") are Heading 3 directly under Heading 1 | Make them Heading 2 |
| `table-merged` WARN: a one-row layout table in the page header | Word exports page headers as artifacts, so it is not read aloud. Leave it, or replace it with tab stops; write down which |

Other known defects that the checker cannot see in the blank template:

- The course-materials lists continue the numbering of the learning-outcomes list, so they can
  print as "4." and "5.". Restart numbering (right-click the first item > Restart at 1) and check
  the printed numbers in the exported PDF.
- The List Paragraph style is not based on Normal and sets no font: new list items typed without
  direct formatting come out in Times New Roman 10 pt. `check_docx.py` reports this as
  `font-fallback`. Fix the style (Modify > Based on: Normal) or apply the body font.
- The Table Grid style carries Minion Pro in grey (#222222). The contrast passes; the font may be
  missing on students' machines and get substituted. Set table text to the body font.
- The opening note mentions "blue blocks" of required text that are not in the file. Ignore it.

A filled-in syllabus made from this template must pass
`python tools/word/check_docx.py SYLLABUS.docx --strict` with no FAIL and no unexplained WARN.
