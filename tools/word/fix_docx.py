#!/usr/bin/env python3
"""Fix the mechanical accessibility problems of a Word document (.docx), from a plan.

Usage:
    python fix_docx.py FILE.docx --export-plan PLAN.json        1. write what can be fixed
    (fill in the plan)                                          2. the agent and the instructor
    python fix_docx.py FILE.docx --plan PLAN.json               3. dry run: list the changes
    python fix_docx.py FILE.docx --plan PLAN.json --go [--out NEW.docx] [--force]     4. write a new file

It never changes FILE.docx. The new file is "FILE (accessible).docx" unless --out says otherwise.
Standard library only.

The plan. These keys start as null (or empty), which means "leave it alone".
    document_title.new          the title in the file's properties
    language.new                e.g. "en-US": the document's default language
    recolor_text                {"BBBBBB": "595959"}: changes this text colour wherever it is written as
                                a hex value (text, page headers and footers, styles)
    paragraphs[].heading        1 to 6: the paragraph gets the real Heading style of that level. Its look
                                is kept: font, size, colour, spacing and alignment are written into it
    pictures[].new_alt          alt text; or "decorative": true
    tables[].header_row         true marks the first row as a repeating header row
    typed_lists[].convert       true turns typed bullets or numbers into a real list; the typed marks go

What it does not do: wording, link text, merged or nested tables, empty paragraphs, floating
objects, text inside pictures. Those are edits in Word (playbooks/word-documents.md).

After --go, run check_docx.py on the new file and compare the pages by eye.

Exit codes: 0 done (or a clean dry run), 1 something in the plan was refused (nothing is written),
2 usage or input error.
"""
import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.dom import minidom
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_docx as C  # noqa: E402

W, WP, A, DC = C.NS["w"], C.NS["wp"], C.NS["a"], C.NS["dc"]
ADEC = "http://schemas.microsoft.com/office/drawing/2017/decorative"
DECO_URI = "{C183D7F6-B498-43B3-948B-1728B52AA6E4}"
RELS = "http://schemas.openxmlformats.org/package/2006/relationships"
OD = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NUMBERING_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"
SCANNED = re.compile(r"word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml")
RPR = ("rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid vanish "
       "webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em lang "
       "eastAsianLayout specVanish oMath rPrChange").split()
PPR = ("pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd tabs "
       "suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd "
       "snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection textAlignment "
       "textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange").split()
# What an absent property means, for writing the old look into a paragraph that becomes a heading.
NEUTRAL = {"b": {"val": "0"}, "i": {"val": "0"}, "caps": {"val": "0"}, "smallCaps": {"val": "0"}, "strike": {"val": "0"},
           "color": {"val": "auto"}, "spacing": {"val": "0"}, "sz": {"val": "20"}, "u": {"val": "none"},
           "rFonts": {"ascii": "Times New Roman", "hAnsi": "Times New Roman"}, "shd": {"val": "clear", "color": "auto", "fill": "auto"}}
MARK = re.compile(r"^\s*(?:([•●○◦▪■·▸►➢✓✔–—])\s*|([-*])\s+|(\(?)(\d{1,2}|[a-hA-H])([.)])\s+)(?=\S)")


class Refused(Exception):
    pass


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ---------------------------------------------------------------- reading

class Doc:
    """The package as C.check reads it: ElementTree for looking, minidom (in apply) for writing."""

    def __init__(self, path):
        try:
            self.zip = zipfile.ZipFile(path)
            self.names = set(self.zip.namelist())
            self.body = ET.fromstring(self.zip.read("word/document.xml"))
        except (zipfile.BadZipFile, KeyError) as e:
            raise ValueError("%s: not a readable .docx (%s)" % (path, e)) from None
        self.styles = C.Styles(self.zip.read("word/styles.xml") if "word/styles.xml" in self.names else None)
        self.parts = ["word/document.xml"] + sorted(n for n in self.names if SCANNED.fullmatch(n) and n != "word/document.xml")

    def root(self, name):
        return self.body if name == "word/document.xml" else ET.fromstring(self.zip.read(name))

    def title(self):
        if "docProps/core.xml" not in self.names:
            return ""
        t = ET.fromstring(self.zip.read("docProps/core.xml")).find("dc:title", C.NS)
        return (t.text or "") if t is not None else ""

    def language(self):
        e = self.styles.defaults.find("w:lang", C.NS) if self.styles.defaults is not None else None
        return e.get(C.W_VAL) if e is not None else None


