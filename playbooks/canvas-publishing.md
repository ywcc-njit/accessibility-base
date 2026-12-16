---
name: canvas-publishing
description: Get accessible files and page content into Canvas without breaking links, then verify with the Canvas checker, Ally and Student View.
applies_to: Canvas course files, pages, assignments, discussions, the syllabus page, quiz text; replacing published files; staging in unpublished folders
tools: tools/canvas/replace_file.py, tools/canvas/check_pages.py, tools/canvas/canvas_client.py, tools/html/audit.cjs
---
# Publishing to Canvas

## When to use

The accessible versions are ready and checked locally (the format playbooks), and they must
replace what students see in Canvas. Or Canvas page content itself (pages, assignments,
discussions, syllabus) needs fixing.

Every upload and every Canvas change needs the instructor's approval first: a dry run, then
`--go`. The agent never posts announcements (they email students) and never edits a quiz that
has submissions without asking.

## Done means

1. Each replaced file was uploaded over the old one, same folder and display name, and
   `replace_file.py --go` reported PASS for: name kept, folder, bytes on Canvas equal the local
   file, old id resolves to the new file, visibility as before.
2. Changed page bodies pass `python tools/canvas/check_pages.py --course ID --strict`, or each
   remaining WARN is recorded with a reason.
3. Canvas's own accessibility checker shows no issues on the changed items (run by the instructor,
   or by an agent with browser access).
4. In Student View, every changed page opens, every replaced file opens or downloads, and nothing
   intended for students sits in a hidden, locked or unpublished place.
5. The instructor read Ally's scores for the changed items after Ally rescanned, and the register
   holds the before and after numbers with dates, or says "not checked in Ally".
6. The fixes also exist in the sources (repository, local files). Nothing was fixed only in Canvas.

## Steps

1. **Access.** The instructor creates an API token (Account > Settings > New access token) and
   sets it for the session: `CANVAS_HOST` (for example `canvas.example.edu`) and `CANVAS_TOKEN`, or
   a token file outside every repository passed with `--token-file`. Agree what may be changed.
2. **Back up and measure.**
   ```
   python tools/canvas/check_pages.py --course ID --json --save-html backups/pages-before > reports/pages-before.json
   ```
   `--save-html` keeps every page body as it was, for comparison or restoring. Download each file
   you will replace into `backups/` too.
3. **Replace files in place.** For each file:
   ```
   python tools/canvas/replace_file.py --course ID "Week 3 notes.pdf" --file-id 12345
   python tools/canvas/replace_file.py --course ID "Week 3 notes.pdf" --file-id 12345 --go --check-modules
   ```
   The first command is a dry run: show its plan to the instructor. With `--go` it uploads into the
   same folder under the same display name with `on_duplicate=overwrite` and verifies the result.
   Canvas gives the upload a new id, but the old id then resolves to the new file, so links
   in pages and assignments that use the old id keep working. `--check-modules` lists module items
   still naming the old id; open them in Student View. Use `--folder "course files/Readings"`
   instead of `--file-id` to find the file by folder and name.
   - Same name and same type only. A `.docx` replacing a `.pdf` is a new file: upload it, relink
     every place by hand, and remove the old one with the instructor's approval.
   - Keep one format per document. A `.doc` next to the accessible `.docx` scored 53% in Ally.
4. **Fix page content** (pages, assignments, discussions, syllabus). Rules for Canvas HTML:
   - The item title is the page's h1. Headings in the body start at **h2**, without skipped levels.
   - Images: alt text, or the editor's "Decorative image" (`alt="" role="presentation"`), per
     [images-and-alt-text.md](images-and-alt-text.md).
   - Links say where they go: "Week 3 notes (PDF)", not "click here", a bare URL or a file name.
   - Data tables: a header row of `<th scope="col">` (and `scope="row"` for row labels) and a
     `<caption>`; layout tables get `role="presentation"` or become paragraphs.
   - Lists are real `<ul>`/`<ol>`, not paragraphs starting with "1." or "•".
   - Embedded video and forms: an `<iframe title="…">`, plus a direct link.
   - Colour: text colours pass 4.5:1 ([color-and-contrast.md](color-and-contrast.md)); nothing
     marked by colour alone.
   - Math: the editor's equation tool makes an image with the TeX as alt; see [math.md](math.md).
   Edit in the Canvas editor, or by the API (`PUT /api/v1/courses/ID/pages/URL` with
   `{"wiki_page": {"body": ...}}`; assignments and discussions likewise). By the API: save the body
   first, change only what is needed, read it back, and compare. For a deeper check of a body
   before pasting it, save it as a file and run
   `node tools/html/audit.cjs --fragment body.html`.
