#!/usr/bin/env python3
"""The intake service's runner: finds shared folders, checks the files, returns a report.

Usage:
    python runner.py sign-in                 sign in once, in the browser
    python runner.py run [--go]              everything below, for every job
    python runner.py find | prepare | work | deliver [--go]     one step
    python runner.py status [--json]         the jobs, without names of files
    python runner.py release CODE            let a held job go on
    python runner.py close CODE              end a job without another e-mail
    python runner.py clean [--go]            delete old job folders on this machine

All take --config FILE (default: INTAKE_CONFIG). Steps:
    find      read new mail sent to the group and take Drive folder ids from it, nothing else
    prepare   ask Drive who shared the folder, list it, apply the limits, download, screen for
              student records, send "Received"
    work      run this library's checkers, confirm the downloads are unchanged, write the report
    deliver   add a dated subfolder with the report, send "Ready"

Without --go nothing is sent, uploaded or recorded: the run reads mail and Drive, works on a copy
of the job state, downloads into data/dry-run and prints the e-mails and uploads it would make.

It never replaces, moves or deletes anything in Drive. The recipient of an e-mail comes from
Drive, never from a message. There is no agent here: files are checked, not fixed.

Exit codes: 0 done, 1 a job is held or failed or hit trouble in this run, 2 usage, settings or
sign-in error, 3 another run is in progress.
"""
import argparse
import hashlib
import html
import json
import re
import shutil
import sys
import traceback
import urllib.parse
from datetime import date, datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import checks  # noqa: E402
import config  # noqa: E402
import files as F  # noqa: E402
import report  # noqa: E402
from google_client import FOLDER, Google, GoogleError, SignInError, sign_in  # noqa: E402
from jobs import OPEN, Busy, Jobs, Lock  # noqa: E402

RESULTS = "Accessible versions"
OLD_RESULTS = re.compile(r"^%s \(\d{4}-\d\d-\d\d(, \d+)?\)$" % RESULTS)
FOLDER_LINK = re.compile(r"https://drive\.google\.com/(?:drive/(?:u/\d+/)?(?:mobile/)?folders/|open\?id=|folderview\?id=)"
                         r"([A-Za-z0-9_-]{10,200})")
MAX_IDS, MAX_DEPTH, MAX_ENTRIES = 5, 12, 2000

# code: (what the requester is told, what the admins are told). None: the requester is not told.
REASONS = {
    "cannot-open": (None, "a message to the group names a folder the account cannot open"),
    "no-owner": (None, "Drive names neither a sharer nor an owner (a shared drive?)"),
    "other-domain": (None, "the person who shared the folder is outside the allowed domain"),
    "not-shared": (None, "the folder is not shared with the group or the account; someone only sent a link"),
    "too-large": ("It holds more files than we take at one time (the limit is %(max_files)d files and %(max_mb)d MB).",
                  "the folder is over the limits"),
    "viewer": ("The folder is shared with us as Viewer, so we cannot add the results. Please share it again as "
               "Editor.", "the folder is not shared as Editor"),
    "nothing": ("We found no files of a type we can check: Word, PowerPoint, PDF, LaTeX, HTML, Jupyter notebooks, "
                "captions, Google Docs and Slides.", "no files to check"),
    "lost-access": ("We can no longer open the folder or add to it. If you stopped sharing it, that is fine. "
                    "Otherwise share it again as Editor.", "access to the folder was lost during the job"),
    "changed-inputs": ("Something went wrong on our side. A person will look at it.",
                       "the downloaded files changed during the job, or the report did not pass its own check"),
    "trouble": ("Something went wrong on our side. A person will look at it.", "the job kept hitting errors"),
}


def folder_ids(text):
    """Drive folder ids in a message, in order, without repeats."""
    text = html.unescape(text)
    return list(dict.fromkeys(FOLDER_LINK.findall(text) + FOLDER_LINK.findall(urllib.parse.unquote(text))))


def one_line(text, limit=120):
    """Text from a file or folder name, made safe for an e-mail: one line, no links."""
    text = re.sub(r"[\x00-\x1f\x7f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069]+", " ", str(text))
    text = re.sub(r"(?i)\b(?:[a-z][a-z0-9+.-]*://|www\.|mailto:)\S*", "[link removed]", text).strip()
    return text if len(text) <= limit else text[:limit - 3] + "..."


