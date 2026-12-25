---
name: powerpoint
description: Make a PowerPoint presentation (.pptx) accessible - slide titles, reading order, alt text, tables, contrast - without changing how it looks or what it says, then export a tagged PDF if one is needed.
applies_to: .pptx lecture slides and posters; .ppt after saving as .pptx; Google Slides downloaded as .pptx
tools: tools/powerpoint/check_pptx.py, tools/powerpoint/fix_pptx.py, tools/powerpoint/export_pdf.ps1, tools/contrast/contrast.py, tools/pdf/check_pdf.py, tools/pdf/fidelity.py
---
# PowerPoint presentations

## When to use

- The slides are a `.pptx`, or can be downloaded as one (Google Slides, Keynote).
- A PDF of slides whose `.pptx` exists: fix the `.pptx` and export again.
- LaTeX slides: [latex-to-tagged-pdf.md](latex-to-tagged-pdf.md). HTML slides:
  [html-notes-and-slides.md](html-notes-and-slides.md).

## Done means

1. `python <lib>/tools/powerpoint/check_pptx.py FILE.pptx --strict` reports no FAIL. Every WARN left was
   looked at on the slide, and the register says why it stays.
2. Every alt text and every added title was approved by the instructor.
3. Someone ran PowerPoint's own Review > Check Accessibility. The register says who and when.
4. The slides were compared by eye with the original, and look the same except for agreed changes.
5. The wording is the instructor's.
6. If a PDF is published, it was exported from this file and `check_pdf.py` reports no FAIL.

## Steps

1. **Keep the original.** `fix_pptx.py` writes a new file. An old `.ppt`: open it in PowerPoint and
   save as `.pptx` first.
2. **Measure.**
   ```
   python <lib>/tools/powerpoint/check_pptx.py "NAME.pptx" --lang en --json > reports/NAME.pptx.before.json
   ```
3. **Look at the slides.** Export a PDF of the original (step 7) and make page images:
   `pdftoppm -png -r 60 NAME.pdf reports/pages/NAME`. Titles, alt text and reading order cannot be
   judged from the file alone.
4. **Export the plan and fill it in.**
   ```
   python <lib>/tools/powerpoint/fix_pptx.py "NAME.pptx" --export-plan reports/NAME.plan.json
   ```
   - *Title:* if a text box already works as the title, put its id in `title.from`. If the slide
     shows no title, write a short one in `title.offslide`. Make repeated titles distinct in
     PowerPoint ("Sorting (2 of 3)").
   - *Alt text:* follow [images-and-alt-text.md](images-and-alt-text.md). For a diagram made of
     shapes and arrows, group it in PowerPoint and describe the group. Mark ornaments decorative.
   - *Tables:* `header_row` when the first row holds headers.
   - *Reading order:* title, then content in the order it is meant to be read. Set `order.new` only
     where the current order is wrong.
   - *Colour:* pick a passing shade with `contrast.py ratio`, then use `recolor_text` for hex
     colours.
5. **Show the plan's dry run to the instructor,** then apply it.
   ```
   python <lib>/tools/powerpoint/fix_pptx.py "NAME.pptx" --plan reports/NAME.plan.json
   python <lib>/tools/powerpoint/fix_pptx.py "NAME.pptx" --plan reports/NAME.plan.json --go
   ```
6. **Finish in PowerPoint** what the tool leaves alone:
   - `typed-list`, `typed-numbers`: Home > Bullets or Numbering.
   - `link-text`: name the destination.
   - `contrast` from a theme colour: Design > Variants > Colors > Customize. Change it once there,
     not slide by slide.
   - `contrast-unknown`: put a solid box behind the text, or move it off the picture.
   - `small-text`: 18 pt or more is a good size for slides. Split a crowded slide.
   - `picture-slide`: if the picture holds text, retype it on the slide.
   - `empty-placeholder`: delete it. `table-merged`: split the cells.
   - `media`: captions ([video-captions.md](video-captions.md)). `timing`: Transitions > Advance
     Slide > On Mouse Click.
7. **Export and compare,** with PowerPoint closed.
   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File <lib>/tools/powerpoint/export_pdf.ps1 "NAME (accessible).pptx"
   python <lib>/tools/pdf/check_pdf.py "NAME (accessible).pdf"
   python <lib>/tools/pdf/fidelity.py "NAME.pdf" "NAME (accessible).pdf"
   ```
   On a Mac: File > Export > PDF in PowerPoint, then the same checks.
8. **PowerPoint's own checker:** ask the instructor to run Review > Check Accessibility on the new
   file and report what it shows.
9. **Record** and publish ([canvas-publishing.md](canvas-publishing.md)).

## Checks

| Command | PASS means | It does not mean |
| --- | --- | --- |
| `check_pptx.py --strict` | titles, alt text, header rows present; readable colours pass | the alt text is right, the order makes sense, charts are readable |
| PowerPoint's Check Accessibility | its own rules pass | the same as above |
| `check_pdf.py` | the PDF has tags, headings, alt text, header cells | screen-reader quality |

## Pitfalls

- **A big text box is not a title.** It looks like one, but screen readers and the PDF's headings
  only find a title placeholder.
- **Built-in themes can fail contrast.** Facet's green titles are 2.11:1 on white, and so is white
  text on its default shapes.
- **Reading order is stacking order.** Sending an object to the back makes it read first.
- **Turning Header Row on can restyle the table.** Look at it, and check the new header's contrast.
- **Animations:** objects that replace each other in one place are all read, one after another, and
  overlap in a PDF. Splitting them over slides is the instructor's decision.
- **`check_pdf.py` may call a slide "scanned"** when it holds a picture and almost no text. Check
  that the picture has alt text and no words inside it, then record it.
- **Speaker notes are not in the PDF.** Do not leave needed explanations only there.

## Ask the instructor

- Titles you add, alt text, and any alt text that could give away an answer.
- Theme colour changes, splitting slides, replacing a picture of text.
- What an unlabelled chart or diagram shows.
- Publisher slides: whether they may be changed and shared
  ([workflow](../knowledge/workflow.md), step 4).

## What not to claim

- "Passes PowerPoint's accessibility checker" unless someone ran it; say who and when.
- "Accessible" or an Ally score from these checks. See [knowledge/limits.md](../knowledge/limits.md).
