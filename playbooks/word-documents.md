---
name: word-documents
description: Make a Word document (.docx) accessible in Word's own terms and beyond, then export a tagged PDF if one is needed.
applies_to: .docx handouts, assignments, instructions, letters, forms; .doc files after saving as .docx. Syllabi have their own playbook.
tools: tools/word/check_docx.py, tools/word/fix_docx.py, tools/word/export_pdf.ps1, tools/contrast/contrast.py, tools/pdf/check_pdf.py, tools/pdf/fidelity.py, tools/canvas/replace_file.py
---
# Word documents

## When to use

- The instructor's material is a Word file, or is best delivered as one.
- A syllabus: follow [syllabus.md](syllabus.md), which adds NJIT's content checklist and
  template on top of this playbook.
- A PDF whose Word source exists: fix the Word file and export again. Never repair only the PDF.
- A PDF with no source: [pdf-without-source.md](pdf-without-source.md).

The standard is in [knowledge/standard.md](../knowledge/standard.md); how Ally scores Word files
is in [knowledge/ally.md](../knowledge/ally.md).

## Done means

1. `python tools/word/check_docx.py FILE.docx --strict` reports no FAIL. Every remaining WARN was
   looked at on the rendered page and is either fixed or written in the register as a false alarm,
   with the reason.
2. Word's own Review > Check Accessibility shows no errors and no warnings. A person (or an agent
   with desktop access) ran it in Word, and the register says when. No script can run it.
3. The rendered pages were looked at: reading order, list numbers, nothing cut off, no leftover
   highlighting.
4. The wording is the instructor's: nothing lost, nothing added that was not agreed
   (`tools/pdf/fidelity.py`, step 8).
5. If a PDF is published too, it was exported from this .docx with `export_pdf.ps1`, and
   `python tools/pdf/check_pdf.py FILE.pdf` reports no FAIL.
6. Only the .docx (and that PDF) are published. No older .doc copy stays next to it.

## Steps

1. **Copy, never edit the original.** Work on `NAME (accessible).docx` in the materials folder;
   keep the original until the instructor approves. An old `.doc`: open it in Word, File > Save As
   > Word Document (.docx), then continue with the .docx.
2. **Measure.**
   ```
   python tools/word/check_docx.py "NAME.docx" --json > reports/NAME.docx.before.json
   python tools/word/check_docx.py "NAME.docx" --strict
   ```
   Record the counts in the register.
3. **Decide how the edits are made.** Ask the instructor:
   - *They edit in Word* with the agent's list. Every finding below names the Word command.
   - *The agent fixes the file from a plan*, for the title, language, headings, alt text, header rows,
     typed lists and text colours: `python tools/word/fix_docx.py "NAME.docx" --export-plan PLAN.json`,
     fill it in, then `--plan PLAN.json`, and with `--go` when the dry run is right.
   - *The agent edits the rest* with python-docx in a scratch virtual environment
     (`python -m venv`, `pip install python-docx lxml`), changing the existing document in place
     and saving under the new name. Do not rebuild the document from scratch: layout and wording
     drift. Open the result in Word afterwards (see Pitfalls).
   - Do not drive Word paragraph by paragraph through COM: long COM loops have hung Word.
