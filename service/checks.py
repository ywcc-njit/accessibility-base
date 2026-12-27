"""Runs this library's checkers on downloaded files and puts their results in one form.

Not run directly. Each checker runs in a process of its own with a time limit. A result is
    {"tool", "status": "pass" | "issues" | "not checked", "issues": [{"level", "rule", "message",
     "count"}], "note"}
where "pass" means only that the tool reported no FAIL. A checker that is missing something
(pypdf, Node, a browser) gives "not checked" with the reason, never a pass.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parent.parent
TOOLS = LIB / "tools"
HERE = Path(__file__).resolve().parent
TIMEOUT = 180


def _run(command):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    try:
        p = subprocess.run([str(c) for c in command], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=LIB, env=env, timeout=TIMEOUT, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return None, "", "stopped after %d seconds" % TIMEOUT
    return p.returncode, p.stdout, p.stderr


def screen(path):
    """files.screen in a process of its own. A crash or a timeout is a reason to leave the file out."""
    code, out, _ = _run([sys.executable, HERE / "files.py", "--screen", path])
    return out.strip() if code == 0 else "could not be screened for student records"


def unpack(archive, target, limit, shown):
    """files.unpack in a process of its own. On an error nothing is left in `target`."""
    code, out, _ = _run([sys.executable, HERE / "files.py", "--unpack", archive, target, limit, shown])
    try:
        if code == 0:
            return json.loads(out)
    except ValueError:
        pass
    shutil.rmtree(target, ignore_errors=True)
    return {"error": "the archive could not be opened; share the files themselves"}


def _issue(level, rule, message, count=1):
    return {"level": level, "rule": rule, "message": str(message)[:300], "count": max(1, int(count or 1))}


def _office(data):
    return [_issue(r["level"], r["rule"], r["message"], len(r.get("details", [])))
            for r in data["results"][0]["results"] if r["level"] in ("FAIL", "WARN")]


def _pdf(data):
    return [_issue(c["status"].upper(), c["id"], c["detail"], len(c.get("items", [])))
            for c in data["files"][0]["checks"] if c["status"] in ("fail", "warn")]


def _captions(data):
    grouped = {}
    for i in data["results"][0]["issues"]:
        if i["level"] in ("FAIL", "WARN"):
            grouped.setdefault((i["level"], i["rule"]), []).append(i["message"])
    return [_issue(level, rule, m[0], len(m)) for (level, rule), m in grouped.items()]


def _notebook(data):
    return [_issue("WARN" if f.get("severity") == "warning" else "FAIL",
                   "headings" if f["key"] == "headings" else "alt-text", f["problem"])
            for f in data["files"][0]["findings"]]


def _html(data):
    f = data["files"][0]
    if f.get("error"):
        raise ValueError("the browser could not open the page")
    return ([_issue("FAIL", i["id"], i["message"], i.get("count")) for i in f["issues"]]
            + [_issue("WARN", k, "axe could not decide; look at it: " + f.get("needsReviewHelp", {}).get(k, k), n)
               for k, n in f.get("needsReview", {}).items()])


def _colours(data):
    return [_issue(r["status"], "contrast", "%s on %s is %.2f:1; %s:1 is needed" % (
        r["fg"], r["bg"], r["ratio"], r["need"])) for r in data["results"] if r["status"] in ("FAIL", "WARN")]


def check(path):
    path = Path(path).resolve()
    ext = path.suffix.lower()
    note = ""
    py = {".docx": ("word/check_docx.py", _office), ".pptx": ("powerpoint/check_pptx.py", _office),
          ".pdf": ("pdf/check_pdf.py", _pdf), ".ipynb": ("notebooks/check_notebooks.py", _notebook),
          ".vtt": ("captions/check_captions.py", _captions), ".srt": ("captions/check_captions.py", _captions)}
    if ext in py:
        tool, read = py[ext]
        command = [sys.executable, TOOLS / tool, "--json", path]
    elif ext == ".tex":
        tool, read = "contrast/contrast.py", _colours
        command = [sys.executable, TOOLS / tool, "scan", "--json", path]
        note = "Only the colours were checked. The structure of LaTeX notes can be checked once they are built as a PDF."
    elif ext in (".html", ".htm"):
        tool, read = "html/audit.cjs", _html
        node = os.environ.get("NODE") or shutil.which("node")
        if not node:
            return _not_checked(tool, "Node.js is not installed on the service's machine")
        # --offline: the page may hold scripts, and must not reach other hosts.
        command = [node, TOOLS / tool, "--offline", "--json", path]
    else:
        return _not_checked("", "no checker for this type")
    code, out, err = _run(command)
    if code is None:
        return _not_checked(tool, err)
    try:
        if code not in (0, 1):
            raise ValueError("the checker could not read the file, or is missing something it needs")
        issues = read(json.loads(out))
    except (ValueError, KeyError, IndexError, TypeError) as e:
        return _not_checked(tool, str(e) if type(e) is ValueError else "the checker's output could not be read")
    failed = any(i["level"] == "FAIL" for i in issues)
    if ext == ".pdf" and any(i["rule"] == "tagged" and i["level"] == "FAIL" for i in issues):
        note = ("The PDF has no usable tags. Send the source (Word, PowerPoint or LaTeX) if you have it: "
                "fixing that is better than repairing the PDF.")
    return {"tool": "tools/" + tool, "status": "issues" if failed or code == 1 else "pass", "issues": issues, "note": note}


def _not_checked(tool, why):
    return {"tool": "tools/" + tool if tool else "", "status": "not checked", "issues": [], "note": why}
