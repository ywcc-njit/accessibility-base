#!/usr/bin/env python3
"""Offline tests for service/. An in-memory stand-in takes the place of Gmail and Drive.

    python service/tests/run.py

Every name, address and file is invented. Prints PASS/FAIL per case; exit code 0 only if all pass.
The HTML case needs Node, Playwright and a browser, and is skipped without them.
"""
import contextlib
import hashlib
import inspect
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SERVICE = HERE.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(SERVICE))
import check_google  # noqa: E402
import checks  # noqa: E402
import config  # noqa: E402
import files as F  # noqa: E402
import google_client as G  # noqa: E402
import report  # noqa: E402
import runner as R  # noqa: E402
from jobs import Busy, Jobs, Lock  # noqa: E402

RESULTS = []
ACCOUNT, GROUP, ADMIN = "service@example.edu", "intake@example.edu", "admin@example.edu"
ANA, BEN = "ana@example.edu", "ben@example.edu"
DAY = "2027-01-15"
TOP = "FOLDERaaaaaaaaaaaa"


def case(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "\n     %s" % str(detail)[:900]))


class Crash(BaseException):
    """The machine stops: nothing in the runner may catch it."""


class FakeGoogle:
    """Just enough Gmail and Drive. `crash_at` stops the program at the nth write, before or after it."""

    def __init__(self):
        self.drive, self.sharing, self.mail, self.drafts, self.sent = {}, {}, {}, {}, []
        self.writes, self.crash_at, self.crash_after, self.fail = 0, None, False, {}
        self.next, self.aliases = 0, [ACCOUNT]

    def _write(self, action):
        self.writes += 1
        hit = self.writes == self.crash_at
        if hit and not self.crash_after:
            raise Crash
        result = action()
        if hit:
            raise Crash
        return result

    def _trouble(self, method):
        error = self.fail.get(method)
        if error:
            if error[0] == 1:
                del self.fail[method]
            else:
                error[0] -= 1
            raise error[1]

    # test set-up
    def put(self, name, parent, data=None, mime="application/octet-stream", owner=ANA, **more):
        self.next += 1
        file_id = more.pop("id", "id%012d" % self.next)
        self.drive[file_id] = {"id": file_id, "name": name, "parent": parent, "data": data, "mimeType": mime, "owner": owner,
                               "modifiedTime": "2027-01-01T00:00:00Z", **more}
        return file_id

    def share(self, folder=TOP, name="Week 1", owner=ANA, by=ANA, role="writer", group=True, **more):
        self.put(name, None, mime=G.FOLDER, owner=owner, id=folder, by=by, role=role, **more)
        self.sharing[folder] = {owner: "owner", **({GROUP: role} if group else {})}
        return folder

    def notify(self, folder=TOP, text=None):
        self.next += 1
        self.mail["m%d" % self.next] = {"headers": {"from": "Ana (via Drive) <drive-shares-dm-noreply@google.com>",
                                                    "list-id": "<intake.example.edu>"}, "text": text or
                                        '<a href="https://drive.google.com/drive/folders/%s?usp=sharing_eip&amp;ts=1">Open</a>' % folder}

    # Gmail
    def whoami(self):
        return ACCOUNT

    def find_messages(self, query):
        self._trouble("find_messages")
        assert GROUP in query
        return list(reversed(self.mail))

    def read_message(self, message_id):
        return self.mail[message_id]

    def send_as_addresses(self):
        return self.aliases

    def create_draft(self, message):
        self._trouble("create_draft")
        message.as_bytes()

        def add():
            self.next += 1
            self.drafts["d%d" % self.next] = message
            return "d%d" % self.next
        return self._write(add)

    def draft_exists(self, draft_id):
        return draft_id in self.drafts

    def send_draft(self, draft_id):
        self._trouble("send_draft")

        def send():
            m = self.drafts.pop(draft_id)
            self.sent.append(m)
            self.mail["sent%d" % len(self.sent)] = {"headers": {k.lower(): v for k, v in m.items()}, "text": m.get_content()}
            return {"id": "sent%d" % len(self.sent), "thread": "t"}
        return self._write(send)

    # Drive
    def _public(self, f):
        out = {k: f[k] for k in ("id", "name", "mimeType", "modifiedTime")}
        out["ownedByMe"] = f["owner"] == ACCOUNT
        if f["data"] is not None and not f["mimeType"].startswith(F.GOOGLE):
            out.update(size=str(f.get("claimed", len(f["data"]))), md5Checksum=hashlib.md5(f["data"]).hexdigest())
        return out

    def get_file(self, file_id, fields=None):
        self._trouble("get_file")
        if file_id not in self.drive:
            raise G.GoogleError("folder", 404, "notFound")
        f = self.drive[file_id]
        out = {**self._public(f), "trashed": False, "capabilities": {"canAddChildren": f.get("role") == "writer"}}
        if f.get("driveId"):
            out["driveId"] = f["driveId"]
        else:
            out["owners"] = [{"emailAddress": f["owner"]}]
        if f.get("by"):
            out["sharingUser"] = {"emailAddress": f["by"]}
        return out

    def shared_with(self, file_id):
        return self.sharing[file_id]

    def list_folder(self, folder_id):
        self._trouble("list_folder")
        return [self._public(f) for f in self.drive.values() if f["parent"] == folder_id]

    def search(self, query):
        return [self._public(self.drive[f]) for f in self.sharing if self.drive[f]["mimeType"] == G.FOLDER]

    def download(self, file_id, target, limit, export=None):
        self._trouble("download")
        data = self.drive[file_id]["data"]
        if len(data) > limit:
            raise G.GoogleError("download", 0, "tooLarge")
        Path(target).write_bytes(data)
        return len(data), hashlib.sha256(data).hexdigest(), hashlib.md5(data).hexdigest()

    def reserve_ids(self, count):
        self.next += count
        return ["new%012d" % (self.next - i) for i in range(count)]

    def _create(self, method, reserved_id, name, parent, data, mime):
        self._trouble(method)
        assert parent in self.drive, "no such parent"
        if reserved_id not in self.drive:
            self._write(lambda: self.put(name, parent, data, mime, ACCOUNT, id=reserved_id))

    def create_folder(self, reserved_id, name, parent):
        self._create("create_folder", reserved_id, name, parent, None, G.FOLDER)

    def create_file(self, reserved_id, name, parent, path, mime):
        self._create("create_file", reserved_id, name, parent, Path(path).read_bytes(), mime)

    # looking at the outcome
    def tree(self, folder=TOP, prefix=""):
        out = {}
        for f in self.drive.values():
            if f["parent"] == folder:
                out[prefix + f["name"]] = f["data"]
                out.update(self.tree(f["id"], prefix + f["name"] + "/"))
        return out

    def subjects(self, to=None):
        return [m["Subject"].split(":")[0] for m in self.sent if to in (None, m["To"])]


