"""Corrected copies of Word and PowerPoint files: what may be proposed, and how it is applied.

Whoever proposes the corrections never touches a file. For each file there is a folder with
    request.json    the problems found, the text, the tables, and the pictures (image files beside it)
    answer.json     the proposal, in the form that ANSWERS describes; anything else is refused
This program turns an accepted answer into a plan for tools/word/fix_docx.py or
tools/powerpoint/fix_pptx.py, writes a copy, and refuses it when its wording differs from the
original or when the checker finds a new kind of problem.

Today a person starts a Claude Code session that writes the answers (CORRECTIONS.md). A program
that calls a model instead only has to write the same answer.json; nothing else would change.

The runner starts `corrections.py --ask` and `--apply` in a process of their own with a time
limit, because the files were written by someone else.
"""
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
for area in ("word", "powerpoint"):
    sys.path.insert(0, str(HERE.parent / "tools" / area))
import checks  # noqa: E402

FIXERS = {".docx": "word/fix_docx.py", ".pptx": "powerpoint/fix_pptx.py"}
CHECKERS = {".docx": "word/check_docx.py", ".pptx": "powerpoint/check_pptx.py"}
SHOWN = {".png", ".jpg", ".jpeg", ".gif", ".webp"}       # pictures that a session can look at
ANSWERS = {
    ".docx": """{"title": "text", "language": "en-US", "colors": {"BBBBBB": "595959"},
 "headings": [{"p": 3, "level": 1}],
 "pictures": [{"id": "word/document.xml#0", "alt": "text"}, {"id": "word/document.xml#1", "decorative": true}],
 "header_rows": [0], "lists": [0], "questions": ["text for the owner"]}""",
    ".pptx": """{"title": "text", "language": "en-US", "colors": {"BBBBBB": "595959"},
 "titles": [{"slide": 2, "from": "5"}, {"slide": 3, "offslide": "text"}],
 "pictures": [{"slide": 2, "id": "3", "alt": "text"}, {"slide": 2, "id": "4", "decorative": true}],
 "header_rows": [{"slide": 2, "id": "4"}], "orders": [{"slide": 2, "ids": ["2", "3", "4"]}],
 "questions": ["text for the owner"]}"""}


class Bad(ValueError):
    """The answer cannot be used; the message says why."""


def wanted(f):
    return f["handling"] == "check" and f["result"]["status"] == "issues" and Path(f["path"]).suffix.lower() in FIXERS


# ---------------------------------------------------------------------- the request
def _save_picture(z, part, rel_id, target):
    """Copies a picture out of the package. Its file name, or None when a session cannot look at it."""
    from xml.etree import ElementTree as ET
    folder, _, name = part.rpartition("/")
    try:
        rels = ET.fromstring(z.read("%s/_rels/%s.rels" % (folder, name)))
        goal = next(r.get("Target") for r in rels if r.get("Id") == rel_id and r.get("TargetMode") != "External")
        inside = posixpath.normpath(posixpath.join("/" + folder, goal)).lstrip("/")
        ext = posixpath.splitext(inside)[1].lower()
        if ext not in SHOWN or z.getinfo(inside).file_size > 20_000_000:
            return None
        target = target.with_suffix(ext)
        target.write_bytes(z.read(inside))
        return target.name
    except (KeyError, StopIteration):
        return None


def _blip(element, ns):
    e = element.find(".//{%s}blip" % ns["a"])
    if e is not None:
        return e.get("{%s}embed" % ns["r"])
    e = element.find(".//{urn:schemas-microsoft-com:vml}imagedata")
    return e.get("{%s}id" % ns["r"]) if e is not None else None