def pictures(root):
    """[(docPr or v:shape, kind)] in document order, as check_docx sees them."""
    out = []
    for e in root.iter():
        if e.tag in (C.q("wp:inline"), C.q("wp:anchor")) and e.find("wp:docPr", C.NS) is not None:
            out.append((e, "drawing"))
        elif e.tag == C.q("v:shape") and e.find("v:imagedata", C.NS) is not None:
            out.append((e, "old picture"))
    return out


def style_of(doc, p):
    e = p.find("w:pPr/w:pStyle", C.NS)
    return e.get(C.W_VAL) if e is not None else doc.styles.default_para


def level_of(doc, p):
    kind, level = doc.styles.heading_level(style_of(doc, p))
    e = p.find("w:pPr/w:outlineLvl", C.NS)
    if e is not None and e.get(C.W_VAL, "9").isdigit():
        kind, level = ("heading", int(e.get(C.W_VAL)) + 1) if int(e.get(C.W_VAL)) < 9 else (None, None)
    return ("title" if kind == "title" else level) if kind else None


def is_listed(doc, p):
    e = p.find("w:pPr/w:numPr/w:numId", C.NS)
    return e.get(C.W_VAL) != "0" if e is not None else doc.styles.has_numbering(style_of(doc, p))


def typed_lists(doc, paras, in_table):
    """Runs of neighbouring paragraphs with typed bullets, or with typed numbers that count up by one."""
    out, group = [], None

    def end():
        if group and (group["kind"] == "bullets" or len(group["paragraphs"]) > 1):
            out.append(group)
    for i, p in enumerate(paras):
        text = C.text_of(p)
        m = MARK.match(text) if i not in in_table and not is_listed(doc, p) and level_of(doc, p) is None else None
        if not m:
            end()
            group = None
            continue
        if m[4]:
            n = int(m[4]) if m[4].isdigit() else ord(m[4])
            shape = (m[3], m[5], "decimal" if m[4].isdigit() else "lowerLetter" if m[4].islower() else "upperLetter")
            if group and group["kind"] == "numbers" and group["shape"] == shape and group["last"] + 1 == n:
                group["last"] = n
                group["paragraphs"].append(i)
                continue
            end()
            start = n if m[4].isdigit() else n - ord("a" if m[4].islower() else "A") + 1
            group = {"kind": "numbers", "shape": shape, "last": n, "start": start, "paragraphs": [i]}
        else:
            mark = m[1] or m[2]
            if group and group["kind"] == "bullets" and group["mark"] == mark:
                group["paragraphs"].append(i)
                continue
            end()
            group = {"kind": "bullets", "mark": mark, "paragraphs": [i]}
    end()
    return out


def table_paragraphs(paras, root):
    inside = {id(p) for t in root.iter(C.q("w:tbl")) for p in t.iter(C.q("w:p"))}
    return {i for i, p in enumerate(paras) if id(p) in inside}


def make_plan(path):
    doc = Doc(path)
    paras = list(doc.body.iter(C.q("w:p")))
    in_table = table_paragraphs(paras, doc.body)
    plan = {"file": Path(path).name, "sha256": sha(path), "document_title": {"current": doc.title(), "new": None},
            "language": {"current": doc.language(), "new": None}, "recolor_text": {}, "paragraphs": [], "pictures": [], "tables": []}
    for i, p in enumerate(paras):
        text = C.text_of(p).strip()
        if not text or i in in_table:
            continue
        runs = [r for r in p.iter(C.q("w:r")) if C.text_of(r).strip()]
        plan["paragraphs"].append({
            "p": i, "text": text[:400], "style": doc.styles.name(style_of(doc, p)), "is_heading": level_of(doc, p),
            "all_bold": bool(runs) and all(C.is_on(r.find("w:rPr/w:b", C.NS)) for r in runs), "heading": None})
    where = {id(e): i for i, p in enumerate(paras) for e in p.iter()}
    for part in doc.parts:
        for n, (e, kind) in enumerate(pictures(doc.root(part))):
            pr = e.find("wp:docPr", C.NS) if kind == "drawing" else e
            plan["pictures"].append({
                "id": "%s#%d" % (part, n), "kind": kind, "name": pr.get("name") or pr.get("id") or "",
                "in_paragraph": where.get(id(e)), "alt": (pr.get("descr") if kind == "drawing" else pr.get("alt")) or "",
                "is_decorative": any(x.tag.endswith("}decorative") and x.get("val") in ("1", "true") for x in pr.iter()),
                "new_alt": None, "decorative": None})
    for n, t in enumerate(doc.body.iter(C.q("w:tbl"))):
        rows = t.findall("w:tr", C.NS)
        h = rows[0].find("w:trPr/w:tblHeader", C.NS) if rows else None
        plan["tables"].append({"id": n, "rows": len(rows), "first_rows": [[C.text_of(c).strip()[:80] for c in r.findall("w:tc", C.NS)]
                                                                         for r in rows[:4]],
                               "header_row_on": h is not None and C.is_on(h), "header_row": None})
    plan["typed_lists"] = [{"id": n, "kind": g["kind"], "paragraphs": g["paragraphs"], "convert": None}
                           for n, g in enumerate(typed_lists(doc, paras, in_table))]
    return plan


