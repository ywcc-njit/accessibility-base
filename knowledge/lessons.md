# Lessons learned

Short, concrete lessons from remediating real course materials. Each one cost time once. The
playbooks build them in; this list is for reading before a job and for adding to after one. Ally's
own behaviour is in [ally.md](ally.md).

## Working method

- **Fix the source, not the export or the Canvas copy.** Contrast fixes made only in a Canvas copy
  were missing from the source files; the next rebuild would have undone them.
- **Commit the accessibility code with the materials.** Checkers and fix scripts left untracked in a
  course folder are one cleanup away from being lost.
- **Fix every instance, not just the ones a reviewer names.** A review cites examples; the same
  problem is usually elsewhere too.
- **Any retagging or recolouring must prove the page did not otherwise change.** Compare renders
  page by page, or check that page content streams are byte-identical.
- **Build scripts must refuse stale output.** A failed compile once left last week's PDF in place,
  and it was published as new.
- **Check coverage, not just correctness.** A checker PASS on a rebuild that silently dropped slides
  is still a PASS. Count slides, sections and figures against the original.
- **Parallel agents need a shared style file, a written convention, and state on disk.** Eight agents
  started at once used up the session limit in about twenty minutes and left half-finished chapters.
- **Write claims after the evidence.** "100% in Ally" and "re-implements Ally's checks" crept into a
  README and a docstring before anything was checked, and had to be removed. See
  [limits.md](limits.md).

## PDF and LaTeX

- **Beamer cannot be tagged; `ltx-talk` can.** It accepts beamer-style frames. It tags frame titles
  H4 by default; map them to H2 and give the deck one H1.
- **Untagged PDFs score about 6–7% in Ally.** Tagging is the single biggest gain.
- **Every formula needs a description.** Ally counts each Formula tag as an image. Tagged notes
  with undescribed formulas scored 53–57%. `\tagpdfsetup{math/alt/use=true}` gives each formula
  its TeX source.
- **TeX source passes the check but reads poorly aloud,** and automatic math speech misreads course
  notation. Hand-written descriptions are better where it matters. See the
  [math playbook](../playbooks/math.md).
- **Silent failures in alt text:** a `tikzpicture` without `alt` is left untagged without warning,
  and `\includegraphics` without `alt` gets its file name. Both pass presence checks.
- **A theorem-like block straight after a list or display can break the tag tree** (TeX Live 2026).
  A `\par` before it fixes this.
- **Some packages and options do not work under tagging yet,** for example enumitem's `style=` and
  `leftmargin=*`. Math in headings needs `\texorpdfstring`.
- **Merging tagged PDFs drops the tags.** Compile combined documents from source instead.
- **Stay on PDF 1.7.** PDF 2.0 with MathML structure elements left formulas undescribed and tags
  unmapped for Ally-style readers.
- **Browser-printed PDFs need repair:** empty figure wrappers, an H1 per slide, math tagged as
  figures. `tools/pdf/fix_tags.py` repairs the tags without touching the page content.
- **Cropping a figure out of a PDF keeps the whole page's hidden text.** Re-render the figure
  instead.
- **Re-typesets by agents need word-level checks both ways,** for missing text and for added
  text, plus each page's first and last lines (`tools/pdf/fidelity.py`).
- **LaTeX command names cannot contain digits.**
- **`latexmk -file-line-error` changes how errors print,** so `grep '^!'` misses them. Search for
  `Error:` too.
- **`--` in the PDF title stays two hyphens.** With `\DocumentMetadata` the title is stored as
  text: TeX's `--` is not turned into a dash there, and `\textendash` is written out by name.
  `\documenttitle` in `a11y-base.sty` converts `--` and `---`; anywhere else, type the dash itself.

## HTML notes and slide decks

- **axe checks only what is on screen.** Hidden slides, closed panels and unrevealed answers have
  to be shown during the audit (`audit.cjs --deck --reveal --state`).
- **axe misses keyboard faults.** It missed focus escaping a dialog, a slider losing focus, and
  Space on a focused button also turning the slide. `keyboard.cjs` checks these.
- **0 axe violations can hide broken content.** Diagram labels pointed at ids that did not exist,
  and a page scrolled sideways at 320 px. axe passed both.