def ask(path, here):
    """Writes request.json, the empty plan and the pictures into the new folder `here`."""
    path, here = Path(path), Path(here)
    ext = path.suffix.lower()
    here.mkdir(parents=True)
    _, out, _ = checks._run([sys.executable, checks.TOOLS / CHECKERS[ext], "--json", path])
    found = json.loads(out)["results"][0]["results"]
    request = {"kind": ext[1:], "answer_form": ANSWERS[ext].replace("\n", ""),
               "problems": [{k: r.get(k) for k in ("level", "rule", "message", "details")} for r in found
                            if r["level"] in ("FAIL", "WARN")]}
    if ext == ".docx":
        import fix_docx
        plan = fix_docx.make_plan(path)
        doc = fix_docx.Doc(path)
        shown = {}
        for part in doc.parts:
            for n, (e, _) in enumerate(fix_docx.pictures(doc.root(part))):
                shown["%s#%d" % (part, n)] = _save_picture(doc.zip, part, _blip(e, fix_docx.C.NS), here / ("picture-%d" % (len(shown) + 1)))
        request["document"] = {
            "title": plan["document_title"]["current"], "language": plan["language"]["current"],
            "paragraphs": [{k: x[k] for k in ("p", "text", "style", "is_heading", "all_bold")} for x in plan["paragraphs"]],
            "pictures": [{**{k: x[k] for k in ("id", "in_paragraph", "alt", "is_decorative")}, "image": shown.get(x["id"])}
                         for x in plan["pictures"]],
            "tables": [{k: x[k] for k in ("id", "rows", "first_rows", "header_row_on")} for x in plan["tables"]],
            "typed_lists": [{k: x[k] for k in ("id", "kind", "paragraphs")} for x in plan["typed_lists"]]}
    else:
        import fix_pptx
        plan = fix_pptx.make_plan(path)
        pkg = fix_pptx.C.Package(path)
        slides, count = [], 0
        for entry, part in zip(plan["slides"], pkg.slides()):
            root, shown = pkg.xml(part), {}
            for e in root.iter(fix_pptx.C.q("p:pic")):
                count += 1
                shown[e.find("p:nvPicPr/p:cNvPr", fix_pptx.C.NS).get("id")] = _save_picture(
                    pkg.zip, part, _blip(e, fix_pptx.C.NS), here / ("picture-%d" % count))
            slides.append({
                "slide": entry["slide"], "title": entry["title"],
                "text": [t for t in (fix_pptx.C.para_text(p).strip() for p in root.iter(fix_pptx.C.q("a:p"))) if t],
                "objects": [{**{k: o[k] for k in ("id", "name", "kind", "alt", "is_decorative")}, "image": shown.get(o["id"])}
                            for o in entry["objects"]],
                "tables": [{k: t[k] for k in ("id", "header_row_on", "first_row")} for t in entry["tables"]],
                "order": entry["order"]["current"]})
        request["document"] = {"title": plan["document_title"]["current"], "runs_without_language": plan["language"]["runs_without"],
                               "slides": slides}
    (here / "plan.json").write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    (here / "request.json").write_text(json.dumps(request, indent=1, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------- the answer
def _text(value, what, limit):
    if not isinstance(value, str) or not value.strip():
        raise Bad("%s: text is needed" % what)
    value = re.sub(r"[\x00-\x1f\x7f\u2028\u2029\u200b-\u200f\u202a-\u202e\u2066-\u2069]+", " ", value).strip()
    if len(value) > limit:
        raise Bad("%s: longer than %d characters" % (what, limit))
    if re.search(r"(?i)\b[a-z][a-z0-9+.-]*://|\bwww\.|\bmailto:", value):
        raise Bad("%s: no web or e-mail links" % what)
    return value


def _rows(answer, key, allowed):
    rows = answer.get(key) or []
    if not isinstance(rows, list) or any(not isinstance(r, dict) or set(r) - set(allowed) for r in rows):
        raise Bad("%s: a list of objects with only %s" % (key, ", ".join(allowed)))
    return rows


def fill(ext, plan, answer):
    """Puts an answer into the plan. Returns (plan, picture descriptions, questions, titles added above slides)."""
    allowed = set(json.loads(ANSWERS[ext]))
    if not isinstance(answer, dict) or set(answer) - allowed:
        raise Bad("only these keys are allowed: %s" % ", ".join(sorted(allowed)))
    questions = answer.get("questions") or []
    if not isinstance(questions, list) or len(questions) > 20:
        raise Bad("questions: a list of at most 20 texts")
    questions, alts, added = [_text(x, "questions", 400) for x in questions], [], []
    if answer.get("title"):
        plan["document_title"]["new"] = _text(answer["title"], "title", 200)
    if answer.get("language"):
        if not re.fullmatch(r"[a-z]{2,3}(-[A-Za-z0-9]{2,8}){0,2}", str(answer["language"])):
            raise Bad("language: a code such as en-US")
        plan["language"]["new" if ext == ".docx" else "set_missing_to"] = answer["language"]
    colors = answer.get("colors") or {}
    if not isinstance(colors, dict) or not all(re.fullmatch(r"#?[0-9A-Fa-f]{6}", str(x)) for kv in colors.items() for x in kv):
        raise Bad('colors: like {"BBBBBB": "595959"}')
    plan["recolor_text"] = colors

    def described(row, target):
        if bool(row.get("alt")) == bool(row.get("decorative")):
            raise Bad("pictures: give alt or decorative, one of them")
        if row.get("alt"):
            target["new_alt"] = _text(row["alt"], "alt", 1000)
            alts.append(target["new_alt"])
        else:
            target["decorative"] = True

    def find(rows, key, value, what):
        row = next((r for r in rows if str(r[key]) == str(value)), None)
        if row is None:
            raise Bad("%s: there is no %r" % (what, value))
        return row
    if ext == ".docx":
        for row in _rows(answer, "headings", ("p", "level")):
            find(plan["paragraphs"], "p", row.get("p"), "headings")["heading"] = row.get("level")
        for row in _rows(answer, "pictures", ("id", "alt", "decorative")):
            described(row, find(plan["pictures"], "id", row.get("id"), "pictures"))
        for key, where, mark in (("header_rows", "tables", "header_row"), ("lists", "typed_lists", "convert")):
            for i in answer.get(key) or []:
                find(plan[where], "id", i, key)[mark] = True
        return plan, alts, questions, added
    slide = lambda row, what: find(plan["slides"], "slide", row.get("slide"), what)  # noqa: E731
    for row in _rows(answer, "titles", ("slide", "from", "offslide")):
        title = slide(row, "titles")["title"]
        if row.get("offslide"):
            title["offslide"] = _text(row["offslide"], "titles", 200)
            added.append(title["offslide"])
        if row.get("from"):
            title["from"] = str(row["from"])
    for row in _rows(answer, "pictures", ("slide", "id", "alt", "decorative")):
        described(row, find(slide(row, "pictures")["objects"], "id", row.get("id"), "pictures"))
    for row in _rows(answer, "header_rows", ("slide", "id")):
        find(slide(row, "header_rows")["tables"], "id", row.get("id"), "header_rows")["header_row"] = True
    for row in _rows(answer, "orders", ("slide", "ids")):
        if not isinstance(row.get("ids"), list):
            raise Bad("orders: ids is a list")
        slide(row, "orders")["order"]["new"] = [str(i) for i in row["ids"]]
    return plan, alts, questions, added


def wording(path):
    """Every paragraph's text, without typed list marks, which may become real ones."""
    out = []
    if Path(path).suffix.lower() == ".docx":
        import fix_docx
        doc = fix_docx.Doc(path)
        for part in doc.parts:
            out += [fix_docx.MARK.sub("", fix_docx.C.text_of(p)).strip() for p in doc.root(part).iter(fix_docx.C.q("w:p"))]
        return [t for t in out if t]
    import check_pptx
    with zipfile.ZipFile(path) as z:
        from xml.etree import ElementTree as ET
        for name in sorted(z.namelist()):
            if re.fullmatch(r"ppt/(slides|notesSlides|slideLayouts|slideMasters)/\w+\.xml", name):
                out += ["%s: %s" % (name, check_pptx.para_text(p).strip()) for p in ET.fromstring(z.read(name)).iter(check_pptx.q("a:p"))
                        if check_pptx.para_text(p).strip()]
    return sorted(out)                                  # the reading order may change; the words may not


def same_words(old, new, added):
    a, b = wording(old), wording(new)
    for title in added:                                 # a title put above a slide is new by design
        hit = next((x for x in b if x.partition(": ")[2] == title), None)
        if hit is None:
            return False
        b.remove(hit)
    return a == b


def apply(path, here, out):
    """Reads answer.json and writes the corrected copy `out`. Raises Bad when it cannot be used."""
    path, here, out = Path(path), Path(here), Path(out)
    ext = path.suffix.lower()
    try:
        answer = json.loads((here / "answer.json").read_text(encoding="utf-8-sig"))
    except OSError:
        raise Bad("there is no answer.json yet") from None
    except ValueError as e:
        raise Bad("answer.json is not valid JSON: %s" % e) from None
    plan, alts, questions, added = fill(ext, json.loads((here / "plan.json").read_text(encoding="utf-8")), answer)
    filled = here / "filled-plan.json"
    filled.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    out.parent.mkdir(parents=True, exist_ok=True)
    code, text, err = checks._run([sys.executable, checks.TOOLS / FIXERS[ext], path, "--plan", filled, "--go", "--out", out, "--json"])
    if code not in (0, 1):
        raise Bad("the fixer stopped: %s" % err.strip()[-300:])
    done = json.loads(text)
    if done["refused"]:
        raise Bad("; ".join(done["refused"]))
    if done["written"] and not same_words(path, out, added):
        out.unlink()
        raise Bad("the wording would change; nothing was written")
    return {"changes": [plain(x) for x in done["changes"]] if done["written"] else [], "alts": alts, "questions": questions, "written": bool(done["written"])}


PLAIN = [(r"^header row on table (\d+)$", lambda m: "the first row of table %d is now marked as its header" % (int(m[1]) + 1)),
         (r"Header Row on for table \d+", "the table's first row is now marked as its header"),
         (r"object \d+ becomes the title", "text that was already there is now marked as the slide's title"),
         (r"^((?:slide \d+: )?)alt text on (.*?)(?: \(id \d+\))?: ", r"\1description of \2: "),
         (r"^heading (\d): ", r"now a real heading (level \1): "),
         (r"^text colour (.*?)(: \d+ places)?$", lambda m: "text colour " + m[1].replace("->", "changed to"))]


def plain(change):
    """The fixers' messages in words for the file's owner."""
    for pattern, words in PLAIN:
        change = re.sub(pattern, words, change)
    return change


def run(*args):
    """ask or apply in a process of its own: its answer, or {"error": ...}."""
    code, out, _ = checks._run([sys.executable, HERE / "corrections.py", *args])
    try:
        return json.loads(out) if code == 0 else {"error": "the file could not be read"}
    except ValueError:
        return {"error": "the file could not be read"}


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--ask":
        ask(*sys.argv[2:])
        print("{}")
    elif len(sys.argv) == 5 and sys.argv[1] == "--apply":
        try:
            print(json.dumps(apply(*sys.argv[2:])))
        except Bad as problem:
            print(json.dumps({"error": str(problem)}))
    else:
        sys.exit(2)
