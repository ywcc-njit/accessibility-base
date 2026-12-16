#!/usr/bin/env python3
"""Read-only accessibility checks of Canvas rich content: pages, assignments, discussions, syllabus.

Usage:
    python check_pages.py --course ID [--only pages,assignments,discussions,announcements,syllabus,quizzes]
                          [--include-unpublished] [--save-html DIR] [--json] [--strict]
    python check_pages.py --html BODY.html [BODY.html ...] [--json] [--strict]

--course fetches the HTML bodies through the API (GET requests only). --html checks bodies saved
as files, for example a page drafted before it is pasted into Canvas or saved with --save-html.

What it checks (the rule names match the --json output)
    FAIL heading-h1            an <h1> in the body: Canvas uses h1 for the item's title
    FAIL heading-start         the first heading is below h2 (Ally and the Canvas checker flag it)
    FAIL heading-skip          a heading level is skipped (h2 then h4)
    FAIL heading-empty         a heading with no text
    FAIL img-alt-missing       an image without alt (alt="" with role="presentation" is decorative)
    FAIL img-alt-filename      alt text that is a file name ("IMG_2041.png")
    FAIL img-alt-placeholder   alt text that says nothing ("image", nbconvert's "No description ...")
    FAIL link-text             link text such as "click here", "here", "link", "read more"
    FAIL link-empty            a link with no text and no labelled image inside
    FAIL table-header          a data table without header cells (<th>)
    FAIL iframe-title          an embedded frame (video, form) without a title
    FAIL contrast              inline text colour below 4.5:1 (3:1 for large text) on its background
    WARN heading-long          a heading over 120 characters
    WARN img-alt-long          alt text over 150 characters: put long descriptions in the text
    WARN link-url              link text that is a bare web address
    WARN link-filename         link text that is a file name; name the document instead
    WARN link-ambiguous        the same link text going to different places
    WARN table-header-scope    <th> without scope (the Canvas checker reports this)
    WARN table-caption         a data table without <caption> (the Canvas checker reports this)
    WARN list-structure        paragraphs that start with typed bullets or numbers instead of a list
    WARN color-words           text that points at colour ("shown in red"); give another cue too
    INFO media                 embedded video or audio: check its captions
    INFO decorative            images marked decorative

What it cannot check: whether alt text is accurate, reading order, contrast of text inside
images, colours set by Canvas's theme, files (PDF, Word) linked from the page, and quiz questions.
Passing it is not an Ally score.

Exit codes: 0 no FAIL (and no WARN with --strict), 1 issues found, 2 usage, input or Canvas error.
"""
import argparse
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source",
        "track", "wbr"}
VAGUE = {"click here", "here", "click", "link", "this link", "read more", "more", "learn more", "this",
         "go", "details", "click this", "this page", "download", "view", "open"}
GENERIC_ALT = re.compile(
    r"^(image|picture|photo|photograph|graphic|figure|img|icon|logo|screenshot|screen shot|chart|"
    r"diagram|untitled|placeholder|no description has been provided for this image)(\s*\d+)?\.?$", re.I)
FILENAME = re.compile(r"^[^\s/]+\.(png|jpe?g|gif|bmp|svg|webp|tiff?|pdf|docx?|pptx?|xlsx?)$", re.I)
TYPED_LIST = re.compile(r"^\s*(?:[•●○◦▪■·\-–*]\s+|\(?\d{1,2}[.)]\s+|\(?[a-h][.)]\s+)")
COLOR_WORDS = re.compile(r"\b(?:in|marked|shown|highlighted|coloured|colored|written)\s+(?:in\s+)?"
                         r"(red|green|blue|orange|yellow|purple|pink|grey|gray)\b", re.I)
MEDIA_HOSTS = re.compile(r"panopto|youtube|youtu\.be|vimeo|zoom\.us|kaltura|instructuremedia|loom\.com|"
                         r"microsoftstream|sharepoint\.com/.*stream", re.I)


# ------------------------------------------------------------------ tiny DOM

