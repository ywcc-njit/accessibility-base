# tools/powerpoint

Checks PowerPoint presentations, fixes their mechanical problems from a plan, and exports them to
tagged PDF. Playbook: [powerpoint](../../playbooks/powerpoint.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `check_pptx.py` | Presentation title, language, slide titles, reading order, alt text, tables, typed lists, links, contrast (through layout, master and theme), text size, empty placeholders, media, self-advancing slides | `python tools/powerpoint/check_pptx.py FILE.pptx [--json] [--strict] [--lang en] [--min-size 12]` | Python 3.10+, standard library |
| `fix_pptx.py` | Writes a plan of what can be fixed, then applies the filled-in plan to a new file: titles, alt text, decorative marks, header rows, reading order, text colour, language | `python tools/powerpoint/fix_pptx.py FILE.pptx --export-plan PLAN.json`, then `--plan PLAN.json [--go]` | Python 3.10+, standard library |
| `export_pdf.ps1` | Tagged PDF through PowerPoint, on a temporary copy, with a timeout | `powershell -NoProfile -ExecutionPolicy Bypass -File tools/powerpoint/export_pdf.ps1 FILE.pptx [OUT.pdf] [-Json] [-Force]` | Windows, desktop PowerPoint, closed; a signed-in user |

## check_pptx.py

- `FAIL` must be fixed. `WARN` is fixed, or judged on the slide and written down as a false alarm.
- **Reading order** is the drawing order: what lies at the back is read first.
- **Contrast** follows colour and size from the text through the shape, layout, master and theme,
  and works out what is behind the text. Over a picture, gradient, transparent or partly covered
  background it says `contrast-unknown`. It does not follow table styles, and it does not look
  inside charts or SmartArt.
- Exit codes: 0 pass, 1 issues found, 2 usage or input error (missing file, `.ppt`, password).

## fix_pptx.py

- It never changes the original. Without `--go` it lists the changes and writes nothing. If any
  item is refused, nothing is written.
- Every value in the plan starts as `null`, "leave it alone". `--help` explains each key.
- `title.from` turns a text box into the slide's real title and writes its inherited look into it,
  so the slide looks the same. `title.offslide` adds a title above the slide, as PowerPoint's own
  "Add Hidden Slide Title" does.
- Reading order is also stacking order, so it refuses to swap overlapping objects.
- `header_row` can change how a table looks: its style may format the first row.
- `recolor_text` changes colours written as hex values. Theme colours are changed in PowerPoint.

## export_pdf.ps1

PowerPoint runs as one program, so a script would share the window of someone using it. The script
therefore refuses to run while PowerPoint is open. Exit codes: 0 exported, 1 failed or timed out,
2 usage or input error.

## Test

```
python tools/powerpoint/tests/run.py                  # also runs export_pdf.ps1 if PowerPoint is installed and closed
python tools/powerpoint/tests/run.py --no-powerpoint
```
