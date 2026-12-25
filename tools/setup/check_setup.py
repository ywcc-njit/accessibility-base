#!/usr/bin/env python3
"""Check which programs and packages the accessibility-base tools need here, and what is missing.

Usage:
    python check_setup.py [FOLDER ...] [--need AREAS] [--json] [--path DIRS]

It looks at the file types in each FOLDER (sub-folders included) and works out which areas of
the library the materials need: pdf, latex, html, word, powerpoint, notebooks, captions, contrast, canvas.
--need adds areas by name. With no FOLDER and no --need, it checks every area.

For each program or package those areas need, it reports one of:
    ok          found, new enough
    missing     not found
    outdated    found, too old
    off-path    installed, but not on this shell's PATH (a shell started before the install)
    untested    found, but not a version the library was tested with
and, for anything not ok, the install command for this platform, whether it needs administrator
rights, and roughly how big it is. Items only some jobs need are marked optional.

What it checks
    Python 3.10+ (the interpreter running this script), pypdf, Node.js 18+, the HTML tools'
    npm packages (playwright, axe-core), Chrome or Edge (or Playwright's Chromium), TeX Live
    2025+ (lualatex or pdflatex), Poppler (pdftoppm, pdftotext), Microsoft Word, PowerPoint, nbconvert.

What it cannot check
    Whether an install will succeed (administrator rights, a managed laptop, a proxy), whether
    the tools work end to end (run tools/<area>/tests/run.py for that), or Canvas access.

It changes nothing, installs nothing and uses no network. --path searches only the given folders
(separated like PATH) instead of PATH and the usual install locations: for tests, or to check
a PATH that differs from this shell's.

Exit codes: 0 everything required is ok, 1 something required is missing, outdated or off the
PATH, 2 usage or input error.
"""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

LIB = Path(__file__).resolve().parents[2]
HTML_TOOLS = LIB / "tools" / "html"
VENV = LIB / ".venv"

AREAS = ["pdf", "latex", "html", "word", "powerpoint", "notebooks", "captions", "contrast", "canvas"]

# area -> (required components, optional components)
NEEDS = {
    "pdf": (["python", "pypdf"], ["poppler"]),
    "latex": (["python", "pypdf", "tex"], ["poppler"]),
    "html": (["python", "node", "html-packages", "browser"], []),
    "word": (["python", "pypdf", "word"], []),
    "powerpoint": (["python", "pypdf"], ["poppler", "powerpoint"]),
    "notebooks": (["python", "node", "html-packages", "browser"], ["nbconvert"]),
    "captions": (["python"], []),
    "contrast": (["python"], []),
    "canvas": (["python"], []),
}

# install order: earlier items are needed by later ones
ORDER = ["python", "pypdf", "node", "html-packages", "browser", "tex", "poppler", "word", "powerpoint", "nbconvert"]

EXT_AREAS = {
    ".pdf": ["pdf"],
    ".tex": ["latex"], ".sty": ["latex"], ".cls": ["latex"], ".ltx": ["latex"],
    ".html": ["html", "contrast"], ".htm": ["html", "contrast"],
    ".css": ["contrast"], ".svg": ["contrast"],
    ".docx": ["word"], ".dotx": ["word"], ".doc": ["word"],
    ".ipynb": ["notebooks"],
    ".vtt": ["captions"], ".srt": ["captions"],
    ".pptx": ["powerpoint"], ".ppt": ["powerpoint"],
}
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", ".ipynb_checkpoints"}
MAX_FILES = 50000

MIN_PYTHON = (3, 10)
MIN_PYPDF = (4, 0)
MIN_NODE = (18, 3)
MIN_TEXLIVE = 2025


def system():
    s = platform.system()
    return {"Windows": "windows", "Darwin": "macos"}.get(s, "linux")


def ver_tuple(text):
    m = re.search(r"(\d+)\.(\d+)(?:\.(\d+))?", text or "")
    return tuple(int(x) for x in m.groups(default="0")) if m else None


def ver_str(t):
    return ".".join(str(x) for x in t)