- **Typical real failures:** heading order, duplicate landmarks (two sidebars both labelled
  "navigation"), and scrollable wide equations or tables that a keyboard cannot reach.
- **Chrome tags `<figure>` as an extra Figure with no alt.** `role="group"` at print time avoids
  it, and Chrome tags math as Figure, not Formula. `print_pdf.cjs` then `fix_tags.py` handle both.
- **A check report must be tied to the hashes of the page and of every file it loads,** or later
  edits slip past the release gate.
- **Hidden is not removed.** Answers and presenter notes hidden in a deck are still in the page
  source. Take them out of the copy students get.

## Notebooks

- **nbconvert's default "lab" template ignores alt text stored in the notebook.** Use the
  "classic" template or `tools/notebooks/lab-alt.html.j2`.
- **nbconvert fills missing alt with "No description has been provided for this image",** so a
  "missing alt" count shows 0. Search for that sentence.
- **Re-running a cell erases alt text kept in its output metadata.** Use
  `display(fig, metadata={"image/png": {"alt": "..."}})` so the alt text survives.
- **nbconvert's `In [1]:` prompts fail contrast (2.2:1).** Export with `--no-prompt`. The empty
  corner header of pandas tables fails axe.

## Word and syllabi

- **Word's Check Accessibility found 2 of 11 planted problems.** Run `tools/word/check_docx.py` as
  well.
- **A PDF cannot pass Word's test,** so a syllabus is delivered as `.docx`.
- **Keep only the `.docx`.** An old `.doc` copy of a syllabus scored 53% in Ally.
- **A style not based on Normal falls back to the document defaults,** often Times New Roman 10 pt.
- **Lists that share one numbering definition print the wrong numbers.** Check the printed PDF.
- **Word run from a script can hang, or keep running after it quits.** Use a timeout, and stop only
  the Word instance you started (`tools/word/export_pdf.ps1`).
- **Word exports page headers as artifacts.** A logo or table in the header is not in the tag tree.

## PowerPoint

- **Reading order is stacking order,** back to front. A title typed after the picture is read after it.
- **Only a title placeholder counts as a title.** A large text box gives neither a slide title nor a
  heading in the PDF.
- **Built-in themes can fail contrast.** Facet's title green is 2.11:1 on white. Fix the theme colour,
  not each slide.
- **PowerPoint runs as one program.** A script that starts it while someone is using it shares their
  window, so `export_pdf.ps1` refuses to run then.

## Images and contrast

- **Placeholder alt text passes presence checks.** Watch for nbconvert's `png`, "Lecture
  illustration" and "Chart for slide N". Search for placeholders explicitly.
- **Measure before recolouring.** Ally flagged a label at 4.53:1, which passes 4.5:1, and title
  slides at 5.3:1. Real failures are usually much lower, such as grey arrows at 2.4:1 or a yellow
  at 1.5:1.
- **A gold or yellow accent on white almost always fails.** Darken it in the shared palette, not
  slide by slide.
- **SVG labels often take their colour from a group.** A colour set on `<g fill="…">` applies to
  the text inside it; a scan that reads only each element sees black and passes pale labels.
  `contrast.py scan` follows groups, but not class rules in an SVG `<style>` block: check those
  by hand.

## Captions and video

- **A transcript in a side pane is not captions.**
- **An empty caption track looks normal** in Panopto's listing. Check that it has cues.
- **Automatic captions need review** for technical terms, names and numbers.
- **Watch for zero-length cues,** and for cues longer than the reading speed allows
  (`tools/captions/check_captions.py`).

## Canvas

- **Replace files in place, under the same name and folder.** The old file id then redirects and
  links keep working. Confirm by fetching the old id.
- **Ally does not credit alt text in quiz HTML to the image file.** Each uploaded image needs its
  own description in Ally.
- **The Canvas checker and Ally are different tools.** Run both.
- **Page headings start at h2,** because the page title is the h1.

## Agents on Windows

- **Claude Code's Bash tool on Windows can collapse `\\` to `\` in command text,** heredocs
  included. Write LaTeX, regexes and Windows paths with the file-writing tools, not shell
  heredocs.
- **Compressed session logs hide past work.** Codex keeps threads as `.jsonl.zst`. Search them too
  when looking for how something was done before.