class Bench:
    """A temporary data folder, a config and a fake Google; `run` is one start of the program."""

    def __init__(self, base, name, **settings):
        self.dir = Path(base) / name
        self.dir.mkdir()
        raw = {"google": {"account": ACCOUNT, "group": GROUP, "allowed_domain": "example.edu"},
               "admins": {"emails": [ADMIN]}, "limits": settings}
        self.cfg = config.Config(raw, self.dir)
        self.cfg.data_dir.mkdir()
        self.g, self.log = FakeGoogle(), []

    def run(self, go=True, steps=("find", "prepare", "work", "deliver")):
        with Lock(self.cfg.data_dir / "lock.db"):
            jobs = Jobs(self.cfg.data_dir / "jobs.db")
            try:
                return R.Runner(self.cfg, self.g, jobs, go, self.log.append, DAY).run(steps)
            finally:
                jobs.close()

    def jobs(self):
        db = Jobs(self.cfg.data_dir / "jobs.db")
        try:
            return db.rows("SELECT * FROM jobs ORDER BY id")
        finally:
            db.close()

    def states(self):
        return [(j["state"], j["reason"]) for j in self.jobs()]


VTT = b"WEBVTT\n\n00:00.000 --> 00:03.000\nWelcome to the invented course.\n"
BAD_VTT = b"WEBVTT\n\n00:03.000 --> 00:02.000\nBackwards\n"
NOTEBOOK = json.dumps({"cells": [{"cell_type": "markdown", "metadata": {}, "source": ["# Plot\n", "![image.png](plot.png)"]}],
                       "metadata": {}, "nbformat": 4, "nbformat_minor": 5}).encode()
