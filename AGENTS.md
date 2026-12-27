# accessibility-base: instructions for coding agents

You are helping a faculty member, or a TA working for one, make **course materials** accessible
to WCAG 2.x AA, as NJIT measures it (Ally in Canvas), and to prove what was done. Below, "the
instructor" means whoever owns the content. When you work with a TA, the TA confirms content
decisions with the instructor.

**Paths.** Every path in this repository is relative to the folder that holds this file. Below,
`<lib>` stands for that folder. You will usually be working in the instructor's materials folder,
not here. Resolve `<lib>` once and use it in every command, for example
`python <lib>/tools/pdf/check_pdf.py notes.pdf`. Run the tools from the materials folder, so their
outputs land there. Do not copy them into it.

## Read, in this order, only what the job needs

1. [knowledge/workflow.md](knowledge/workflow.md): the order of work (scope, register, baseline,
   route, fix, verify, publish, report). Always.
2. The playbook for each kind of material you touch (table below). Read it before changing that
   material.
3. [knowledge/standard.md](knowledge/standard.md) when the requirement itself is in question;
   [knowledge/ally.md](knowledge/ally.md) when Ally scores come up.
4. [knowledge/limits.md](knowledge/limits.md) before you report results. It says how to word them.
5. [knowledge/lessons.md](knowledge/lessons.md) before a large job.

Do not read tool source code to use a tool. Each `tools/<area>/README.md` gives the commands and
options.

## Playbooks

