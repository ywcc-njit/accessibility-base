# tools/word

Checks Word documents, fixes what is mechanical, and exports them to tagged PDF. Playbooks:
[word-documents](../../playbooks/word-documents.md), [syllabus](../../playbooks/syllabus.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `check_docx.py` | Accessibility checks on a .docx: title, language, headings, alt text, table header rows, typed lists, blank-paragraph spacing, link text, contrast, content controls, colour-only cues, small text, font fallback, leftover notes and placeholders; optional evidence check of quotes. Stricter than Word's Check Accessibility. | `python tools/word/check_docx.py FILE.docx [--json] [--strict] [--lang en] [--allow-markers] [--quotes Q.txt]` | Python 3.10+, standard library only |
| `fix_docx.py` | Fixes from a plan, into a new file: title, language, headings (keeping their look), alt text, header rows, typed lists, text colour. Never changes wording. | `python tools/word/fix_docx.py FILE.docx --export-plan PLAN.json`, fill it in, then `--plan PLAN.json [--go] [--out NEW.docx]` | Python 3.10+, standard library only |
| `export_pdf.ps1` | Word → tagged PDF through Word itself, on a temporary copy, with a timeout, one retry, and cleanup of the Word instance it started. Refuses protected files and files that pull in outside parts. | `powershell -NoProfile -ExecutionPolicy Bypass -File tools/word/export_pdf.ps1 FILE.docx [OUT.pdf] [-Json] [-Force]` | Windows, Microsoft Word (desktop), a signed-in user |

## check_docx.py

- `FAIL` items must be fixed. `WARN` items are fixed, or judged on the rendered page and written
  down as a false alarm (for example a bold line that is not a heading).
- `--strict`: warnings count for the exit code and all text needs 4.5:1. Use it for syllabi
  (NJIT counts Word's warnings as failures) and before publishing anything.
- `--allow-markers`: draft mode. `[Fill in: …]`, `[added: …]`, `Please check:` and "Remove
  Before Posting" notes become INFO. The final check runs without it.
- `--quotes FILE`: evidence check. Each line of FILE is a quote (optionally `7: quote`) that must
  appear word for word in the document (spacing, curly quotes and dashes normalised). Used for
  the syllabus checklist, so that no item is credited on a quote that is not there.
- Exit codes: 0 pass, 1 issues found, 2 usage or input error (missing file, `.doc`, not a zip).
- What it establishes: the structure Word and Ally test for is present. What it does not: that
  alt text is right, that the reading order of floating objects is sensible, contrast inside
  pictures, or how the exported PDF is tagged (check that with `tools/pdf/`).

Calibration that shaped it: on a file with eleven planted problems, Word's Accessibility
Assistant reported two (missing alt text, low contrast). It did not report the missing header
row, merged cells, the skipped heading level, "click here", the untitled content control, the
floating image or the blank-paragraph spacing. This checker reports all of them.

## fix_docx.py

- `--export-plan` lists every paragraph, picture, table and typed list. `null` means "leave it alone".
  `--help` explains each key.
- A paragraph that becomes a heading gets the real Heading style, and its old font, size, colour and
  spacing are written into it, so the page should look the same. Compare the pages all the same.
- When anything in the plan is refused, nothing is written. A plan fits only the exact file it was
  exported from.
- Not handled: link text and other wording, theme colours, merged or nested tables, empty paragraphs,
  floating objects.

## export_pdf.ps1

- Default method `SaveAs2(pdf, wdFormatPDF)`. `-Method ExportAsFixedFormat` sets document
  structure tags and heading bookmarks explicitly. Both gave tagged PDFs with a language, the
  title from File > Info > Properties, bookmarks, and "display title" on in testing.
- A hidden Word has hung in practice (in `ExportAsFixedFormat`, and in long COM loops). The script
  runs Word in a child process, stops it after `-TimeoutSeconds` (default 120), and retries
  `-Retries` times (default 1). It stops only the Word instance it started, identified by process
  id and the `/Automation` flag; a Word you have open is never touched.
- Word often keeps running for a while after it is told to quit. The script waits 10 seconds,
  then stops its own instance and says so in a note. That is expected.
- Run one export at a time. When two start together, the script cannot tell which Word is its own and
  leaves a hidden WINWORD.EXE behind.
- It refuses to overwrite an existing PDF unless `-Force`.
- Exit codes: 0 exported, 1 failed or timed out, 2 usage or input error (no Word, `.doc`,
  protected file, outside parts).

## Install and test

```
python tools/word/tests/run.py            # builds tiny .docx files; runs export_pdf.ps1 if Word is installed
python tools/word/tests/run.py --no-word  # skip the Word export cases
```

`requirements.txt` lists `pypdf`, used only by the tests to confirm the exported PDF is tagged.
None of the tools needs python-docx.