def run_version(exe, args=("--version",)):
    """First non-empty line of `exe --version`, or None."""
    try:
        r = subprocess.run([str(exe)] + list(args), capture_output=True, text=True, timeout=30,
                           encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError):
        return None
    out = (r.stdout or "") + "\n" + (r.stderr or "")
    for line in out.splitlines():
        if line.strip():
            return line.strip()
    return None


class Finder:
    """Finds programs on PATH, or only in --path folders."""

    def __init__(self, path=None):
        self.path = path            # None: PATH plus known locations
        self.isolated = path is not None

    def which(self, name):
        return shutil.which(name, path=self.path) if self.isolated else shutil.which(name)

    def known(self, candidates):
        """First existing file among usual install locations (skipped with --path)."""
        if self.isolated:
            return None
        for c in candidates:
            if c and Path(c).is_file():
                return Path(c)
        return None


def env_dir(name, *parts):
    base = os.environ.get(name)
    return str(Path(base, *parts)) if base else None


def home(*parts):
    return str(Path.home().joinpath(*parts))


# ---------------------------------------------------------------- components

def comp(cid, name, status, found="", detail="", install=None, admin=None, size="", after=""):
    return {"id": cid, "name": name, "status": status, "found": found, "detail": detail,
            "install": install or [], "admin": admin, "size": size, "after": after}


def check_python(sysname):
    v = sys.version_info[:3]
    found = "Python %s at %s" % (ver_str(v), sys.executable)
    if v[:2] >= MIN_PYTHON:
        return comp("python", "Python 3.10+", "ok", found)
    install = {
        "windows": ["winget install Python.Python.3.12",
                    "or the installer from https://www.python.org/downloads/ (tick 'Add python.exe to PATH')"],
        "macos": ["brew install python@3.12",
                  "or the installer from https://www.python.org/downloads/"],
        "linux": ["install python3 (3.10 or newer) from your distribution"],
    }[sysname]
    return comp("python", "Python 3.10+", "outdated", found, "the tools need Python 3.10 or newer",
                install, admin="maybe", size="about 30 MB",
                after="start a new terminal or agent session, then run this check again with the new python")


def externally_managed():
    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        return False          # inside a virtual environment
    try:
        import sysconfig
        return Path(sysconfig.get_paths()["stdlib"], "EXTERNALLY-MANAGED").is_file()
    except Exception:
        return False


def venv_python(sysname):
    return VENV / ("Scripts/python.exe" if sysname == "windows" else "bin/python")


def pip_install(sysname, requirements):
    req = '"%s"' % (LIB / "tools" / requirements / "requirements.txt")
    if externally_managed():
        vpy = venv_python(sysname)
        return ['"%s" -m venv "%s"' % (sys.executable, VENV),
                '"%s" -m pip install -r %s' % (vpy, req),
                "then run every Python tool with \"%s\" instead of python" % vpy], \
            "this Python refuses pip installs (externally managed), so a virtual environment in the library folder is used"
    return ['"%s" -m pip install -r %s' % (sys.executable, req)], ""


def module_version(module):
    try:
        mod = __import__(module)
    except Exception:
        return None
    return getattr(mod, "__version__", "") or "unknown version"


def venv_module_version(sysname, module):
    vpy = venv_python(sysname)
    if not vpy.is_file():
        return None
    line = run_version(vpy, ["-c", "import %s; print(getattr(%s, '__version__', 'unknown version'))" % (module, module)])
    if line and not line.startswith("Traceback") and "Error" not in line:
        return line
    return None


def check_pypdf(sysname):
    name = "pypdf %s+" % ver_str(MIN_PYPDF)
    v = module_version("pypdf")
    where = ""
    if v is None:
        v = venv_module_version(sysname, "pypdf")
        where = " in %s (run the Python tools with %s)" % (VENV, venv_python(sysname)) if v else ""
    install, note = pip_install(sysname, "pdf")
    if v is None:
        return comp("pypdf", name, "missing", "", note or "used by the PDF tools", install,
                    admin="no", size="under 1 MB")
    t = ver_tuple(v)
    if t and t[:2] < MIN_PYPDF:
        return comp("pypdf", name, "outdated", "pypdf %s%s" % (v, where), note, install,
                    admin="no", size="under 1 MB")
    return comp("pypdf", name, "ok", "pypdf %s%s" % (v, where))