# ---------------------------------------------------------------- writing (minidom keeps prefixes and namespaces)

def kids(el, name=None):
    return [c for c in el.childNodes if c.nodeType == c.ELEMENT_NODE and (name is None or c.localName == name)]


def child(el, *path):
    for name in path:
        el = next(iter(kids(el, name)), None) if el is not None else None
    return el


def make(dom, tag, **attrs):
    e = dom.createElementNS(W, "w:" + tag)
    for k, v in attrs.items():
        e.setAttributeNS(W, "w:" + k, str(v))
    return e


def put(parent, new, order):
    """Insert `new` where the schema wants it, in place of an element of the same name."""
    old = child(parent, new.localName)
    if old is not None:
        parent.replaceChild(new, old)
        return new
    later = order[order.index(new.localName) + 1:]
    parent.insertBefore(new, next((c for c in kids(parent) if c.localName in later), None))
    return new


def first(dom, el, tag):
    """The pPr, rPr or trPr of an element, made when missing; it comes first."""
    e = child(el, tag)
    return e if e is not None else el.insertBefore(make(dom, tag), el.firstChild)


def attrs_of(e):
    """The w: attributes of an ElementTree element."""
    return {k.rpartition("}")[2]: v for k, v in e.attrib.items() if k.startswith("{%s}" % W)}


