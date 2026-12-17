# tools/html

Browser checks for HTML course notes, slide decks, notebook exports and Canvas page HTML.
The playbook that uses them is [playbooks/html-notes-and-slides.md](../../playbooks/html-notes-and-slides.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `audit.cjs` | axe-core (WCAG 2.0/2.1/2.2 A and AA rules plus best practice) in a real browser, in every state it visits: each viewport, each slide of a deck, revealed answers, named states such as a reading view. Adds checks axe lacks: sideways scrolling at 320 px, `aria-labelledby`/`aria-describedby` pointing at missing ids, duplicate ids, broken in-page links and images, placeholder or file-name alt text, alt text that repeats the heading. Counts axe's "needs review" results without passing them. | `node audit.cjs page.html` / `node audit.cjs --deck --reveal 'button[aria-expanded="false"]' --state "reading=click:#reading-view" deck.html` | Node 18+, Playwright, axe-core, Chrome or Edge |
| `keyboard.cjs` | Operates the page with the keyboard: Tab reaches every control with no trap; focus is visible (screenshots with and without focus) and not hidden; Enter/Space/arrows do something; sliders keep focus; dialogs take focus, keep it (modal), close on Escape and return it. With `--deck`: arrow keys change slides, a live region announces it, Space on a button does not turn the slide, single-letter shortcuts can be switched off. | `node keyboard.cjs notes.html` / `node keyboard.cjs --deck --each-slide deck.html` | as above |
| `print_pdf.cjs` | Prints a page to a tagged PDF (`tagged: true`, bookmarks), after opening `<details>`, firing `beforeprint`, setting `<figure role="group">` and labelling each MathML formula "Mathematical expression: <alttext>" so `tools/pdf/fix_tags.py --formula-prefix` can retag it as Formula. Refuses a page with no title or language. Then reads the PDF: tagged, language, title, heading sequence, Figures without alt, page count. | `node print_pdf.cjs notes.html notes.pdf` | as above (no axe) |
| `release_gate.py` | Refuses a release unless every file has a passing `audit.cjs` report (and `keyboard.cjs` for files given with `--keyboard`) for its exact bytes, and for every stylesheet, script and image the page loaded. Writes a release record with `--manifest`. | `python release_gate.py --report qa/audit.json --report qa/keyboard.json --keyboard deck.html notes.html deck.html` | Python 3.10+ |

Shared code is in `common.cjs`. Every tool prints a summary by default and JSON with `--json`;
`audit.cjs` and `keyboard.cjs` also write their JSON report to a file with `--out`. Exit codes:
0 all checks pass, 1 issues found, 2 usage or setup error. None of them change the files checked;
`print_pdf.cjs` writes only the PDF you name.

## What a pass means, and does not

- `audit.cjs` covers what axe-core can test automatically plus the extra checks above. It
  cannot say whether alt text is right, whether the reading order makes sense, or whether
  the contrast cases axe lists as "needs review" pass. Those are counted in the summary;
  measure them with `tools/contrast/` or by hand.
- `keyboard.cjs` checks that each key does *something*, not the right thing, and that a live
  region changed, not what a screen reader says. Try the deck yourself.
- `print_pdf.cjs` checks tags exist. Chrome tags math as Figure, not Formula: run
  `python tools/pdf/fix_tags.py OUT.pdf --formula-prefix "Mathematical expression: " --go`
  ([playbooks/math.md](../../playbooks/math.md)). Table header scope and reading order are not
  checked here: run `python tools/pdf/check_pdf.py OUT.pdf`, look at the pages, and use a PDF/UA
  validator before saying anything about the PDF. `tests/run.py` runs this whole route on the
  notes template when pypdf is installed.
- `release_gate.py` exit 0 means "the automated checks ran on these exact files and passed".
  See [knowledge/limits.md](../../knowledge/limits.md) for how to word results.

## Useful options

| Option | Tool | Use |
| --- | --- | --- |
| `--viewports 1280x900,390x844,320x900` | audit | Default is 1280x900 and 320x900 (WCAG reflow is tested at 320 CSS px). |
| `--deck`, `--next key:ArrowRight` or `--next click:#next` | audit | Walk the slides until the page stops changing. |
| `--reveal SELECTOR` | audit | Click every visible match (in a deck, on every slide) and scan again. Use a selector that matches only the unrevealed state, such as `button[aria-expanded="false"]`. |
| `--state "NAME=click:#id; press:Escape"` | audit | Scan an extra state (reading view, an opened panel). Steps: `click`, `press`, `focus`, `check`, `uncheck`, `fill:SEL=VALUE`, `select:SEL=VALUE`, `wait:MS`, `waitfor:SEL`. |
| `--fragment` | audit | The file is an HTML fragment, such as a Canvas page body. It is wrapped in a page whose `h1` is the file name, as Canvas shows the page title as the `h1`; content headings must start at `h2`. |
| `--offline` | audit | Block and report requests to other hosts (CDN scripts, fonts). |
| `--require-math-labels` | audit | Fail when a `<math>` has no `alttext` or `aria-label` (needed for the tagged PDF route). |
| `--ignore RULE` | audit | Waive an axe rule; the waiver is printed and recorded in the report. Say why in the register. |
| `--each-slide`, `--slide SELECTOR` | keyboard | Check controls on every slide; how to find the visible slide (default `[aria-roledescription="slide"], .slide`). |
| `--shortcut-off "click:#settings; uncheck:#letter-keys"` | keyboard | Steps that turn single-letter shortcuts off, so the check can confirm they stop. |
| `--skip SELECTOR` | keyboard | Do not press keys on these controls (print, download, reset everything). |
| `--css FILE`, `--footer TEXT`, `--title`, `--lang` | print_pdf | Extra print CSS; a footer with page numbers; set title or language when the page lacks them. |

Paths to Playwright, axe-core and the browser come from options or environment variables:
`PLAYWRIGHT_MODULE` (a `playwright` folder), `AXE_PATH` (an `axe.min.js`), `--browser-channel`
or `BROWSER_CHANNEL` (`chrome`, `msedge`, `bundled`), `--browser-path` or `BROWSER_PATH`. With
none given, the tools use `node_modules` here and try Playwright's Chromium, then Chrome, then Edge.

## Install

`python tools/setup/check_setup.py --need html` says what is missing here (Node.js, these
packages, a browser) and prints the commands below with this library's paths
([playbooks/setup.md](../../playbooks/setup.md)).

**Node.js first.** Many faculty machines do not have it. Check with `node --version`; it must be
18 or newer. If it is missing, ask the instructor before installing it, because it is a
system-wide install:

- Windows: `winget install OpenJS.NodeJS.LTS`, then open a new terminal.
- macOS: `brew install node`, or the installer from [nodejs.org](https://nodejs.org/).
- Without admin rights: the portable zip from nodejs.org, unpacked anywhere. Put its folder on
  `PATH` for the session.

**Until Node is installed, check by hand and say so.** Open the page in a browser and check:

- `<html lang>` and `<title>`;
- one `h1`, with no skipped levels;
- alt text on every `img`;
- `th` cells in every data table;
- link text that makes sense on its own;
- colours, measured with `tools/contrast/contrast.py scan PAGE.html`;
- no sideways scrolling at 320 px wide;
- every control reachable and usable with Tab, Enter, Space and Escape.

Record "audit.cjs not run (no Node)" in the register. A by-hand check is not a substitute for
the audit.

Then:

```sh
cd tools/html
npm install                        # axe-core and playwright, from package.json
npx playwright install chromium    # optional: skip it if Chrome or Edge is installed
python tests/run.py                # about a minute; prints PASS/FAIL per case
```

If `npm` is not available but Node and a Playwright install are, point the tools at them:
`PLAYWRIGHT_MODULE=/path/to/node_modules/playwright AXE_PATH=/path/to/axe.min.js node audit.cjs ...`.
`NODE` tells `tests/run.py` which `node` to run. Keep `node_modules/` out of git (`.gitignore` here does).

## Report format (for `release_gate.py` and the register)

`audit.cjs --out` and `keyboard.cjs --out` write
`{"tool", "generatedAt", "files": [{"path", "sha256", "resources": [{"path", "sha256"}], "pass", "issues": [...]}]}`.
`audit.cjs` adds `needsReview` (axe rule id: node count), `states`, `headings`, `images` and `math`
per file. Keep the reports next to the register as evidence; a report is valid only for the
hashes it records.
