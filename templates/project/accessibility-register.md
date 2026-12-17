# Accessibility register: <course or collection name>

Kept by the agent in the materials folder; one row per item students reach. See
`knowledge/workflow.md` in accessibility-base for how each column is filled.

## Scope (agreed with the instructor on <date>)

- Materials in scope: <folders, Canvas course, site, Panopto folder>
- Sources available: <LaTeX / Word / HTML / notebooks / PDFs only>
- May change: structure, tags, alt text, colours, file properties. <Exceptions or permissions>
- Must not change: wording, numbers, examples, order. <Exceptions>
- Publishing: <the instructor approves each upload / the agent may upload to an unpublished folder>
- Priority and deadline: <...>

## Items

| # | Item | Format | Source | Published at | Baseline | Route | Status | Evidence | Ally (date, before → after) |
|---|------|--------|--------|--------------|----------|-------|--------|----------|-----------------------------|
| 1 | Syllabus | docx | syllabus.docx | Canvas Files /Syllabus | check_docx: 3 issues | fix source | done | reports/syllabus.json | 53% → 100% (2026-12-09, read by instructor) |
| 2 | Week 1 notes | pdf | week1.tex | Canvas Files /Notes | check_pdf: untagged | rebuild tagged | in progress | | not checked |
| 3 | Publisher chapter | pdf | none (third party) | Canvas Files /Readings | scanned | ask instructor | waiting | | |

Status values: `to do`, `in progress`, `waiting` (on a decision), `done`, `won't fix` (with the
reason).

## Decisions

Dated, with who decided. Example: 2026-12-02, instructor: keep the original slide colours on the
title slides (measured 5.3:1 or better).

## Setup

Dated: the `tools/setup/check_setup.py` result, what was installed (with versions), what the
instructor declined, and which checks therefore cannot run. Example: 2026-12-02, Node.js 22.12
installed with the instructor's yes; `tools/html/tests/run.py` passes. TeX Live not needed (no
LaTeX here).

## Not checked

Say what was not checked and why: screen reader, PDF/UA validator, Ally score, caption accuracy.