def node_candidates(sysname):
    if sysname == "windows":
        c = [env_dir("ProgramFiles", "nodejs", "node.exe"),
             env_dir("ProgramFiles(x86)", "nodejs", "node.exe"),
             env_dir("LOCALAPPDATA", "Programs", "nodejs", "node.exe"),
             env_dir("NVM_SYMLINK", "node.exe")]
        for base in [home("tools"), home(), home("node")]:
            p = Path(base)
            if p.is_dir():
                try:
                    c += [str(d / "node.exe") for d in sorted(p.glob("node*"), reverse=True) if d.is_dir()]
                except OSError:
                    pass
        return c
    return ["/opt/homebrew/bin/node", "/usr/local/bin/node", "/usr/bin/node",
            home(".volta", "bin", "node")]


def check_node(sysname, finder):
    name = "Node.js %s+" % ver_str(MIN_NODE)
    install = {
        "windows": ["winget install OpenJS.NodeJS.LTS",
                    "without administrator rights: the Windows .zip from https://nodejs.org/en/download, "
                    "unpacked into an ordinary folder such as %USERPROFILE%\\tools\\node, and that folder added to PATH"],
        "macos": ["brew install node", "or the installer from https://nodejs.org/en/download"],
        "linux": ["the Linux binaries from https://nodejs.org/en/download (distribution packages are often older than 18)"],
    }[sysname]
    after = "start a new terminal or agent session so PATH is read again, then run this check again"
    exe = finder.which("node")
    off_path = False
    if not exe:
        exe = finder.known(node_candidates(sysname))
        off_path = exe is not None
    if not exe:
        return comp("node", name, "missing", "", "needed by the HTML checks (audit.cjs, keyboard.cjs, print_pdf.cjs)",
                    install, admin="yes (winget's installer asks for it)" if sysname == "windows" else "no (Homebrew)",
                    size="about 30 MB download", after=after)
    line = run_version(exe) or ""
    t = ver_tuple(line)
    found = "Node.js %s at %s" % (line.lstrip("v") or "?", exe)
    if t is None or t[:2] < MIN_NODE:
        return comp("node", name, "outdated", found, "the HTML tools need Node.js 18.3 or newer",
                    install, admin="yes" if sysname == "windows" else "no", size="about 30 MB download", after=after)
    if off_path:
        c = comp("node", name, "off-path", found,
                 "installed, but this shell's PATH does not include %s" % Path(exe).parent,
                 [], after=after + "; or call node and npm by their full paths (the commands below do)")
    else:
        c = comp("node", name, "ok", found)
    c["path"] = str(exe)
    return c


def node_commands(node, sysname):
    """How to call npm and node, given the Node.js component: by full path when it is off the PATH."""
    if not node or node.get("status") != "off-path" or not node.get("path"):
        return "npm", "node"
    folder = Path(node["path"]).parent
    if sysname == "windows":
        return '"%s"' % (folder / "npm.cmd"), '"%s"' % node["path"]
    # npm is a script that runs `node` from PATH, so put the folder first for that one command
    return 'PATH="%s:$PATH" npm' % folder, '"%s"' % node["path"]


def package_version(pkg_json):
    try:
        return json.loads(Path(pkg_json).read_text(encoding="utf-8")).get("version", "?")
    except (OSError, ValueError):
        return None


