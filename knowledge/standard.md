# The standard

What "accessible" means for NJIT course materials, and which tools at NJIT measure it.

## The rule

- **The law.** In 2024 the U.S. Department of Justice issued a final rule under Title II of the
  ADA. It made **WCAG 2.1 Level AA** the technical standard for the web content and mobile apps
  of state and local government entities. Public universities are covered.
- **The date.** An interim final rule of April 20, 2026 moved the compliance dates back by one
  year:
  - **April 26, 2027** for entities serving 50,000 people or more, which covers a state
    university;
  - April 26, 2028 for smaller ones.
  The standard itself did not change. Check [ADA.gov](https://www.ada.gov/) and NJIT's own
  guidance before quoting a date: the rule is being revisited.
- **What it covers.** Everything used to teach a course that a student reaches online:
  - the syllabus, Canvas pages and announcements;
  - readings, notes and slides (PDF, Word, HTML, PowerPoint);
  - assignments, quizzes and exams;
  - notebooks, videos and recordings, and interactive tools.
  The rule has exceptions, for example for some archived and pre-existing documents. Do not rely
  on one without NJIT's confirmation.
- **Aim for WCAG 2.2 AA.** It is a superset of 2.1 AA, and the HTML tools here check 2.2 rules
  where axe-core supports them. Meeting 2.2 AA meets 2.1 AA.

Student accommodations, arranged through NJIT's Office of Accessibility Resources and Services
(OARS), are a separate matter: they adapt the course for one student. This repository is about
making the materials accessible to everyone from the start.

## What WCAG asks of course materials, in short

| Need | Typical failure | Playbook |
| --- | --- | --- |
| Text alternatives for images, charts, diagrams | No alt text, or "image1.png" | [images-and-alt-text](../playbooks/images-and-alt-text.md) |
| Structure a screen reader can navigate | Untagged PDF; fake headings (bold text) | [latex-to-tagged-pdf](../playbooks/latex-to-tagged-pdf.md), [word-documents](../playbooks/word-documents.md) |
| Readable math | Formulas as unlabelled images or untagged glyphs | [math](../playbooks/math.md) |
| Table headers | Data tables with no header row | every format's playbook |
| Language and title | PDF with no language and a title like `all.dvi` | [latex-to-tagged-pdf](../playbooks/latex-to-tagged-pdf.md) |
| Colour contrast; colour not the only cue | Light grey labels, red/green-only legends | [color-and-contrast](../playbooks/color-and-contrast.md) |
| Keyboard operation | Slide decks or widgets that need a mouse | [html-notes-and-slides](../playbooks/html-notes-and-slides.md) |
| Captions and transcripts | Recordings without captions | [video-captions](../playbooks/video-captions.md) |
| Real text, not pictures of text | Scanned PDFs | [pdf-without-source](../playbooks/pdf-without-source.md) |
| Reflow on small screens | Content that needs sideways scrolling at 320 px | [html-notes-and-slides](../playbooks/html-notes-and-slides.md) |

## The tools that measure it at NJIT

- **Ally** (Anthology Ally, inside Canvas). It scores every file and page in a course and gives
  guidance per item. It is the measure faculty see and the one NJIT reports. How it scores, and
  where it differs from the checks here: [ally.md](ally.md).
- **Canvas accessibility checker.** A separate tool, built into the Canvas editor and course
  settings. It checks pages, assignments, discussions and the syllabus, not files. It reports
  issues such as table header scope, image alt equal to the file name, list structure, and
  headings that do not start at h2.
- **Panopto** holds most course videos. It produces automatic captions, which need review.
- **Syllabi have their own standard.** From Spring 2027 every NJIT syllabus must meet WCAG
  2.1 AA **and** pass Microsoft Word's Check Accessibility, so it is delivered as a Word file. It
  must also cover the 25 items of NJIT's syllabus checklist. NJIT provides an accessible syllabus
  template. See [syllabus](../playbooks/syllabus.md).
- **The tools in this repository** run locally, before anything is uploaded. They check
  presence and structure, not meaning. See [limits.md](limits.md).

## What counts as evidence

| Claim | Evidence it needs |
| --- | --- |
| "Tagged, titled, language set, headings, alt text present" | `tools/pdf/check_pdf.py` PASS on the published file |
| "No automated WCAG A/AA violations" | `tools/html/audit.cjs` with 0 violations, plus the "needs review" count stated |
| "Keyboard operable" | `tools/html/keyboard.cjs` PASS, plus a person trying it |
| "Scores 100% in Ally" | The Ally report in Canvas, read after the upload, with the date |
| "PDF/UA conformant" | A PDF/UA validator (veraPDF or PAC) report. A LaTeX `pdfstandard` declaration is not evidence |
| "Accessible" without qualification | A screen-reader test of the real content as well as the checks above. Rarely available, so rarely claimed |

## Sources

- [DOJ extends compliance dates for state and local governments (SBA Office of Advocacy, April 2026)](https://advocacy.sba.gov/2026/04/27/doj-extends-compliance-dates-for-state-and-local-governments-to-make-their-websites-accessible/)
- [DOJ extends public entities' compliance deadline (Jackson Lewis)](https://www.jacksonlewis.com/insights/doj-extends-public-entities-compliance-deadline-ada-related-website-accessibility-hhss-may-2026-deadline-still-looms)
- [Course Accessibility FAQ, Rutgers](https://academicaffairs.rutgers.edu/course-accessibility-faq), a neighbouring university's reading of the rule's scope
- [WCAG 2.2](https://www.w3.org/TR/WCAG22/) and [WCAG 2.1](https://www.w3.org/TR/WCAG21/), W3C