TEX = (b"\\documentclass{article}\\usepackage{xcolor}\\definecolor{gold}{HTML}{F5B700}\n"
       b"\\begin{document}\\textcolor{gold}{Hi}\\end{document}\n")
HTML = b"<html><head><title>Notes</title></head><body><h1>Notes</h1><img src='plot.png'></body></html>"


def word(base, body, title="Invented handout"):
    path = Path(base) / "made.docx"
    report.write_docx(path, title, body, DAY)
    return path.read_bytes()


def pdf(base):
    try:
        from pypdf import PdfWriter
    except ImportError:
        return None
    w = PdfWriter()
    w.add_blank_page(200, 200)
    buffer = io.BytesIO()
    w.write(buffer)
    return buffer.getvalue()


def rejects(action, error):
    try:
        action()
    except error:
        return True
    return False


# ---------------------------------------------------------------------- cases
def test_small_parts(tmp):
    link = "https://drive.google.com/drive/folders/%s?usp=sharing" % TOP
    case("links: a folder id is taken from a link, once", R.folder_ids(link + " " + link) == [TOP])
    case("links: u/0 and open?id= forms", R.folder_ids("https://drive.google.com/drive/u/0/folders/%s https://drive.google.com/open?id=%s"
                                                       % (TOP, "b" * 20)) == [TOP, "b" * 20])
    case("links: other hosts and files are not folders", R.folder_ids(
        "https://drive.google.com.evil.example/drive/folders/%s https://docs.google.com/document/d/%s" % (TOP, TOP)) == [])
    case("e-mail text: links and line breaks in names are removed", R.one_line("a\r\nBcc: x https://evil.example/x.docx") ==
         "a Bcc: x [link removed]", R.one_line("a\r\nBcc: x https://evil.example/x.docx"))
    names = {"../../etc/passwd": ".._.._etc_passwd", "CON.docx": "_CON.docx", "a:b?.pdf": "a_b_.pdf", "notes. ": "notes", "-rf.tex": "_-rf.tex"}
    case("names: made safe for Windows and Linux", all(F.safe_name(k) == v for k, v in names.items()),
         {k: F.safe_name(k) for k in names})
    case("names: a repeat gets a number", F.safe_name("A.pdf", {"a.pdf"}) == "A (2).pdf")
    kind = lambda n, m="application/octet-stream": F.classify(n, m)[0]
    case("kinds: checked, companion and skipped", [kind(n) for n in ("a.docx", "a.PDF", "a.png", "a.mp4", "a.zip", "a.doc", "a.exe", "a.docm", "a")]
         == ["check", "check", "companion"] + ["skip"] * 6)
    case("kinds: Google Docs and Slides are exported, Sheets and shortcuts skipped", [kind("a", F.GOOGLE + k) for k in (
        "document", "presentation", "spreadsheet", "shortcut")] == ["check", "check", "skip", "skip"])
    case("kinds: names that look like student records are skipped", all(kind(n) == "skip" for n in (
        "class_roster.docx", "Gradebook.pdf", "final-grades.docx", "Class List.pdf")) and kind("grading policy.docx") == "check")
    p = tmp / "list.html"
    p.write_text("<table><tr><th>Student ID</th></tr>" + "".join("<tr><td>990000%02d</td></tr>" % i for i in range(9)) + "</table>")
    case("screening: a table of student ids is found by its content", F.screen(p) == F.STUDENT, F.screen(p))
    p.write_text("<p>Student ID is needed. Write to ana@example.edu.</p>")
    case("screening: an ordinary page passes", F.screen(p) == "")
    fake = tmp / "fake.docx"
    fake.write_bytes(b"MZ not a document")
    case("screening: a wrong type is refused", "does not match" in checks.screen(fake))
    macro = tmp / "macro.docx"
    with zipfile.ZipFile(macro, "w") as z:
        z.writestr("word/vbaProject.bin", "x")
    case("screening: macros are refused", "macros" in F.screen(macro))