def check_html_packages(sysname, node=None):
    name = "HTML tool packages (playwright, axe-core)"
    pw_env, axe_env = os.environ.get("PLAYWRIGHT_MODULE"), os.environ.get("AXE_PATH")
    pw_dir = Path(pw_env) if pw_env else HTML_TOOLS / "node_modules" / "playwright"
    axe_file = Path(axe_env) if axe_env else HTML_TOOLS / "node_modules" / "axe-core" / "axe.min.js"
    pw_v = package_version(pw_dir / "package.json")
    axe_ok = axe_file.is_file()
    npm, _ = node_commands(node, sysname)
    install = ['%s --prefix "%s" install' % (npm, HTML_TOOLS)]
    if pw_v and axe_ok:
        axe_v = package_version(axe_file.parent / "package.json") or "?"
        src = " (from PLAYWRIGHT_MODULE / AXE_PATH)" if (pw_env or axe_env) else ""
        return comp("html-packages", name, "ok", "playwright %s, axe-core %s%s" % (pw_v, axe_v, src))
    missing = [n for n, ok in (("playwright", pw_v), ("axe-core", axe_ok)) if not ok]
    return comp("html-packages", name, "missing", "", "not found: %s (in %s)" % (", ".join(missing), HTML_TOOLS / "node_modules"),
                install, admin="no", size="about 20 MB", after="needs Node.js first")