class Node:
    __slots__ = ("tag", "attrs", "children", "parent", "text", "line")

    def __init__(self, tag, attrs=None, parent=None, line=0):
        self.tag, self.attrs, self.parent, self.line = tag, dict(attrs or {}), parent, line
        self.children, self.text = [], ""

    def iter(self, tag=None):
        for c in self.children:
            if isinstance(c, Node):
                if tag is None or c.tag == tag or (isinstance(tag, (set, tuple)) and c.tag in tag):
                    yield c
                yield from c.iter(tag)

    def get_text(self):
        out = []
        for c in self.children:
            out.append(c.get_text() if isinstance(c, Node) else c)
        return "".join(out)

    def label(self):
        """Accessible name, roughly: text, aria-label, or alt of images inside."""
        if self.attrs.get("aria-label", "").strip():
            return self.attrs["aria-label"].strip()
        txt = " ".join(self.get_text().split())
        if txt:
            return txt
        alts = [i.attrs.get("alt", "").strip() for i in self.iter("img")]
        return " ".join(a for a in alts if a)


class Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        node = Node(tag, [(k, v if v is not None else "") for k, v in attrs], self.cur, self.getpos()[0])
        self.cur.children.append(node)
        if tag not in VOID:
            self.cur = node

    def handle_startendtag(self, tag, attrs):
        self.cur.children.append(Node(tag, [(k, v or "") for k, v in attrs], self.cur, self.getpos()[0]))

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.children.append(data)


def parse(html):
    b = Builder()
    b.feed(html or "")
    b.close()
    return b.root


# ------------------------------------------------------------------ contrast (WCAG formula)

def _hex(value):
    v = value.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3}|[0-9a-f]{6})", v)
    if m:
        h = m.group(1)
        return h if len(h) == 6 else "".join(c * 2 for c in h)
    m = re.fullmatch(r"rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+).*\)", v)
    if m:
        return "%02x%02x%02x" % tuple(min(255, int(x)) for x in m.groups())
    names = {"white": "ffffff", "black": "000000", "red": "ff0000", "green": "008000", "blue": "0000ff",
             "gray": "808080", "grey": "808080", "yellow": "ffff00", "orange": "ffa500", "silver": "c0c0c0"}
    return names.get(v)