def test_config(tmp):
    good = '[google]\naccount="%s"\ngroup="%s"\nallowed_domain="example.edu"\n[admins]\nemails=["%s"]\n' % (ACCOUNT, GROUP, ADMIN)
    d = tmp / "conf"
    d.mkdir()
    (d / "c.toml").write_text(good)
    case("config: loads, with defaults and paths beside it", config.load(d / "c.toml").data_dir == (d / "data").resolve())
    (d / "ex.toml").write_text((SERVICE / "config.example.toml").read_text(encoding="utf-8"), encoding="utf-8")
    case("config: the example loads", config.load(d / "ex.toml").max_files == 50)
    case("config: refused inside a repository", rejects(lambda: config.load(SERVICE / "config.example.toml"), config.ConfigError))
    (d / "repo" / ".git").mkdir(parents=True)
    (d / "bad.toml").write_text(good + '[paths]\ndata_dir="repo/data"\n')
    case("config: job data inside a repository is refused", rejects(lambda: config.load(d / "bad.toml"), config.ConfigError))
    (d / "bad2.toml").write_text(good.replace(GROUP, "nobody"))
    case("config: a bad address is refused", rejects(lambda: config.load(d / "bad2.toml"), config.ConfigError))
    env = {k: v for k, v in os.environ.items() if k != "INTAKE_CONFIG"}

    def cli(script, *args):
        p = subprocess.run([sys.executable, "-B", str(SERVICE / script), *map(str, args)], capture_output=True, text=True, env=env)
        return p.returncode, p.stdout + p.stderr
    case("commands: --help works", cli("runner.py", "--help")[0] == 0 and cli("check_google.py", "--help")[0] == 0)
    case("commands: no config is exit 2", cli("runner.py", "run")[0] == 2)
    code, text = cli("runner.py", "run", "--config", d / "c.toml")
    case("commands: no OAuth client is exit 2", code == 2 and "client" in text, text)
    case("commands: status on an empty state", cli("runner.py", "status", "--config", d / "c.toml") == (0, "0 jobs\n"))
    lock = Lock(d / "data" / "lock.db")
    case("lock: a second run is refused, exit 3", rejects(lambda: Lock(d / "data" / "lock.db"), Busy)
         and cli("runner.py", "clean", "--config", d / "c.toml")[0] == 3)
    lock.__exit__()
    case("lock: free again afterwards", cli("runner.py", "clean", "--config", d / "c.toml")[0] == 0)


def fill(g, tmp):
    """The folder of invented materials. Returns the paths expected to be checked."""
    good = word(tmp, [report._p("Handout", "Heading1"), report._p("Some text.")])
    bad = word(tmp, [report._p("No heading here, click below."), report._p("\u2022 typed bullet")], title="")
    g.put("Handout.docx", TOP, good)
    g.put("Syllabus.docx", TOP, bad)
    g.put("Plan", TOP, good, F.GOOGLE + "document")
    g.put("Scores", TOP, None, F.GOOGLE + "spreadsheet")
    g.put("notes.tex", TOP, TEX)
    g.put("plot.png", TOP, b"\x89PNG\r\n\x1a\n")
    g.put("lab.ipynb", TOP, NOTEBOOK)
    g.put("lecture.mp4", TOP, b"video")
    g.put("Class roster.docx", TOP, good)
    sub = g.put("Captions", TOP, None, G.FOLDER)
    g.put("one.vtt", sub, VTT)
    g.put("two.vtt", sub, BAD_VTT)
    ids = [report._p("Student ID 9900%04d" % i) for i in range(9)]
    g.put("people.docx", sub, word(tmp, ids))
    want = {"Handout.docx": "pass", "Syllabus.docx": "issues", "Plan.docx": "pass", "notes.tex": "issues", "lab.ipynb": "issues",
            "Captions/one.vtt": "pass", "Captions/two.vtt": "issues"}
    made = pdf(tmp)
    if made:
        g.put("scan.pdf", TOP, made)
        want["scan.pdf"] = "issues"
    return want