def browser_candidates(sysname):
    if sysname == "windows":
        return [("Chrome", env_dir("ProgramFiles", "Google", "Chrome", "Application", "chrome.exe")),
                ("Chrome", env_dir("ProgramFiles(x86)", "Google", "Chrome", "Application", "chrome.exe")),
                ("Chrome", env_dir("LOCALAPPDATA", "Google", "Chrome", "Application", "chrome.exe")),
                ("Edge", env_dir("ProgramFiles(x86)", "Microsoft", "Edge", "Application", "msedge.exe")),
                ("Edge", env_dir("ProgramFiles", "Microsoft", "Edge", "Application", "msedge.exe"))]
    if sysname == "macos":
        return [("Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                ("Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge")]
    return []


def playwright_chromium(sysname):
    base = {"windows": env_dir("LOCALAPPDATA", "ms-playwright"),
            "macos": home("Library", "Caches", "ms-playwright")}.get(sysname, home(".cache", "ms-playwright"))
    base = os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or base
    if base and Path(base).is_dir():
        found = sorted(Path(base).glob("chromium*"))
        if found:
            return found[-1]
    return None


def check_browser(sysname, finder, node=None):
    name = "Chrome, Edge or Playwright's Chromium"
    env = os.environ.get("BROWSER_PATH")
    if env and Path(env).is_file():
        return comp("browser", name, "ok", "BROWSER_PATH %s" % env)
    for label, exe in (("Chrome", "chrome"), ("Chrome", "google-chrome"), ("Chromium", "chromium"),
                       ("Edge", "msedge"), ("Edge", "microsoft-edge")):
        p = finder.which(exe)
        if p:
            return comp("browser", name, "ok", "%s at %s" % (label, p))
    if not finder.isolated:
        for label, p in browser_candidates(sysname):
            if p and Path(p).is_file():
                return comp("browser", name, "ok", "%s at %s" % (label, p))
        pw = playwright_chromium(sysname)
        if pw:
            return comp("browser", name, "ok", "Playwright Chromium in %s" % pw)
    cli = HTML_TOOLS / "node_modules" / "playwright" / "cli.js"
    _, node_cmd = node_commands(node, sysname)
    return comp("browser", name, "missing", "", "the HTML tools drive a Chromium browser",
                ['%s "%s" install chromium' % (node_cmd, cli), "or install Google Chrome or Microsoft Edge"],
                admin="no", size="about 150 MB download", after="needs the HTML tool packages first")


def check_tex(sysname, finder):
    name = "TeX Live %d+" % MIN_TEXLIVE
    install = {
        "windows": ["install-tl-windows.exe from https://tug.org/texlive/acquire-netinstall.html (run it and follow the installer)"],
        "macos": ["MacTeX from https://tug.org/mactex/", "or: brew install --cask mactex-no-gui"],
        "linux": ["install-tl from https://tug.org/texlive/acquire-netinstall.html (distribution packages are often older than %d)" % MIN_TEXLIVE],
    }[sysname]
    size = "several GB for the full scheme; an hour or more"
    admin = {"windows": "no, for a single-user install", "macos": "yes", "linux": "no, in your home folder"}[sysname]
    after = "start a new terminal or agent session so PATH is read again, then run this check again"
    engines = []
    for e in ("lualatex", "pdflatex"):
        p = finder.which(e)
        if p:
            engines.append((e, p))
    if not engines:
        cands = []
        if sysname == "windows" and not finder.isolated:
            if Path("C:/texlive").is_dir():
                years = sorted(Path("C:/texlive").glob("20*"), reverse=True)
                cands = [str(y / "bin" / "windows" / "lualatex.exe") for y in years]
        elif not finder.isolated:
            cands = ["/Library/TeX/texbin/lualatex", "/usr/local/texlive/%d/bin/x86_64-linux/lualatex" % MIN_TEXLIVE]
        p = finder.known(cands)
        if p:
            line = run_version(p) or ""
            return comp("tex", name, "off-path", "%s at %s" % (line, p),
                        "installed, but this shell's PATH does not include %s" % p.parent, [], after=after)
        return comp("tex", name, "missing", "", "LaTeX's tagging needs TeX Live %d or newer" % MIN_TEXLIVE,
                    install, admin=admin, size=size, after=after)
    e, p = engines[0]
    line = run_version(p) or ""
    names = ", ".join(x for x, _ in engines)
    m = re.search(r"TeX Live (\d{4})", line)
    if m:
        year = int(m.group(1))
        found = "TeX Live %d (%s)" % (year, names)
        if year >= MIN_TEXLIVE:
            return comp("tex", name, "ok", found)
        return comp("tex", name, "outdated", found,
                    "tagging needs TeX Live %d or newer; install the current year alongside (tlmgr does not upgrade across years)" % MIN_TEXLIVE,
                    install, admin=admin, size=size, after=after)
    if "MiKTeX" in line:
        return comp("tex", name, "untested", "%s (%s)" % (line, names),
                    "the library was tested with TeX Live 2025 and 2026 only. Build templates/latex/notes-example.tex "
                    "with the build script first; if tagging fails, install TeX Live",
                    install, admin=admin, size=size)
    return comp("tex", name, "untested", "%s (%s)" % (line or "unknown version", names),
                "could not tell which TeX distribution this is", install, admin=admin, size=size)


def check_poppler(sysname, finder):
    name = "Poppler (pdftoppm, pdftotext)"
    found = [(n, finder.which(n)) for n in ("pdftoppm", "pdftotext")]
    have = [n for n, p in found if p]
    install = {"windows": ["comes with TeX Live on Windows; or install Poppler for Windows and add its bin folder to PATH"],
               "macos": ["brew install poppler"],
               "linux": ["install poppler-utils from your distribution"]}[sysname]
    if len(have) == 2:
        return comp("poppler", name, "ok", ", ".join("%s at %s" % (n, p) for n, p in found))
    missing = [n for n, p in found if not p]
    return comp("poppler", name, "missing", ", ".join(have),
                "not found: %s (page renders for comparisons; fidelity.py)" % ", ".join(missing),
                install, admin="no", size="about 20 MB")


def check_word(sysname):
    name = "Microsoft Word"
    install = ["Microsoft 365 apps from the instructor's NJIT Microsoft 365 account (office.com, Install apps); "
               "this needs their sign-in, so it is not something the agent installs"]
    if sysname == "windows":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"Word.Application\CurVer") as k:
                cur = winreg.QueryValueEx(k, "")[0]
            return comp("word", name, "ok", "%s (registered for automation)" % cur)
        except OSError:
            pass
        return comp("word", name, "missing", "",
                    "export_pdf.ps1 and Word's own Check Accessibility need desktop Word; check_docx.py does not",
                    install, admin="yes", size="several GB")
    if sysname == "macos" and Path("/Applications/Microsoft Word.app").is_dir():
        return comp("word", name, "ok", "/Applications/Microsoft Word.app",
                    "export_pdf.ps1 runs on Windows only; on a Mac, export from Word itself and check the PDF with tools/pdf")
    return comp("word", name, "missing", "",
                "export_pdf.ps1 needs Word on Windows; check_docx.py works without Word",
                install, admin="yes", size="several GB")


def check_powerpoint(sysname):
    name = "Microsoft PowerPoint (PDF export)"
    if sysname == "windows":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, r"PowerPoint.Application\CurVer") as k:
                return comp("powerpoint", name, "ok", "%s (registered for automation)" % winreg.QueryValueEx(k, "")[0])
        except OSError:
            pass
    elif sysname == "macos" and Path("/Applications/Microsoft PowerPoint.app").is_dir():
        return comp("powerpoint", name, "ok", "/Applications/Microsoft PowerPoint.app",
                    "export_pdf.ps1 runs on Windows only; on a Mac, export from PowerPoint itself")
    return comp("powerpoint", name, "missing", "",
                "only for export_pdf.ps1 and PowerPoint's own checker; check_pptx.py and fix_pptx.py do not need it",
                ["Microsoft 365 apps from the instructor's NJIT Microsoft 365 account (office.com, Install apps); "
                 "this needs their sign-in, so it is not something the agent installs"], admin="yes", size="several GB")