5. **Check the pages again:** `python tools/canvas/check_pages.py --course ID --strict`.
6. **Canvas's accessibility checker.** Ask the instructor to run it (the checker icon in the
   editor for one item; the course accessibility report where enabled). It reports what
   `check_pages.py` mostly covers: table header scope and captions, alt equal to a file name, list
   structure, headings not starting at h2, small-text contrast. Bring it to 0 for changed items.
7. **Student View.** Settings > View as Student. Open every changed page and download every replaced
   file. Leave Student View afterwards.
   - A locked (unpublished) folder hides everything inside it, and unlocking the top folder alone
     releases all its subfolders and files.
   - A hidden file is reachable only through a link; it does not show in Files. That is fine for
     files linked from pages.
8. **Ally.** Ally needs an interactive sign-in, so the agent cannot read it through the API. After
   Ally rescans (on its own schedule, sometimes hours), ask the instructor to open the Ally course
   report and read the scores of the changed items, and to add file-level descriptions for image
   files ([knowledge/ally.md](../knowledge/ally.md)). If an item stays flagged in the overview while
   its own feedback shows 100%, re-saving it in the editor refreshes the overview.
9. **Record** in the register: what was uploaded or changed, the verification output, Student View,
   Canvas checker and Ally results with dates, and what was not checked.

## Staging in an unpublished folder

To let the instructor review before students see anything, upload new files into a locked
(unpublished) folder, have them check the files there, then swap them in with step 3. For a set
of new files that belong together (transcripts, a reading pack), upload them into a locked folder
and release them by unlocking only the top folder, with the instructor's go-ahead.

## Checks

- `replace_file.py`: PASS lines for name, folder, bytes, old id, visibility; `WARN` for module items
  naming the old id. Exit 1 if any verification failed.
- `check_pages.py`: FAIL rules must be fixed; WARN rules (`table-header-scope`, `table-caption`,
  `list-structure`, `link-url`, `color-words`) are what Canvas's checker or a reviewer will report next.
- Neither shows an Ally score or what a student sees.

## Pitfalls

- **New name, new id, broken links.** Uploading the fixed file under another name leaves every
  link pointing at the old file. Overwrite under the same name in the same folder.
- **`replacement_attachment_id` can be empty** even when the old id redirects; GET the old id to
  verify (the tool does).
- **Module items needed re-pointing** after re-uploads in one course; check them every time.
- **Visibility can change on upload.** The tool restores locked, hidden and the lock dates; check
  in Student View anyway.
- **Fixes made only in Canvas drift from the sources.** Contrast fixes applied only to the course
  copies would have been undone by the next export. Change the source, rebuild, then upload.
- **Course copies do not update each other.** A fix in this term's course is not in the master
  course or the next term's copy; tell the instructor which courses were changed.
- **Uploaded HTML files download instead of displaying** (Canvas serves them as attachments), so
  an HTML deck cannot be embedded in a page with an iframe. Offer it as a download, and show a PDF.
- **The page sanitizer** removes `<style>` and `<script>` and some CSS properties. Renaming a page
  changes its URL slug.
- **Ally counts files as heavily as pages.** In one course, pages scored 99% and files 94%; most of
  the lost points were in uploaded files.
- **The Canvas editor's default red (#E03E2D) is 4.29:1** on white: large text only.
- **Fix every instance, not only the ones a reviewer names.** A reviewer named two of the five h4
  headings on a page; all five became h2. A scan of all pages then found no other page like it.

## Ask the instructor

- Approval of each dry-run plan before `--go`, and of every page body change.
- Whether originals are overwritten or kept as hidden copies; whether old formats (`.doc`) are removed.
- Unlocking folders, publishing items, and anything that notifies students.
- Reading Ally and running Canvas's checker, and sharing the numbers.

## What not to claim

- "Students can see it" without Student View.
- An Ally score nobody read, or "Ally will show 100%" before the rescan.
- That Canvas's checker passes because `check_pages.py` passes: they overlap, they are not the same.
