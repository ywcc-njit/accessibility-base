# service: the intake service

Someone shares a Google Drive folder with one address and gets a report back in a new subfolder of
that folder. Design: [design/intake-service.md](../design/intake-service.md). Agents working on an
instructor's materials do not need this folder.

**Today it checks and reports. It does not fix files**: that part (milestone 2, the agent) is not
built.

| File | What it does |
| --- | --- |
| `runner.py` | The program: `sign-in`, `run`, `status`, `release`, `close`, `clean`, and each step alone (`find`, `prepare`, `work`, `deliver`). `--help` explains them. |
| `check_google.py` | Tests the design's assumptions about Google on a real test group and folder. |
| `google_client.py` | Gmail and Drive calls, and the sign-in. |
| `jobs.py` | Job state (SQLite) and the lock. |
| `files.py` | Which files are checked or skipped, safe names, screening for student records. |
| `checks.py` | Runs the checkers in `tools/` and puts their results in one form. |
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

## When a job stops

`runner.py status` lists the jobs. The admins get one e-mail per held or failed job.

| State | Meaning | What to do |
| --- | --- | --- |
| `held`, over the limits | More files or megabytes than the config allows | `release CODE` to do it anyway, or `close CODE` |
| `held`, any other reason | The requester or the sharing is not as it should be | Look at the folder. `close CODE`, or put the sharing right and `release CODE`. Releasing lifts only the size limit; the other checks run again |
| `failed` | The requester was told, where there was something to tell | Sharing the folder again starts a new job |
| trouble, try n | Google or the network had a problem | Nothing; the next run tries again, up to `attempts` |

A folder that is shared or linked again starts a new job only if its files changed.

## Privacy

- `data/` holds downloaded materials. Run `clean --go` on a schedule: it deletes job folders and
  file names `retention_days` after a job ended. The dry-run folder goes too.
- Files that look like student records are deleted from the machine as soon as they are found. The
  screening reads names and text and **can miss some**, scans above all.
- What `run --go` prints holds job codes and counts, no names. A dry run prints whole e-mails: do
  not save its output.

## Not built yet

The agent and its fixes, replies and second rounds, the weekly e-mail, the spending limits, and a
warning before a sign-in expires.

## Tests

```sh
python service/tests/run.py        # about 15 seconds, no network
```

The stand-in shows that the runner's logic holds, including a stop before and after every single
write. It cannot show how Google behaves: that is what `check_google.py` is for.
