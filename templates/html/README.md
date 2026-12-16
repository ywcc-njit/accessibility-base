# templates/html

Starting points for accessible HTML course materials. Both pass `tools/html/audit.cjs` and
`tools/html/keyboard.cjs` as shipped, and print to tagged PDFs with `tools/html/print_pdf.cjs`
(`python tools/html/tests/run.py` checks all of this). The playbook is
[playbooks/html-notes-and-slides.md](../../playbooks/html-notes-and-slides.md).

| File | What it is |
| --- | --- |
| `notes.html` | A notes page: skip link, header, named navigation, one `main`, footer; one `h1` and ordered `h2`/`h3`; a figure with alt text, caption and visible description; a captioned data table with header scopes in a focusable scroll region; code in a focusable scroll region; MathML with `alttext` and an "In words" line; a `<details>` answer; print CSS; answers opened for printing. |
| `deck.html`, `deck.css`, `deck.js` | A slide deck: one `h1` for the deck, an `h2` per slide (`<section class="slide" aria-roledescription="slide">`), Previous/Next buttons, arrow keys, a Contents dialog, a reading view (`?view=reading`), reveal buttons, a live region that announces "Slide 3 of 5: Title", one slide per printed page. `deck.js` works on any slides marked up this way. |

## Change

- `<title>` and the `h1`: name the lecture. The title becomes the PDF title.
- `lang` on `<html>` if the text is not English.
- The slides and sections: your content, in the same patterns.
- Colours, fonts and spacing in the CSS. Re-check contrast with `tools/contrast/` for every
  colour you change, including text drawn inside SVG figures (axe cannot measure it and lists
  it as "needs review"; the template's SVG text is #1b2733 on #dfe8f2, about 12:1).
- The example widget on slide 5 of the deck: replace it, keeping a labelled native control.

## Keep

- **One `h1`**, then `h2` and `h3` in order. In the deck the `h1` sits in the header so every
  slide shown has one; slide titles are `h2`.
- **Landmarks**: one `header`, one `main`, `nav` elements with distinct names, one `footer`.
  Two `nav` elements with the same name fail axe's `landmark-unique`.
- **Skip link** first in the page.
- **Figures**: alt text that says what the image shows; a caption that names it; a visible
  description for anything a reader needs from it (values, trends, relationships). Inline SVG
  gets `role="img"` and `aria-labelledby` pointing at its `<title>`. Describe only what is on
  screen in that state, never an answer that is still hidden.
- **Focusable scroll regions** (`tabindex="0" role="region"` with a unique name) around wide
  tables, code and equations, so the page never scrolls sideways at 320 px and keyboard users
  can scroll them.
- **MathML with `alttext`**: `print_pdf.cjs` carries those words into the PDF. See
  [playbooks/math.md](../../playbooks/math.md) for writing them and for Formula tags.
- **Real buttons** for every control, with visible `:focus-visible` outlines. No `outline: none`.
- **The status region** (`role="status"`) in the deck and the keyboard rules in `deck.js`:
  arrows change slides except inside text fields, sliders and other widgets; Space and Enter
  are left to the focused control; no single-letter shortcuts. If you add letter shortcuts,
  add a switch that turns them off (WCAG 2.1.4) and test it with `keyboard.cjs --shortcut-off`.
- **The Contents dialog** as a native `<dialog>` opened with `showModal()`: focus moves in,
  Escape closes it, focus returns to the button.
- **Print rules**: `beforeprint` handlers open answers and show every slide; `@media print`
  hides navigation and keeps figures and tables whole.

## Notes

- Hidden answers are still in the HTML. Remove anything students must not see from the copy
  you publish; hiding it is not enough.
- `deck.js` and `deck.css` are separate files so one copy serves many decks. To publish a
  single self-contained file, paste them into `<script>` and `<style>` elements; the checks
  hash every file a page loads, so re-run them after any change.
- axe lists the code block in `notes.html` as "needs review" for contrast at narrow widths
  (its background is partly scrolled out of view). It is #1b2733 on #f4f6f8, about 14:1.