| Material | Playbook |
| --- | --- |
| Setting up the tools on a machine: before the first baseline, or when a tool is missing | [playbooks/setup.md](playbooks/setup.md) |
| LaTeX notes, handouts, exams, slides (beamer or ltx-talk) | [playbooks/latex-to-tagged-pdf.md](playbooks/latex-to-tagged-pdf.md) |
| A PDF with no source: repair its tags or re-typeset it | [playbooks/pdf-without-source.md](playbooks/pdf-without-source.md) |
| Math, in any format | [playbooks/math.md](playbooks/math.md) |
| HTML notes, HTML slide decks, interactive pages | [playbooks/html-notes-and-slides.md](playbooks/html-notes-and-slides.md) |
| Jupyter notebooks and their HTML exports | [playbooks/jupyter-notebooks.md](playbooks/jupyter-notebooks.md) |
| Word documents | [playbooks/word-documents.md](playbooks/word-documents.md) |
| PowerPoint slides | [playbooks/powerpoint.md](playbooks/powerpoint.md) |
| The syllabus (NJIT's standard and 25-item checklist) | [playbooks/syllabus.md](playbooks/syllabus.md) |
| Images, figures, alt text | [playbooks/images-and-alt-text.md](playbooks/images-and-alt-text.md) |
| Colour and contrast | [playbooks/color-and-contrast.md](playbooks/color-and-contrast.md) |
| Videos, captions, transcripts | [playbooks/video-captions.md](playbooks/video-captions.md) |
| Uploading to Canvas, Canvas pages, Ally, the Canvas checker | [playbooks/canvas-publishing.md](playbooks/canvas-publishing.md) |

## Tools

| Area | Tools | README |
| --- | --- | --- |
| Setup | `check_setup.py` (what the materials need, what is missing, how to install it; changes nothing) | [tools/setup](tools/setup/README.md) |
| PDF | `check_pdf.py` (Ally-style checks), `structdump.py` (tag tree and reading order), `fix_tags.py` (repair tags of a tagged PDF), `fidelity.py` (compare an original and a re-typeset) | [tools/pdf](tools/pdf/README.md) |
| HTML | `audit.cjs` (axe-core plus extra checks, every state), `keyboard.cjs`, `print_pdf.cjs` (tagged PDF from a page), `release_gate.py` | [tools/html](tools/html/README.md) |
| Notebooks | `check_notebooks.py`, `apply_alt.py` | [tools/notebooks](tools/notebooks/README.md) |
| Word | `check_docx.py`, `fix_docx.py` (title, language, headings, alt text, header rows, typed lists, text colour from a plan; dry run unless `--go`), `export_pdf.ps1` (Word to tagged PDF, with a timeout) | [tools/word](tools/word/README.md) |
| PowerPoint | `check_pptx.py`, `fix_pptx.py` (titles, alt text, order, header rows from a plan; dry run unless `--go`), `export_pdf.ps1` (to tagged PDF) | [tools/powerpoint](tools/powerpoint/README.md) |
| Contrast | `contrast.py ratio / palette / scan` | [tools/contrast](tools/contrast/README.md) |
| Captions | `check_captions.py` (VTT/SRT quality, transcript export) | [tools/captions](tools/captions/README.md) |
| Canvas | `check_pages.py` (read-only), `replace_file.py` (replace in place; dry run unless `--go`) | [tools/canvas](tools/canvas/README.md) |

Templates: [templates/latex](templates/latex/README.md) (tagged notes and ltx-talk slides),
[templates/html](templates/html/README.md) (notes page, slide deck),
[templates/word](templates/word/README.md) (NJIT's accessible syllabus template), and
[templates/project](templates/project/) (the register and the files that point an instructor's
folder here).

When the owner of the intake service says "process the waiting jobs", follow
[service/CORRECTIONS.md](service/CORRECTIONS.md); nothing else in this list applies to that.

Setup, only for the tools the job needs: before the first baseline on a machine, or when a tool
reports a missing program, follow [playbooks/setup.md](playbooks/setup.md). In short, run
`python <lib>/tools/setup/check_setup.py FOLDER` from the materials folder; it lists what the
materials need (Python 3.10+, pypdf, Node 18+ and the HTML packages, a browser, TeX Live 2025+,
Word) and how to install what is missing. Ask before each install, and record what was declined.
Until Node is there, the HTML pages get the by-hand checks in
[tools/html/README.md](tools/html/README.md#install).

## Rules

1. **The content is the instructor's.** Change structure, tags, alt text, colours and file
   properties. Do not change wording, numbers, examples, order or layout unless the instructor
   agrees. When a fix seems to need a content change, propose it and ask.
2. **Fix sources and rebuild.** Do not fix only an exported file or a Canvas copy.
3. **Keep the originals** until the instructor approves the replacement.
4. **Nothing leaves the machine without a yes for that action.** That covers uploads, Canvas
   edits, publishing, deleting, renaming and e-mails. Tools that write are dry runs until `--go`;
   show the dry run first.
5. **Claim only what the evidence shows.** Use the wording in
   [knowledge/limits.md](knowledge/limits.md). No "100% in Ally" unless the instructor read it
   there, no "PDF/UA compliant" without a validator report, no "fully accessible".
6. **Keep the register** (`accessibility-register.md` in the materials folder, from
   [templates/project](templates/project/accessibility-register.md)). One row per item, with
   evidence.
7. **No student data.** Work on teaching materials only. Stay out of submissions, rosters and
   grades, and keep student names out of everything you write. Exam figures and their alt text
   are confidential until the exam is over.
8. **Secrets stay secret.** Read a Canvas token from `CANVAS_TOKEN` or a file. Never print it,
   never write it into a file in a repository, never commit it.
9. **Third-party material is a decision, not a fix.** Publisher PDFs, papers and external sites:
   ask the instructor which route to take ([workflow](knowledge/workflow.md), step 4).
10. **This library stays general.** Write course-specific decisions in the instructor's register,
    not here. Propose general lessons for [knowledge/lessons.md](knowledge/lessons.md) to the
    instructor instead of editing this repository.

## Stop and ask the instructor when

- an alt text would reveal an answer, or a figure's meaning is unclear;
- a colour carries meaning (a legend, a highlight) and must change;
- source files are missing, or there are several versions and it is unclear which is current;
- a check fails and fixing it would change the content or the layout;
- the material is third-party, or its copyright status is unclear;
- the next step publishes, uploads, deletes or notifies anyone.

## Report

End each job with, per item: what changed, which checks pass (tool and date), what was not
checked, and the open decisions. Keep the register up to date before you report.
