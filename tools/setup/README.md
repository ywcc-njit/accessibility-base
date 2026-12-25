# tools/setup

Finds out which programs and packages the other tools need for a set of materials, and which are
missing. Playbook: [setup](../../playbooks/setup.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `check_setup.py` | Looks at the file types in the materials folder, works out the areas they need (pdf, latex, html, word, powerpoint, notebooks, captions, contrast, canvas), and checks each program or package those areas use: Python 3.10+, pypdf, Node.js 18+, the HTML tools' npm packages, Chrome or Edge, TeX Live 2025+, Poppler, Microsoft Word, PowerPoint, nbconvert. For anything missing it gives the install command for this platform, whether it needs administrator rights, the rough size, and the order to install in. | `python tools/setup/check_setup.py FOLDER [--need AREAS] [--json] [--path DIRS]` | Python 3.10+, standard library |

It changes nothing, installs nothing and uses no network. Installing is the agent's job, with the
instructor's yes for each item ([playbooks/setup.md](../../playbooks/setup.md)).

## Reading the output

| Status | Meaning | What to do |
| --- | --- | --- |
| `ok` | found and new enough | nothing |
| `MISSING` | not found | install it, after asking |
| `OUTDATED` | found, too old (Node before 18.3, TeX Live before 2025, pypdf before 4.0) | install a current version |
| `OFF-PATH` | installed, but this shell's PATH does not have it: the shell started before the install | start a new terminal or agent session, or call the program by its full path |
| `UNTESTED` | found, but not what the library was tested with (MiKTeX instead of TeX Live) | build the LaTeX template once; install TeX Live if tagging fails |
| `optional` | only some jobs use it (Poppler for page renders, nbconvert for notebook export) | install when the job needs it |

Exit codes: 0 everything required is ok (optional and untested items do not count), 1 something
required is missing, outdated or off the PATH, 2 usage or input error.

- **Areas.** With a folder, only the areas its files need: `.tex` means latex, `.html` means html
  and contrast, `.docx` means word, `.pptx` means powerpoint, `.ipynb` means notebooks (whose HTML exports need the html
  tools), `.vtt`/`.srt` means captions. `--need canvas,pdf` adds areas; `--need all` checks
  everything (useful to set up one machine that does the work for several courses). No folder and
  no `--need` also means everything.
- **Python** is the interpreter that runs the check. If `python --version` itself fails, nothing
  here can run: install Python first ([playbooks/setup.md](../../playbooks/setup.md), step 1).
- **pypdf** is installed into that same interpreter. Where that Python refuses pip installs
  (Homebrew's Python, many Linux systems), the command creates `.venv` in the library folder
  instead; then run every Python tool with `.venv`'s python.
- **The HTML packages** are found in `tools/html/node_modules`, or through `PLAYWRIGHT_MODULE` and
  `AXE_PATH`. **The browser** through `BROWSER_PATH`, Chrome or Edge in their usual folders, or
  Playwright's own Chromium.
- **Word** is found through its automation registration on Windows (`Word.Application`). Word
  cannot be installed by an agent: it comes with the instructor's Microsoft 365 account.
- `--path DIRS` looks only in those folders, not on PATH or in the usual install locations. The
  tests use it with fake programs; it also checks a PATH that differs from this shell's.

## What it cannot check

Whether an install will work (administrator rights, a managed laptop, a proxy), and whether the
tools work end to end. After installing, run each area's `tests/run.py`; the checker lists them.

## Test

```
python tools/setup/tests/run.py
```