class Editor:
    def __init__(self, path):
        self.doc = Doc(path)
        self.doms, self.touched, self.new_parts = {}, set(), {}
        if not self.doc.zip.read("word/document.xml").count(b"<w:document"):
            raise Refused("the file uses unusual XML prefixes; fix it in Word")
        self.ps = self.dom("word/document.xml").getElementsByTagNameNS(W, "p")
        self.et = list(self.doc.body.iter(C.q("w:p")))
        self.added_styles = {}

    def dom(self, name, touch=False):
        if name not in self.doms:
            self.doms[name] = minidom.parseString(self.new_parts.get(name) or self.doc.zip.read(name))
        if touch:
            self.touched.add(name)
        return self.doms[name]

    def parts(self):
        return {**self.new_parts, **{n: self.doms[n].toxml(encoding="UTF-8", standalone=True) for n in self.touched}}

    def set_title(self, text):
        if "docProps/core.xml" not in self.doc.names:
            raise Refused("the file has no properties part; set the title in Word")
        dom = self.dom("docProps/core.xml", True)
        t = next(iter(dom.getElementsByTagNameNS(DC, "title")), None)
        if t is None:
            t = dom.createElementNS(DC, "dc:title")
            t.setAttribute("xmlns:dc", DC)
            dom.documentElement.appendChild(t)
        while t.firstChild:
            t.removeChild(t.firstChild)
        t.appendChild(dom.createTextNode(text))

    def styles_dom(self):
        if "word/styles.xml" not in self.doc.names:
            raise Refused("the file has no styles; save it once in Word")
        return self.dom("word/styles.xml", True)

    def set_language(self, lang):
        dom = self.styles_dom()
        el = dom.documentElement
        for tag in ("docDefaults", "rPrDefault", "rPr"):
            el = first(dom, el, tag)
        old = child(el, "lang")
        more = {k: old.getAttributeNS(W, k) for k in ("eastAsia", "bidi") if old is not None and old.hasAttributeNS(W, k)}
        put(el, make(dom, "lang", val=lang, **more), RPR)

    # ---- headings

    def heading_style(self, level):
        for sid, s in self.doc.styles.by_id.items():
            if s.get(C.q("w:type")) == "paragraph" and self.doc.styles.name(sid).lower() == "heading %d" % level:
                return sid
        if level not in self.added_styles:
            dom = self.styles_dom()
            sid = "Heading%d" % level
            while sid in self.doc.styles.by_id:
                sid += "x"
            s = make(dom, "style", type="paragraph", styleId=sid)
            s.appendChild(make(dom, "name", val="heading %d" % level))
            if self.doc.styles.default_para:
                s.appendChild(make(dom, "basedOn", val=self.doc.styles.default_para))
                s.appendChild(make(dom, "next", val=self.doc.styles.default_para))
            s.appendChild(make(dom, "uiPriority", val="9"))
            s.appendChild(make(dom, "qFormat"))
            pr = s.appendChild(make(dom, "pPr"))
            pr.appendChild(make(dom, "keepNext"))
            pr.appendChild(make(dom, "outlineLvl", val=level - 1))
            dom.documentElement.appendChild(s)
            self.added_styles[level] = sid
        return self.added_styles[level]

    def _merged(self, sid, tag):
        """The attributes a style chain gives a paragraph property, over the document defaults."""
        out = {}
        if "word/styles.xml" in self.doc.names:
            d = ET.fromstring(self.doc.zip.read("word/styles.xml")).find("w:docDefaults/w:pPrDefault/w:pPr/w:" + tag, C.NS)
            out.update(attrs_of(d) if d is not None else {})
        for s in reversed(self.doc.styles.chain(sid)):
            e = s.find("w:pPr/w:" + tag, C.NS)
            out.update(attrs_of(e) if e is not None else {})
        return out

    def make_heading(self, i, level):
        if not isinstance(level, int) or isinstance(level, bool) or not 1 <= level <= 6:
            raise Refused("paragraph %s: a heading level is 1 to 6" % i)
        if not isinstance(i, int) or not 0 <= i < len(self.et) or not C.text_of(self.et[i]).strip():
            raise Refused("there is no paragraph %s with text" % i)
        if i in table_paragraphs(self.et, self.doc.body):
            raise Refused("paragraph %d is in a table; it cannot become a heading here" % i)
        dom, p, st = self.dom("word/document.xml", True), self.ps[i], self.doc.styles
        old, new = style_of(self.doc, self.et[i]), self.heading_style(level)
        ppr = first(dom, p, "pPr")
        if new in st.by_id:
            self._keep_look(dom, p, ppr, old, new)
        put(ppr, make(dom, "pStyle", val=new), PPR)
        if child(ppr, "outlineLvl") is not None:
            ppr.removeChild(child(ppr, "outlineLvl"))

    def _keep_look(self, dom, p, ppr, old, new):
        st = self.doc.styles
        for tag, empty in (("spacing", {"before": "0", "after": "0", "line": "240", "lineRule": "auto"}), ("ind", {})):
            a, b = self._merged(old, tag), self._merged(new, tag)
            direct = child(ppr, tag)
            want = {k: a.get(k, empty.get(k, "0")) for k in {**a, **b} if a.get(k) != b.get(k)}
            if want:
                e = direct if direct is not None else put(ppr, make(dom, tag), PPR)
                for k, v in want.items():
                    if not e.hasAttributeNS(W, k):
                        e.setAttributeNS(W, "w:" + k, v)
        for tag in ("jc", "shd", "contextualSpacing"):
            a, b = st.ppr(old, "w:" + tag), st.ppr(new, "w:" + tag)
            if b is not None and child(ppr, tag) is None and (a is None or attrs_of(a) != attrs_of(b)):
                put(ppr, make(dom, tag, **(attrs_of(a) if a is not None else {"val": {"jc": "left", "shd": "clear"}.get(tag, "0")})), PPR)
        if st.has_numbering(new) and not st.has_numbering(old) and child(ppr, "numPr") is None:
            put(ppr, make(dom, "numPr"), PPR).appendChild(make(dom, "numId", val="0"))
        if st.ppr(new, "w:pBdr") is not None and st.ppr(old, "w:pBdr") is None and child(ppr, "pBdr") is None:
            e = put(ppr, make(dom, "pBdr"), PPR)
            for side in ("top", "left", "bottom", "right"):
                e.appendChild(make(dom, side, val="nil"))
        for r in p.getElementsByTagNameNS(W, "r"):
            rpr = first(dom, r, "rPr")
            rs = child(rpr, "rStyle")
            rs = rs.getAttributeNS(W, "val") if rs is not None else None
            for tag, neutral in NEUTRAL.items():
                b = st.find_rpr(new, "w:" + tag)
                if b is None or child(rpr, tag) is not None or (rs and st.find_rpr(rs, "w:" + tag) is not None):
                    continue
                a = st.find_rpr(old, "w:" + tag)
                if a is None and st.defaults is not None:
                    a = st.defaults.find("w:" + tag, C.NS)
                if a is None or attrs_of(a) != attrs_of(b):
                    put(rpr, make(dom, tag, **(attrs_of(a) if a is not None else neutral)), RPR)

    # ---- pictures and tables

    def _picture(self, pid):
        part, _, n = str(pid).partition("#")
        if part not in self.doc.parts or not n.isdigit():
            raise Refused("there is no picture %s" % pid)
        found = pictures(self.doc.root(part))
        if int(n) >= len(found):
            raise Refused("there is no picture %s" % pid)
        dom = self.dom(part, True)
        same = []
        for e in dom.getElementsByTagName("*"):
            if e.namespaceURI == WP and e.localName in ("inline", "anchor") and child(e, "docPr") is not None:
                same.append((child(e, "docPr"), "drawing"))
            elif e.namespaceURI == C.NS["v"] and e.localName == "shape" and child(e, "imagedata") is not None:
                same.append((e, "old picture"))
        return dom, *same[int(n)]

    def set_alt(self, pid, text):
        _, e, kind = self._picture(pid)
        e.setAttribute("descr" if kind == "drawing" else "alt", text)
        for d in e.getElementsByTagNameNS(ADEC, "decorative"):
            d.setAttribute("val", "0")

    def set_decorative(self, pid):
        dom, e, kind = self._picture(pid)
        if kind != "drawing":
            raise Refused("picture %s is in an old format that cannot be marked decorative" % pid)
        e.setAttribute("descr", "")
        old = e.getElementsByTagNameNS(ADEC, "decorative")
        if old:
            old[0].setAttribute("val", "1")
            return

        def add(parent, name):
            x = dom.createElementNS(A, "a:" + name)
            x.setAttribute("xmlns:a", A)
            return parent.appendChild(x)
        lst = child(e, "extLst") or add(e, "extLst")
        ext = add(lst, "ext")
        ext.setAttribute("uri", DECO_URI)
        d = ext.appendChild(dom.createElementNS(ADEC, "adec:decorative"))
        d.setAttribute("xmlns:adec", ADEC)
        d.setAttribute("val", "1")

    def header_row(self, n):
        dom = self.dom("word/document.xml", True)
        tables = dom.getElementsByTagNameNS(W, "tbl")
        if not isinstance(n, int) or not 0 <= n < len(tables) or not kids(tables[n], "tr"):
            raise Refused("there is no table %s" % n)
        row = kids(tables[n], "tr")[0]
        pr = child(row, "trPr")
        if pr is None:
            ref = next((c for c in kids(row) if c.localName != "tblPrEx"), None)
            pr = row.insertBefore(make(dom, "trPr"), ref)
        for e in kids(pr, "tblHeader"):
            pr.removeChild(e)
        pr.insertBefore(make(dom, "tblHeader"), next((c for c in kids(pr) if c.localName in ("ins", "del", "trPrChange")), None))

    # ---- lists

    def _numbering(self):
        name = "word/numbering.xml"
        if name not in self.doc.names and name not in self.new_parts:
            self.new_parts[name] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:numbering xmlns:w="%s"/>' % W).encode()
            rels = self.dom("word/_rels/document.xml.rels", True)
            used = {e.getAttribute("Id") for e in rels.getElementsByTagNameNS(RELS, "Relationship")}
            e = rels.createElementNS(RELS, "Relationship")
            for k, v in (("Id", next("rIdN%d" % n for n in range(1, 999) if "rIdN%d" % n not in used)),
                         ("Type", OD + "/numbering"), ("Target", "numbering.xml")):
                e.setAttribute(k, v)
            rels.documentElement.appendChild(e)
            types = self.dom("[Content_Types].xml", True)
            e = types.createElementNS(types.documentElement.namespaceURI, "Override")
            e.setAttribute("PartName", "/" + name)
            e.setAttribute("ContentType", NUMBERING_TYPE)
            types.documentElement.appendChild(e)
        return self.dom(name, True)

    def make_list(self, n):
        groups = typed_lists(self.doc, self.et, table_paragraphs(self.et, self.doc.body))
        if not isinstance(n, int) or not 0 <= n < len(groups):
            raise Refused("there is no typed list %s" % n)
        g, num = groups[n], self._numbering()
        root = num.documentElement
        ids = {tag: [int(e.getAttributeNS(W, key) or 0) for e in kids(root, tag)] for tag, key in (("abstractNum", "abstractNumId"), ("num", "numId"))}
        aid, nid = max(ids["abstractNum"] + [-1]) + 1, max(ids["num"] + [0]) + 1
        ab = make(num, "abstractNum", abstractNumId=aid)
        ab.appendChild(make(num, "multiLevelType", val="singleLevel"))
        lvl = ab.appendChild(make(num, "lvl", ilvl="0"))
        if g["kind"] == "bullets":
            start, fmt, text = 1, "bullet", g["mark"]
        else:
            start, fmt, text = g["start"], g["shape"][2], "%s%%1%s" % (g["shape"][0], g["shape"][1])
        for tag, val in (("start", start), ("numFmt", fmt), ("lvlText", text), ("lvlJc", "left")):
            lvl.appendChild(make(num, tag, val=val))
        lvl.appendChild(make(num, "pPr")).appendChild(make(num, "ind", left="720", hanging="360"))
        root.insertBefore(ab, next((c for c in kids(root) if c.localName in ("num", "numIdMacAtCleanup")), None))
        e = make(num, "num", numId=nid)
        e.appendChild(make(num, "abstractNumId", val=aid))
        root.insertBefore(e, next(iter(kids(root, "numIdMacAtCleanup")), None))
        dom = self.dom("word/document.xml", True)
        for i in g["paragraphs"]:
            self._drop_mark(self.ps[i], len(MARK.match(C.text_of(self.et[i]))[0]))
            pr = put(first(dom, self.ps[i], "pPr"), make(dom, "numPr"), PPR)
            pr.appendChild(make(dom, "ilvl", val="0"))
            pr.appendChild(make(dom, "numId", val=nid))

    @staticmethod
    def _drop_mark(p, count):
        """Removes the first `count` characters of the text, over as many runs as they take."""
        for e in list(p.getElementsByTagName("*")):
            if count <= 0:
                return
            if e.namespaceURI != W:
                continue
            if e.localName in ("tab", "br", "cr") and e.parentNode.localName == "r":
                e.parentNode.removeChild(e)
                count -= 1
            elif e.localName == "t":
                text = "".join(c.data for c in e.childNodes)
                while e.firstChild:
                    e.removeChild(e.firstChild)
                e.appendChild(e.ownerDocument.createTextNode(text[count:]))
                e.setAttribute("xml:space", "preserve")
                count -= len(text)

    def recolor(self, table):
        total = 0
        for name in self.doc.parts + ["word/styles.xml"] * ("word/styles.xml" in self.doc.names):
            hits = [e for e in self.dom(name).getElementsByTagNameNS(W, "color") if e.parentNode.localName == "rPr"
                    and e.getAttributeNS(W, "val").upper() in table]
            for e in hits:
                e.setAttributeNS(W, "w:val", table[e.getAttributeNS(W, "val").upper()])
                for k in ("themeColor", "themeTint", "themeShade"):
                    if e.hasAttributeNS(W, k):
                        e.removeAttributeNS(W, k)
            if hits:
                self.touched.add(name)
            total += len(hits)
        if not total:
            raise Refused("recolor_text: none of these colours is written as a hex value on text")
        return total