4. **Fix the structure, finding by finding** (rule names as `check_docx.py` prints them):
   - `title`: File > Info > Properties > Title. A real title, not the file name.
   - `language`: Review > Language > Set Proofing Language > English (United States) > Set As Default.
   - `headings`: apply Heading 1, 2, 3 (Home > Styles). One Heading 1 level to start, no skipped
     levels, no empty headings. Bold lines that are section titles (`fake-heading`) become headings.
   - `typed-list`: replace typed "•", "-", "1." with Home > Bullets or Numbering. Restart numbering
     where a new list starts (right-click > Restart at 1).
   - `blank-spacing`: delete empty paragraphs; use Paragraph > Spacing Before/After or a page break.
   - `table-header`: Table Design > Header Row, and Layout > Repeat Header Rows on the first row
     (the second is what Word turns into header cells in a PDF). No nested tables. Split merged
     cells (`table-merged`); a table used only for layout becomes paragraphs or tab stops.
   - `alt-text`: right-click > View Alt Text. Write it by [images-and-alt-text.md](images-and-alt-text.md),
     or tick "Mark as decorative". Review anything Word generated ("Description automatically
     generated"). Wrap Text > In Line with Text for floating pictures (`floating`). Move text out of
     text boxes into normal paragraphs.
   - `link-text`: select the link text and say where it goes ("Final exam schedule", not "click
     here" or a long URL). Replace links that go through a mail-tracking or "safe links" redirect
     with the real address.
   - `contrast`: pick a passing colour with `python tools/contrast/contrast.py ratio "#4F81BD"`
     (it prints the nearest passing shade). Change it in the style, not run by run.
   - `color-only`: if a colour means something ("optional problems in red"), add a word, a symbol
     or bold as well.
   - `small-text`: nothing below 9 pt, including tables and footnotes.
   - `font-fallback`: modify the style (Based on: Normal), or apply the body font.
   - `content-control`: Developer > Properties > Title for each control.
   - `format`: File > Info > Convert (Compatibility Mode); Review > Accept/Reject all changes and
     Delete All Comments.
5. **Check again** until `--strict` has no FAIL; look at each WARN on the page (step 6) before
   calling it a false alarm.
6. **Export and look.**
   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File tools/word/export_pdf.ps1 "NAME (accessible).docx" -Json
   pdftoppm -png -r 60 "NAME (accessible).pdf" reports/pages/NAME
   ```
   Look at every page image: headings where expected, list numbers printed right (a list can print
   "1." where "4." was meant), tables readable, nothing highlighted.
7. **Word's own checker.** Ask the instructor to open the file in Word, run Review > Check
   Accessibility, and report what it shows (or a screenshot). Record the date.
8. **Compare the wording.** Export the original the same way (or use the instructor's PDF of it)
   and run `python tools/pdf/fidelity.py original.pdf "NAME (accessible).pdf"`. Every missing or
   added run must be one the instructor agreed to.
9. **PDF copy, if one is published:** `python tools/pdf/check_pdf.py "NAME (accessible).pdf"`.
10. **Publish** by replacing the old file in place: [canvas-publishing.md](canvas-publishing.md).
11. **Record** the before/after results, the Word checker result and what was not checked.

## Checks

| Command | PASS means | It does not mean |
| --- | --- | --- |
| `check_docx.py --strict` | title, language, headings, lists, tables, alt text present, links named, colours readable, no notes left | the alt text is right, the reading order of floating objects is right |
| Word's Check Accessibility | Word's own rules pass | much: it found 2 of 11 planted problems in a calibration file |
| `export_pdf.ps1` | Word wrote a tagged PDF and quit | the PDF is well tagged; run `check_pdf.py` |
| `check_pdf.py` | the PDF has tags, title, language, headings, alt, header cells | screen-reader quality |
| `fidelity.py` | no words lost or added | layout matches |

## Pitfalls

- **Word's checker is weak.** On a file with eleven planted problems it reported only the missing
  alt text and the low contrast. A missing header row, merged cells, a skipped heading level,
  "click here", an untitled content control, a floating picture and blank-paragraph spacing all
  passed it. Passing `check_docx.py` implies passing Word's checker on these rules, not the reverse.
- **Default blues fail.** The headings of python-docx's default template are #4F81BD, 4.03:1 on
  white. Word judged them a contrast failure too.
- **python-docx's blank document opens in Compatibility Mode.** Convert it (File > Info >
  Convert) or start from a current .docx made in Word.
- **python-docx and Word disagree on details.** Table properties written out of schema order made
  Word report "unreadable content". Lists that share one numbering definition lost count in Word
  (an item printed "1." instead of "4."). Give each list its own numbering and check the printed
  numbers in the PDF.
- **A style not based on Normal** (List Paragraph in some templates) falls back to the document
  defaults, often Times New Roman 10 pt, for any text added without direct formatting.
- **A .doc saved from the accessible .docx scored 53% in Ally** while the .docx scored 100%.
  Publish the .docx only.
- **A logo without alt text** held a Word syllabus at 53% in Ally; adding it gave 100%.
- **Word automation hangs.** `ExportAsFixedFormat` hung a hidden Word twice; a COM loop over
  paragraphs hung too. `export_pdf.ps1` works on a temp copy with a timeout and stops only its own
  Word instance. Never leave a hidden WINWORD.EXE running. A document that links to an outside
  picture or template can stall Word: embed it first.
- **Page headers and footers are not read** in Word's PDF (they become artifacts). Anything
  students need, such as the course number or a date, must also be in the body.
- **Yellow highlighting prints.** Remove review highlights before publishing.
- **Typed "*" footnote markers are not bullets**; the checker ignores them, but check similar
  false alarms on the page before changing the text.

## Ask the instructor

- Any change to wording, order, numbers or examples, even an obvious typo.
- Their layout or a template (for a syllabus, see [syllabus.md](syllabus.md)).
- Alt text for figures in assessments.
- Colour changes that alter the look of a designed document.
- Whether to publish a PDF copy next to the Word file, and whether to replace the Canvas file.

## What not to claim

- "Passes Word's accessibility checker" unless someone ran it in Word; say who and when.
- "Accessible", "WCAG conformant" or "PDF/UA" from these checks: see
  [knowledge/limits.md](../knowledge/limits.md).
- An Ally score nobody read in Ally.
