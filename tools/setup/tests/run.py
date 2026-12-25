#!/usr/bin/env python3
"""Tests for tools/setup/check_setup.py. Builds tiny folders and fake programs in a temporary folder.

    python tools/setup/tests/run.py

The fake programs (node, lualatex, chrome) only print a version line, and --path makes the
checker look only at them, so the results do not depend on what this machine has installed.
Prints PASS/FAIL per case; exit code 0 only if all pass.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "check_setup.py"
WINDOWS = os.name == "nt"
RESULTS = []


def case(name, ok, detail=""):
    ok = bool(ok)
    RESULTS.append(ok)
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "  -> %s" % detail))


def fake(bindir, name, line):
    """A program that prints one line, for --version."""
    bindir.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        p = bindir / (name + ".cmd")
        p.write_text("@echo off\r\necho %s\r\n" % line, encoding="ascii")
    else:
        p = bindir / name
        p.write_text("#!/bin/sh\necho '%s'\n" % line, encoding="ascii")
        p.chmod(0o755)
    return p


def folder(root, name, files):
    d = root / name
    for f in files:
        p = d / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("made up for the tests\n", encoding="utf-8")
    return d


def run(args, cwd, env_extra=None):
    env = dict(os.environ)
    for k in ("PLAYWRIGHT_MODULE", "AXE_PATH", "BROWSER_PATH"):
        env.pop(k, None)
    env.update(env_extra or {})
    r = subprocess.run([sys.executable, str(TOOL)] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", cwd=str(cwd), env=env, timeout=120)
    return r


def as_json(r):
    try:
        return json.loads(r.stdout)
    except ValueError:
        return None


def comps(report):
    return {c["id"]: c for c in (report or {}).get("components", [])}


def snapshot(d):
    return sorted((str(p.relative_to(d)), p.stat().st_mtime_ns, p.stat().st_size) for p in d.rglob("*"))


def main():
    tmp = Path(tempfile.mkdtemp(prefix="setup-tests-"))
    try:
        # fake HTML tool packages, used through PLAYWRIGHT_MODULE and AXE_PATH
        pw = tmp / "fake-modules" / "playwright"
        pw.mkdir(parents=True)
        (pw / "package.json").write_text('{"version": "1.49.0"}', encoding="utf-8")
        axe_dir = tmp / "fake-modules" / "axe-core"
        axe_dir.mkdir(parents=True)
        (axe_dir / "axe.min.js").write_text("/* fake */", encoding="utf-8")
        (axe_dir / "package.json").write_text('{"version": "4.10.0"}', encoding="utf-8")
        packages = {"PLAYWRIGHT_MODULE": str(pw), "AXE_PATH": str(axe_dir / "axe.min.js")}
        no_packages = {"PLAYWRIGHT_MODULE": str(tmp / "nowhere"), "AXE_PATH": str(tmp / "nowhere" / "axe.min.js")}

        good = tmp / "bin-good"
        fake(good, "node", "v20.11.0")
        fake(good, "lualatex", "This is LuaHBTeX, Version 1.24.0 (TeX Live 2026)")
        fake(good, "chrome", "Google Chrome 130.0")
        old = tmp / "bin-old"
        fake(old, "node", "v16.20.0")
        fake(old, "lualatex", "This is LuaHBTeX, Version 1.17.0 (TeX Live 2023)")
        miktex = tmp / "bin-miktex"
        fake(miktex, "lualatex", "This is LuaHBTeX, Version 1.18.0 (MiKTeX 24.1)")
        empty = tmp / "bin-empty"
        empty.mkdir()

        captions = folder(tmp, "captions-only", ["rec/lecture.vtt"])
        html = folder(tmp, "html-page", ["web/page.html", "web/style.css"])
        tex = folder(tmp, "tex-notes", ["notes/week1.tex"])
        mixed = folder(tmp, "mixed", ["a.pptx", "b.ppt", "old.doc", "node_modules/x/readme.html", ".git/index.html"])

        # 1 help
        r = run(["--help"], tmp)
        case("--help exits 0 and shows the usage", r.returncode == 0 and "Usage" in r.stdout, r.stderr)

        # 2 usage errors
        r = run(["--need", "slides"], tmp)
        case("an unknown area is a usage error (exit 2)", r.returncode == 2 and "unknown area" in r.stderr, r.returncode)
        r = run([str(tmp / "no-such-folder")], tmp)
        case("a missing folder is a usage error (exit 2)", r.returncode == 2, r.returncode)

        # 3 captions only: Python is all it needs
        r = run([str(captions), "--json", "--path", str(empty)], tmp)
        j = as_json(r)
        case("a folder of captions needs only the captions area",
             j and j["areas"] == ["captions"] and list(comps(j)) == ["python"], r.stdout[:300])
        case("Python alone passes (exit 0)", r.returncode == 0 and j and j["pass"] is True, r.returncode)

        # 4 HTML with everything present
        r = run([str(html), "--json", "--path", str(good)], tmp, packages)
        j = as_json(r)
        c = comps(j)
        case("an HTML page needs the html and contrast areas", j and j["areas"] == ["html", "contrast"], j and j["areas"])
        case("fake Node 20.11.0 is found and ok",
             c.get("node", {}).get("status") == "ok" and "20.11.0" in c["node"]["found"], c.get("node"))
        case("packages from PLAYWRIGHT_MODULE and AXE_PATH count",
             c.get("html-packages", {}).get("status") == "ok", c.get("html-packages"))
        case("a browser on the given path counts", c.get("browser", {}).get("status") == "ok", c.get("browser"))
        case("everything present: exit 0", r.returncode == 0, r.stdout[-400:])

        # 5 HTML with old Node
        r = run([str(html), "--json", "--path", str(old)], tmp, packages)
        c = comps(as_json(r))
        case("Node 16 is outdated", c.get("node", {}).get("status") == "outdated", c.get("node"))
        case("an outdated required item fails (exit 1)", r.returncode == 1, r.returncode)

        # 6 HTML with nothing installed
        r = run([str(html), "--json", "--path", str(empty)], tmp, no_packages)
        j = as_json(r)
        c = comps(j)
        case("missing Node is reported with an install command",
             c.get("node", {}).get("status") == "missing" and c["node"]["install"], c.get("node"))
        case("missing packages give the npm command for the library's tools/html",
             c.get("html-packages", {}).get("status") == "missing"
             and any("npm --prefix" in x and str(Path("tools", "html")) in x for x in c["html-packages"]["install"]),
             c.get("html-packages"))
        case("missing browser is reported", c.get("browser", {}).get("status") == "missing", c.get("browser"))
        case("missing items fail (exit 1, pass false)", r.returncode == 1 and j["pass"] is False, r.returncode)
        r = run([str(html), "--path", str(empty)], tmp, no_packages)
        order = [r.stdout.find("MISSING   Node.js"), r.stdout.find("MISSING   HTML tool packages")]
        case("the text report lists Node before the packages", -1 not in order and order[0] < order[1], r.stdout[:600])
        case("the text report names administrator rights and size",
             "administrator rights" in r.stdout and "MB" in r.stdout, r.stdout[:600])

        # 7 TeX versions
        r = run([str(tex), "--json", "--path", str(good)], tmp)
        c = comps(as_json(r))
        case("TeX Live 2026 is ok", c.get("tex", {}).get("status") == "ok" and "2026" in c["tex"]["found"], c.get("tex"))
        case("Poppler is optional for LaTeX", "poppler" in c and not c["poppler"]["required"], c.get("poppler"))
        r = run([str(tex), "--json", "--path", str(old)], tmp)
        c = comps(as_json(r))
        case("TeX Live 2023 is outdated", c.get("tex", {}).get("status") == "outdated", c.get("tex"))
        r = run([str(tex), "--json", "--path", str(miktex)], tmp)
        c = comps(as_json(r))
        case("MiKTeX is untested, not failed", c.get("tex", {}).get("status") == "untested", c.get("tex"))
        r = run([str(tex), "--json", "--path", str(empty)], tmp)
        c = comps(as_json(r))
        case("no TeX at all is missing", c.get("tex", {}).get("status") == "missing", c.get("tex"))

        # 8 file types without a tool, skipped folders
        r = run([str(mixed), "--json", "--path", str(empty)], tmp)
        j = as_json(r)
        notes = " ".join(j["notes"]) if j else ""
        case("old .ppt and .doc get notes", ".ppt files" in notes and ".doc files" in notes, notes)
        case(".pptx needs the powerpoint area", j and "powerpoint" in j["areas"], j and j["areas"])
        case("files under node_modules and .git are skipped", j and "html" not in j["areas"], j and j["areas"])

        # 9 --need
        r = run(["--need", "all", "--json", "--path", str(empty)], tmp, no_packages)
        j = as_json(r)
        case("--need all checks every area", j and len(j["areas"]) == 9, j and j["areas"])
        r = run(["--json", "--path", str(empty)], tmp, no_packages)
        j2 = as_json(r)
        case("no folder and no --need means every area", j2 and j2["areas"] == (j or {}).get("areas"), j2 and j2["areas"])
        r = run([str(captions), "--need", "pdf", "--json", "--path", str(empty)], tmp)
        j = as_json(r)
        case("--need adds to the areas found", j and j["areas"] == ["pdf", "captions"], j and j["areas"])

        # 10 Node installed but off the PATH (a session started before the install): the next
        #    commands must call npm and node by full path, or they fail in that same session
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_setup", str(TOOL))
        cs = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cs)
        node_exe = tmp / "nodejs" / "node.exe"
        off = {"status": "off-path", "path": str(node_exe)}
        npm, node = cs.node_commands(off, "windows")
        case("off the PATH on Windows: npm.cmd and node.exe by full path",
             npm == '"%s"' % (node_exe.parent / "npm.cmd") and node == '"%s"' % node_exe, (npm, node))
        npm, node = cs.node_commands(off, "macos")
        case("off the PATH on macOS: npm with Node's folder first on PATH",
             npm.startswith('PATH="%s:' % node_exe.parent) and npm.endswith(" npm"), npm)
        case("on the PATH: plain npm and node",
             cs.node_commands({"status": "ok", "path": str(node_exe)}, "windows") == ("npm", "node"))
        saved = {k: os.environ.get(k) for k in ("PLAYWRIGHT_MODULE", "AXE_PATH")}
        os.environ.update(no_packages)
        try:
            c = cs.check_html_packages("windows", off)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        case("the package install command uses that npm",
             c["install"] and c["install"][0].startswith('"%s"' % (node_exe.parent / "npm.cmd")), c["install"])

        # 11 it changes nothing
        before = snapshot(tmp)
        run([str(html), "--path", str(empty)], tmp, no_packages)
        run([str(tex), "--json", "--path", str(good)], tmp)
        case("the checker writes nothing", snapshot(tmp) == before)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print("%d/%d passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
