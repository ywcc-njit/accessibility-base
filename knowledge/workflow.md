# Workflow

How an agent takes a course's materials from "we don't know" to "checked and recorded", working
with the instructor or a TA. "The instructor" below is whoever owns the content.
The playbooks cover each format; this file covers the order of work and the rules that hold
across all of them.

## 1. Agree the scope with the instructor

Ask, and write the answers at the top of the register (step 2):

- **Which materials**, and where students reach them: Canvas files, Canvas pages, a course web
  site, Panopto, Google Drive.
- **Where the sources are.** LaTeX, Word, HTML, notebooks, or only the PDFs.
- **What may change.** The default: structure, tags, alt text, colours and file properties may
  change; wording, numbers, examples and layout may not, unless the instructor says so.
- **Who publishes.** The default: the agent prepares files and the instructor approves each
  upload or Canvas change.
- **Deadline and priority.** Usually the syllabus and the materials students need this week come
  first.

## 2. Take stock

Make a register in the materials folder, from
[templates/project/accessibility-register.md](../templates/project/accessibility-register.md):
one row per item with its format, source, where it is published, its baseline check result, the
route chosen, its status and its evidence.

- List local files by type (`.tex`, `.pdf`, `.docx`, `.pptx`, `.html`, `.ipynb`, video links).
- For Canvas, the instructor's Ally course report is the fastest inventory of what students
  actually see. The agent cannot open it (it needs an interactive sign-in), so ask the instructor
  for the list or a screenshot.
- Mark third-party items (publisher PDFs, papers, external sites) separately. They need a
  decision, not a fix (step 4).

## 3. Measure the baseline

Run the checker for each format before changing anything, and save its `--json` output next to
the register:

`<lib>` is the path of this library. Run the tools from the materials folder, so the outputs land
there.

On a machine where the tools have not run yet, or when a checker cannot start (a missing program
or package), set up first: [playbooks/setup.md](../playbooks/setup.md). A check that did not run
is recorded as not run, never replaced by a by-hand result written as if it were the check.

| Format | Checker |
| --- | --- |
| PDF | `python <lib>/tools/pdf/check_pdf.py FILE.pdf --json` |
| HTML notes, slides | `node <lib>/tools/html/audit.cjs PAGE.html` and `node <lib>/tools/html/keyboard.cjs DECK.html` |
| Word | `python <lib>/tools/word/check_docx.py FILE.docx --json` |
| PowerPoint | `python <lib>/tools/powerpoint/check_pptx.py FILE.pptx --json` |
| Notebooks | `python <lib>/tools/notebooks/check_notebooks.py FILE.ipynb --json` |
| Colours | `python <lib>/tools/contrast/contrast.py scan FILE` (CSS, HTML, SVG, `.sty`) |
| Captions | `python <lib>/tools/captions/check_captions.py FILE.vtt --json` |
| Canvas pages | `python <lib>/tools/canvas/check_pages.py --course ID --json` (read-only) |

Each tool's README gives the exact options.

## 4. Choose a route per item

1. **Source exists:** fix the source and rebuild. Never fix only the exported file or only the
   Canvas copy: the next rebuild or course copy brings the problem back.
2. **No source, the instructor's own material:** repair the tags if the PDF has real text and a
   sound layout. Otherwise re-typeset it faithfully
   ([pdf-without-source](../playbooks/pdf-without-source.md)).
3. **Third-party material:** ask the instructor. The choices are an accessible edition from the
   publisher or the library, a link to an accessible web version, a re-typeset copy for the
   course (a copyright question for the instructor and the library), or a replacement reading.
4. **Video:** captions and, where useful, a transcript
   ([video-captions](../playbooks/video-captions.md)).

## 5. Fix, preserving the content

- Change only what accessibility needs. Keep the instructor's wording, numbers, examples and
  slide order. When a fix seems to need a content change (an ambiguous figure, a colour that
  carries meaning), propose it and ask.
- Alt text for assessments describes the figure without giving away the answer. The instructor
  approves alt text for exam and quiz figures.
- After retagging or recolouring, compare renders page by page. The visible output should differ
  only where a colour was meant to change.
- Keep originals until the instructor has approved the replacement.

## 6. Verify

- Re-run every checker from step 3 on the **final** files, the ones that will be uploaded.
- Do the manual checks the tools cannot do ([limits.md](limits.md)): read the alt text, follow
  the reading order on a few pages, operate a deck with the keyboard, listen to a sample of
  captions.
- Record each result in the register, with the tool output file as evidence.

## 7. Publish, with the instructor's approval

- Replace files in place, under the same name and folder, so existing links keep working
  ([canvas-publishing](../playbooks/canvas-publishing.md)).
- Check the published copy, not just the local one. Download it back and re-run the checker,
  or compare its checksum.
- Ask the instructor to read Ally's score for the changed items, and record it with the date.

## 8. Report

Tell the instructor, item by item:

- what changed and why;
- which checks pass;
- what was not checked (screen reader, PDF/UA validator, Ally score, caption accuracy);
- the open items, with the decisions that are theirs.

Use the wording rules in [limits.md](limits.md).

## Working at scale

- **One shared style file and one written convention** (a short AUTHORING note) before any
  parallel work. Every agent or session then produces the same structure.
- **Work item by item, with state on disk.** Sessions hit usage limits: a batch of eight
  parallel agents ran out in about twenty minutes and left five chapters half done. A register
  row per item lets any session resume.
- **Coverage checks**, not just pass/fail checks. Confirm that every slide, page or section of
  the original appears in the rebuild. A checker PASS on an incomplete document is still a PASS.
- **Build gating.** A failed compile must never leave an old PDF looking new. Build scripts
  delete or refuse stale outputs.
