# tools/contrast

WCAG 2.x contrast for colours in any format. Playbook:
[color-and-contrast](../../playbooks/color-and-contrast.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `contrast.py ratio` | Ratio of two colours, judged for normal text (4.5:1), large text (3:1), graphics (3:1) and AAA (7:1); suggests the nearest passing shade | `python tools/contrast/contrast.py ratio "#98ABC1" "#FFFFFF"` | Python 3.10+, standard library |
| `contrast.py palette` | Every colour of a palette file against its background; `--pairs` for series that must be told apart | `python tools/contrast/contrast.py palette palette.json [--min 3] [--pairs]` | same |
| `contrast.py scan` | Colours found in `.css`, `.html`, `.svg`, `.sty`, `.tex`, `.cls`: CSS rules and inline styles, `<font color>`, SVG text and shapes, `\definecolor`, `\colorlet`, `\textcolor`, `\color`, `\colorbox` | `python tools/contrast/contrast.py scan styles.css notes.sty figure.svg` | same |

All three take `--json`. Exit codes: 0 all pass, 1 at least one FAIL, 2 usage or input error.

## Reading the output

- `PASS`/`FAIL` use the exact WCAG thresholds, with no rounding: 4.48:1 fails.
- Text uses 4.5:1, or 3:1 when the size is known to be large (18 pt, or 14 pt bold; 24 px or
  18.7 px bold in CSS).
- Shapes and lines in SVG use 3:1 and only `WARN`: decorative shapes are exempt, and the colour
  that matters is the one next to the shape, which the tool cannot know.
- SVG text and shapes with no `fill` or `stroke` of their own (or set to `inherit`) take it
  from the nearest enclosing `<g>`, `<svg>` or `<a>` that sets one, as an attribute or in
  `style="fill:..."`. Text with no fill anywhere is black, as browsers draw it. The background
  is the first `<rect>` when it covers the whole picture; its fill, too, may come from a `<g>`.
- Colours whose use is unknown (LaTeX definitions, CSS variables) `FAIL` below 3:1 and `WARN`
  between 3:1 and 4.5:1 ("large text or graphics only").
- `[background assumed]`: no background was found, so `--bg` (default white) was used. Check
  it against the real background.
- `-> try #xxxxxx`: the same hue, lighter or darker, aimed `--margin` (default 0.2) above the
  threshold. Ally has flagged a colour measured at 4.53:1, so a small margin avoids
  re-work. The suggestion changes only lightness; check that it still looks right.

## Palette files

- JSON of any shape: every string that parses as a colour is checked. A `bg` or `background`
  key sets the background for its group. Names like `bg`, `paper`, `tint`, `line`, `border`
  and `grid` are treated as backgrounds and skipped (`--skip REGEX` changes that).
- Text: one colour per line, with an optional name (`ink #24384B`, `#24384B ink`,
  `ink: #24384B`). Lines starting with `%`, `//` or `;` are comments.

## What it cannot check

Text drawn inside pictures (PNG, JPG, screenshots, slides saved as images), gradients,
transparency, colours set by scripts, by class rules in an SVG `<style>` block or inherited
from another file, and whether colour is the only way a meaning is shown. For pictures, sample
the two colours with a colour picker and use `ratio`.

## Test

```
python tools/contrast/tests/run.py
```