def check_nbconvert(sysname):
    name = "nbconvert 7+ (notebook export)"
    v = module_version("nbconvert") or venv_module_version(sysname, "nbconvert")
    if v:
        t = ver_tuple(v)
        if t and t[0] >= 7:
            return comp("nbconvert", name, "ok", "nbconvert %s" % v)
    install, note = pip_install(sysname, "notebooks")
    return comp("nbconvert", name, "missing" if not v else "outdated", "nbconvert %s" % v if v else "",
                note or "only for exporting notebooks to HTML", install, admin="no", size="about 10 MB")


def package_manager(sysname, finder):
    for name in {"windows": ["winget"], "macos": ["brew"], "linux": ["apt", "dnf", "pacman"]}[sysname]:
        if finder.which(name):
            return name
    return None


# ---------------------------------------------------------------- folders

def scan(folders):
    counts, areas, notes, n = {}, set(), [], 0
    for folder in folders:
        for root, dirs, files in os.walk(folder):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                n += 1
                if n > MAX_FILES:
                    notes.append("stopped after %d files" % MAX_FILES)
                    return counts, areas, notes
                ext = Path(f).suffix.lower()
                if ext in EXT_AREAS:
                    counts[ext] = counts.get(ext, 0) + 1
                    areas.update(EXT_AREAS[ext])
    if counts.get(".ppt"):
        notes.append(".ppt files: convert to .pptx in PowerPoint first; check_pptx.py reads only .pptx")
    if counts.get(".doc"):
        notes.append(".doc files: convert to .docx in Word first; check_docx.py reads only .docx")
    return counts, areas, notes


# ---------------------------------------------------------------- main

def plan(areas):
    required, optional = set(), set()
    for a in areas:
        req, opt = NEEDS[a]
        required.update(req)
        optional.update(opt)
    optional -= required
    return [c for c in ORDER if c in required], [c for c in ORDER if c in optional]


def run_checks(ids, sysname, finder):
    done = {}
    fns = {
        "python": lambda: check_python(sysname),
        "pypdf": lambda: check_pypdf(sysname),
        "node": lambda: check_node(sysname, finder),
        "html-packages": lambda: check_html_packages(sysname, done.get("node")),
        "browser": lambda: check_browser(sysname, finder, done.get("node")),
        "tex": lambda: check_tex(sysname, finder),
        "poppler": lambda: check_poppler(sysname, finder),
        "word": lambda: check_word(sysname),
        "powerpoint": lambda: check_powerpoint(sysname),
        "nbconvert": lambda: check_nbconvert(sysname),
    }
    out = []
    for i in ids:         # in ORDER, so Node.js is checked before the items that use it
        done[i] = fns[i]()
        out.append(done[i])
    return out


