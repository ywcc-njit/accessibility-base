# tools/pdf

Check and repair PDFs. All four tools need only Python 3.10+ and `pypdf`. None of them uses the
network, and none of them claims PDF/UA or WCAG conformance: they check that structure is
present, not that it is right ([knowledge/limits.md](../../knowledge/limits.md)).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `check_pdf.py` | Ally-style structural check: opens, real text (not a scan), tagged, language, title and DisplayDocTitle, headings present / start at H1 / no skipped levels / at most six, every Figure with `/Alt` (and no placeholder or file-name descriptions), every Formula described, every Table with TH cells, fonts embedded with Unicode mapping, pages tied to the tag tree, tab order, bookmarks, local-file links, leftover placeholders (TODO, `??`, "Alternative text missing"), custom tags mapped to standard ones. Resolves `/RoleMap`, so LaTeX's `section` counts as H1. | `python tools/pdf/check_pdf.py FILE.pdf [...] [--json] [--pages] [--brief] [--strict]` | pypdf |
| `structdump.py` | Prints the tag tree: document facts, structure types with their standard mapping, the tree with page numbers, `/Alt`, `/ActualText`, table attributes, and (with `--text`) the text inside each element, for reading-order review. `--roles Figure,Formula` lists just the descriptions. | `python tools/pdf/structdump.py FILE.pdf [--text] [--roles Figure,Formula] [--rolemap] [--json]` | pypdf |
| `fix_tags.py` | Repairs an already-tagged PDF without touching what is drawn: sets language, title (Info and XMP) and DisplayDocTitle; turns browser-printed math Figures into Formulas (`--formula-prefix`); demotes extra H1s (`--single-h1`); unwraps empty Figure wrappers (`--unwrap-figures`); exports every Figure and Formula description to JSON and applies edited ones (`--export-alts`, `--alts`). Dry run unless `--go`; verifies every page's content stream is byte-identical after writing. | `python tools/pdf/fix_tags.py IN.pdf [options] [-o OUT.pdf] --go` | pypdf |
| `fidelity.py` | Compares the words of an original PDF (page range) with a re-typeset one: missing runs, added runs, first and last prose line of every original page, and a list of must-keep phrases. | `python tools/pdf/fidelity.py ORIGINAL.pdf NEW.pdf --pages 3-12 [--ignore REGEX] [--phrases FILE]` | pypdf; uses `pdftotext` if on PATH |

Exit codes for all four: 0 pass (or nothing to do), 1 issues found, 2 usage or input error.
`check_pdf.py` fails only on `fail` results; `--strict` also fails on warnings.

## Reading `check_pdf.py` output

Each line is `status [severity] check: detail`.

- **severity** is Ally's for checks on Ally's list (`severe`, `major`, `minor`) and `extra` for
  checks that catch problems seen in practice but that Ally does not list.
- **fail** must be fixed before posting. **warn** needs a look: a short description may be fine,
  a font that is not embedded may be a standard one. **info** is information, for example how
  many formula descriptions are TeX source.
- `formula-speech` counts descriptions that contain TeX commands. Ally accepts them; they read
  poorly aloud ([playbooks/math.md](../../playbooks/math.md)).
- A PASS says the structure is present. It says nothing about whether the descriptions are
  correct, the reading order is right, or the colours have enough contrast.

## Typical use

```sh
python tools/pdf/check_pdf.py build/notes.pdf                      # one file
python tools/pdf/check_pdf.py pdf/*.pdf --brief                    # a folder, problems only
python tools/pdf/check_pdf.py notes.pdf --json > notes.check.json  # evidence for the register
python tools/pdf/structdump.py notes.pdf --roles Figure,Formula    # review the descriptions
python tools/pdf/fix_tags.py deck.pdf --formula-prefix "Mathematical expression: " \
    --single-h1 --unwrap-figures --lang en-US -o deck-fixed.pdf --go
python tools/pdf/fix_tags.py notes.pdf --export-alts notes.alts.json   # then fill in new_alt
python tools/pdf/fix_tags.py notes.pdf --alts notes.alts.json -o notes-described.pdf --go
```

The playbooks say when to use which: [latex-to-tagged-pdf](../../playbooks/latex-to-tagged-pdf.md),
[pdf-without-source](../../playbooks/pdf-without-source.md), [math](../../playbooks/math.md).

## Install

```sh
python -m pip install -r tools/pdf/requirements.txt
python tools/pdf/tests/run.py        # 23 cases, builds its own tiny PDFs; expect "23 of 23 cases pass."
```

Tested with pypdf 4.0.0 and 6.18.1 on Python 3.12. Poppler's `pdftotext` (optional, for
`fidelity.py`) and `pdftoppm` (for page renders in the playbooks) come with TeX Live on Windows
or with the `poppler-utils` package elsewhere.

## Known limits

- Text extraction is pypdf's. A PDF whose fonts lack a Unicode mapping can show garbled or no
  text here and in Ally alike; `fonts` and `text` flag it.
- Pages are tied to tags through `/StructParents`; content on a tagged page that sits outside
  any marked content (untagged text) is not detected. Read `structdump.py --text` against the
  page to find it.
- Contrast is not checked here: see `tools/contrast/`.
- For PDF/UA conformance use veraPDF or PAC; for what a reader hears, a screen reader.
