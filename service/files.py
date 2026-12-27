"""What to do with each file in a shared folder: its kind, a safe local name, and the screening
for student records and suspicious content, and unpacking zip archives.

Not run directly, except that the runner starts `files.py --screen FILE` and `files.py --unpack ...`
in a process of its own with a time limit, because the file was written by someone else.

The screening looks at names and text. It can miss student records: a scan has no text to read,
and an unusual layout may not match. It is a safety net, not a guarantee.
"""
import json
import re
import shutil
import stat
import sys
import zipfile
from pathlib import Path

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
GOOGLE = "application/vnd.google-apps."
EXPORTS = {GOOGLE + "document": (DOCX, ".docx"), GOOGLE + "presentation": (PPTX, ".pptx")}
CHECKED = {".docx", ".pptx", ".pdf", ".tex", ".html", ".htm", ".ipynb", ".vtt", ".srt"}
# Pictures and styles that a .tex, .html or .ipynb file uses. Downloaded only next to one of those.
COMPANION = {".png", ".jpg", ".jpeg", ".gif", ".svg", ".eps", ".webp", ".css", ".js", ".sty", ".cls",
             ".bib", ".bst"}
USES_COMPANIONS = {".tex", ".html", ".htm", ".ipynb"}
SKIPS = [
    ({".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".wmv"}, "video files are not handled; captions (.vtt, .srt) are"),
    ({".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}, "audio files are not handled"),
    ({".7z", ".rar", ".gz", ".tar", ".tgz"}, "of the archives only .zip is opened; share the files themselves"),
    ({".exe", ".msi", ".bat", ".cmd", ".ps1", ".sh", ".com", ".scr", ".jar", ".app", ".dmg", ".vbs"},
     "programs are not handled"),
    ({".doc"}, "old Word format; save it as .docx"),
    ({".ppt"}, "old PowerPoint format; save it as .pptx"),
    ({".docm", ".pptm", ".dotm"}, "the file contains macros; save it without them"),
]
STUDENT = "looks like student records"
STUDENT_NAME = re.compile(r"\b(rosters?|grade ?books?|grades|class ?lists?|student ?lists?|submissions?|"
                          r"attendance|transcripts? of (grades|records))\b", re.I)
EMAIL = re.compile(r"[\w.+-]{2,40}@[\w-]{1,40}(?:\.[\w-]{1,20}){1,3}")
STUDENT_ID = re.compile(r"(?<![\w.])\d{8,9}(?![\w.])")
ID_HEADING = re.compile(r"\b(student (id|name|number)s?|ucid|njit id)\b", re.I)
MAX_UNPACKED = 1000 * 1000 * 1000
MAX_TEXT = 5 * 1000 * 1000
MAX_ZIP_ENTRIES = 2000
ZIP_NOISE = re.compile(r"(^|/)(__MACOSX/|\._|\.DS_Store$|Thumbs\.db$|desktop\.ini$)", re.I)


def classify(name, mime, folder_path=""):
    """(handling, reason, extension). handling: check, companion, unpack or skip."""
    if mime in EXPORTS:
        ext = EXPORTS[mime][1]
    elif mime == GOOGLE + "shortcut":
        return "skip", "a shortcut; share the file itself", ""
    elif mime.startswith(GOOGLE):
        return "skip", "Google %s files are not handled" % mime[len(GOOGLE):].replace("spreadsheet", "Sheets"), ""
    else:
        ext = Path(name).suffix.lower()
    words = re.sub(r"[_\-./]+", " ", "%s %s" % (folder_path, name))
    if STUDENT_NAME.search(words):
        return "skip", STUDENT + " (by its name)", ext
    for group, reason in SKIPS:
        if ext in group:
            return "skip", reason, ext
    if ext == ".zip":
        return "unpack", "", ext
    if ext in CHECKED:
        return "check", "", ext
    if ext in COMPANION:
        return "companion", "", ext
    return "skip", "this type of file is not handled", ext


def safe_name(name, taken=()):
    """A file or folder name that is safe on Windows and Linux, and not in `taken` (lower case)."""
    name = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*\u200b-\u200f\u202a-\u202e\u2066-\u2069]', "_", name).strip().rstrip(". ")
    stem, dot, ext = name.rpartition(".")
    if not stem or len(ext) > 10:
        stem, dot, ext = name, "", ""
    stem = stem[:80].rstrip(". ") or "file"
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", stem, re.I) or stem.startswith("-"):
        stem = "_" + stem
    out, n = stem + dot + ext, 2
    while out.lower() in taken:
        out, n = "%s (%d)%s%s" % (stem, n, dot, ext), n + 1
    return out


def _text(path, ext):
    if ext in (".docx", ".pptx"):
        with zipfile.ZipFile(path) as z:
            parts = [i for i in z.infolist() if i.filename.endswith(".xml") and
                     re.match(r"(word|ppt)/", i.filename)]
            text, size = [], 0
            for i in parts:
                if size > MAX_TEXT:
                    break
                raw = z.read(i).decode("utf-8", "replace")
                size += len(raw)
                text.append(re.sub(r"<[^>]+>", "", re.sub(r"</(w:p|w:tc|a:p|a:tc)>|<(w:tab|w:br|a:br)\b[^>]*>", "\n", raw)))
            return "\n".join(text)
    if ext == ".pdf":
        import pypdf
        out = []
        for i, page in enumerate(pypdf.PdfReader(path).pages):
            if i >= 40:
                break
            out.append(page.extract_text() or "")
        return "\n".join(out)
    with open(path, "rb") as f:
        return f.read(MAX_TEXT).decode("utf-8", "replace")


def screen(path):
    """A reason to leave the file out, or ""."""
    path = Path(path)
    ext = path.suffix.lower()
    with open(path, "rb") as f:
        head = f.read(1024)
    if not head:
        return "the file is empty"
    if ext in (".docx", ".pptx"):
        if not zipfile.is_zipfile(path):
            return "the content does not match the file type"
        with zipfile.ZipFile(path) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_UNPACKED:
                return "suspicious: it unpacks to more than 1 GB"
            names = set(z.namelist())
        if any(n.endswith("vbaProject.bin") for n in names):
            return "the file contains macros; save it without them"
    elif ext == ".pdf" and b"%PDF" not in head:
        return "the content does not match the file type"
    elif ext not in COMPANION and ext != ".pdf" and b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "the content does not match the file type"
    if ext in COMPANION:
        return ""
    try:
        text = _text(path, ext)
    except ImportError:
        return "could not be screened for student records"
    except Exception:           # a damaged file: the checker says so in its own words
        return ""
    emails = {m.lower() for m in EMAIL.findall(text)}
    ids = set(STUDENT_ID.findall(text))
    if len(emails) >= 15 or (ID_HEADING.search(text) and max(len(ids), len(emails)) >= 5):
        return STUDENT
    return ""


class TooLarge(Exception):
    pass


def unpack(archive, target, limit, shown=""):
    """Unpacks a zip into the new folder `target`: {"files": [...]}, or {"error": why it was left out}.

    Only files that classify() wants are written; the others are listed with the reason. `shown` is
    the archive's display path. Nothing in the archive is trusted: local names are made here, never
    taken from it, so no name can point outside `target`, and the bytes are counted as they are
    written, whatever sizes the archive claims. Raises TooLarge above `limit` bytes.
    """
    target, out, folders, taken, total = Path(target), [], {}, {}, 0
    target.mkdir()
    try:
        with zipfile.ZipFile(archive) as z:
            entries = z.infolist()
            if len(entries) > MAX_ZIP_ENTRIES:
                return {"error": "the archive holds more than %d entries" % MAX_ZIP_ENTRIES}
            if any(i.flag_bits & 1 for i in entries):
                return {"error": "the archive has a password; share the files themselves"}
            for n, info in enumerate(entries, 1):
                inner = "/".join(p for p in info.filename.replace("\\", "/").split("/") if p)
                if info.is_dir() or not inner or ZIP_NOISE.search(inner):
                    continue
                *parents, name = inner.split("/")
                parents = "/".join([shown, *parents])
                handling, reason, ext = classify(name, "", parents)
                if handling == "unpack":
                    handling, reason = "skip", "an archive inside an archive is not opened"
                if stat.S_ISLNK(info.external_attr >> 16):
                    handling, reason = "skip", "a link, not a file"
                entry = {"name": name, "path": shown + "/" + inner, "parents": parents + "/",
                         "handling": handling, "reason": reason, "local": "", "size": 0}
                out.append(entry)
                if handling == "skip":
                    continue
                here = ""
                for part in inner.split("/")[:-1]:
                    if (here, part) not in folders:
                        safe = safe_name(part, taken.setdefault(here, set()))
                        taken[here].add(safe.lower())
                        folders[here, part] = here + safe + "/"
                    here = folders[here, part]
                safe = safe_name(name, taken.setdefault(here, set()))
                if len(here + safe) > 120:              # Windows refuses very long paths
                    here, safe = "-long/", "%04d%s" % (n, ext)
                taken.setdefault(here, set()).add(safe.lower())
                entry["local"] = here + safe
                (target / here).mkdir(parents=True, exist_ok=True)
                with z.open(info) as source, open(target / here / safe, "xb") as f:
                    while chunk := source.read(1 << 18):
                        total += len(chunk)
                        if total > limit:
                            raise TooLarge
                        f.write(chunk)
                        entry["size"] += len(chunk)
    except TooLarge:
        raise
    except Exception:           # damaged, or packed in a way this Python cannot read
        return {"error": "the archive could not be opened; share the files themselves"}
    return {"files": out} if out else {"error": "the archive is empty"}


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--unpack":
        try:
            answer = unpack(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5])
        except TooLarge:
            answer = {"error": "tooLarge"}
        if "error" in answer:
            shutil.rmtree(sys.argv[3], ignore_errors=True)
        print(json.dumps(answer))
        sys.exit(0)
    if len(sys.argv) != 3 or sys.argv[1] != "--screen":
        sys.exit(2)
    sys.stdout.reconfigure(encoding="utf-8")
    print(screen(sys.argv[2]))