def _lum(h):
    def lin(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((_lum(a), _lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def _style(node):
    out = {}
    for part in node.attrs.get("style", "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip().replace("!important", "").strip()
    return out


def _inherited(node, prop):
    n = node
    while n is not None and n.tag != "#root":
        st = _style(n)
        if prop == "background" and (st.get("background-color") or st.get("background")):
            c = _hex((st.get("background-color") or st.get("background")).split()[0])
            if c:
                return c
        if prop == "color" and st.get("color"):
            c = _hex(st["color"])
            if c:
                return c
        n = n.parent
    return None


def _large(node):
    n, bold = node, False
    while n is not None and n.tag != "#root":
        st = _style(n)
        if st.get("font-weight") in ("bold", "bolder", "600", "700", "800", "900") or n.tag in ("strong", "b"):
            bold = True
        if n.tag in ("h1", "h2", "h3"):
            return True                    # Canvas renders h1 to h3 at 18 pt or more
        m = re.match(r"([\d.]+)\s*(px|pt|em|rem)?", st.get("font-size", ""))
        if m:
            v, unit = float(m.group(1)), m.group(2) or "px"
            pt = v * 0.75 if unit == "px" else v if unit == "pt" else v * 12
            return pt >= 18 or (bold and pt >= 14)
        n = n.parent
    return False


# ------------------------------------------------------------------ the checks

def check_html(html):
    root = parse(html)
    issues = []

    def add(level, rule, node, msg):
        issues.append({"level": level, "rule": rule, "line": getattr(node, "line", 0), "message": msg})

    # headings
    heads = list(root.iter({"h1", "h2", "h3", "h4", "h5", "h6"}))
    prev = None
    for i, h in enumerate(heads):
        lvl, text = int(h.tag[1]), " ".join(h.get_text().split())
        if lvl == 1:
            add("FAIL", "heading-h1", h, "<h1> %r: the item title is the page's h1; use h2" % text[:60])
        if i == 0 and lvl > 2:
            add("FAIL", "heading-start", h, "first heading is h%d (%r); start at h2" % (lvl, text[:60]))
        if prev is not None and lvl > prev + 1:
            add("FAIL", "heading-skip", h, "h%d after h%d: %r" % (lvl, prev, text[:60]))
        if not text and not h.label():
            add("FAIL", "heading-empty", h, "empty <h%d>" % lvl)
        if len(text) > 120:
            add("WARN", "heading-long", h, "heading of %d characters; headings should be short" % len(text))
        prev = lvl
    # images
    for img in root.iter("img"):
        role = img.attrs.get("role", "").lower()
        hidden = img.attrs.get("aria-hidden", "").lower() == "true"
        if "alt" not in img.attrs:
            if role in ("presentation", "none") or hidden:
                add("INFO", "decorative", img, "decorative image without alt attribute; add alt=\"\"")
            else:
                add("FAIL", "img-alt-missing", img, "image without alt: %s" % _src(img))
            continue
        alt = img.attrs["alt"].strip()
        if not alt:
            add("INFO", "decorative", img, "decorative image (alt=\"\"): %s" % _src(img))
            continue
        if FILENAME.match(alt):
            add("FAIL", "img-alt-filename", img, "alt text is a file name: %r" % alt)
        elif GENERIC_ALT.match(alt):
            add("FAIL", "img-alt-placeholder", img, "alt text says nothing: %r" % alt)
        elif len(alt) > 150 and "equation_image" not in img.attrs.get("class", ""):
            add("WARN", "img-alt-long", img, "alt text of %d characters; move the long description into the page" % len(alt))
    # links
    seen = {}
    for a in root.iter("a"):
        href = a.attrs.get("href", "")
        if not href:
            continue                         # a named anchor, not a link
        name = a.label()
        low = name.lower().strip(" .:!>»→")
        if not name:
            add("FAIL", "link-empty", a, "link with no text: %s" % href[:80])
            continue
        if low in VAGUE:
            add("FAIL", "link-text", a, "link text %r; say where it goes (%s)" % (name, href[:60]))
        elif re.match(r"^(https?://|www\.)\S+$", name):
            add("WARN", "link-url", a, "link text is a web address: %r" % name[:60])
        elif FILENAME.match(name):
            add("WARN", "link-filename", a, "link text is a file name: %r" % name)
        key = low
        target = re.sub(r"[?#].*$", "", href)
        if key in seen and seen[key] != target and key not in VAGUE:
            add("WARN", "link-ambiguous", a, "%r also links to a different place" % name[:60])
        seen.setdefault(key, target)
    # tables
    for t in root.iter("table"):
        role = t.attrs.get("role", "").lower()
        if role in ("presentation", "none"):
            continue
        ths = list(t.iter("th"))
        rows = list(t.iter("tr"))
        if not ths:
            if len(rows) >= 2:
                add("FAIL", "table-header", t, "table without header cells (%d rows); mark the header row as <th>" % len(rows))
            continue
        if any(not th.attrs.get("scope") for th in ths):
            add("WARN", "table-header-scope", t, "%d <th> without scope=\"col\" or \"row\"" %
                sum(1 for th in ths if not th.attrs.get("scope")))
        if not any(True for _ in t.iter("caption")):
            add("WARN", "table-caption", t, "table without <caption>")
    # iframes and media
    for f in root.iter("iframe"):
        src = f.attrs.get("src", "")
        if not f.attrs.get("title", "").strip():
            add("FAIL", "iframe-title", f, "iframe without title: %s" % src[:80])
        if MEDIA_HOSTS.search(src):
            add("INFO", "media", f, "embedded media (%s): check its captions" % re.sub(r"^https?://([^/]+).*", r"\1", src))
    for m in root.iter({"video", "audio"}):
        add("INFO", "media", m, "<%s> element: check captions or a transcript" % m.tag)
    for a in root.iter("a"):
        if MEDIA_HOSTS.search(a.attrs.get("href", "")):
            add("INFO", "media", a, "link to a recording (%s): check its captions" % a.label()[:50])
    # lists typed by hand
    blocks = [c for c in _blocks(root)]
    run = []
    for node in blocks + [None]:
        if node is not None and node.tag == "p" and TYPED_LIST.match(node.get_text()):
            run.append(node)
            continue
        if len(run) >= 2:
            add("WARN", "list-structure", run[0], "%d paragraphs start with typed bullets or numbers: %r" %
                (len(run), " ".join(run[0].get_text().split())[:50]))
        run = []
    # contrast of inline colours
    for n in root.iter():
        st = _style(n)
        if "color" not in st and not (n.tag == "font" and n.attrs.get("color")):
            continue
        fg = _hex(st["color"]) if "color" in st else _hex(n.attrs.get("color", ""))
        text = " ".join(n.get_text().split())
        if not fg or not text:
            continue
        bg = _inherited(n, "background") or "ffffff"
        r = contrast(fg, bg)
        need = 3.0 if _large(n) else 4.5
        if r < need:
            add("FAIL", "contrast", n, "#%s on #%s = %.2f:1 (needs %.1f): %r" % (fg, bg, r, need, text[:40]))
    # colour as the only cue
    full = " ".join(root.get_text().split())
    for m in COLOR_WORDS.finditer(full):
        issues.append({"level": "WARN", "rule": "color-words", "line": 0,
                       "message": "text points at colour: %r; give another cue (a label, bold, a symbol)" %
                       full[max(0, m.start() - 20):m.end() + 20]})
    return issues


def _blocks(root):
    """Top-level-ish block elements in document order (for spotting typed lists)."""
    out = []
    for n in root.iter():
        if n.tag in ("p", "ul", "ol", "table", "h2", "h3", "h4", "h5", "h6", "div", "pre", "blockquote"):
            if n.tag != "div":
                out.append(n)
    return out


def _src(img):
    s = img.attrs.get("src", "")
    m = re.search(r"/files/(\d+)", s)
    return ("file %s" % m.group(1)) if m else s.rsplit("/", 1)[-1][:60]


# ------------------------------------------------------------------ fetching

KINDS = ("pages", "assignments", "discussions", "announcements", "syllabus", "quizzes")


def fetch(cv, course, kinds, unpublished):
    items = []
    if "pages" in kinds:
        for p in cv.get_all("/courses/%s/pages" % course, {"include[]": "body"}):
            if not p.get("published", True) and not unpublished:
                continue
            body = p.get("body")
            if body is None:
                body = cv.get("/courses/%s/pages/%s" % (course, p["url"])).get("body")
            items.append(("page", p.get("title"), p.get("html_url"), p.get("published", True), body))
    if "assignments" in kinds:
        for a in cv.get_all("/courses/%s/assignments" % course):
            types = a.get("submission_types") or []
            if "discussion_topic" in types or "online_quiz" in types:
                continue                     # checked as the discussion or quiz
            if not a.get("published", True) and not unpublished:
                continue
            items.append(("assignment", a.get("name"), a.get("html_url"), a.get("published", True), a.get("description")))
    if "discussions" in kinds:
        for d in cv.get_all("/courses/%s/discussion_topics" % course):
            if not d.get("published", True) and not unpublished:
                continue
            items.append(("discussion", d.get("title"), d.get("html_url"), d.get("published", True), d.get("message")))
    if "announcements" in kinds:
        for d in cv.get_all("/courses/%s/discussion_topics" % course, {"only_announcements": "true"}):
            items.append(("announcement", d.get("title"), d.get("html_url"), True, d.get("message")))
    if "syllabus" in kinds:
        c = cv.get("/courses/%s" % course, {"include[]": "syllabus_body"})
        items.append(("syllabus", "Syllabus", None, True, c.get("syllabus_body")))
    if "quizzes" in kinds:
        for q in cv.get_all("/courses/%s/quizzes" % course):
            if not q.get("published", True) and not unpublished:
                continue
            items.append(("quiz", q.get("title"), q.get("html_url"), q.get("published", True), q.get("description")))
    return items


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--course", help="Canvas course id (read-only API calls)")
    src.add_argument("--html", nargs="+", help="saved HTML bodies to check instead")
    ap.add_argument("--only", default=",".join(KINDS), help="comma list of: " + ", ".join(KINDS))
    ap.add_argument("--include-unpublished", action="store_true", help="also check unpublished items")
    ap.add_argument("--save-html", help="folder to save each fetched body in (new files)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--strict", action="store_true", help="WARN counts as an issue for the exit code")
    ap.add_argument("--host", help="Canvas host (default: CANVAS_HOST)")
    ap.add_argument("--token-file", help="file holding the API token (default: CANVAS_TOKEN)")
    args = ap.parse_args(argv)
    try:
        if args.html:
            items = []
            for f in args.html:
                p = Path(f)
                if not p.is_file():
                    print("error: no such file: %s" % f, file=sys.stderr)
                    return 2
                items.append(("file", p.name, str(p), True, p.read_text(encoding="utf-8-sig", errors="replace")))
        else:
            from canvas_client import Canvas, CanvasError  # noqa: F401
            kinds = {k.strip() for k in args.only.split(",") if k.strip()}
            bad = kinds - set(KINDS)
            if bad:
                print("error: unknown --only value(s): %s" % ", ".join(sorted(bad)), file=sys.stderr)
                return 2
            cv = Canvas.from_args(args)
            items = fetch(cv, args.course, kinds, args.include_unpublished)
    except Exception as e:          # CanvasError, OSError, JSON errors: report without a traceback
        print("error: %s" % e, file=sys.stderr)
        return 2
    if args.save_html:
        out = Path(args.save_html)
        out.mkdir(parents=True, exist_ok=True)
    results, totals = [], {}
    for kind, title, url, published, body in items:
        issues = check_html(body or "")
        for i in issues:
            totals[i["rule"]] = totals.get(i["rule"], 0) + 1
        results.append({"kind": kind, "title": title, "url": url, "published": published, "issues": issues})
        if args.save_html and kind != "file":
            name = re.sub(r"[^\w.-]+", "-", "%s-%s" % (kind, title or "untitled")).strip("-")[:80] + ".html"
            target = out / name
            n = 2
            while target.exists():
                target = out / (name[:-5] + "-%d.html" % n)
                n += 1
            target.write_text(body or "", encoding="utf-8")
    fails = sum(1 for r in results for i in r["issues"] if i["level"] == "FAIL")
    warns = sum(1 for r in results for i in r["issues"] if i["level"] == "WARN")
    if args.json:
        print(json.dumps({"items": results, "by_rule": totals, "fail": fails, "warn": warns}, indent=2))
    else:
        for r in results:
            shown = [i for i in r["issues"] if i["level"] != "INFO"]
            infos = [i for i in r["issues"] if i["level"] == "INFO"]
            status = "FAIL" if any(i["level"] == "FAIL" for i in shown) else "WARN" if shown else "PASS"
            print("%-4s %s: %s%s" % (status, r["kind"], r["title"], "" if r["published"] else " (unpublished)"))
            for i in shown:
                print("       %-4s %-20s %s" % (i["level"], i["rule"], i["message"]))
            media = [i for i in infos if i["rule"] == "media"]
            if media:
                print("       INFO %d embedded or linked recording(s): check captions" % len(media))
        print("-> %d items, %d FAIL, %d WARN; by rule: %s" % (
            len(results), fails, warns, ", ".join("%s %d" % kv for kv in sorted(totals.items())) or "none"))
    return 1 if fails or (args.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