def bullet_list(lines, limit=60):
    out = ["  - " + one_line(x, 200) for x in lines[:limit]]
    if len(lines) > limit:
        out.append("  - and %d more" % (len(lines) - limit))
    return "\n".join(out) or "  (none)"


def file_hash(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


class Stop(Exception):
    """Ends a job as held or failed, with a code from REASONS."""

    def __init__(self, state, reason):
        super().__init__(reason)
        self.state, self.reason = state, reason


class Runner:
    def __init__(self, cfg, google, jobs, go, say=print, today=None):
        self.cfg, self.g, self.go, self.say = cfg, google, go, say
        self.jobs = jobs if go else jobs.copy()
        self.today = today or date.today().isoformat()
        self.work_dir = cfg.data_dir / ("jobs" if go else "dry-run")
        self.trouble = 0
        if not go and self.work_dir.exists():
            shutil.rmtree(self.work_dir)

    def folder(self, job):
        """The job's folder on this machine. A dry run gets a copy, so it cannot touch the real one."""
        path = self.work_dir / job["code"]
        real = self.cfg.data_dir / "jobs" / job["code"]
        if not self.go and not path.exists() and real.exists():
            shutil.copytree(real, path)
        path.mkdir(parents=True, exist_ok=True)
        return path

    # ------------------------------------------------------------------ e-mail
    def send(self, job, kind, to, template, values):
        """Sends one e-mail at most once per job and kind, also across restarts."""
        row = self.jobs.email(job["id"], kind)
        if row and row["sent"]:
            return
        if row and not self.g.draft_exists(row["draft"]):
            self.jobs.email_sent(job["id"], kind)       # the draft is gone: the last run did send it
            return
        text = Template((HERE / "emails" / (template + ".txt")).read_text(encoding="utf-8")).substitute(values)
        subject, _, body = text.partition("\n\n")
        m = EmailMessage()
        m["To"] = to
        m["From"] = self.cfg.group if self.cfg.send_as == "group" else self.cfg.account
        m["Reply-To"] = self.cfg.group
        m["Subject"] = one_line(subject.removeprefix("Subject: "), 200)
        m["Auto-Submitted"] = "auto-generated"
        m.set_content(body)
        if not self.go:
            self.say("--- would send to %s\nSubject: %s\n\n%s---" % (to, m["Subject"], body))
            self.jobs.email_sent(job["id"], kind)
            return
        if row:
            draft = row["draft"]
        else:
            draft = self.g.create_draft(m)
            self.jobs.email_drafted(job["id"], kind, draft)
        sent = self.g.send_draft(draft)
        self.jobs.email_sent(job["id"], kind, sent["id"], sent["thread"])

    def tell_about_stopped_jobs(self):
        """Held and failed jobs: tell the admins, and the requester where REASONS says so."""
        for job in self.jobs.in_states("held", "failed"):
            to_requester, to_admin = REASONS[job["reason"]]
            try:
                if to_requester and job["requester"]:
                    self.send(job, "%s:%s" % (job["state"], job["reason"]), job["requester"], job["state"], {
                        "folder": one_line(job["folder_name"]), "code": job["code"],
                        "reason": to_requester % {"max_files": self.cfg.max_files, "max_mb": self.cfg.max_bytes // 10**6}})
                for n, admin in enumerate(self.cfg.admins):
                    self.send(job, "admin%d:%s:%s" % (n, job["state"], job["reason"]), admin, "admin", {
                        "code": job["code"], "state": job["state"], "reason": to_admin,
                        "requester": job["requester"] or "not known"})
            except GoogleError as e:
                self.trouble += 1
                self.say("%s could not send about it (%s)" % (job["code"], e))

    # ------------------------------------------------------------------ find
    def find(self):
        group = self.cfg.group
        query = "{list:%s to:%s cc:%s} newer_than:%dd -in:drafts" % (group, group, group, self.cfg.days)
        for message_id in reversed(self.g.find_messages(query)):        # oldest first
            if self.jobs.seen(message_id):
                continue
            ids = folder_ids(self.g.read_message(message_id)["text"])
            notes = []
            for folder_id in ids[:MAX_IDS]:
                if self.jobs.is_result(folder_id):
                    notes.append("a results folder")
                elif self.jobs.open_for_folder(folder_id):
                    notes.append("already open")
                else:
                    job = self.jobs.add(folder_id)
                    notes.append(job["code"])
                    self.say("%s new" % job["code"])
            if len(ids) > MAX_IDS:
                notes.append("%d more folders ignored" % (len(ids) - MAX_IDS))
            # Recorded last: after a crash the message is read again and the open job is found.
            self.jobs.mark_seen(message_id, ", ".join(notes) or "no folder")

    # ------------------------------------------------------------------ prepare
    def prepare(self, job):
        if not job["prepared"]:
            job = self.inspect_and_download(job)
            if job["state"] != "new" or not job["prepared"]:
                return job
        files = self.jobs.files(job["id"])
        ours = [f["path"] for f in files if f["handling"] == "check"]
        out = ["%s: %s" % (f["path"], f["reason"]) for f in files if f["handling"] == "skip"]
        self.send(job, "received", job["requester"], "received", {
            "folder": one_line(job["folder_name"]), "code": job["code"], "checked_count": len(ours),
            "checked": bullet_list(ours), "skipped_count": len(out), "skipped": bullet_list(out)})
        return self.move(job, "received", "%d to check, %d left out" % (len(ours), len(out)))

    def inspect_and_download(self, job):
        try:
            top = self.g.get_file(job["folder_id"])
        except GoogleError as e:
            if e.transient:
                raise
            raise Stop("held", "cannot-open") from None
        if top.get("mimeType") != FOLDER or top.get("trashed"):
            return self.close(job, "not a folder")
        if self.jobs.is_result(job["folder_id"]) or (top.get("ownedByMe") and OLD_RESULTS.match(top["name"])):
            return self.close(job, "a results folder")
        job = self.jobs.update(job["id"], folder_name=top["name"])
        requester = (top.get("sharingUser") or {}).get("emailAddress", "")
        if not requester and not top.get("driveId"):
            requester = next((o.get("emailAddress", "") for o in top.get("owners", [])), "")
        requester = requester.lower()
        if not requester:
            raise Stop("held", "no-owner")
        if not config.ADDRESS.match(requester) or requester.rpartition("@")[2] != self.cfg.domain:
            raise Stop("held", "other-domain")          # admins see it in Drive; the address is not kept
        # Sharing is the yes. A link anyone can open, or one that a third person posted, is not.
        may_write = top.get("capabilities", {}).get("canAddChildren", False)
        if may_write:
            shared = self.g.shared_with(job["folder_id"])
            if self.cfg.group not in shared and shared.get(self.cfg.account, "owner") == "owner":
                raise Stop("held", "not-shared")
        elif not top.get("sharingUser"):
            raise Stop("held", "not-shared")            # a Viewer cannot read the sharing list
        if self.jobs.requester_busy(requester, job["id"]):
            self.say("%s waits: the same person has another job open" % job["code"])
            return job
        job = self.jobs.update(job["id"], requester=requester)
        listing, complete = self.list_all(job["folder_id"])
        fingerprint = hashlib.sha256(json.dumps([may_write] + sorted(
            [f["id"], f["path"], f.get("md5Checksum") or f.get("modifiedTime", "")] for f in listing)).encode()).hexdigest()
        before = self.jobs.last_finished(job["folder_id"], job["id"])
        if before and before["fingerprint"] == fingerprint and before["reason"] in ("", "viewer", "nothing"):
            return self.close(job, "nothing changed since job %s" % before["code"])
        job = self.jobs.update(job["id"], fingerprint=fingerprint)
        if not may_write:
            raise Stop("failed", "viewer")
        self.choose(listing)
        wanted = [f for f in listing if f["handling"] != "skip"]
        over = (not complete or len(wanted) > self.cfg.max_files
                or sum(int(f.get("size") or 0) for f in wanted) > self.cfg.max_bytes)
        if over and not (job["over_limit_ok"] and complete):
            raise Stop("held", "too-large")
        self.download(job, wanted, job["over_limit_ok"])
        if not any(f["handling"] == "check" for f in listing):
            raise Stop("failed", "nothing")
        self.jobs.set_files(job["id"], listing)
        return self.jobs.get(job["id"])

    def list_all(self, folder_id):
        """Every entry below the folder, with its display path and a safe local path."""
        out, todo, seen = [], [(folder_id, "", "", 0)], {folder_id}
        while todo:
            here, shown, local, depth = todo.pop(0)
            taken = set()
            for f in sorted(self.g.list_folder(here), key=lambda f: (f["name"], f["id"])):
                if len(out) + len(todo) >= MAX_ENTRIES:
                    return out, False
                if f["id"] in seen:
                    continue
                seen.add(f["id"])
                name = f["name"] + F.EXPORTS.get(f["mimeType"], ("", ""))[1]
                path = shown + name.replace("/", "_")
                safe = F.safe_name(name, taken)
                taken.add(safe.lower())
                if f["mimeType"] == FOLDER:
                    if self.jobs.is_result(f["id"]) or (f.get("ownedByMe") and OLD_RESULTS.match(f["name"])):
                        continue                        # our own earlier results
                    if depth >= MAX_DEPTH:
                        return out, False
                    todo.append((f["id"], path + "/", local + safe + "/", depth + 1))
                else:
                    if len(local + safe) > 150:         # Windows refuses very long paths
                        safe, local_dir = "%04d%s" % (len(out), Path(safe).suffix), "long/"
                    else:
                        local_dir = local
                    out.append({**f, "path": path, "local": local_dir + safe, "parents": shown})
        return out, True

    @staticmethod
    def choose(listing):
        kinds = set()
        for f in listing:
            f["handling"], f["reason"], ext = F.classify(f["name"], f["mimeType"], f["parents"])
            if f["handling"] == "check":
                kinds.add(ext)
        if not kinds & F.USES_COMPANIONS:
            for f in listing:
                if f["handling"] == "companion":
                    f["handling"], f["reason"] = "skip", "this type of file is not handled on its own"

    def download(self, job, wanted, no_limit):
        place = self.folder(job) / "in"
        if place.exists():
            shutil.rmtree(place)                        # a download that an earlier run left unfinished
        place.mkdir()
        left = 10 * self.cfg.max_bytes if no_limit else self.cfg.max_bytes
        for f in wanted:
            target = place / f["local"]
            target.parent.mkdir(parents=True, exist_ok=True)
            export = F.EXPORTS.get(f["mimeType"], (None,))[0]
            try:
                f["size"], f["sha256"], md5 = self.g.download(f["id"], target, left, export)
            except GoogleError as e:
                target.unlink(missing_ok=True)
                if e.transient:
                    raise
                if e.reason == "tooLarge":
                    raise Stop("held", "too-large") from None
                f["handling"] = "skip"
                f["reason"] = ("too large for Google to export; share it as a Word or PowerPoint file" if export
                               else "could not be downloaded (its owner may have turned downloads off)")
                continue
            if f.get("md5Checksum") and md5 != f["md5Checksum"]:
                raise GoogleError("download", 0, "the file changed while it was read", transient=True)
            left -= f["size"]
            reason = checks.screen(target)
            if reason:
                target.unlink()
                f["handling"], f["reason"] = "skip", reason

    # ------------------------------------------------------------------ work
    def work(self, job):
        if job["state"] == "received":
            job = self.move(job, "working")
        here = self.folder(job)
        place, out = here / "in", here / "out"
        files = self.jobs.files(job["id"])
        for f in files:
            if f["handling"] == "check" and not f["result"]:
                self.jobs.set_result(job["id"], f["drive_id"], checks.check(place / f["local"]))
        files = self.jobs.files(job["id"])
        for f in files:
            f["result"] = json.loads(f["result"]) if f["result"] else None
        if out.exists():
            shutil.rmtree(out)
        s = report.write(out, job, files, self.today)
        self.validate(place, out, files)
        return self.move(self.jobs.update(job["id"], outcome=json.dumps(s)), "validated",
                         "%(issues)d with problems, %(pass)d without, %(not_checked)d not checked" % s)

    @staticmethod
    def validate(place, out, files):
        expected = {f["local"]: f["sha256"] for f in files if f["handling"] != "skip"}
        found = {p.relative_to(place).as_posix(): p for p in place.rglob("*") if p.is_file()}
        if set(found) != set(expected) or any(file_hash(p) != expected[k] for k, p in found.items()):
            raise Stop("failed", "changed-inputs")
        made = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
        if made != set(report.OUTPUTS) or checks.check(out / "Report.docx")["status"] != "pass":
            raise Stop("failed", "changed-inputs")

    # ------------------------------------------------------------------ deliver
    def deliver(self, job):
        if job["state"] == "validated":
            self.upload(job)
            job = self.move(job, "delivered")
        top = self.jobs.uploads(job["id"])[0]
        s = json.loads(job["outcome"])
        summary = "%s checked: %d with problems to fix, %d where the checks found none%s." % (
            report.count(s["files"], "file"), s["issues"], s["pass"],
            ", %d that could not be checked" % s["not_checked"] if s["not_checked"] else "")
        self.send(job, "ready", job["requester"], "ready", {
            "folder": one_line(job["folder_name"]), "code": job["code"], "results": top["name"],
            "link": "https://drive.google.com/drive/folders/" + top["drive_id"], "summary": summary})
        return self.move(job, "closed", "delivered")

    def upload(self, job):
        here = self.folder(job) / "out"
        try:
            if not self.jobs.uploads(job["id"]):
                names = {f["name"] for f in self.g.list_folder(job["folder_id"])}
                name, n = "%s (%s)" % (RESULTS, self.today), 2
                while name in names:
                    name, n = "%s (%s, %d)" % (RESULTS, self.today, n), n + 1
                paths = [("", name, 1), ("Details", "Details", 1)] + [(p, p.rpartition("/")[2], 0) for p in report.OUTPUTS]
                ids = self.g.reserve_ids(len(paths))
                # Saved before the first upload, so that a restart reuses the same ids.
                self.jobs.plan_uploads(job["id"], [(p, n, i, d) for (p, n, d), i in zip(paths, ids)])
            rows = self.jobs.uploads(job["id"])
            where = {r["path"]: r["drive_id"] for r in rows}
            for r in rows:
                if r["done"]:
                    continue
                parent = where[r["path"].rpartition("/")[0]] if r["path"] else job["folder_id"]
                if not self.go:
                    self.say("would %s %s" % ("add the subfolder" if r["folder"] else "upload", r["path"] or r["name"]))
                elif r["folder"]:
                    self.g.create_folder(r["drive_id"], r["name"], parent)
                else:
                    self.g.create_file(r["drive_id"], r["name"], parent, here / r["path"], report.OUTPUTS[r["path"]])
                self.jobs.upload_done(job["id"], r["path"])
        except GoogleError as e:
            if e.status in (403, 404) and not e.transient:
                raise Stop("failed", "lost-access") from None
            raise

    # ------------------------------------------------------------------ moving jobs along
    def move(self, job, state, note=""):
        job = self.jobs.update(job["id"], state=state, attempts=0, last_error="")
        self.say("%s %s%s" % (job["code"], state, " (%s)" % note if note else ""))
        return job

    def close(self, job, note):
        self.jobs.update(job["id"], last_error=note, state="closed", reason="ignored")
        self.say("%s closed without e-mail (%s)" % (job["code"], note))
        return self.jobs.get(job["id"])

    STEPS = {"prepare": ("new",), "work": ("received", "working"), "deliver": ("validated", "delivered")}

    def advance(self, job, steps):
        """Takes one job through `steps`. Trouble leaves it where it is, for the next run."""
        try:
            for step in steps:
                if job["state"] in self.STEPS[step]:
                    job = getattr(self, step)(job)
        except Stop as e:
            self.jobs.update(job["id"], state=e.state, reason=e.reason)
            self.say("%s %s (%s)" % (job["code"], e.state, REASONS[e.reason][1]))
            self.trouble += 1
        except SignInError:
            raise
        except Exception as e:
            # Only the kind of error and the place: a message could hold a file's name or text.
            last = traceback.extract_tb(e.__traceback__)[-1]
            what = str(e) if isinstance(e, GoogleError) else "%s at %s:%d" % (type(e).__name__, Path(last.filename).name, last.lineno)
            job = self.jobs.get(job["id"])
            tries = job["attempts"] + 1
            self.jobs.update(job["id"], attempts=tries, last_error=what)
            self.say("%s trouble, try %d of %d (%s)" % (job["code"], tries, self.cfg.max_attempts, what))
            self.trouble += 1
            if tries >= self.cfg.max_attempts:
                self.jobs.update(job["id"], state="failed", reason="trouble")

    def run(self, steps=("find", "prepare", "work", "deliver")):
        if "find" in steps:
            self.find()
        rest = [s for s in steps if s != "find"]
        if rest:
            for job in self.jobs.in_states("received", "working", "validated", "delivered") + self.jobs.in_states("new"):
                self.advance(job, rest)
            self.tell_about_stopped_jobs()
        return 1 if self.trouble else 0


# ---------------------------------------------------------------------- commands
def status(jobs, as_json):
    rows = [{k: j[k] for k in ("code", "state", "reason", "requester", "attempts", "last_error", "created", "updated")}
            for j in jobs.in_states(*OPEN, "held", "failed", "closed")]
    if as_json:
        print(json.dumps({"jobs": rows}, indent=2))
        return
    for r in rows:
        print("%-9s %-9s %s  %s%s" % (r["code"], r["state"], r["updated"][:16], r["requester"] or "-", "  " + (
            r["last_error"] or REASONS.get(r["reason"], ("", ""))[1]) if r["last_error"] or r["reason"] else ""))
    print("%d jobs" % len(rows))


def clean(cfg, jobs, go):
    limit = (datetime.now(timezone.utc) - timedelta(days=cfg.retention_days)).isoformat(timespec="seconds")
    for job in jobs.in_states("closed", "failed"):
        path = cfg.data_dir / "jobs" / job["code"]
        if job["updated"] < limit:
            if path.exists():
                print("%s %s" % ("deleting" if go else "would delete", job["code"]))
            if go:
                shutil.rmtree(path, ignore_errors=True)
                jobs.db.execute("DELETE FROM files WHERE job=?", (job["id"],))      # file names
                jobs.db.execute("UPDATE jobs SET folder_name='' WHERE id=?", (job["id"],))
    if go and (cfg.data_dir / "dry-run").exists():
        shutil.rmtree(cfg.data_dir / "dry-run")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["sign-in", "run", "find", "prepare", "work", "deliver", "status", "release",
                                        "close", "clean"])
    ap.add_argument("code", nargs="?", help="job code, for release and close")
    ap.add_argument("--go", action="store_true", help="send, upload and record (default: dry run)")
    ap.add_argument("--json", action="store_true", help="machine-readable status")
    config.add_config_arg(ap)
    args = ap.parse_args(argv)
    if (args.command in ("release", "close")) != bool(args.code):
        ap.error("release and close need a job code; the other commands take none")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        cfg = config.load(args.config)
        if args.command == "sign-in":
            sign_in(cfg.client_file, cfg.token_file, cfg.account)
            print("Signed in.")
            return 0
        cfg.data_dir.mkdir(parents=True, exist_ok=True)
        if args.command == "status":            # reads only, so it needs no lock
            status(Jobs(cfg.data_dir / "jobs.db"), args.json)
            return 0
        with Lock(cfg.data_dir / "lock.db"):
            jobs = Jobs(cfg.data_dir / "jobs.db")
            try:
                if args.command == "clean":
                    clean(cfg, jobs, args.go)
                elif args.command in ("release", "close"):
                    job = jobs.by_code(args.code)
                    if not job or (args.command == "release" and job["state"] != "held"):
                        print("error: no such job%s" % (" on hold" if job else ""), file=sys.stderr)
                        return 2
                    if args.command == "release":
                        jobs.update(job["id"], state="new", reason="", over_limit_ok=1, attempts=0)
                    else:
                        jobs.update(job["id"], state="closed", reason="by-admin")
                    print("%s is now %s" % (args.code, jobs.get(job["id"])["state"]))
                else:
                    google = Google(cfg.client_file, cfg.token_file)
                    runner = Runner(cfg, google, jobs, args.go)
                    steps = ("find", "prepare", "work", "deliver") if args.command == "run" else (args.command,)
                    code = runner.run(steps)
                    if not args.go:
                        print("Dry run: nothing was sent, uploaded or recorded. Add --go to do it.")
                    return code
            finally:
                jobs.close()
        return 0
    except Busy as e:
        print("error: %s" % e, file=sys.stderr)
        return 3
    except (config.ConfigError, SignInError, GoogleError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
