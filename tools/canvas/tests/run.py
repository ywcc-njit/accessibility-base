#!/usr/bin/env python3
"""Offline tests for tools/canvas. No network: check_pages.py runs on saved sample HTML, and
replace_file.py runs against an in-memory stand-in for Canvas.

    python tools/canvas/tests/run.py

Prints PASS/FAIL per case; exit code 0 only if all pass.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True          # keep __pycache__ out of the repository
sys.path.insert(0, str(HERE.parent))
import canvas_client  # noqa: E402
import replace_file  # noqa: E402
from canvas_client import CanvasError  # noqa: E402

SAMPLES = HERE / "samples"
CHECK = HERE.parent / "check_pages.py"
RESULTS = []
TOKEN = "1234~FAKETOKENFORTESTSONLY"


def case(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("  [%s]" % detail) if detail and not ok else ""))


def check(*args):
    env = dict(os.environ)
    env.pop("CANVAS_TOKEN", None)
    p = subprocess.run([sys.executable, str(CHECK)] + [str(a) for a in args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    return p.returncode, (p.stdout or "") + (p.stderr or "")


class FakeCanvas:
    """Just enough of Canvas to exercise replace_file.py: files, folders, overwrite uploads."""

    def __init__(self, reset_visibility=False, keep_old_id=False, rename=False):
        self.files = {501: {"id": 501, "display_name": "Week 1 notes.pdf", "folder_id": 77, "size": 5,
                            "updated_at": "2026-01-01T00:00:00Z", "content-type": "application/pdf",
                            "locked": False, "hidden": True, "lock_at": None, "unlock_at": None,
                            "url": "https://canvas.example.edu/files/501/download", "data": b"old!!"}}
        self.redirect = {}
        self.next_id = 900
        self.reset_visibility, self.keep_old_id, self.rename = reset_visibility, keep_old_id, rename
        self.puts = []

    def _public(self, f):
        return {k: v for k, v in f.items() if k != "data"}

    def get(self, path, params=None):
        parts = path.strip("/").split("/")
        if parts[-2] == "files":
            fid = int(parts[-1])
            fid = self.redirect.get(fid, fid)
            if fid not in self.files:
                raise CanvasError("GET %s: HTTP 404" % path)
            return self._public(self.files[fid])
        if parts[0] == "folders":
            return {"id": int(parts[1]), "full_name": "course files/Readings"}
        raise CanvasError("unexpected GET %s" % path)

    def get_all(self, path, params=None):
        if "/folders/by_path/" in path:
            return [{"id": 1, "full_name": "course files"}, {"id": 77, "full_name": "course files/Readings"}]
        if path.startswith("/folders/77/files"):
            return [self._public(f) for f in self.files.values() if f["folder_id"] == 77]
        if path.endswith("/modules"):
            return [{"name": "Week 1", "items": [{"id": 3, "type": "File", "content_id": 501, "title": "Notes"}]}]
        raise CanvasError("unexpected list %s" % path)

    def request(self, method, path, payload=None, params=None):
        if method == "PUT" and path.startswith("/files/"):
            fid = int(path.split("/")[-1])
            self.files[fid].update(payload)
            self.puts.append(payload)
            return self._public(self.files[fid])
        return self.get(path, params)

    def upload(self, course, local, name, folder_id, on_duplicate="overwrite"):
        data = Path(local).read_bytes()
        old = next((f for f in self.files.values() if f["display_name"] == name and f["folder_id"] == folder_id), None)
        nid = self.next_id
        self.next_id += 1
        shown = name if not self.rename else name.replace(".pdf", "-1.pdf")
        self.files[nid] = {"id": nid, "display_name": shown, "folder_id": folder_id, "size": len(data),
                           "updated_at": "2026-02-01T00:00:00Z", "content-type": "application/pdf",
                           "locked": False, "hidden": False if self.reset_visibility else (old or {}).get("hidden", False),
                           "lock_at": None, "unlock_at": None,
                           "url": "https://canvas.example.edu/files/%d/download" % nid, "data": data}
        if old and not self.keep_old_id and not self.rename:
            del self.files[old["id"]]
            self.redirect[old["id"]] = nid
        return self._public(self.files[nid])

    def download(self, url):
        fid = int(url.split("/files/")[1].split("/")[0])
        return self.files[self.redirect.get(fid, fid)]["data"]


def args_for(local, **kw):
    a = argparse.Namespace(course="42", local=str(local), file_id=None, folder=None, name=None, go=False,
                           check_modules=False, allow_new=False, allow_type_change=False, json=False)
    for k, v in kw.items():
        setattr(a, k, v)
    return a


def main():
    # ---------------- check_pages.py on saved HTML
    bad, good = SAMPLES / "bad-page.html", SAMPLES / "good-page.html"
    code, out = check("--html", bad, good, "--json")
    data = json.loads(out)
    items = {Path(i["url"]).name: i for i in data["items"]}
    found = {i["rule"]: i["level"] for i in items["bad-page.html"]["issues"]}
    case("check_pages: bad sample exits 1", code == 1)
    for rule in ("heading-h1", "heading-skip", "heading-empty", "img-alt-missing", "img-alt-filename",
                 "img-alt-placeholder", "link-text", "link-empty", "table-header", "iframe-title", "contrast"):
        case("check_pages: %s FAIL" % rule, found.get(rule) == "FAIL", str(found.get(rule)))
    for rule in ("link-url", "link-filename", "list-structure", "color-words"):
        case("check_pages: %s WARN" % rule, found.get(rule) == "WARN", str(found.get(rule)))
    good_levels = {i["level"] for i in items["good-page.html"]["issues"]}
    case("check_pages: good sample has no FAIL or WARN", not ({"FAIL", "WARN"} & good_levels),
         str(items["good-page.html"]["issues"]))
    code, out = check("--html", good, "--strict")
    case("check_pages: good sample passes --strict", code == 0, out)

    tmp = Path(tempfile.mkdtemp(prefix="canvas-tests-"))
    try:
        extra = tmp / "extra.html"
        extra.write_text('<h3>Late start</h3><p>x</p>'
                         '<table><tr><th>Week</th><th>Topic</th></tr><tr><td>1</td><td>Sets</td></tr></table>'
                         '<table role="presentation"><tr><td>layout</td><td>only</td></tr><tr><td>a</td><td>b</td></tr></table>'
                         '<h2 style="color:#e03e2d">Large red heading</h2>'
                         '<p style="background-color:#1a1a1a"><span style="color:#ffffff">white on dark</span></p>',
                         encoding="utf-8")
        code, out = check("--html", extra, "--json")
        rules = {i["rule"]: i["level"] for i in json.loads(out)["items"][0]["issues"]}
        case("check_pages: first heading h3 is heading-start FAIL", rules.get("heading-start") == "FAIL", str(rules))
        case("check_pages: <th> without scope and no caption are WARN",
             rules.get("table-header-scope") == "WARN" and rules.get("table-caption") == "WARN", str(rules))
        case("check_pages: presentation table not treated as data", "table-header" not in rules, str(rules))
        case("check_pages: 4.29:1 heading passes as large text; white on dark passes", "contrast" not in rules, str(rules))
        warn_only = tmp / "warn-only.html"
        warn_only.write_text('<h2>Schedule</h2><table><tr><th>Week</th><th>Topic</th></tr>'
                             '<tr><td>1</td><td>Sets</td></tr></table>', encoding="utf-8")
        code, out = check("--html", warn_only)
        case("check_pages: WARN only exits 0 without --strict", code == 0, out[-200:])
        code, out = check("--html", warn_only, "--strict")
        case("check_pages: --strict turns WARN into exit 1", code == 1, out[-200:])
        code, out = check("--course", "1")
        case("check_pages: --course without host or token exits 2", code == 2 and TOKEN not in out, out)
        code, out = check("--html", tmp / "missing.html")
        case("check_pages: missing file exits 2", code == 2, out)
        save = tmp / "saved"
        code, out = check("--html", good, "--save-html", save)
        case("check_pages: --save-html does not copy local files", not save.exists() or not any(save.iterdir()), out)

        # ---------------- canvas_client
        tf = tmp / "token.txt"
        tf.write_text("CANVAS_API_TOKEN=%s\n" % TOKEN, encoding="utf-8")
        case("client: token file with NAME= prefix", canvas_client.load_token(str(tf)) == TOKEN)
        tf.write_text("﻿  %s  \n" % TOKEN, encoding="utf-8")
        case("client: token file with BOM and spaces", canvas_client.load_token(str(tf)) == TOKEN)
        case("client: token from CANVAS_TOKEN", canvas_client.load_token(None, {"CANVAS_TOKEN": TOKEN}) == TOKEN)
        try:
            canvas_client.load_token(None, {})
            case("client: no token is an error", False)
        except CanvasError as e:
            case("client: no token is an error", "CANVAS_TOKEN" in str(e))
        case("client: host normalised", canvas_client.normalize_host("https://canvas.example.edu/api/v1/") == "canvas.example.edu"
             and canvas_client.normalize_host("canvas.example.edu") == "canvas.example.edu")
        try:
            canvas_client.normalize_host("http://canvas.example.edu")
            case("client: plain http refused", False)
        except CanvasError:
            case("client: plain http refused", True)
        cv = canvas_client.Canvas("canvas.example.edu", TOKEN)
        case("client: repr does not show the token", TOKEN not in repr(cv))
        case("client: errors are redacted", TOKEN not in cv._redact("failed with %s and ?verifier=abc" % TOKEN)
             and "verifier=[hidden]" in cv._redact("x?verifier=abc"))
        try:
            cv._send("GET", "https://elsewhere.example.com/x")
            case("client: token never sent to another host", False)
        except CanvasError as e:
            case("client: token never sent to another host", "another host" in str(e))

        # ---------------- replace_file.py against the stand-in
        local = tmp / "Week 1 notes.pdf"
        local.write_bytes(b"%PDF-new tagged version")
        fake = FakeCanvas()
        p = replace_file.plan(fake, args_for(local, file_id="501"))
        case("replace: dry-run plan names the old file", p["old"]["id"] == 501 and p["name"] == "Week 1 notes.pdf", str(p))
        case("replace: dry run changes nothing", set(fake.files) == {501})
        p2 = replace_file.plan(fake, args_for(local, folder="course files/Readings"))
        case("replace: target found by folder path and name", p2["old"]["id"] == 501, str(p2))
        ok = replace_file.execute(fake, p, check_modules=True)
        checks = {c["check"].split(" ")[0]: c["status"] for c in p["checks"]}
        case("replace: verified (name, folder, bytes, old id resolves)", ok and all(c["status"] != "FAIL" for c in p["checks"]),
             json.dumps(p["checks"]))
        case("replace: old id now resolves to the new file", any("now resolves to the new file" in c["check"] for c in p["checks"]))
        case("replace: module item naming the old id reported", p["module_items_with_old_id"] and p["module_items_with_old_id"][0]["item"] == "Notes")

        fake = FakeCanvas(reset_visibility=True)
        p = replace_file.plan(fake, args_for(local, file_id="501"))
        ok = replace_file.execute(fake, p)
        case("replace: hidden flag lost on upload is restored", ok and fake.puts == [{"hidden": True}], str(fake.puts))

        fake = FakeCanvas(rename=True)
        p = replace_file.plan(fake, args_for(local, file_id="501"))
        ok = replace_file.execute(fake, p)
        case("replace: Canvas renaming to name-1 is a FAIL", not ok, json.dumps(p["checks"]))

        fake = FakeCanvas(keep_old_id=True)
        p = replace_file.plan(fake, args_for(local, file_id="501"))
        ok = replace_file.execute(fake, p)
        case("replace: old id still pointing at the old file is a FAIL", not ok, json.dumps(p["checks"]))

        docx = tmp / "Week 1 notes.docx"
        docx.write_bytes(b"PK fake")
        try:
            replace_file.plan(FakeCanvas(), args_for(docx, file_id="501"))
            case("replace: different file type refused", False)
        except CanvasError as e:
            case("replace: different file type refused", "not a replacement" in str(e))
        other = tmp / "Other.pdf"
        other.write_bytes(b"x")
        try:
            replace_file.plan(FakeCanvas(), args_for(other, folder="course files/Readings"))
            case("replace: no file of that name refused without --allow-new", False)
        except CanvasError as e:
            case("replace: no file of that name refused without --allow-new", "nothing to replace" in str(e))
        same = tmp / "same.pdf"
        same.write_bytes(b"old!!")
        p = replace_file.plan(FakeCanvas(), args_for(same, file_id="501", name="Week 1 notes.pdf"))
        case("replace: identical bytes detected, nothing to do", p.get("identical") is True, str(p["notes"]))

        env = dict(os.environ)
        env.pop("CANVAS_HOST", None)
        env["CANVAS_TOKEN"] = TOKEN
        r = subprocess.run([sys.executable, str(HERE.parent / "replace_file.py"), str(local), "--course", "42",
                            "--file-id", "501"], capture_output=True, text=True, env=env)
        case("replace: no host exits 2 and does not print the token", r.returncode == 2 and TOKEN not in r.stdout + r.stderr,
             r.stdout + r.stderr)
        r = subprocess.run([sys.executable, str(HERE.parent / "replace_file.py"), "--help"], capture_output=True, text=True)
        case("replace: --help works", r.returncode == 0 and "--go" in r.stdout)
        sha = hashlib.sha256(local.read_bytes()).hexdigest()
        case("replace: plan records the local sha256", replace_file.plan(FakeCanvas(), args_for(local, file_id="501"))["local_sha256"] == sha)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d/%d passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