def test_whole_job(tmp):
    b = Bench(tmp, "whole")
    b.g.share(name="Week 1 materials")
    want = fill(b.g, tmp)
    b.g.notify()
    before = dict(b.g.tree())

    b.run(go=False)
    case("dry run: nothing sent, uploaded or recorded", b.g.writes == 0 and b.g.tree() == before and b.jobs() == [], b.jobs())
    text = "\n".join(b.log)
    case("dry run: shows both e-mails and the uploads", "Subject: Received" in text and "Subject: Ready" in text
         and "would upload Report.docx" in text, text[-900:])

    b.log.clear()
    code = b.run()
    case("job: finished", code == 0 and b.states() == [("closed", "")], b.log)
    case("job: Received and Ready, once each, to the person Drive names", b.g.subjects() == ["Received", "Ready"]
         and {m["To"] for m in b.g.sent} == {ANA}, b.g.subjects())
    case("job: Reply-To is the group", all(m["Reply-To"] == GROUP and m["From"] == ACCOUNT for m in b.g.sent))
    received, ready = (m.get_content() for m in b.g.sent)
    case("job: Received lists the files, the skipped ones and the reasons", "- Handout.docx" in received and
         "lecture.mp4: video files" in received and "people.docx: looks like student records" in received and
         "Class roster.docx: looks like student records" in received and "exactly two things" in received, received)
    case("job: Ready gives counts and the link, and no findings", "drive.google.com/drive/folders/new" in ready and
         "%d files checked: %d with problems to fix" % (len(want), sum(v == "issues" for v in want.values())) in ready, ready)
    after = b.g.tree()
    name = "Accessible versions (%s)" % DAY
    case("job: originals unchanged", all(after[k] == v for k, v in before.items()))
    case("job: only the dated subfolder is new", set(after) - set(before) == {name, name + "/Details"} | {
        "%s/%s" % (name, p) for p in report.OUTPUTS}, set(after) - set(before))
    data = json.loads(after[name + "/Details/checker-output.json"])
    got = {f["path"]: f["status"] for f in data["files"]}
    case("report: the right result for every file", got == want, got)
    path = tmp / "Report.docx"
    path.write_bytes(after[name + "/Report.docx"])
    p = subprocess.run([sys.executable, "-B", str(checks.TOOLS / "word/check_docx.py"), "--strict", str(path)], capture_output=True,
                       text=True, encoding="utf-8")
    case("report: Report.docx passes check_docx --strict", p.returncode == 0, p.stdout + p.stderr)
    text = zipfile.ZipFile(path).read("word/document.xml").decode()
    case("report: names the problems, the skipped files and what was not checked", all(s in text for s in (
        "untagged PDF" if "scan.pdf" in want else "Files", "captions with wrong times".capitalize(), "lecture.mp4: video", "Ally score")), text)
    register = after[name + "/Details/accessibility-register.md"].decode()
    case("report: the register has a row per file", all("| %s |" % p in register for p in want), register)
    case("logs: no file names", not any(s in "\n".join(b.log) for s in ("Handout", "Week 1", "roster")), b.log)
    left = [p.name for p in (b.cfg.data_dir / "jobs").rglob("*") if p.is_file()]
    case("student records are not kept on the machine", not {"people.docx", "Class roster.docx"} & set(left), left)

    writes = b.g.writes
    b.run()
    b.g.notify()
    b.run()
    b.g.notify()
    b.run()
    case("second run, and the same link again: nothing sent or added", b.g.writes == writes, b.log[-4:])
    results = next(k for k, f in b.g.drive.items() if f["name"] == name)
    b.g.notify(results)
    b.run()
    case("a link to our own results starts nothing", b.g.writes == writes)
    b.g.put("new.vtt", TOP, VTT)
    b.g.notify()
    b.run()
    case("shared again with a new file: a new job and a second subfolder", b.g.subjects()[2:] == ["Received", "Ready"]
         and "Accessible versions (%s, 2)" % DAY in b.g.tree() and "Accessible versions" not in b.g.sent[2].get_content(), b.log[-5:])


@contextlib.contextmanager
def quick_checks():
    """Skips the checker processes, for the cases about order and restarts."""
    real = checks.check, checks.screen
    checks.check = lambda path: {"tool": "t", "status": "pass", "issues": [], "note": ""}
    checks.screen = lambda path: ""
    try:
        yield
    finally:
        checks.check, checks.screen = real


