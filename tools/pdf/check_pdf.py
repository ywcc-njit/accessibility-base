#!/usr/bin/env python3
"""check_pdf.py - structural accessibility check for PDF files, modelled on Ally's PDF checklist.

Usage:
    python check_pdf.py FILE.pdf [FILE.pdf ...] [--json] [--pages] [--brief] [--strict]
                        [--lang en] [--min-alt 10] [--placeholder REGEX ...]

What it checks (the severity is the one Ally's published checklist gives; "extra" marks checks
that are not on Ally's list but catch problems seen in practice):

  severe  open        the file opens, is not malformed, and is not encrypted
  severe  text        real text on the pages (not a scan); lists image-only pages
  major   tagged      a structure tree and MarkInfo /Marked true
  minor   lang        /Lang on the catalog (and, with --lang, the expected language)
  minor   title       a document title (Info or XMP); warns on titles like "all.dvi"
  extra   display-title  ViewerPreferences /DisplayDocTitle true
  major   headings    headings present when the PDF has 3 or more pages
  major   heading-start  the first heading is H1
  minor   heading-order  no skipped levels (H1 -> H3)
  minor   heading-depth  no more than six levels
  major   figure-alt  every Figure has a non-empty /Alt
  extra   alt-quality placeholder, file-name-like, generic or very short descriptions
  major   formula-alt every Formula has /Alt or /ActualText (Ally counts a Formula as an image)
  extra   formula-speech  how many formula descriptions are TeX source (information only)
  major   table-headers  every Table has at least one TH cell
  extra   fonts       fonts embedded, with a Unicode mapping
  extra   page-tags   every page with content is tied to the structure tree (/StructParents)
  extra   tab-order   pages with links or fields use structure tab order (/Tabs /S)
  extra   bookmarks   documents of 10+ pages have bookmarks
  extra   links       no links to local files (file:)
  extra   placeholders  leftover TODO, FIXME, "??", lorem ipsum, missing-alt markers
  extra   rolemap     every structure type maps to a standard PDF 1.7 type

Roles are resolved through /RoleMap (LaTeX writes "section" mapped to H1, for example), so the
check sees what a PDF reader sees.

What it cannot check: whether a description is correct or useful, reading order, colour
contrast, whether table headers are associated correctly in complex tables, math speech
quality, or anything a screen reader user would notice. It is not Ally, not a PDF/UA validator
(use veraPDF or PAC for that), and a PASS is not a WCAG or PDF/UA conformance claim. It reads
the PDF with pypdf only; text extraction is pypdf's, which may differ from Ally's.

Exit status: 0 every file passes (warnings allowed unless --strict), 1 issues found,
2 usage or input error (no such file).
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter
from pathlib import Path

try:
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject
except ImportError:  # pragma: no cover
    sys.stderr.write("check_pdf.py needs pypdf: pip install -r requirements.txt\n")
    sys.exit(2)

logging.getLogger("pypdf").setLevel(logging.ERROR)

STANDARD_TYPES = {
    "Document", "Part", "Art", "Sect", "Div", "BlockQuote", "Caption", "TOC", "TOCI", "Index",
    "NonStruct", "Private", "P", "H", "H1", "H2", "H3", "H4", "H5", "H6", "L", "LI", "Lbl",
    "LBody", "Table", "TR", "TH", "TD", "THead", "TBody", "TFoot", "Span", "Quote", "Note",
    "Reference", "BibEntry", "Code", "Link", "Annot", "Ruby", "RB", "RT", "RP", "Warichu", "WT",
    "WP", "Figure", "Formula", "Form",
}
# PDF 2.0 adds these; Ally-style readers may not know them (see playbooks/latex-to-tagged-pdf.md)
PDF2_TYPES = {"DocumentFragment", "Aside", "Title", "FENote", "Sub", "Em", "Strong", "Artifact"}
HEADING_LEVEL = {f"H{i}": i for i in range(1, 7)}

DEFAULT_PLACEHOLDERS = [
    r"\bTODO\b", r"\bFIXME\b", r"\bTBD\b", r"\bXXX+\b", r"(?i)lorem ipsum",
    r"\[\s*(?:INSERT|CHECK|PLACEHOLDER|ALT)\b[^\]]*\]", r"%%\s*CHECK",
    r"(?i)alternative text missing", r"(?i)no description has been provided for this image",
    r"(?<![?\w])\?\?(?![?\w])",
]
PLACEHOLDER_ALT = re.compile(
    r"(?i)^(alternative text missing!?|no description has been provided for this image\.?|"
    r"alt text|alt|todo.*|tbd|fixme.*|placeholder|description)$")
GENERIC_ALT = {"image", "figure", "picture", "graphic", "photo", "diagram", "chart", "img",
               "png", "jpg", "icon", "logo", "untitled", "screenshot", "plot", "graph"}
FILENAME_ALT = re.compile(
    r"(?i)^[\w\-. /\\]+\.(png|jpe?g|gif|svg|pdf|eps|tiff?|bmp|webp|ps)$|^[\w]+[-_.][\w\-_.]*\d*$")
BAD_TITLE = re.compile(
    r"(?i)(\.(dvi|tex|pdf|docx?|pptx?|ps|indd|ipynb)\s*$)|^microsoft (word|powerpoint) - |"
    r"^untitled|^document\d*$|^presentation\d*$")
TEX_ALT = re.compile(r"\\[A-Za-z]+|[\^_]\{|LaTeX formula starts")
LANG_RE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{1,8})*$")
INVISIBLE_TEXT = re.compile(rb"(?:^|[\s\]])3\s+Tr\b")
STANDARD_14 = re.compile(r"^(Helvetica|Times|Courier|Symbol|ZapfDingbats|Arial|TimesNewRoman)")
UNICODE_ENCODINGS = {"/WinAnsiEncoding", "/MacRomanEncoding", "/StandardEncoding",
                     "/PDFDocEncoding"}


def res(obj):
    """Resolve an indirect reference (pypdf's dict.get does not)."""
    while isinstance(obj, IndirectObject):
        obj = obj.get_object()
    return obj


def text_of(obj) -> str:
    obj = res(obj)
    return "" if obj is None else str(obj).strip()


# --------------------------------------------------------------------------- structure walk
class Structure:
    """Everything the checks need from the structure tree, collected in one pass."""

    def __init__(self, reader: PdfReader, root):
        self.reader = reader
        self.page_no = {}
        for i, page in enumerate(reader.pages, 1):
            ref = page.indirect_reference
            if ref is not None:
                self.page_no[ref.idnum] = i
        self.tree = res(root.get("/StructTreeRoot"))
        self.rolemap = {}
        self.ns_rolemaps = {}
        self.elements = []        # dicts: role, raw, page, alt, actual, title, depth, node
        self.unresolved = Counter()
        self.pdf2 = Counter()
        if isinstance(self.tree, DictionaryObject):
            rm = res(self.tree.get("/RoleMap"))
            if isinstance(rm, DictionaryObject):
                self.rolemap = {str(k)[1:]: str(res(v))[1:] for k, v in rm.items()
                                if str(res(v)).startswith("/")}
            nss = res(self.tree.get("/Namespaces"))
            if isinstance(nss, ArrayObject):
                for ns in nss:
                    ns = res(ns)
                    if not isinstance(ns, DictionaryObject):
                        continue
                    rmns = res(ns.get("/RoleMapNS"))
                    mapping = {}
                    if isinstance(rmns, DictionaryObject):
                        for k, v in rmns.items():
                            v = res(v)
                            target = v[0] if isinstance(v, ArrayObject) and v else v
                            target = res(target)
                            if hasattr(target, "startswith") and str(target).startswith("/"):
                                mapping[str(k)[1:]] = str(target)[1:]
                    ref = ns.indirect_reference
                    self.ns_rolemaps[ref.idnum if ref else id(ns)] = mapping
            self._walk()

    def resolve(self, raw: str, ns_key=None) -> str:
        seen = set()
        role = raw
        nsmap = self.ns_rolemaps.get(ns_key, {}) if ns_key is not None else {}
        while role not in seen:
            seen.add(role)
            if role in STANDARD_TYPES:
                return role
            if role in nsmap:
                role = nsmap[role]
            elif role in self.rolemap:
                role = self.rolemap[role]
            else:
                break
        return role

    def _walk(self):
        visited = set()
        stack = [(self.tree.get("/K"), None, 0, None)]
        while stack:
            kid, page, depth, parent_table = stack.pop()
            if isinstance(kid, IndirectObject):
                if kid.idnum in visited:
                    continue
                visited.add(kid.idnum)
            node = res(kid)
            if isinstance(node, ArrayObject):
                for k in reversed(node):
                    stack.append((k, page, depth, parent_table))
                continue
            if not isinstance(node, DictionaryObject) or "/S" not in node:
                continue  # MCID integer, marked-content or object reference
            pg = node.get("/Pg")
            own = self.page_no.get(pg.idnum) if isinstance(pg, IndirectObject) else None
            inherited = own or page
            page = own or self._first_page_below(node) or page
            raw = str(node["/S"])[1:]
            ns = node.get("/NS")
            ns_key = ns.idnum if isinstance(ns, IndirectObject) else None
            role = self.resolve(raw, ns_key)
            if role not in STANDARD_TYPES:
                if role in PDF2_TYPES:
                    self.pdf2[role] += 1
                else:
                    self.unresolved[raw] += 1
            el = {"role": role, "raw": raw, "page": page, "depth": depth,
                  "alt": text_of(node.get("/Alt")), "actual": text_of(node.get("/ActualText")),
                  "title": text_of(node.get("/T")), "node": node, "table": parent_table}
            el["index"] = len(self.elements)
            self.elements.append(el)
            table_ref = el["index"] if role == "Table" else parent_table
            k = node.get("/K")
            if k is not None:
                stack.append((k, inherited, depth + 1, table_ref))

    def _first_page_below(self, node, limit=200):
        """Page of the first content below an element that has no /Pg of its own."""
        todo, n = [node.get("/K")], 0
        while todo and n < limit:
            n += 1
            k = res(todo.pop(0))
            if isinstance(k, ArrayObject):
                todo[0:0] = list(k)
            elif isinstance(k, DictionaryObject):
                pg = k.get("/Pg")
                if isinstance(pg, IndirectObject) and pg.idnum in self.page_no:
                    return self.page_no[pg.idnum]
                if "/K" in k:
                    todo.insert(0, k.get("/K"))
        return None


# --------------------------------------------------------------------------- page facts
def count_images(resources, depth=0):
    """Image XObjects in a resource dictionary, looking two levels into form XObjects."""
    if not isinstance(resources, DictionaryObject) or depth > 2:
        return 0
    xobjects = res(resources.get("/XObject"))
    if not isinstance(xobjects, DictionaryObject):
        return 0
    n = 0
    for xo in xobjects.values():
        xo = res(xo)
        if not isinstance(xo, DictionaryObject):
            continue
        sub = str(xo.get("/Subtype"))
        if sub == "/Image":
            n += 1
        elif sub == "/Form":
            n += count_images(res(xo.get("/Resources")), depth + 1)
    return n


def page_facts(reader: PdfReader):
    facts = []
    for i, page in enumerate(reader.pages, 1):
        try:
            text = page.extract_text() or ""
        except Exception:  # noqa: BLE001 - a broken page should not stop the report
            text = ""
        images = count_images(res(page.get("/Resources")))
        try:
            data = page.get_contents().get_data() if page.get_contents() is not None else b""
        except Exception:  # noqa: BLE001
            data = b""
        annots = res(page.get("/Annots"))
        local_links = 0
        if isinstance(annots, ArrayObject):
            for a in annots:
                a = res(a)
                act = res(a.get("/A")) if isinstance(a, DictionaryObject) else None
                if isinstance(act, DictionaryObject):
                    uri = text_of(act.get("/URI")).lower()
                    if uri.startswith("file:") or str(act.get("/S")) == "/Launch":
                        local_links += 1
        facts.append({
            "page": i, "chars": len("".join(text.split())), "text": text, "images": images,
            "invisible_text": bool(INVISIBLE_TEXT.search(data)),
            "struct_parents": "/StructParents" in page,
            "annots": len(annots) if isinstance(annots, ArrayObject) else 0,
            "tabs": str(page.get("/Tabs", "")), "local_links": local_links,
            "has_content": bool(data.strip()),
        })
    return facts


def font_report(reader: PdfReader):
    """Fonts used by page resources (one level of form XObjects): embedded? Unicode-mapped?"""
    seen, not_embedded, no_unicode, type3 = set(), set(), set(), set()

    def visit_fonts(fonts):
        fonts = res(fonts)
        if not isinstance(fonts, DictionaryObject):
            return
        for ref in fonts.values():
            key = ref.idnum if isinstance(ref, IndirectObject) else id(ref)
            if key in seen:
                continue
            seen.add(key)
            font = res(ref)
            if not isinstance(font, DictionaryObject):
                continue
            sub = str(font.get("/Subtype"))
            name = str(font.get("/BaseFont", "/(unnamed)"))[1:].split("+")[-1]
            if sub == "/Type3":
                type3.add(name)
                if "/ToUnicode" not in font:
                    no_unicode.add(name)
                continue
            target = font
            if sub == "/Type0":
                desc = res(font.get("/DescendantFonts"))
                if isinstance(desc, ArrayObject) and desc:
                    target = res(desc[0])
            fd = res(target.get("/FontDescriptor"))
            embedded = isinstance(fd, DictionaryObject) and any(
                k in fd for k in ("/FontFile", "/FontFile2", "/FontFile3"))
            if not embedded:
                not_embedded.add(name)
            if "/ToUnicode" not in font:
                enc = res(font.get("/Encoding"))
                if sub == "/Type0":
                    no_unicode.add(name)
                elif isinstance(enc, DictionaryObject):
                    base = str(enc.get("/BaseEncoding", "/StandardEncoding"))
                    if base not in UNICODE_ENCODINGS:
                        no_unicode.add(name)
                elif enc is not None and str(enc) not in UNICODE_ENCODINGS:
                    no_unicode.add(name)
                # no /Encoding: the font's built-in encoding; extraction then depends on its
                # glyph names, which pypdf's text check below exercises anyway

    for page in reader.pages:
        resources = res(page.get("/Resources"))
        if not isinstance(resources, DictionaryObject):
            continue
        visit_fonts(resources.get("/Font"))
        xobjects = res(resources.get("/XObject"))
        if isinstance(xobjects, DictionaryObject):
            for xo in xobjects.values():
                xo = res(xo)
                inner = res(xo.get("/Resources")) if isinstance(xo, DictionaryObject) else None
                if isinstance(inner, DictionaryObject):
                    visit_fonts(inner.get("/Font"))
    return {"fonts": len(seen), "not_embedded": sorted(not_embedded),
            "no_unicode": sorted(no_unicode), "type3": sorted(type3)}


# --------------------------------------------------------------------------- the checks
def pages_list(nums, cap=12):
    nums = sorted({n for n in nums if n})
    s = ", ".join(str(n) for n in nums[:cap])
    return s + (f" and {len(nums) - cap} more" if len(nums) > cap else "")


def check_file(path: Path, opts) -> dict:
    result = {"file": str(path), "pages": 0, "checks": [], "counts": {}, "page_summary": []}

    def add(cid, severity, status, detail, items=None):
        entry = {"id": cid, "severity": severity, "status": status, "detail": detail}
        if items:
            entry["items"] = items
        result["checks"].append(entry)

    # open ---------------------------------------------------------------------------
    try:
        reader = PdfReader(str(path), strict=False)
        if reader.is_encrypted:
            try:
                ok = reader.decrypt("")
            except Exception:  # noqa: BLE001
                ok = 0
            if not ok:
                add("open", "severe", "fail", "encrypted with a password; Ally cannot read it")
                return finish(result, opts)
            add("open", "severe", "warn",
                "encrypted (opens without a password, but permissions are restricted); "
                "remove the encryption before publishing")
        root = res(reader.trailer["/Root"])
        npages = len(reader.pages)
    except Exception as exc:  # noqa: BLE001
        add("open", "severe", "fail", f"malformed: pypdf cannot read it ({exc.__class__.__name__}: {exc})")
        return finish(result, opts)
    if not any(c["id"] == "open" for c in result["checks"]):
        add("open", "severe", "pass", "opens; not encrypted")
    result["pages"] = npages

    facts = page_facts(reader)

    # text layer ---------------------------------------------------------------------
    total_chars = sum(f["chars"] for f in facts)
    image_only = [f["page"] for f in facts if f["chars"] < 20 and f["images"] > 0]
    ocr_pages = [f["page"] for f in facts if f["invisible_text"] and f["images"] > 0]
    no_text = [f["page"] for f in facts if f["chars"] == 0 and f["has_content"] and not f["images"]]
    if npages and total_chars == 0:
        add("text", "severe", "fail",
            "no extractable text at all: a scan, text drawn as outlines, or fonts without a "
            "Unicode mapping")
    elif len(image_only) >= max(1, npages / 2):
        add("text", "severe", "fail", f"looks scanned: image-only pages {pages_list(image_only)}")
    elif image_only or no_text:
        detail = []
        if image_only:
            detail.append(f"pages with an image but almost no text: {pages_list(image_only)}")
        if no_text:
            detail.append(f"pages with drawings but no text: {pages_list(no_text)}")
        add("text", "severe", "warn", "; ".join(detail))
    else:
        add("text", "severe", "pass", f"{total_chars} characters of extractable text")
    if ocr_pages:
        add("ocr", "extra", "info",
            f"invisible text over images (an OCR layer?) on pages {pages_list(ocr_pages)}: "
            "check its accuracy")

    # document properties ----------------------------------------------------------------
    lang = text_of(root.get("/Lang"))
    if not lang:
        add("lang", "minor", "fail", "no /Lang on the document")
    elif not LANG_RE.match(lang):
        add("lang", "minor", "warn", f"/Lang {lang!r} is not a valid language tag")
    elif opts.lang and lang.split("-")[0].lower() != opts.lang.split("-")[0].lower():
        add("lang", "minor", "warn", f"/Lang is {lang!r}, expected {opts.lang!r}")
    else:
        add("lang", "minor", "pass", f"/Lang {lang}")

    info_title = ""
    try:
        meta = reader.metadata
        info_title = (meta.title or "").strip() if meta else ""
    except Exception:  # noqa: BLE001
        pass
    xmp_title = ""
    try:
        xmp = reader.xmp_metadata
        if xmp is not None and xmp.dc_title:
            xmp_title = (xmp.dc_title.get("x-default") or next(iter(xmp.dc_title.values()), "")).strip()
    except Exception:  # noqa: BLE001
        pass
    title = info_title or xmp_title
    if not title:
        add("title", "minor", "fail", "no document title")
    elif BAD_TITLE.search(title) or title.lower() == path.stem.lower():
        add("title", "minor", "warn", f"title {title!r} looks like a file name; give a real title")
    elif info_title and xmp_title and info_title != xmp_title:
        add("title", "minor", "warn", f"Info title {info_title!r} differs from XMP title {xmp_title!r}")
    else:
        add("title", "minor", "pass", f"title {title!r}")
    vp = res(root.get("/ViewerPreferences"))
    if isinstance(vp, DictionaryObject) and bool(res(vp.get("/DisplayDocTitle"))):
        add("display-title", "extra", "pass", "viewers show the title, not the file name")
    else:
        add("display-title", "extra", "warn", "ViewerPreferences /DisplayDocTitle is not true")

    # tags ---------------------------------------------------------------------------------
    markinfo = res(root.get("/MarkInfo"))
    marked = isinstance(markinfo, DictionaryObject) and bool(res(markinfo.get("/Marked")))
    st = Structure(reader, root)
    has_tree = isinstance(st.tree, DictionaryObject) and st.tree.get("/K") is not None
    counts = Counter(e["role"] for e in st.elements)
    if not has_tree:
        add("tagged", "major", "fail", "untagged: no structure tree")
    elif not marked:
        add("tagged", "major", "fail", "has a structure tree but MarkInfo /Marked is not true")
    elif not st.elements:
        add("tagged", "major", "fail", "the structure tree is empty")
    else:
        add("tagged", "major", "pass", f"{len(st.elements)} structure elements")
    tagged = has_tree and bool(st.elements)

    if tagged:
        check_structure(st, counts, npages, facts, opts, add)

    # fonts --------------------------------------------------------------------------------
    fr = font_report(reader)
    problems = []
    if fr["not_embedded"]:
        problems.append("not embedded: " + ", ".join(
            n + (" (a standard font)" if STANDARD_14.match(n) else "") for n in fr["not_embedded"][:8]))
    if fr["no_unicode"]:
        problems.append("no Unicode mapping: " + ", ".join(fr["no_unicode"][:8]))
    if fr["type3"]:
        problems.append("Type 3 (often bitmap) fonts: " + ", ".join(fr["type3"][:5]))
    add("fonts", "extra", "warn" if problems else "pass",
        "; ".join(problems) if problems else f"{fr['fonts']} fonts, all embedded with a Unicode mapping")

    # navigation and links -------------------------------------------------------------------
    try:
        outline = reader.outline
        has_outline = bool(outline)
    except Exception:  # noqa: BLE001
        has_outline = False
    if npages >= opts.bookmark_pages:
        add("bookmarks", "extra", "pass" if has_outline else "warn",
            "has bookmarks" if has_outline else f"{npages} pages and no bookmarks")
    local = [f["page"] for f in facts if f["local_links"]]
    add("links", "extra", "warn" if local else "pass",
        f"links to local files on pages {pages_list(local)}" if local else "no links to local files")

    # placeholders ---------------------------------------------------------------------------
    patterns = [re.compile(p) for p in DEFAULT_PLACEHOLDERS + list(opts.placeholder or [])]
    hits = []
    for f in facts:
        for pat in patterns:
            m = pat.search(f["text"])
            if m:
                hits.append(f"page {f['page']}: {m.group(0)!r}")
    for e in st.elements:
        for field in ("alt", "actual"):
            for pat in patterns:
                m = pat.search(e[field])
                if m:
                    hits.append(f"{e['role']} {field} on page {e['page']}: {m.group(0)!r}")
    add("placeholders", "extra", "warn" if hits else "pass",
        f"{len(hits)} leftover placeholder(s)" if hits else "no leftover placeholders", hits[:20])

    result["counts"] = {
        "pages": npages, "characters": total_chars, "structure_elements": len(st.elements),
        "roles": dict(sorted(counts.items(), key=lambda kv: -kv[1])),
        "fonts": fr["fonts"],
    }
    if opts.pages:
        result["page_summary"] = page_summary(facts, st)
    return finish(result, opts)


def check_structure(st, counts, npages, facts, opts, add):
    els = st.elements
    # headings
    heads = [e for e in els if e["role"] in HEADING_LEVEL or e["role"] == "H"]
    numbered = [e for e in heads if e["role"] in HEADING_LEVEL]
    if not heads:
        if npages >= 3:
            add("headings", "major", "fail", f"no headings in {npages} pages")
        else:
            add("headings", "major", "pass", "no headings (Ally asks for them from 3 pages)")
    else:
        levels = Counter(e["role"] for e in heads)
        add("headings", "major", "pass",
            f"{len(heads)} headings (" + ", ".join(f"{k} {v}" for k, v in sorted(levels.items())) + ")")
    if numbered:
        first = numbered[0]
        if first["role"] != "H1":
            add("heading-start", "major", "fail",
                f"the first heading is {first['role']} (page {first['page']}), not H1")
        else:
            add("heading-start", "major", "pass", "the first heading is H1")
        skips, prev = [], HEADING_LEVEL[first["role"]]  # the start is heading-start's job
        for e in numbered[1:]:
            lvl = HEADING_LEVEL[e["role"]]
            if lvl > prev + 1:
                label = f" {e['title'][:40]!r}" if e["title"] else ""
                skips.append(f"H{prev}->H{lvl} on page {e['page']}{label}")
            prev = lvl
        add("heading-order", "minor", "fail" if skips else "pass",
            f"{len(skips)} skipped level(s)" if skips else "no skipped levels", skips[:15])
        depth_raw = [e for e in heads if re.fullmatch(r"H([7-9]|\d\d)", e["raw"])]
        add("heading-depth", "minor", "fail" if depth_raw else "pass",
            "headings deeper than H6 (mapped down)" if depth_raw else "six levels or fewer")

    # figures
    figs = [e for e in els if e["role"] == "Figure"]
    missing = [e for e in figs if not e["alt"]]
    if figs:
        add("figure-alt", "major", "fail" if missing else "pass",
            (f"{len(missing)} of {len(figs)} figures have no /Alt (pages {pages_list(e['page'] for e in missing)})"
             if missing else f"all {len(figs)} figures have /Alt"))
    else:
        add("figure-alt", "major", "pass", "no Figure elements")
    placeholder, weak = [], []
    for e in figs:
        a = e["alt"]
        if not a:
            continue
        bare = a.strip(" .!").lower()
        if PLACEHOLDER_ALT.match(a.strip()):
            placeholder.append(f"page {e['page']}: {a[:60]!r}")
        elif FILENAME_ALT.match(a.strip()) or bare in GENERIC_ALT:
            weak.append(f"page {e['page']}: {a[:60]!r} (file name or generic word)")
        elif len(a) < opts.min_alt:
            weak.append(f"page {e['page']}: {a[:60]!r} (shorter than {opts.min_alt} characters)")
    if placeholder:
        add("alt-quality", "extra", "fail",
            f"{len(placeholder)} figure description(s) are placeholders", placeholder[:15] + weak[:10])
    elif weak:
        add("alt-quality", "extra", "warn", f"{len(weak)} figure description(s) to review", weak[:15])
    elif figs:
        add("alt-quality", "extra", "pass", "no placeholder, file-name or one-word descriptions")

    # formulas
    forms = [e for e in els if e["role"] == "Formula"]
    if forms:
        nodesc = [e for e in forms if not (e["alt"] or e["actual"])]
        add("formula-alt", "major", "fail" if nodesc else "pass",
            (f"{len(nodesc)} of {len(forms)} formulas have no /Alt or /ActualText "
             f"(pages {pages_list(e['page'] for e in nodesc)}); Ally counts each as an image "
             "without a description") if nodesc else f"all {len(forms)} formulas are described")
        described = [e["alt"] or e["actual"] for e in forms if e["alt"] or e["actual"]]
        wrapped = sum(1 for d in described if "LaTeX formula starts" in d)
        tex = sum(1 for d in described if TEX_ALT.search(d))
        if wrapped:
            add("formula-speech", "extra", "warn",
                f"{wrapped} formula descriptions keep latex-lab's 'LaTeX formula starts ... ends' "
                "wrapper; use the bare source or plain-language descriptions (playbooks/math.md)")
        elif described:
            add("formula-speech", "extra", "info",
                f"{tex} of {len(described)} formula descriptions contain TeX commands "
                "(Ally accepts them; they read poorly aloud; see playbooks/math.md)")
    else:
        add("formula-alt", "major", "pass", "no Formula elements")

    # tables
    tables = [e for e in els if e["role"] == "Table"]
    if tables:
        th_by_table = Counter(e["table"] for e in els if e["role"] == "TH")
        bare = [t for t in tables if th_by_table[t["index"]] == 0]
        add("table-headers", "major", "fail" if bare else "pass",
            (f"{len(bare)} of {len(tables)} tables have no TH cell (pages {pages_list(t['page'] for t in bare)})"
             if bare else f"all {len(tables)} tables have header cells"))
        no_scope = 0
        for e in els:
            if e["role"] != "TH":
                continue
            attrs = res(e["node"].get("/A"))
            attrs = list(attrs) if isinstance(attrs, ArrayObject) else [attrs]
            if not any(isinstance(res(a), DictionaryObject) and "/Scope" in res(a) for a in attrs) \
                    and "/ID" not in e["node"]:
                no_scope += 1
        if no_scope:
            add("table-scope", "extra", "info",
                f"{no_scope} TH cells have no /Scope (fine for simple tables; PDF/UA validators "
                "may ask for it)")
    else:
        add("table-headers", "major", "pass", "no Table elements")

    # pages tied to the tree, tab order
    untied = [f["page"] for f in facts if f["has_content"] and f["chars"] + f["images"] > 0
              and not f["struct_parents"]]
    add("page-tags", "extra", "warn" if untied else "pass",
        f"pages whose content is not in the structure tree: {pages_list(untied)}" if untied
        else "every page with content is tied to the structure tree")
    tabs = [f["page"] for f in facts if f["annots"] and f["tabs"] != "/S"]
    add("tab-order", "extra", "warn" if tabs else "pass",
        f"pages with links but no structure tab order (/Tabs /S): {pages_list(tabs)}" if tabs
        else "tab order follows the structure where pages have links")

    # role map
    if st.unresolved:
        add("rolemap", "extra", "warn",
            "structure types with no mapping to a standard type: "
            + ", ".join(f"{k} ({v})" for k, v in st.unresolved.most_common(8)))
    elif st.pdf2:
        add("rolemap", "extra", "info",
            "PDF 2.0 types without a PDF 1.7 mapping: " + ", ".join(st.pdf2)
            + " (Ally-style readers may not know them)")
    else:
        add("rolemap", "extra", "pass", "every structure type maps to a standard type")


def page_summary(facts, st):
    per = {f["page"]: Counter() for f in facts}
    for e in st.elements:
        if e["page"] in per:
            r = e["role"]
            if r in HEADING_LEVEL or r == "H":
                per[e["page"]]["headings"] += 1
            elif r in ("Figure", "Formula", "Table"):
                per[e["page"]][r.lower() + "s"] += 1
                if r == "Figure" and not e["alt"]:
                    per[e["page"]]["figures_no_alt"] += 1
                if r == "Formula" and not (e["alt"] or e["actual"]):
                    per[e["page"]]["formulas_no_alt"] += 1
    rows = []
    for f in facts:
        c = per[f["page"]]
        rows.append({"page": f["page"], "chars": f["chars"], "images": f["images"],
                     "tagged": f["struct_parents"], "invisible_text": f["invisible_text"],
                     "headings": c["headings"], "figures": c["figures"],
                     "figures_no_alt": c["figures_no_alt"], "formulas": c["formulas"],
                     "formulas_no_alt": c["formulas_no_alt"], "tables": c["tables"]})
    return rows


def finish(result, opts):
    statuses = [c["status"] for c in result["checks"]]
    if "fail" in statuses or (opts.strict and "warn" in statuses):
        result["status"] = "fail"
    else:
        result["status"] = "pass"
    return result


# --------------------------------------------------------------------------- output
def print_result(r, opts):
    tag = "PASS" if r["status"] == "pass" else "FAIL"
    roles = r["counts"].get("roles", {})
    print(f"{tag}  {r['file']}  ({r['pages']} pages)")
    if opts.brief:
        bad = [c for c in r["checks"] if c["status"] in ("fail", "warn")]
        for c in bad:
            print(f"      {c['status']:<4}  {c['id']}: {c['detail']}")
        return
    for c in r["checks"]:
        print(f"  {c['status']:<4}  [{c['severity']}] {c['id']}: {c['detail']}")
        for item in c.get("items", [])[:10]:
            print(f"          - {item}")
    if roles:
        keys = ["H1", "H2", "H3", "H4", "H5", "H6", "Figure", "Formula", "Table", "TH", "L", "Link"]
        print("  counts: " + ", ".join(f"{k} {roles[k]}" for k in keys if roles.get(k)))
    if r.get("page_summary"):
        print("  page  chars  images  tagged  headings  figures(no alt)  formulas(no alt)  tables")
        for p in r["page_summary"]:
            print(f"  {p['page']:>4}  {p['chars']:>5}  {p['images']:>6}  {'yes' if p['tagged'] else 'no':>6}"
                  f"  {p['headings']:>8}  {p['figures']:>7}({p['figures_no_alt']})"
                  f"  {p['formulas']:>9}({p['formulas_no_alt']})  {p['tables']:>6}")


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Structural accessibility check for PDFs, modelled on Ally's PDF checklist. "
                    "Not Ally, not a PDF/UA validator.")
    ap.add_argument("files", nargs="+", type=Path, help="PDF files to check")
    ap.add_argument("--json", action="store_true", help="print machine-readable JSON")
    ap.add_argument("--pages", action="store_true", help="add a per-page summary")
    ap.add_argument("--brief", action="store_true", help="one line per file plus its problems")
    ap.add_argument("--strict", action="store_true", help="treat warnings as failures")
    ap.add_argument("--lang", help="expected language, e.g. en (warn if /Lang differs)")
    ap.add_argument("--min-alt", type=int, default=10,
                    help="warn on figure descriptions shorter than this (default 10)")
    ap.add_argument("--bookmark-pages", type=int, default=10,
                    help="warn when a PDF this long has no bookmarks (default 10)")
    ap.add_argument("--placeholder", action="append", metavar="REGEX",
                    help="extra leftover-text pattern to flag (repeatable)")
    opts = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")  # a cp1252 console must not crash on math text
        except (AttributeError, ValueError):
            pass

    missing = [str(f) for f in opts.files if not f.is_file()]
    if missing:
        sys.stderr.write("no such file: " + ", ".join(missing) + "\n")
        return 2
    results = [check_file(f, opts) for f in opts.files]
    if opts.json:
        print(json.dumps({"tool": "check_pdf.py", "files": results,
                          "passed": sum(r["status"] == "pass" for r in results),
                          "failed": sum(r["status"] != "pass" for r in results)},
                         indent=2, ensure_ascii=True))
    else:
        for r in results:
            print_result(r, opts)
        if len(results) > 1:
            ok = sum(r["status"] == "pass" for r in results)
            print(f"\n{ok} of {len(results)} files pass.")
    return 0 if all(r["status"] == "pass" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
