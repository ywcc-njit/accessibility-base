# service: the intake service

Someone shares a Google Drive folder with one address and gets a report, and corrected copies of
their Word and PowerPoint files, back in a new subfolder of that folder. Design: [design/intake-service.md](../design/intake-service.md). Agents working on an
instructor's materials do not need this folder.

**The report needs no model and no person.** Corrected copies are optional: a person starts a Claude
Code session that proposes them, and approves them before they go out
([CORRECTIONS.md](CORRECTIONS.md)). The service itself never calls a model. Other kinds of files get
the report only.

| File | What it does |
| --- | --- |
| `runner.py` | The program: `sign-in`, `run`, `status`, `waiting`, `apply`, `approve`, `report-only`, `release`, `close`, `clean`, and each step alone (`find`, `prepare`, `work`, `deliver`). `--help` explains them. |
| `check_google.py` | Tests the design's assumptions about Google on a real test group and folder. |
| `google_client.py` | Gmail and Drive calls, and the sign-in. |
| `jobs.py` | Job state (SQLite) and the lock. |
| `files.py` | Which files are checked or skipped, safe names, unpacking zips, screening for student records. |
| `checks.py` | Runs the checkers in `tools/` and puts their results in one form. |
| `corrections.py` | The request to whoever proposes corrections, the form of the answer, and how it is applied to a copy. |
| `CORRECTIONS.md` | What a session does when it is told to "process the waiting jobs". |
| `report.py` | Writes `Report.docx`, the register and the checkers' output. |
| `config.py`, `config.example.toml` | Settings. |
| `emails/` | The text of every e-mail. |
| `tests/run.py` | Offline tests with a stand-in for Gmail and Drive. |

Needs Python 3.11 or newer. The service itself uses only the standard library. The checkers need
pypdf (PDF) and Node with the packages in [tools/html](../tools/html/README.md) (HTML). When one is
missing, the report says "Not checked", with the reason; without pypdf, PDFs are left out.

## Set up

Steps 1 to 4 are for the person who owns the accounts. An agent must not do them.

1. **A folder for secrets**, outside every repository, such as `C:\Users\you\a11y-intake`. The
   tools refuse a config, token or data folder inside a repository.
2. **The group** (groups.google.com). Who can post: anyone in the organization. Who can view
   conversations, and who can view members: group managers. Who can join: only invited people.
   Add the service's account as a member, with its subscription set to "Each email".
   **Every member can open every shared folder**, so keep the list short.
3. **The Cloud project** (console.cloud.google.com), under the organization. Turn on the Gmail API
   and the Google Drive API. In Google Auth Platform, set the audience to **Internal**. "External"
   in testing loses its sign-in after 7 days.
4. **The OAuth client**: Google Auth Platform > Clients > Create client > **Desktop app**. Download
   the JSON into the folder from step 1 as `client.json`.
5. **The config**: copy `config.example.toml` into that folder as `config.toml` and edit it.
6. **Sign in once**. A browser opens; sign in as the service's account and approve:

   ```powershell
   python service/runner.py sign-in --config C:\Users\you\a11y-intake\config.toml
   ```

   It asks for: reading mail, drafting and sending mail, and full Drive access. Drive has no
   smaller permission that covers folders other people share.
7. **Test the assumptions**. From another account, share a folder of invented materials with the
   group as Editor, with "Notify people" on. Then:

   ```powershell
   python service/check_google.py --config C:\Users\you\a11y-intake\config.toml
   ```

   With `--mail-to ADDRESS --go` it also adds a test subfolder and sends up to two test e-mails.

To send as the group, add its address in Gmail > Settings > Accounts > "Send mail as", then set
`send_as = "group"`. Until then mail comes from the account, with Reply-To set to the group.

## Run

```powershell
python service/runner.py run --config C:\Users\you\a11y-intake\config.toml
python service/runner.py run --config C:\Users\you\a11y-intake\config.toml --go
```

Without `--go` it reads mail and Drive, downloads into `data/dry-run`, and prints the e-mails and
uploads it would make. It sends, uploads and records nothing.

Start `run --go` on a schedule (every 30 minutes in Windows Task Scheduler). Only one run works at
a time. Exit codes: 0 fine, 1 a job needs a look, 2 settings or sign-in, 3 another run is going.
**A failed sign-in cannot be e-mailed**, because mail needs the sign-in: watch for exit code 2.

## Corrected copies

Set `mode = "session"` under `[corrections]` in the config. Then a job with Word or PowerPoint files
that need work stops after the checks, and the admins get an e-mail. Its state is `waiting` (for
proposals), then `review` (for a yes), then `validated`; the next `run --go` delivers it. The steps
are in [CORRECTIONS.md](CORRECTIONS.md).

What keeps this safe:

- The proposal is a short list in a fixed form. Only `tools/word/fix_docx.py` and
  `tools/powerpoint/fix_pptx.py` write files, and only copies.
- A copy is refused when its words differ from the original, or when the checker finds a kind of
  problem that the original did not have. Links are not allowed in proposed text.
- `approve` checks that the copies are the ones `apply` made and that the originals are unchanged.

**File contents go to the model's provider** in such a session. Settle that with your institution
before real materials are used, and say so to the people who share.

A requester with a waiting job is not served again until it is done, so look at `waiting` often.

## When a job stops

`runner.py status` lists the jobs. The admins get one e-mail per held or failed job.

| State | Meaning | What to do |
| --- | --- | --- |
| `held`, over the limits | More files or megabytes than the config allows | `release CODE` to do it anyway, or `close CODE` |
| `held`, any other reason | The requester or the sharing is not as it should be | Look at the folder. `close CODE`, or put the sharing right and `release CODE`. Releasing lifts only the size limit; the other checks run again |
| `waiting`, `review` | Corrections are to be proposed, or approved | [CORRECTIONS.md](CORRECTIONS.md), or `report-only CODE` |
| `failed` | The requester was told, where there was something to tell | Sharing the folder again starts a new job |
| trouble, try n | Google or the network had a problem | Nothing; the next run tries again, up to `attempts` |

A folder that is shared or linked again starts a new job only if its files changed.

## Zip archives

A `.zip` in the folder is unpacked on this machine, and each file in it is treated like any other:
it is screened, it counts towards the limits, and the report names it by its place, such as
`Old handouts.zip/Unit 1/notes.docx`. The zip in Drive is not touched, and nothing is unpacked there.

Left out, with the reason: archives with a password, damaged ones, those with more than 2,000
entries, archives inside archives, and other kinds (`.7z`, `.rar`, `.tar`, `.gz`). An archive that
unpacks to more than the size limit puts the job on hold, like a folder that is too large.

## Privacy

- `data/` holds downloaded materials. Run `clean --go` on a schedule: it deletes job folders and
  file names `retention_days` after a job ended. The dry-run folder goes too.
- Files that look like student records are deleted from the machine as soon as they are found. The
  screening reads names and text and **can miss some**, scans above all.
- What `run --go` prints holds job codes and counts, no names. A dry run prints whole e-mails: do
  not save its output.

## Not built yet

Corrected copies of HTML, notebooks, captions and tagged PDFs; proposals through the Claude API;
replies and second rounds; the weekly e-mail; and a warning before a sign-in expires.

## Tests

```sh
python service/tests/run.py               # under a minute, three parts at a time, no network
python service/tests/run.py corrections   # one part; a wrong name lists them
```

The stand-in shows that the runner's logic holds, including a stop before and after every single
write. It cannot show how Google behaves: that is what `check_google.py` is for.