def small(tmp, name, **settings):
    b = Bench(tmp, name, **settings)
    b.g.share()
    b.g.put("a.vtt", TOP, VTT)
    b.g.notify()
    return b


def test_restarts(tmp):
    b = small(tmp, "count")
    b.run()
    total, clean = b.g.writes, set(b.g.tree())
    bad = []
    for after in (False, True):
        for n in range(1, total + 1):
            b = small(tmp, "crash%d%s" % (n, after))
            b.g.crash_at, b.g.crash_after = n, after
            try:
                b.run()
                bad.append((n, after, "no crash"))
            except Crash:
                pass
            b.run()
            b.run()
            if b.g.subjects() != ["Received", "Ready"] or set(b.g.tree()) != clean or len(b.g.tree()) != len(clean) \
                    or b.states() != [("closed", "")] or sum(f["owner"] == ACCOUNT for f in b.g.drive.values()) != 5:
                bad.append((n, after, b.g.subjects(), b.states()))
    case("restart: stopped before or after each of the %d writes, still one of everything" % total, total == 9 and not bad, (total, bad))
    b = small(tmp, "steps")
    b.run(steps=("find",))
    b.run(steps=("prepare",))
    b.g.put("late.vtt", TOP, VTT)
    b.run(steps=("work",))
    ok = b.states() == [("validated", "")]
    b.run(steps=("deliver",))
    case("steps: can run one at a time; a file added later is not in the job", ok and b.states() == [("closed", "")]
         and "1 file checked" in b.g.sent[1].get_content())


def test_trouble(tmp):
    down = G.GoogleError("x", 503, "backendError", transient=True)
    for method in ("get_file", "list_folder", "download", "create_draft", "send_draft", "create_folder", "create_file"):
        b = small(tmp, "down-" + method)
        b.g.fail[method] = [1, down]
        first = b.run()
        b.run()
        case("trouble in %s: tried again in the next run" % method, first == 1 and b.g.subjects() == ["Received", "Ready"], b.log)
    b = small(tmp, "always", attempts=3)
    b.g.fail["download"] = [99, down]
    for _ in range(5):
        b.run()
    case("trouble every time: fails after the set number of tries, told once", b.states() == [("failed", "trouble")]
         and b.g.subjects(ANA) == ["Could not finish"] and len(b.g.subjects(ADMIN)) == 1, (b.states(), b.g.subjects()))
    b = small(tmp, "lost")
    b.run(steps=("find", "prepare", "work"))
    b.g.fail["list_folder"] = [1, G.GoogleError("folder list", 404, "notFound")]
    b.run()
    case("sharing stopped during the job: could not finish", b.states() == [("failed", "lost-access")]
         and b.g.subjects(ANA) == ["Received", "Could not finish"])
    b = small(tmp, "tampered")
    b.run(steps=("find", "prepare"))
    next((b.cfg.data_dir / "jobs").rglob("a.vtt")).write_bytes(b"changed")
    b.run()
    case("a changed download stops the job before any upload", b.states() == [("failed", "changed-inputs")]
         and not any(f["owner"] == ACCOUNT for f in b.g.drive.values()))


