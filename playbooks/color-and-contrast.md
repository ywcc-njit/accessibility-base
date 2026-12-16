---
name: color-and-contrast
description: Make text and graphics readable (WCAG contrast) and make sure colour is never the only way meaning is shown, in slides, plots, LaTeX, HTML, Word and Canvas.
applies_to: colour palettes, .sty/.cls/.tex, .css/.html, .svg, plots, slide decks, Word styles, Canvas pages, images with text; Ally or reviewer contrast flags
tools: tools/contrast/contrast.py, tools/word/check_docx.py, tools/canvas/check_pages.py, tools/html/audit.cjs, tools/pdf/check_pdf.py
---
# Colour and contrast

## When to use

- Choosing or checking the colours of a course style (LaTeX package, CSS, slide theme, plot style).
- Ally, the Canvas checker, axe or a reviewer reports a contrast problem.
- A figure, legend or page uses colour to carry meaning (red = wrong, green = optional).
- Text sits inside pictures: screenshots, exported charts, slide images.

## The rules (WCAG 2.1/2.2 AA)

| What | Minimum against what is behind it |
| --- | --- |
| Normal text | 4.5:1 |
| Large text: 18 pt (24 px), or 14 pt (18.7 px) bold | 3:1 |
| Graphics needed to understand content (plot lines, arrows, chart bars, icons that mean something), and boundaries of controls | 3:1 against adjacent colours |
| Logos, decorative shapes, disabled controls | no requirement |
| Colour as the only way to show a meaning (1.4.1) | never: add text, a symbol, a pattern or a line style |

Thresholds are not rounded: 4.48:1 fails. How Ally reports contrast, and how noisy it is, is in
[knowledge/ally.md](../knowledge/ally.md).

## Done means

1. `python tools/contrast/contrast.py scan` over every style source (`.sty`, `.cls`, `.tex`,
   `.css`, `.html`, `.svg`) reports no FAIL; each WARN is a colour used only for large text or
   graphics, and the register says so.
2. The format checkers agree: `check_docx.py` (Word), `check_pages.py` (Canvas pages),
   `tools/html/audit.cjs` (HTML; its "needs review" contrast items each looked at).
3. Text inside images was measured (sampled colours through `contrast.py ratio`) or the image was
   regenerated from its source with passing colours.
4. No meaning depends on colour alone: each such use has a second cue, checked by looking at a
   greyscale render.
5. The fixes are in the **source** (style file, plot script, template), the materials were rebuilt
   from it, and a page-by-page render comparison shows changes only where colours were meant to
   change.
6. Every Ally or reviewer contrast flag has an entry in the register: measured ratio, and
   "fixed" or "left, passes at N:1" with the instructor's decision.

## Steps

1. **Inventory the colours.**
   ```
   python tools/contrast/contrast.py scan path/to/*.sty path/to/*.css figures/*.svg
   python tools/contrast/contrast.py palette palette.json --pairs
   ```
   For Word files the colours are checked by `check_docx.py`; for Canvas pages by
   `check_pages.py`. Keep one palette file per course (JSON or `name #RRGGBB` lines) as the
   reference for every format.
2. **Measure every flag before changing anything.** For an Ally or reviewer flag, find the real
   foreground and background (source file, or a colour picker on a render) and run
   `python tools/contrast/contrast.py ratio "#FG" "#BG"`. Ally has flagged a label at 4.53:1 and
   title slides at 5.3:1 or better; those pass and need no change unless the instructor wants a margin.
3. **Choose replacements.** `contrast.py` prints the nearest passing shade of the same hue (aimed
   0.2 above the threshold). Prefer darkening one palette entry to changing many uses. Examples
   measured on white:

   | Colour | On white | Use |
   | --- | --- | --- |
   | #1A1A1A, #333333 | 17.4, 12.6 | body text |
   | #555555, #595959 | 7.46, 7.0 | muted text, captions |
   | #1F5FA8, #0033CC | 6.44, 8.95 | links, accents |
   | #CC0033 | 5.81 | red accents, headings |
   | #08796E, #94611B, #8A4D82 | 5.29, 5.27, 6.06 | second and third accents |
   | #9A6700 | 4.87 | gold that passes (#F5A623 was 2.03) |
   | #E03E2D | 4.29 | large text only (Canvas editor's default red) |
   | #4F81BD | 4.03 | fails: older Word/python-docx default heading blue |
   | #FFCC00 | 1.51 | fails even as a graphic |

