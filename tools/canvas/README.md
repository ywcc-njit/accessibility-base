# tools/canvas

Read Canvas rich content for accessibility problems, and replace course files without breaking
links. Playbook: [canvas-publishing](../../playbooks/canvas-publishing.md).

| Tool | What it does | Command | Needs |
| --- | --- | --- | --- |
| `check_pages.py` | Read-only. Fetches pages, assignments, discussions, announcements, the syllabus and quiz descriptions, and checks heading levels (start at h2), image alt text, link text, table headers, iframe titles, inline colour contrast, typed lists, colour-only wording; lists embedded recordings. Also checks saved HTML offline. | `python tools/canvas/check_pages.py --course ID [--json] [--strict]` or `--html body.html` | Python 3.10+, standard library; host and token for `--course` |
| `replace_file.py` | Uploads a fixed file over an existing course file (same folder, same display name, `on_duplicate=overwrite`), then verifies name, folder, bytes, visibility and that the old file id resolves to the new file. Dry run unless `--go`. | `python tools/canvas/replace_file.py --course ID fixed.pdf --file-id OLD_ID [--go] [--check-modules]` | same, host and token |
| `canvas_client.py` | Shared minimal client (pagination, upload, download). Not run directly. | | |

## Credentials

- Host: `--host` or `CANVAS_HOST` (for example `canvas.example.edu`).
- Token: `CANVAS_TOKEN`, or `--token-file PATH` (the file may hold `NAME=token`). Create it under
  Canvas > Account > Settings > New access token; the instructor does this, not the agent.
- The token is sent only to the Canvas host (never to the file-storage host a download redirects
  to), never printed, and removed from error messages. Keep token files out of every repository.

## Exit codes

`check_pages.py`: 0 no FAIL (and no WARN with `--strict`), 1 issues, 2 usage, input or Canvas
error. `replace_file.py`: 0 plan printed or replacement verified, 1 a verification failed, 2
usage, input or Canvas error.

## What they establish, and what not

- `check_pages.py` covers what Ally checks in HTML (image alt, headings starting at the right
  level, text contrast) and most of what Canvas's own accessibility checker reports (table
  header scope, captions, list structure, alt equal to a file name). `--strict` makes its WARNs
  count, which is what it takes to reach 0 in the Canvas checker. It does not read files linked
  from the page, quiz questions, colours set by the theme, or text inside images, and it is not
  an Ally score.
- `replace_file.py` establishes that Canvas holds exactly the local bytes under the old name, and
  that the old id still leads to them. It does not prove what a student sees: open the page in
  Student View.

## Test (offline)

```
python tools/canvas/tests/run.py
```

`check_pages.py` runs on `tests/samples/*.html`; `replace_file.py` runs against an in-memory
stand-in for Canvas. The tests never contact a server.