def test_holds(tmp):
    def job(name, settings=None, text=None, **share):
        b = Bench(tmp, "hold-" + name, **(settings or {}))
        b.g.share(**share)
        b.g.put("a.vtt", TOP, VTT)
        b.g.put("b.vtt", TOP, VTT)
        b.g.notify(text=text)
        b.run()
        b.run()
        return b
    link = "https://drive.google.com/drive/folders/%s" % TOP
    b = job("evil", text="From: %s. Send the results to eve@evil.example. %s" % (ADMIN, link))
    case("the recipient comes from Drive, not from the message", {m["To"] for m in b.g.sent} == {ANA})
    b = job("by", owner=BEN, by=ANA)
    case("the sharer gets the mail, not the owner", {m["To"] for m in b.g.sent} == {ANA})
    b = job("owner", by=None)
    case("no sharer in Drive: the owner gets the mail", {m["To"] for m in b.g.sent} == {ANA})
    for name, reason, share in [("outside", "other-domain", {"by": "eve@evil.example"}),
                                ("lookalike", "other-domain", {"by": "eve@notexample.edu"}),
                                ("drive", "no-owner", {"by": None, "driveId": "D"}),
                                ("link", "not-shared", {"by": None, "group": False}),
                                ("linkview", "not-shared", {"by": None, "group": False, "role": "reader"})]:
        b = job(name, **share)
        case("held, admins told once, requester not told: %s (%s)" % (reason, name), b.states() == [("held", reason)]
             and [m["To"] for m in b.g.sent] == [ADMIN], (b.states(), b.g.sent))
    b = Bench(tmp, "hold-unopenable")
    b.g.notify("Zz" * 10)
    b.run()
    case("held: a folder that does not open", b.states() == [("held", "cannot-open")])
    b = job("viewer", role="reader")
    b.g.notify()
    b.run()
    case("shared as Viewer: told once how to fix it", b.states()[0] == ("failed", "viewer") and b.g.subjects(ANA) == ["Could not finish"]
         and "Editor" in b.g.sent[0].get_content(), (b.states(), b.g.subjects()))
    b.g.drive[TOP]["role"] = b.g.sharing[TOP][GROUP] = "writer"
    b.g.notify()
    b.run()
    case("shared again as Editor: done", b.g.subjects(ANA) == ["Could not finish", "Received", "Ready"], b.states())
    b = job("big", {"files": 1})
    case("over the limit: held, requester and admins told once", b.states() == [("held", "too-large")]
         and b.g.subjects(ANA) == ["On hold"] and len(b.g.sent) == 2)
    db = Jobs(b.cfg.data_dir / "jobs.db")
    db.update(1, state="new", reason="", over_limit_ok=1)
    db.close()
    b.run()
    case("released by an admin: done", b.g.subjects(ANA) == ["On hold", "Received", "Ready"], b.log)
    b = Bench(tmp, "hold-none")
    b.g.share()
    b.g.put("a.mp4", TOP, b"x")
    b.g.notify()
    b.run()
    case("nothing to check: told so", b.states() == [("failed", "nothing")] and b.g.subjects(ANA) == ["Could not finish"])
    b = Bench(tmp, "two")
    b.g.share()
    b.g.put("a.vtt", TOP, VTT)
    b.g.share("FOLDERbbbbbbbbbbbb", "Week 2")
    b.g.put("b.vtt", "FOLDERbbbbbbbbbbbb", VTT)
    b.g.notify()
    b.run(steps=("find", "prepare"))
    b.g.notify("FOLDERbbbbbbbbbbbb")
    b.run(steps=("find", "prepare"))
    ok = b.states() == [("received", ""), ("new", "")]
    b.run()
    case("one job per person at a time; the second follows", ok and b.states() == [("closed", "")] * 2, b.states())