def text_report(r):
    out = []
    if r["folders"]:
        out.append("Setup check for: %s" % ", ".join(r["folders"]))
        files = ", ".join("%d %s" % (n, ext) for ext, n in sorted(r["files"].items()))
        out.append("Materials found: %s" % (files or "none of the types the library checks"))
    out.append("Areas: %s" % (", ".join(r["areas"]) or "none"))
    out.append("Platform: %s; package manager: %s; library: %s" % (r["platform"], r["package_manager"] or "none found", r["lib"]))
    for n in r["notes"]:
        out.append("Note: %s" % n)
    out.append("")
    for c in r["components"]:
        tag = c["status"].upper() if c["status"] != "ok" else "ok"
        if not c["required"] and c["status"] != "ok":
            tag = "optional"
        line = "  %-9s %-42s %s" % (tag, c["name"], c["found"])
        out.append(line.rstrip())
        if c["status"] == "ok":
            if c["detail"]:
                out.append("            note: %s" % c["detail"])
            continue
        if c["detail"]:
            out.append("            %s" % c["detail"])
        out.append("            needed for: %s%s" % (", ".join(c["needed_for"]), "" if c["required"] else " (optional)"))
        for i, cmd in enumerate(c["install"]):
            out.append("            %s %s" % ("install:" if i == 0 else "        ", cmd))
        facts = [x for x in ("administrator rights: %s" % c["admin"] if c["admin"] else "", c["size"]) if x]
        if facts:
            out.append("            %s" % "; ".join(facts))
        if c["after"]:
            out.append("            then: %s" % c["after"])
    out.append("")
    todo = [c["name"] for c in r["components"] if c["required"] and c["status"] != "ok"]
    warn = [c["name"] for c in r["components"] if (not c["required"] or c["status"] == "untested") and c["status"] != "ok"]
    if todo:
        out.append("-> %d required item(s) to install or fix, in this order: %s" % (len(todo), "; ".join(todo)))
    else:
        out.append("-> everything required is present")
    if warn:
        out.append("   also worth a look: %s" % "; ".join(warn))
    if r["test_areas"]:
        out.append("   Then run each area's tests:")
        for a in r["test_areas"]:
            out.append('     python "%s"' % (Path(r["lib"]) / "tools" / a / "tests" / "run.py"))
    return "\n".join(out)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("folders", nargs="*", help="materials folders to look at (default: none)")
    ap.add_argument("--need", default="", help="extra areas, comma-separated: " + ", ".join(AREAS) + ", or all")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--path", help="search only these folders (os.pathsep-separated) instead of PATH and the usual locations")
    opts = ap.parse_args(argv)

    for f in opts.folders:
        if not Path(f).is_dir():
            print("error: not a folder: %s" % f, file=sys.stderr)
            return 2
    extra = [a.strip().lower() for a in opts.need.split(",") if a.strip()]
    if "all" in extra:
        extra = list(AREAS)
    bad = [a for a in extra if a not in AREAS]
    if bad:
        print("error: unknown area(s): %s (known: %s)" % (", ".join(bad), ", ".join(AREAS)), file=sys.stderr)
        return 2

    counts, areas, notes = scan(opts.folders)
    areas.update(extra)
    if not opts.folders and not extra:
        areas = set(AREAS)
    areas = [a for a in AREAS if a in areas]

    sysname = system()
    finder = Finder(opts.path)
    required, optional = plan(areas)
    comps = run_checks(required + optional, sysname, finder)
    for c in comps:
        c["required"] = c["id"] in required
        c["needed_for"] = [a for a in areas if c["id"] in NEEDS[a][0] + NEEDS[a][1]]

    test_areas = sorted({a if a != "latex" else "pdf" for a in areas} |
                        ({"html"} if "notebooks" in areas else set()))
    test_areas = [a for a in test_areas if (LIB / "tools" / a / "tests" / "run.py").is_file()]
    report = {
        "tool": "check_setup.py",
        "lib": str(LIB),
        "platform": sysname,
        "python": sys.executable,
        "package_manager": package_manager(sysname, finder),
        "folders": [str(Path(f).resolve()) for f in opts.folders],
        "files": counts,
        "areas": areas,
        "notes": notes,
        "components": comps,
        "test_areas": test_areas,
    }
    failing = [c for c in comps if c["required"] and c["status"] in ("missing", "outdated", "off-path")]
    report["pass"] = not failing
    if opts.json:
        print(json.dumps(report, indent=2))
    else:
        print(text_report(report))
    return 1 if failing else 0


if __name__ == "__main__":
    sys.exit(main())