def apply(path, plan):
    """({part: new bytes}, [change], [refusal])."""
    ed, log, bad = Editor(path), [], []

    def attempt(message, fn, *args):
        try:
            fn(*args)
            log.append(message)
        except Refused as e:
            bad.append(str(e))
    if (plan.get("document_title") or {}).get("new"):
        attempt("document title: %r" % plan["document_title"]["new"], ed.set_title, plan["document_title"]["new"])
    if (plan.get("language") or {}).get("new"):
        attempt("language: %s" % plan["language"]["new"], ed.set_language, plan["language"]["new"])
    for x in plan.get("paragraphs") or []:
        if x.get("heading") is not None:
            attempt("heading %s: %r" % (x["heading"], str(x.get("text", ""))[:80]), ed.make_heading, x.get("p"), x["heading"])
    for x in plan.get("pictures") or []:
        if x.get("new_alt") and x.get("decorative"):
            bad.append("picture %s has both new_alt and decorative" % x.get("id"))
        elif x.get("new_alt"):
            attempt("alt text on %s: %r" % (x.get("name") or x.get("id"), x["new_alt"]), ed.set_alt, x.get("id"), x["new_alt"])
        elif x.get("decorative"):
            attempt("%s marked decorative" % (x.get("name") or x.get("id")), ed.set_decorative, x.get("id"))
    for x in plan.get("tables") or []:
        if x.get("header_row"):
            attempt("header row on table %s" % x.get("id"), ed.header_row, x.get("id"))
    for x in plan.get("typed_lists") or []:
        if x.get("convert"):
            attempt("typed %s became a real list (%d items)" % (x.get("kind", "marks"), len(x.get("paragraphs", []))), ed.make_list, x.get("id"))
    table = {str(k).lstrip("#").upper(): str(v).lstrip("#").upper() for k, v in (plan.get("recolor_text") or {}).items()}
    if any(not C.hexok(x) for kv in table.items() for x in kv):
        bad.append("recolor_text: colours must be 6-digit hex values")
    elif table:
        attempt("text colour %s" % ", ".join("#%s -> #%s" % kv for kv in table.items()), ed.recolor, table)
    return ed.parts() if log else {}, log, bad


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("file", help=".docx file; never changed")
    ap.add_argument("--export-plan", metavar="PLAN.json", help="write an empty plan listing what can be fixed")
    ap.add_argument("--plan", metavar="PLAN.json", help="apply this plan (dry run unless --go)")
    ap.add_argument("--out", help='new file (default "NAME (accessible).docx" next to the original)')
    ap.add_argument("--go", action="store_true", help="write the new file")
    ap.add_argument("--force", action="store_true", help="replace the output (or plan) if it exists")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    opts = ap.parse_args(argv)

    def stop(msg):
        print("error: %s" % msg, file=sys.stderr)
        return 2
    src = Path(opts.file)
    if not src.is_file() or src.suffix.lower() != ".docx":
        return stop("%s is not an existing .docx file" % src)
    if bool(opts.export_plan) == bool(opts.plan):
        return stop("give --export-plan or --plan")
    try:
        if opts.export_plan:
            p = Path(opts.export_plan)
            if p.exists() and not opts.force:
                return stop("%s exists; use --force to replace it" % p)
            p.write_text(json.dumps(make_plan(src), indent=2, ensure_ascii=False), encoding="utf-8")
            print("wrote %s; fill in the null values and run --plan" % p)
            return 0
        plan = json.loads(Path(opts.plan).read_text(encoding="utf-8-sig"))
        if plan.get("sha256") != sha(src):
            return stop("the plan was made for another version of this file; export it again")
        parts, log, bad = apply(src, plan)
    except Refused as e:
        parts, log, bad = {}, [], [str(e)]
    except (OSError, ValueError, ET.ParseError) as e:
        return stop(e)
    out = Path(opts.out) if opts.out else src.with_name(src.stem + " (accessible).docx")
    if opts.go and not bad and parts:
        if out.resolve() == src.resolve():
            return stop("the output must not be the original")
        if out.exists() and not opts.force:
            return stop("%s exists; use --force to replace it" % out)
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for i in zin.infolist():
                if not i.is_dir():
                    zout.writestr(i, parts.pop(i.filename, None) or zin.read(i.filename), compress_type=i.compress_type)
            for name, data in parts.items():
                zout.writestr(name, data)
    wrote = str(out) if opts.go and not bad and log else None
    if opts.json:
        print(json.dumps({"changes": log, "refused": bad, "written": wrote}, indent=2, ensure_ascii=False))
    else:
        for x in log:
            print("  change   %s" % x)
        for x in bad:
            print("  REFUSED  %s" % x)
        print("wrote %s" % wrote if wrote else "nothing written: fix the refused items first" if bad
              else "nothing to do" if not log else "dry run: nothing written; add --go to write %s" % out)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