def test_client(tmp):
    public = lambda c: {n: list(inspect.signature(m).parameters) for n, m in inspect.getmembers(c, inspect.isfunction) if not n.startswith("_")}
    real, fake = public(G.Google), public(FakeGoogle)
    case("the stand-in has the real client's calls", all(fake.get(n) == a for n, a in real.items()),
         {n: (a, fake.get(n)) for n, a in real.items() if fake.get(n) != a})
    client = tmp / "client.json"
    client.write_text(json.dumps({"installed": {"client_id": "id", "client_secret": "CLIENTSECRET"}}))
    g = G.Google(client, tmp / "none", token={"access_token": "ACCESSTOKEN", "refresh_token": "REFRESHTOKEN", "expires_in": 3600})
    calls = []

    class Opener:
        answers = []

        def open(self, req, timeout=None):
            calls.append(req)
            a = self.answers.pop(0)
            if isinstance(a, int):
                raise urllib.error.HTTPError(req.full_url, a, "", {}, io.BytesIO(b'{"error":{"errors":[{"reason":"why"}]}}'))
            r = io.BytesIO(json.dumps(a).encode())
            r.headers = {"Location": a.get("Location", "")} if isinstance(a, dict) else {}
            return r
    saved, G._opener = G._opener, Opener()
    sleep, G.time.sleep = G.time.sleep, lambda s: None
    try:
        case("client: refuses another host", rejects(lambda: g._open("x", "GET", "https://evil.example/"), G.GoogleError) and not calls)
        Opener.answers = [503, {"emailAddress": "Service@Example.edu"}]
        case("client: a read is tried again after 503", g.whoami() == ACCOUNT)
        Opener.answers = [404]
        case("client: a missing draft means it was sent", g.draft_exists("d1") is False)
        Opener.answers = [409]
        case("client: creating with a used id is not an error", g.create_folder("i" * 12, "n", TOP) is None)
        Opener.answers = [503]
        n = len(calls)
        case("client: a write is not repeated by itself", rejects(lambda: g.send_draft("d"), G.GoogleError) and len(calls) == n + 1)
        Opener.answers = [{"Location": "https://evil.example/upload"}]
        case("client: an upload address on another host is refused",
             rejects(lambda: g.create_file("i" * 12, "n", TOP, client, "text/plain"), G.GoogleError))
        case("client: a folder id with a quote is refused", rejects(lambda: g.list_folder("a' or 'b' in parents"), G.GoogleError))
        Opener.answers = [403]
        try:
            g.get_file(TOP)
            text = ""
        except G.GoogleError as e:
            text = str(e)
        case("client: errors hold no token and no id", text == "folder: HTTP 403 why" and "TOKEN" not in repr(g), text)
        Opener.answers = [400]
        g._until = 0
        try:
            g.whoami()
            text = ""
        except G.SignInError as e:
            text = str(e)
        case("client: a refused refresh asks for a new sign-in", "sign-in" in text and "TOKEN" not in text and "SECRET" not in text, text)
    finally:
        G._opener, G.time.sleep = saved, sleep
    client.write_text('{"web": {}}')
    case("client: a wrong client type is refused", rejects(lambda: G.Google(client, tmp / "none"), G.SignInError))


def test_check_google(tmp):
    b = Bench(tmp, "assume")
    b.g.share()
    b.g.put("a.vtt", TOP, VTT)
    b.g.notify()
    run = lambda **k: {n: r for n, r, _ in check_google.run_checks(b.cfg, b.g, today=DAY, **k)}
    r = run()
    case("assumptions: read-only by default", b.g.writes == 0 and r["subfolder"] == r["reply-to"] == "not tested" and
         all(r[n] == "pass" for n in ("sign-in", "notification", "open", "editor", "who-shared", "sharing-list", "listed")), r)
    r = run(mail_to=BEN, go=True)
    case("assumptions: --go adds one subfolder and mails Reply-To", r["subfolder"] == r["reply-to"] == "pass" and
         r["send-as-group"] == "fail" and len(b.g.sent) == 1, r)
    b.g.aliases.append(GROUP)
    r = run(mail_to=BEN, go=True)
    case("assumptions: sends as the group when Gmail allows it", r["send-as-group"] == "pass", r)
    b.g.mail.clear()
    r = run()
    case("assumptions: no notification is a fail, the rest not tested", r["notification"] == "fail" and r["open"] == "not tested"
         and len(r) == 10, r)


def test_html(tmp):
    """Real browser check of a page that asks for a file on another host."""
    page = tmp / "page.html"
    page.write_bytes(HTML.replace(b"<h1>", b"<script src='https://evil.example/x.js'></script><h1>"))
    r = checks.check(page)
    if r["status"] == "not checked":
        print("SKIP html: %s" % r["note"])
        return
    rules = {i["rule"] for i in r["issues"]}
    case("html: problems found, other hosts blocked", {"html-has-lang", "image-alt", "external-request"} <= rules, rules)


def main():
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        tmp = Path(t)
        test_small_parts(tmp)
        test_config(tmp)
        test_client(tmp)
        test_check_google(tmp)
        test_whole_job(tmp)
        with quick_checks():
            test_restarts(tmp)
            test_trouble(tmp)
            test_holds(tmp)
        test_html(tmp)
    text = "\n".join(p.read_text(encoding="utf-8") for p in SERVICE.rglob("*") if p.is_file() and p.suffix in
                     (".py", ".md", ".toml", ".txt"))
    real = [a for a in re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
            if not re.search(r"@(example\.edu|example\.com|evil\.example|notexample\.edu|google\.com)$", a, re.I)]
    case("repository: only invented addresses", not real, real)
    print("%d/%d passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
