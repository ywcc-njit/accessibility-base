# Intake service: design

Status (2026-12-27): **milestones 1 and 2 (Word and PowerPoint) are built, and one job with invented
files went through on the real Google, from the share to the "Ready" e-mail.** What that did and did
not show is under [Tested against Google](#tested-against-google). Code and operation:
[service/README.md](../service/README.md). `service/check_google.py` tests the
assumptions about Google.

## Goal

A faculty member shares a Google Drive folder of course materials with one address. Later they
get an e-mail: accessible versions, a short report and any questions are in a new subfolder of
that same folder. They install nothing, fill in no form and need no GitHub account.

This serves people who will not run Claude Code or Codex themselves. The work is done with this
library's playbooks and tools.

**Not in scope:** Canvas edits, student work, judging whether someone complies, and video files
(caption files are in scope).

## What the faculty member does

1. Shares the folder with the group's address, as **Editor**, with "Notify people" on.
2. Gets a **Received** e-mail: the files found, and those skipped with the reason.
3. Gets a **Ready** e-mail: the link, a short summary, and questions if there are any.
4. Looks over the drafts and uses them. Replies to the e-mail to answer a question or ask for a
   change.

Sharing is the submission. Every result is a draft until its owner accepts it.

## Parts

| Part | What it does |
| --- | --- |
| **Google Group** | The one public address. Anyone at NJIT can post; only admins can read. |
| **Service account** | A dedicated NJIT Google account (a normal mailbox, not a Cloud "service account"). Member of the group, so it can open the shared folders and receives the mail. Sends the replies. |
| **Runner** | One Python program on one machine, started on a schedule. Uses the Gmail and Drive APIs, runs the checkers, and applies corrections to copies. |
| **Correction session** | A Claude Code session on that machine that a person starts. It proposes corrections and that person approves them. |

The runner uses the APIs directly, so there is no web app, no clasp and no results repository.
If NJIT blocks the APIs, see [Fallbacks](#fallbacks).

## How a job runs

```
share -> notification -> [runner] find -> check -> download -> Received e-mail
                                                      |
                                    checks -> requests -> [session] proposals
                                                      |
   Ready e-mail <- upload to subfolder <- [person] approve <- [runner] apply, check again
```

1. **Find.** Read new mail in the service account and take Drive folder ids from it. Use only the
   id: ignore the rest of the message.
2. **Check.** Open the folder through the Drive API. Find who shared it, or who owns it, from
   Drive, never from the e-mail. That person is the **requester** and must have an `@njit.edu`
   address. Otherwise hold the job for an admin.
3. **List and limit.** Apply the limits below. Skip unsupported and suspicious files, and keep
   the reasons.
4. **Download** into a new job folder and record each file's Drive id and SHA-256. Google Docs
   and Slides are exported to Word and PowerPoint.
5. **Send "Received".**
6. **Correct** the Word and PowerPoint files that need work. The runner writes a request for each: the
   problems, the text, the pictures. The session answers with a list of corrections in a fixed form.
   The runner applies the list to a copy. A person looks over the copies and approves.
7. **Validate.** The runner reruns the checkers on the copies, compares their words with the
   originals, confirms that the inputs are unchanged, and checks that the result files are the ones it
   expects.
8. **Upload** to a new subfolder, `Accessible versions (YYYY-MM-DD)`. Never replace, move or
   delete anything already in the folder.
9. **Send "Ready"**, or **"Could not finish"** with the reason, and close the job.

### Job states

`new` → `received` → `working` → `validated` → `delivered` → `closed`, plus `held` (needs an
admin) and `failed`. With corrections: `working` → `waiting` (for proposals) → `review` (for a
person's yes) → `validated`.

State is a small SQLite file on the runner's machine. The runner saves each step before starting
the next, so a restart continues where it stopped and never sends an e-mail twice. A lock allows
one run at a time.

### Replies

The runner matches a reply to its job by Gmail thread, then by the job number in the subject. It
accepts replies from the requester only; others are held for an admin. An accepted reply starts a
new round with the earlier register and answers, and delivers to a new dated subfolder.

## What is delivered

```
Accessible versions (2027-01-15)/
  Report.docx          one page: what changed, what passed, what was not checked, questions
  Corrected files/     same names and subfolders as the originals
  Details/             accessibility register and checker output
```

- **Decisions.** The file's owner is not there to answer, so the session makes the cautious choice and
  the report lists it as a draft. It never guesses facts, never changes wording, and never writes alt
  text that would give away an answer: those become questions in the report.
- **No source.** For a PDF without its source, the first version reports only, unless the PDF is
  already tagged and can be repaired. Re-typesetting is offered, not started.
- **Claims** follow [knowledge/limits.md](../knowledge/limits.md).

### Fit with this library's rules

Rule 4 in `AGENTS.md` says nothing leaves the machine without a yes for that action. Here,
sharing the folder is the yes for exactly two things: adding the dated subfolder, and e-mailing
the requester about that job. The group's description and the "Received" e-mail must say so.
Anything else still needs a yes. The session itself never uploads or sends.

## Which files

| Handling | Files |
| --- | --- |
| Corrected | `.docx`, `.pptx` |
| Reported only; to be corrected next | `.html`, `.ipynb`, `.vtt` and `.srt`, tagged `.pdf` |
| Reported only | `.tex`, untagged or scanned `.pdf` |
| Unpacked, then handled by the rows here | `.zip` |
| Skipped | video, audio, other archives, archives inside archives, programs, old `.doc` and `.ppt`, anything that looks like student records |

Starting limits per job, to adjust after the pilot: 50 files, 200 MB, one job per person at a
time. A larger folder is held for an admin, and the requester is told.

## Security and privacy

The main risk is a model reading files written by other people. A document can contain text meant to
steer it.

- **The model proposes, code applies.** Its answer is a list in a fixed form; anything else is refused.
  It has no key for text that would replace the owner's words. The worst that a hostile document can
  get is a bad suggestion, which a person then sees.
- **A person is there.** They start the session, and nothing is delivered before their yes for that
  job. The session runs with that person's rights on the machine, so it must treat the files as data:
  [CORRECTIONS.md](../service/CORRECTIONS.md) says what it may read, write and run.
- **Fixed e-mail text.** The runner fills in templates. The recipient comes from Drive. Nothing the
  model wrote goes into an e-mail; it appears in the report, without links.
- **LaTeX, notebooks and HTML can run code.** Build LaTeX with shell escape off, do not execute
  notebooks, and open HTML with other hosts blocked.
- **Student data.** The runner looks for signs of rosters, grades and submissions in names and
  contents before anything else. It skips those files and says so. This check can miss some,
  so the group's description also asks people not to share them.
- **Unreleased exams** are confidential. Only the group's admins and the service account can open
  the folder, and job contents never go into logs or e-mails.
- **Retention.** Delete job folders 30 days after delivery. Keep only the job record: requester,
  dates, file counts, outcome and cost. When a job closes, the report asks the owner to stop
  sharing the folder.
- **Secrets.** The OAuth client file and token stay outside every repository, readable only by
  the runner's user.

**Group members can open every shared folder.** Keep membership to the service account and the
fewest admins possible.

## Google setup

1. **Group:** anyone in the organization can post; only managers can view conversations and
   members; nobody can join without approval. The service account gets every message by e-mail.
2. **Cloud project** under NJIT with the Gmail and Drive APIs on, and the audience set to
   **Internal**. An external app left in "Testing" loses its sign-in after 7 days, which would
   silently stop the service.
3. **OAuth client** of type "Desktop app". Sign in once as the service account. The runner needs
   to read and send mail, and full Drive access, because it opens folders that others shared.
4. **Sender:** the group's address through Gmail's "Send mail as". If NJIT does not allow it, use
   the service account's address with Reply-To set to the group.

### Fallbacks

| If | Then |
| --- | --- |
| Drive's notification does not reach the group | Allow Google's sender in the group's settings, or find new shares through the Drive API. A folder shared with a group is **not** listed for its members, so people would have to share with the service account's address instead. |
| NJIT blocks the Cloud project or its permissions | An Apps Script web app owned by the service account does the Gmail and Drive calls, and the runner calls it with a secret key. |
| Drive does not say who shared the folder | Use the folder's owner. If there is none (a shared drive), hold for an admin. |

## Where it runs

One Windows machine. The runner needs neither WSL nor Office. Whoever approves corrections needs Word
and PowerPoint to look at the copies. The machine must be on when jobs run.

Windows Task Scheduler starts the runner every 30 minutes. A run with nothing new ends in seconds.

**Alerts.** The runner e-mails the admins when a job is held or fails, when a sign-in is about to
expire or fails, and once a week with counts and cost. A missing weekly e-mail means it stopped.

## Cost and capacity

Checks and reports cost nothing to run. A correction session uses the plan of the person who runs it,
and that person's time; the pilot will measure both. If proposals move to the Claude API, each job
and each month get a spending limit first.

## Code layout

The code is general, so it can live in this repository. Addresses, tokens and job data never do.

```
service/
  README.md           setup and operation
  runner.py           the steps above, one command each, plus `run`
  check_google.py     milestone 0: tests the assumptions about Google
  google_client.py    Gmail and Drive calls, sign-in
  jobs.py             SQLite state and the lock
  files.py            kinds of files, safe names, screening for student records
  checks.py           runs the checkers in tools/
  report.py           Report.docx, the register, the checkers' output
  config.py           settings, refused inside a repository
  corrections.py      requests, the form of the answers, applying them to copies
  CORRECTIONS.md      what a correction session does
  emails/             received, ready, waiting, failed, held, admin
  config.example.toml addresses, limits, paths
  tests/run.py        fake Gmail and Drive; no network
```

As in the rest of the library, every step that sends or uploads is a dry run without `--go`.

## Milestones

| # | Build | Done when |
| --- | --- | --- |
| 0 | Test group, Cloud project, sign-in | A share by a non-member reaches the service account; it can open the folder, see who shared it, add a subfolder and send as the group |
| 1 | Runner without corrections: find, download, run the checkers, report | A folder of invented materials gets both e-mails and a correct report; a second run does nothing |
| 2 | Corrections: proposals, copies, approval, delivery. Word and PowerPoint first | The invented folder comes back fixed, with inputs unchanged; planted "ignore your instructions" text and a planted roster are handled as designed |
| 3 | Pilot with 3 to 5 volunteers, each delivery looked over by an admin | Real cost and time per folder known; volunteers used the results |
| 4 | Replies and second rounds, then opening to all faculty | The decisions below are settled |

Milestone 1 is useful alone: it uses no model, so it costs nothing to run.

### Settled while building milestone 1

- **Never twice.** An e-mail is made as a draft, the draft's id is saved, and then it is sent. A
  draft that is gone was sent. Drive ids for the subfolder and its files are reserved and saved
  before the first upload, so a repeat cannot make a copy.
- **A link is not a share.** The folder's sharing list must name the group or the account. A link
  that somebody posts to the group is held for an admin.
- **Shared again.** The same folder starts a new job only when its files changed.
- **Shared as Viewer.** The person who shared it is told to share it again as Editor.
- **Zip archives** are unpacked on the runner's machine, in a process of their own with a time limit.
  Names and sizes in the archive are not trusted. The limits apply to what was unpacked, and the
  downloaded archive is deleted at once, because it may hold files that the screening refuses.
- **Before HTML is corrected:** `audit.cjs --offline` blocks a page's ordinary requests to other hosts, but
  not WebSockets. Close that at the network level before a model works on HTML from others.

### Settled while building milestone 2

- **No unattended agent.** The first design let an agent work alone on the files in a sandbox. Now a
  person starts a session, the model only proposes, and that person approves. This needs no sandbox
  and no API key.
- **The API stays open as a later choice.** `request.json` and `answer.json` are the only contact with
  the model. A program that calls the Claude API can replace the session there; the form, the checks
  and the approval stay the same.
- **Links to the copies, not attachments.** The "Ready" e-mail links to the subfolder.
- **Vague link text and theme colours** are not corrected; they are listed as open or as questions.

### Tested against Google

On 2026-12-27, with a folder of invented files that a non-member of the group shared as Editor. The
owner's own account stood in for the service account.

| Assumption | Result |
| --- | --- |
| Drive's notification reaches a group member's mailbox | Yes |
| Drive names the person who shared the folder, and the owner | Yes; both were the same person |
| The sharing list shows the group, with its role | Yes |
| A member can open the folder, read its subfolders and download | Yes |
| "Shared with me" lists a folder that was shared with a group | **No.** New shares can only be found through mail |
| A dated subfolder and files can be added with reserved ids | Yes; the originals were unchanged afterwards |
| E-mails go out through a draft, once each | Gmail accepted them; a second run (dry) had nothing to do |

Not tested: sending as the group (its address is not in "Send mail as" yet), whether a reply reaches
the group, a folder shared by someone who does not own it, shared drives, Google Docs and Slides,
folders over the limits, the 30-minute schedule, and a stop in the middle of a real upload.

## Decisions still open

1. **NJIT approval:** may faculty materials, including unreleased exams, be processed this way,
   and who approves it? Needed before milestone 3.
2. **Claude account:** which account and terms cover correcting colleagues' files? File contents go to
   the provider. A person starting each session is closer to ordinary use than an unattended service,
   but a personal subscription should not be assumed to cover a regular service. Needed before
   milestone 3.
3. **Names:** the group's address and the service account's, and who in NJIT IT creates them.
   Milestone 0 can use the owner's own account.
4. **Machine:** which one, and who looks after it.
5. **Admins:** who reads the group, given that they can open every folder.
6. **Notice:** people who share must be told beforehand that an AI model reads their Word and PowerPoint
   files. Where: the group's description and the guide.
7. **API key:** whether and when a program should propose instead of a session, and its spending limits.