4. **Apply in the source, once.**
   - LaTeX: change the `\definecolor` in the shared `.sty`; avoid light mixes such as `blue!30`
     for text (use them only as backgrounds under dark text). See
     [latex-to-tagged-pdf.md](latex-to-tagged-pdf.md).
   - HTML/CSS: CSS custom properties in one place; see [html-notes-and-slides.md](html-notes-and-slides.md).
   - Canvas pages: only inline `color` styles survive; prefer no colour at all. The editor's
     default red #E03E2D needs a darker red such as #892419 (9.0:1) for normal text.
   - Word: modify the style (Heading 2, Hyperlink, a table style), not individual runs.
   - Plots: set the palette in the plotting script (for matplotlib, `axes.prop_cycle`), then
     re-run the script; never edit exported images.
5. **Plots and diagrams: colour plus another cue.**
   - Use markers or line styles per series, direct labels at line ends, hatching for areas, and a
     legend whose entries show the marker, not just a coloured box.
   - Thin lines and small markers need 3:1 against the background. Common palettes do not all pass
     on white: matplotlib's orange #FF7F0E is 2.53:1 and green #2CA02C 3.40:1; the colour-blind-safe
     Okabe–Ito orange #E69F00 is 2.25:1 and yellow #F0E442 1.32:1. Use those for filled areas with
     dark outlines or labels, not for lines or text.
   - `python tools/contrast/contrast.py palette series.json --min 3 --pairs`: series closer than
     3:1 to each other cannot be told apart without hue, so they need a second cue.
   - Greyscale check: render, convert to grey (`python -c "from PIL import Image; Image.open('fig.png').convert('L').save('fig-grey.png')"`,
     needs Pillow), and look: can every series and region still be told apart?
6. **Text inside images and SVG.** `contrast.py scan figure.svg` checks SVG text and shapes. For
   raster images, sample the text and background colours and use `ratio`, or rebuild the image
   from its source. A screenshot whose text cannot be fixed gets its text repeated in the
   surrounding text or alt text ([images-and-alt-text.md](images-and-alt-text.md)).
7. **PDF slides and notes flagged by Ally.** Ally's page-level preview highlights the exact
   glyphs. Measure them, recolour only those in the source, rebuild, and compare renders page by
   page: changed pixels should fall only inside the recoloured labels.
8. **Rebuild, re-check, record.** Re-run step 1 and the format checker; update the register.

## Checks

- `contrast.py scan`: FAIL = text below threshold; WARN = graphic below 3:1, or a colour of unknown
  use between 3:1 and 4.5:1; `[background assumed]` = check the real background.
- `check_pages.py` rule `contrast`, `check_docx.py` rule `contrast`: the same formula on inline
  colours in Canvas pages and on Word runs (with paragraph, cell and highlight backgrounds).
- axe `color-contrast` "incomplete" items (overlapping or transformed elements, MathML) are
  unknown, not passes: measure them.

## Pitfalls

- **Fixes made only in Canvas or only in the PDF drift.** Contrast fixes applied to the course
  copies never reached the source repository; the next export would have brought back the
  low-contrast labels. Fix the style source, rebuild, then publish.
- **Ally's contrast is noisy both ways** (4.53:1 flagged; header slides at 5.3:1 suspected but
  passing). Measure; change only what fails or what the instructor decides.
- **Grey arrows and grey zeros** on slides measured 2.24–2.46:1; recoloured to #40505F they reached
  7.7–8.3:1 and Ally's highlights cleared.
- **A yellow badge or dot** (#FFCC00, #F5A623) fails as text and as a graphic. A row of coloured
  dots in headings that codes something by colour alone also fails 1.4.1 and is read aloud as
  "black large circle".
- **Python-docx and older Word themes** use #4F81BD headings (4.03:1).
- **AI image editing to fix contrast** changed a template screenshot; its labels had to be re-read
  with OCR and compared. Check every label after such an edit, or regenerate from the source.
- **Light tints as text colours** (`blue!30`, `#98ABC1` at 2.35:1) look fine on a bright monitor
  and fail.

## Ask the instructor

- Changing colours of a designed look (title slides, brand colours) that pass but were flagged.
- Whether colour codes something (difficulty, priority, correct/incorrect) and which second cue to use.
- Replacing a screenshot or third-party figure that cannot be recoloured.

## What not to claim

- "All colours pass" from a scan that assumed backgrounds or skipped images; say what was scanned.
- That Ally will stop flagging a colour: it may not, even at 4.5:1 or above.
