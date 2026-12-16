#!/usr/bin/env python3
"""Accessibility checks for Word documents (.docx), stricter than Word's own Check Accessibility.

Usage:
    python check_docx.py FILE.docx [FILE.docx ...] [--json] [--strict] [--lang en]
                         [--allow-markers] [--min-size 9] [--quotes QUOTES.txt]

Reads the .docx package directly (standard library only; python-docx is not needed). Checks the
body, page headers and footers, footnotes and endnotes.

What it checks (rule names as in the --json output)
    FAIL title              document title (File > Info > Properties) missing or a placeholder
    FAIL language           no default language, or not the one given by --lang
    FAIL headings           no headings; empty headings; skipped levels; first heading not level 1
    FAIL alt-text           pictures, charts, SmartArt and shapes without alt text (or "decorative"),
                            or alt text that is a file name or a placeholder ("image", "Picture 3")
    FAIL table-header       data tables whose first row is not marked "Repeat as header row";
                            empty header cells; nested tables
    FAIL typed-list         paragraphs that start with typed bullets, or runs of typed numbers,
                            instead of real Word lists
    FAIL link-text          links with no text or vague text ("click here", "here", "link")
    FAIL contrast           text below 4.5:1 (3:1 for 18 pt, or 14 pt bold) on its shading
    FAIL content-control    content controls without a title
    FAIL markers            leftover "[Fill in: ...]", "[added: ...]", "Please check:",
                            "Remove Before Posting" (INFO with --allow-markers, for drafts)
    WARN alt-text-review    alt text that Word generated automatically, or kept in the Title field
    WARN floating           pictures and shapes not in line with text; text boxes
    WARN table-merged       merged or split cells; tables of one row or column (layout tables)
    WARN blank-spacing      two or more empty paragraphs in a row used as spacing
    WARN fake-heading       short bold lines that look like headings but are not heading styles
    WARN link-url           links whose text is a long web address or a file name; tracking redirects
    WARN color-only         coloured text with no other cue; text that points at a colour
    WARN small-text         text smaller than --min-size points (default 9)
    WARN font-fallback      text whose style is not based on Normal and falls back to the document
                            defaults (often Times New Roman 10 pt)
    WARN placeholders       other bracketed placeholders ("[replace this text]"); yellow highlight
    WARN format             Compatibility Mode; tracked changes or comments left in
    FAIL quotes             with --quotes FILE: a quoted line of FILE that is not in the document
                            (evidence check: one quote per line; spacing, curly quotes and dashes
                            are normalised; lines starting with # are comments)
    INFO                    counts of headings, lists, tables, images, links, equations

What it cannot check: whether alt text describes the picture, the reading order of floating
objects, text inside pictures, contrast of theme or table-style colours it cannot resolve, and
how Word will tag the exported PDF (check that with tools/pdf). Passing it implies passing Word's
Check Accessibility on the same rules, not the other way round, and is not an Ally score.

Exit codes: 0 no FAIL (and no WARN with --strict), 1 issues found, 2 usage or input error.
"""
import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "v": "urn:schemas-microsoft-com:vml",
    "o": "urn:schemas-microsoft-com:office:office",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "dc": "http://purl.org/dc/elements/1.1/",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
}


def q(tag):
    p, t = tag.split(":")
    return "{%s}%s" % (NS[p], t)


W_VAL = q("w:val")
HIGHLIGHT = {"yellow": "FFFF00", "green": "00FF00", "cyan": "00FFFF", "magenta": "FF00FF", "blue": "0000FF",
             "red": "FF0000", "darkBlue": "000080", "darkCyan": "008080", "darkGreen": "008000",
             "darkMagenta": "800080", "darkRed": "800000", "darkYellow": "808000", "darkGray": "808080",
             "lightGray": "C0C0C0", "black": "000000", "white": "FFFFFF"}
VAGUE = {"here", "click here", "click", "link", "this link", "read more", "more", "learn more", "this",
         "click this link", "go", "details", "download"}
FILENAME = re.compile(r"^[^\s/\\]+\.(png|jpe?g|gif|bmp|svg|emf|wmf|tiff?|pdf|docx?|pptx?|xlsx?)$", re.I)
GENERIC_ALT = re.compile(r"^(image|picture|photo|graphic|figure|chart|diagram|logo|icon|screenshot|"
                         r"shape|text ?box|untitled|placeholder|alt text)(\s*\d+)?\.?$", re.I)
AUTO_ALT = re.compile(r"description automatically generated|ai-generated content may be incorrect", re.I)
BULLET = re.compile(r"^\s*[•●○◦▪■·▸►➢✓✔–—]\s*\S|^\s*[-*]\s+\S")
NUMBERED = re.compile(r"^\s*\(?(\d{1,2}|[a-hA-H]|[ivxIVX]{1,4})[.)]\s+\S")
COLOR_WORDS = re.compile(r"\b(?:in|marked|shown|highlighted|coloured|colored|written|printed)\s+(?:in\s+)?"
                         r"(red|green|blue|orange|yellow|purple|pink|grey|gray)\b", re.I)
TRACKING = re.compile(r"safelinks\.protection\.outlook\.com|urldefense|e2ma\.net/click|list-manage\.com/track|"
                      r"/click\?|sendgrid\.net|links\.\w+\.com/ls/click", re.I)
MARKERS = [("[Fill in", "markers"), ("[added:", "markers"), ("Please check:", "markers"),
           ("Remove Before Posting", "markers")]
PLACEHOLDER = re.compile(r"\[(?!\d+(?:[,–-]\s*\d+)*\])[^\[\]\n]{2,90}\]")
TITLE_PLACEHOLDER = re.compile(r"^(document\d*|untitled|microsoft word\b.*|.*\.(docx?|dvi|pdf|tex))$", re.I)


# ---------------------------------------------------------------- helpers

def text_of(el):
    out = []
    for n in el.iter():
        if n.tag == q("w:t"):
            out.append(n.text or "")
        elif n.tag == q("w:tab"):
            out.append("\t")
        elif n.tag in (q("w:br"), q("w:cr")):
            out.append(" ")
    return "".join(out)


def is_on(el):
    """A w:b / w:i style toggle that is present and not switched off."""
    if el is None:
        return False
    return el.get(W_VAL, "true") not in ("0", "false", "off")


def lum(h):
    def lin(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def hexok(v):
    return bool(v) and bool(re.fullmatch(r"[0-9A-Fa-f]{6}", v))


class Styles:
    def __init__(self, xml):
        self.by_id = {}
        self.default_para = None
        self.defaults = None
        if xml is None:
            return
        root = ET.fromstring(xml)
        dd = root.find("w:docDefaults/w:rPrDefault/w:rPr", NS)
        self.defaults = dd
        for s in root.findall("w:style", NS):
            sid = s.get(q("w:styleId"))
            self.by_id[sid] = s
            if s.get(q("w:type")) == "paragraph" and s.get(q("w:default")) in ("1", "true"):
                self.default_para = sid

    def name(self, sid):
        s = self.by_id.get(sid)
        n = s.find("w:name", NS) if s is not None else None
        return (n.get(W_VAL) if n is not None else sid or "") or ""

    def chain(self, sid):
        seen, out = set(), []
        while sid and sid in self.by_id and sid not in seen:
            seen.add(sid)
            out.append(self.by_id[sid])
            b = self.by_id[sid].find("w:basedOn", NS)
            sid = b.get(W_VAL) if b is not None else None
        return out

    def heading_level(self, sid):
        """(kind, level): ('title', 0), ('heading', n) or (None, None)."""
        for s in self.chain(sid):
            n = (s.find("w:name", NS).get(W_VAL) if s.find("w:name", NS) is not None else "").lower()
            if n == "title":
                return "title", 0
            m = re.fullmatch(r"heading (\d)", n)
            if m:
                return "heading", int(m.group(1))
        for s in self.chain(sid):
            o = s.find("w:pPr/w:outlineLvl", NS)
            if o is not None and o.get(W_VAL, "9").isdigit() and int(o.get(W_VAL)) < 9:
                return "heading", int(o.get(W_VAL)) + 1
        return None, None

    def has_numbering(self, sid):
        for s in self.chain(sid):
            n = s.find("w:pPr/w:numPr/w:numId", NS)
            if n is not None:
                return n.get(W_VAL) != "0"
        return False

    def find_rpr(self, sid, path):
        """First matching element under rPr/<path> along the style chain, or None."""
        for s in self.chain(sid):
            e = s.find("w:rPr/" + path, NS)
            if e is not None:
                return e
        return None

    def ppr(self, sid, path):
        for s in self.chain(sid):
            e = s.find("w:pPr/" + path, NS)
            if e is not None:
                return e
        return None


# ---------------------------------------------------------------- the checker

class Report:
    def __init__(self):
        self.items = []

    def add(self, level, rule, message, details=None):
        self.items.append({"level": level, "rule": rule, "message": message, "details": details or []})


def check(path, opts):
    rep = Report()
    p = Path(path)
    head = p.read_bytes()[:8]
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        rep.add("FAIL", "format", "not a .docx package: an old .doc, or a file protected by a password or "
                "rights management (Word's checker treats restricted access as an error). Save it as an "
                "unrestricted .docx and check again.")
        return rep, {}
    try:
        z = zipfile.ZipFile(path)
        names = set(z.namelist())
        doc_xml = z.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as e:
        raise ValueError("%s: not a readable .docx (%s)" % (path, e))

    def part(name):
        return z.read(name) if name in names else None

    styles = Styles(part("word/styles.xml"))
    stats = {}

    # ---- properties
    title = ""
    core = part("docProps/core.xml")
    if core is not None:
        t = ET.fromstring(core).find("dc:title", NS)
        title = (t.text or "").strip() if t is not None else ""
    if not title:
        rep.add("FAIL", "title", "no document title: set File > Info > Properties > Title")
    elif TITLE_PLACEHOLDER.match(title):
        rep.add("FAIL", "title", "document title is a placeholder or file name: %r" % title)
    else:
        rep.add("PASS", "title", "document title: %r" % title)
    lang = None
    if styles.defaults is not None:
        le = styles.defaults.find("w:lang", NS)
        lang = le.get(W_VAL) if le is not None else None
    if not lang:
        rep.add("FAIL", "language", "no default language (Review > Language > Set Proofing Language, then Default)")
    elif opts.lang and not lang.lower().startswith(opts.lang.lower()):
        rep.add("FAIL", "language", "default language is %s, expected %s" % (lang, opts.lang))
    else:
        rep.add("PASS", "language", "default language: %s" % lang)
    settings = part("word/settings.xml")
    if settings is not None:
        st = ET.fromstring(settings)
        mode = [c.get(q("w:val")) for c in st.iter(q("w:compatSetting")) if c.get(q("w:name")) == "compatibilityMode"]
        if not mode or (mode[0].isdigit() and int(mode[0]) < 15):
            rep.add("WARN", "format", "opens in Compatibility Mode (mode %s): File > Info > Convert, then save"
                    % (mode[0] if mode else "not set"))
        if st.find("w:documentProtection", NS) is not None:
            rep.add("INFO", "format", "editing restrictions are set (Review > Restrict Editing)")

    # ---- parts to scan
    rels = {}
    rel_xml = part("word/_rels/document.xml.rels")
    if rel_xml is not None:
        for r in ET.fromstring(rel_xml).findall("rel:Relationship", NS):
            rels[r.get("Id")] = r.get("Target")
    parts = [("body", "word/document.xml")]
    for n in sorted(names):
        m = re.fullmatch(r"word/(header|footer|footnotes|endnotes)\d*\.xml", n)
        if m:
            parts.append((m.group(1), n))
    part_rels = {}
    for kind, name in parts[1:]:
        rx = part("word/_rels/%s.rels" % name.split("/")[-1])
        part_rels[name] = {r.get("Id"): r.get("Target") for r in ET.fromstring(rx).findall("rel:Relationship", NS)} if rx else {}
    part_rels["word/document.xml"] = rels

    body_root = ET.fromstring(doc_xml)
    page_bg = body_root.find("w:background", NS)
    page_bg = page_bg.get(q("w:color")) if page_bg is not None and hexok(page_bg.get(q("w:color"))) else "FFFFFF"

    heads, untitled_cc, alt_fail, alt_review, floating, textboxes = [], [], [], [], [], []
    tbl_noheader, tbl_emptyhdr, tbl_nested, tbl_merged, tbl_layout = [], [], [], [], []
    links_empty, links_vague, links_url, links_tracking = [], [], [], []
    contrast_fail, small, fallback, color_only, color_words = [], [], [], [], []
    typed_bullets, typed_numbers, fake_heads, markers, placeholders = [], [], [], [], []
    blank_runs, titles, highlights = 0, 0, 0
    n_images = n_tables = n_links = n_list = n_math = n_ole = 0
    ins_del = 0

    normal = styles.default_para
    normal_font = styles.find_rpr(normal, "w:rFonts") if normal else None
    normal_size = styles.find_rpr(normal, "w:sz") if normal else None

    for kind, name in parts:
        root = body_root if name == "word/document.xml" else ET.fromstring(part(name))
        parent = {c: pa for pa in root.iter() for c in pa}
        prels = part_rels.get(name, {})
        where = "" if kind == "body" else " (%s)" % kind

        def ancestors(el):
            while el in parent:
                el = parent[el]
                yield el

        ins_del += sum(1 for _ in root.iter(q("w:ins"))) + sum(1 for _ in root.iter(q("w:del")))
        n_math += sum(1 for _ in root.iter(q("m:oMath")))

        # ---- drawings (pictures, charts, SmartArt, shapes)
        for container in list(root.iter(q("wp:inline"))) + list(root.iter(q("wp:anchor"))):
            dp = container.find("wp:docPr", NS)
            if dp is None:
                continue
            gd = container.find("a:graphic/a:graphicData", NS)
            uri = gd.get("uri", "") if gd is not None else ""
            what = ("picture" if uri.endswith("/picture") else "chart" if "chart" in uri else
                    "SmartArt" if "diagram" in uri else "shape" if "wordprocessingShape" in uri else
                    "group" if "Group" in uri else "canvas" if "Canvas" in uri else "object")
            label = "%s %r%s" % (what, dp.get("name", ""), where)
            n_images += 1
            has_text = gd is not None and gd.find(".//wps:txbx", NS) is not None
            if has_text:
                textboxes.append(label)
            deco = any(e.tag.endswith("}decorative") and e.get("val") in ("1", "true") for e in dp.iter())
            descr = (dp.get("descr") or "").strip()
            ttl = (dp.get("title") or "").strip()
            if container.tag == q("wp:anchor"):
                floating.append(label)
            if deco:
                continue
            if not descr:
                if ttl:
                    alt_review.append("%s: alt text is in the Title field only (%r); put it in the description" % (label, ttl[:40]))
                elif has_text and what == "shape":
                    continue          # a text box: its text is read (see the floating warning)
                else:
                    alt_fail.append("%s: no alt text and not marked decorative" % label)
            elif FILENAME.match(descr) or GENERIC_ALT.match(descr):
                alt_fail.append("%s: alt text says nothing: %r" % (label, descr[:60]))
            elif AUTO_ALT.search(descr):
                alt_review.append("%s: generated automatically, review it: %r" % (label, descr[:70]))
        for shp in root.iter(q("v:shape")):
            img = shp.find("v:imagedata", NS)
            if img is None:
                continue
            n_images += 1
            alt = (shp.get("alt") or img.get(q("o:title")) or "").strip()
            if not alt:
                alt_fail.append("older-format picture %r%s: no alt text" % (shp.get("id", ""), where))
        n_ole += sum(1 for _ in root.iter(q("w:object")))

        # ---- content controls
        for sdt in root.iter(q("w:sdt")):
            pr = sdt.find("w:sdtPr", NS)
            if pr is None:
                continue
            if any(pr.find(t, NS) is not None for t in ("w:docPartObj", "w:docPartList", "w:citation", "w:bibliography")):
                continue
            alias = pr.find("w:alias", NS)
            if alias is None or not (alias.get(W_VAL) or "").strip():
                untitled_cc.append("%r%s" % (text_of(sdt).strip()[:40], where))

        # ---- tables
        for tbl in root.iter(q("w:tbl")):
            n_tables += 1
            rows = tbl.findall("w:tr", NS)
            ncols = max((len(r.findall("w:tc", NS)) for r in rows), default=0)
            first = " | ".join(text_of(tc).strip()[:15] for tc in rows[0].findall("w:tc", NS)) if rows else ""
            label = "table %d%s (%d x %d, first row: %s)" % (n_tables, where, len(rows), ncols, first[:50])
            if any(a.tag == q("w:tbl") for a in ancestors(tbl)):
                tbl_nested.append(label)
            if len(rows) < 2 or ncols < 2:
                tbl_layout.append(label)
                continue
            if kind in ("header", "footer"):
                tbl_layout.append(label + ": a table in the page " + kind)
                continue
            hdr = rows[0].find("w:trPr/w:tblHeader", NS)
            if hdr is None or hdr.get(W_VAL, "true") in ("0", "false"):
                tbl_noheader.append(label)
            elif any(not text_of(tc).strip() for tc in rows[0].findall("w:tc", NS)):
                tbl_emptyhdr.append(label)
            if tbl.find(".//w:gridSpan", NS) is not None and any(
                    int(g.get(W_VAL, "1")) > 1 for g in tbl.iter(q("w:gridSpan"))) or tbl.find(".//w:vMerge", NS) is not None:
                tbl_merged.append(label)

        # ---- paragraphs and runs
        paras = list(root.iter(q("w:p")))
        run_len, numbers_run = 0, []
        for idx, pel in enumerate(paras):
            in_table = any(a.tag == q("w:tc") for a in ancestors(pel))
            ppr = pel.find("w:pPr", NS)
            sid_el = ppr.find("w:pStyle", NS) if ppr is not None else None
            sid = sid_el.get(W_VAL) if sid_el is not None else normal
            txt = text_of(pel)
            stripped = txt.strip()
            hk, hl = styles.heading_level(sid)
            direct_ol = ppr.find("w:outlineLvl", NS) if ppr is not None else None
            if direct_ol is not None and direct_ol.get(W_VAL, "9").isdigit():
                v = int(direct_ol.get(W_VAL))
                hk, hl = ("heading", v + 1) if v < 9 else (None, None)
            listed = (ppr is not None and ppr.find("w:numPr/w:numId", NS) is not None
                      and ppr.find("w:numPr/w:numId", NS).get(W_VAL) != "0") or styles.has_numbering(sid)
            if listed:
                n_list += 1
            if kind == "body" and hk == "title":
                titles += 1
            if kind == "body" and hk == "heading":
                heads.append((hl, stripped))
            # blank paragraphs used as spacing
            if kind == "body" and not in_table:
                empty = (not stripped and pel.find(".//w:drawing", NS) is None and pel.find(".//w:pict", NS) is None
                         and pel.find(".//w:object", NS) is None and pel.find(".//m:oMath", NS) is None
                         and not any(b.get(q("w:type")) == "page" for b in pel.iter(q("w:br")))
                         and pel.find(".//w:sectPr", NS) is None)
                if empty:
                    run_len += 1
                    if run_len == 2:
                        blank_runs += 1
                else:
                    run_len = 0
            # typed lists
            if kind == "body" and stripped and not listed and hk is None:
                if BULLET.match(txt):
                    typed_bullets.append(stripped[:50])
                if NUMBERED.match(txt):
                    numbers_run.append(stripped[:50])
                else:
                    if len(numbers_run) >= 2:
                        typed_numbers.extend(numbers_run)
                    numbers_run = []
            elif kind == "body" and stripped:
                if len(numbers_run) >= 2:
                    typed_numbers.extend(numbers_run)
                numbers_run = []
            # runs: contrast, size, fonts, colour cues
            pshade = None
            if ppr is not None and ppr.find("w:shd", NS) is not None:
                pshade = ppr.find("w:shd", NS).get(q("w:fill"))
            if not hexok(pshade):
                pshade = None
                e = styles.ppr(sid, "w:shd")
                if e is not None and hexok(e.get(q("w:fill"))):
                    pshade = e.get(q("w:fill"))
            cell_shade = None
            tbl_style = None
            for a in ancestors(pel):
                if a.tag == q("w:tc") and cell_shade is None:
                    e = a.find("w:tcPr/w:shd", NS)
                    if e is not None and hexok(e.get(q("w:fill"))):
                        cell_shade = e.get(q("w:fill"))
                if a.tag == q("w:tbl"):
                    ts = a.find("w:tblPr/w:tblStyle", NS)
                    tbl_style = ts.get(W_VAL) if ts is not None else None
                    if cell_shade is None:
                        e = a.find("w:tblPr/w:shd", NS)
                        if e is not None and hexok(e.get(q("w:fill"))):
                            cell_shade = e.get(q("w:fill"))
                    break
            base_bg = pshade or cell_shade or page_bg
            runs = [r for r in pel.iter(q("w:r")) if text_of(r).strip()]
            all_bold, sizes, coloured, plain_text = bool(runs), [], [], False
            for r in runs:
                rpr = r.find("w:rPr", NS)
                rs = rpr.find("w:rStyle", NS) if rpr is not None else None
                rsid = rs.get(W_VAL) if rs is not None else None

                def prop(path):
                    if rpr is not None and rpr.find(path, NS) is not None:
                        return rpr.find(path, NS), "run"
                    if rsid and styles.find_rpr(rsid, path) is not None:
                        return styles.find_rpr(rsid, path), "character style"
                    if styles.find_rpr(sid, path) is not None:
                        return styles.find_rpr(sid, path), "paragraph style"
                    if tbl_style and in_table and styles.find_rpr(tbl_style, path) is not None:
                        return styles.find_rpr(tbl_style, path), "table style"
                    if styles.defaults is not None and styles.defaults.find(path, NS) is not None:
                        return styles.defaults.find(path, NS), "defaults"
                    return None, "built-in"
                col_el, _ = prop("w:color")
                colour = col_el.get(W_VAL) if col_el is not None else None
                is_link = rsid == "Hyperlink" or any(a.tag == q("w:hyperlink") for a in ancestors(r))
                if not hexok(colour):
                    colour = "0563C1" if (is_link and colour != "auto") else None
                sz_el, sz_src = prop("w:sz")
                size = int(sz_el.get(W_VAL)) / 2.0 if sz_el is not None and sz_el.get(W_VAL, "").isdigit() else 10.0
                b_el, _ = prop("w:b")
                bold = is_on(b_el) or hk is not None
                all_bold = all_bold and is_on(b_el)
                sizes.append(size)
                bg = base_bg
                if rpr is not None:
                    hl_el = rpr.find("w:highlight", NS)
                    if hl_el is not None and hl_el.get(W_VAL) in HIGHLIGHT:
                        bg = HIGHLIGHT[hl_el.get(W_VAL)]
                        if hl_el.get(W_VAL) == "yellow":
                            highlights += 1
                    sh = rpr.find("w:shd", NS)
                    if sh is not None and hexok(sh.get(q("w:fill"))):
                        bg = sh.get(q("w:fill"))
                snippet = text_of(r).strip()[:30]
                if colour:
                    ratio = contrast(colour, bg)
                    large = size >= 18 or (bold and size >= 14)
                    need = 4.5 if (opts.strict or not large) else 3.0
                    if ratio < need:
                        contrast_fail.append("#%s on #%s = %.2f:1 (needs %.1f)%s: %r" % (colour.upper(), bg.upper(), ratio, need, where, snippet))
                if size < opts.min_size:
                    small.append("%.1f pt%s: %r" % (size, where, snippet))
                font_el, font_src = prop("w:rFonts")
                if sz_src in ("defaults", "built-in") or font_src in ("defaults", "built-in"):
                    if (normal_font is not None and font_src in ("defaults", "built-in")) or \
                            (normal_size is not None and sz_src in ("defaults", "built-in")):
                        fname = (font_el.get(q("w:ascii")) or font_el.get(q("w:asciiTheme")) or "theme") if font_el is not None else "Times New Roman"
                        fallback.append("style %r%s: %s %.0f pt instead of Normal's font: %r"
                                        % (styles.name(sid), where, fname, size, snippet))
                fmt = rpr is not None and any(rpr.find(t, NS) is not None and is_on(rpr.find(t, NS))
                                              for t in ("w:b", "w:i", "w:u"))
                if colour and not is_link and hk is None and lum(colour) > 0.02 and not fmt and \
                        (rpr is not None and rpr.find("w:color", NS) is not None):
                    coloured.append(snippet)
                elif not colour or lum(colour) <= 0.02:
                    plain_text = True
            if coloured and plain_text and kind == "body":
                color_only.extend(coloured[:2])
            for m in COLOR_WORDS.finditer(txt):
                color_words.append(txt[max(0, m.start() - 25):m.end() + 15].strip())
            # fake headings
            if (kind == "body" and hk is None and not in_table and not listed and runs and all_bold
                    and 2 < len(stripped) < 70 and not stripped.endswith((".", ":", ";", ",", "?", "!"))
                    and idx + 1 < len(paras) and text_of(paras[idx + 1]).strip()):
                fake_heads.append(stripped[:50])
            # markers and placeholders
            for needle, _ in MARKERS:
                if needle.lower() in txt.lower():
                    markers.append("%s%s" % (stripped[:60], where))
                    break
            else:
                for m in PLACEHOLDER.finditer(txt):
                    placeholders.append(m.group(0)[:50])
        if len(numbers_run) >= 2:
            typed_numbers.extend(numbers_run)

        # ---- links (hyperlink elements and HYPERLINK fields)
        found = []
        for h in root.iter(q("w:hyperlink")):
            target = prels.get(h.get(q("r:id")), "") if h.get(q("r:id")) else "#" + (h.get(q("w:anchor")) or "")
            found.append((text_of(h).strip(), target))
        for fs in root.iter(q("w:fldSimple")):
            m = re.match(r'\s*HYPERLINK\s+"([^"]*)"', fs.get(q("w:instr")) or "")
            if m:
                found.append((text_of(fs).strip(), m.group(1)))
        for pel in root.iter(q("w:p")):
            state, instr, res = None, "", []
            for r in pel.iter(q("w:r")):
                fc = r.find("w:fldChar", NS)
                if fc is not None:
                    t = fc.get(q("w:fldCharType"))
                    if t == "begin":
                        state, instr, res = "instr", "", []
                    elif t == "separate":
                        state = "result"
                    elif t == "end":
                        m = re.match(r'\s*HYPERLINK\s+"([^"]*)"', instr)
                        if m:
                            found.append(("".join(res).strip(), m.group(1)))
                        state = None
                    continue
                if state == "instr":
                    instr += "".join(it.text or "" for it in r.findall("w:instrText", NS))
                elif state == "result":
                    res.append(text_of(r))
        for text, target in found:
            n_links += 1
            low = text.lower().strip(" .:!>»→")
            if not text:
                links_empty.append("link to %s%s" % (target[:60], where))
            elif low in VAGUE:
                links_vague.append("%r -> %s%s" % (text, target[:60], where))
            elif (re.match(r"^(https?://|www\.)\S{30,}$", text) or FILENAME.match(text)):
                links_url.append("%r%s" % (text[:60], where))
            if TRACKING.search(target or ""):
                links_tracking.append("%r goes through a redirect or tracking address%s" % (text[:40], where))

    # ---- headings verdicts
    stats.update(headings=len(heads), list_items=n_list, tables=n_tables, images=n_images, links=n_links,
                 equations=n_math, embedded_objects=n_ole)
    body_paras = sum(1 for pel in body_root.iter(q("w:p")) if text_of(pel).strip())
    if not heads:
        rep.add("FAIL" if body_paras > 5 else "WARN", "headings",
                "no headings: use Heading 1, Heading 2, ... for the section titles")
    else:
        problems = []
        if heads[0][0] != 1:
            problems.append("first heading is level %d (%r); start at Heading 1" % (heads[0][0], heads[0][1][:40]))
        prev = None
        for lvl, txt in heads:
            if prev is not None and lvl > prev + 1:
                problems.append("Heading %d after Heading %d: %r" % (lvl, prev, txt[:40]))
            prev = lvl
        empties = sum(1 for _, t in heads if not t)
        if empties:
            problems.append("%d empty heading(s)" % empties)
        rep.add("FAIL" if problems else "PASS", "headings",
                "%d headings, levels %s" % (len(heads), "-".join(str(x) for x in sorted({h[0] for h in heads}))), problems)
        if max(h[0] for h in heads) > 6:
            rep.add("WARN", "headings", "more than six heading levels")
        long = [t[:60] for _, t in heads if len(t) > 120]
        if long:
            rep.add("WARN", "headings", "very long headings (a paragraph styled as a heading?)", long)
    if titles > 1:
        rep.add("WARN", "headings", "%d paragraphs in the Title style; use it once" % titles)

    def verdict(items, level, rule, ok_msg, bad_msg):
        if items:
            rep.add(level, rule, bad_msg % len(items), items[:12] + (["... %d more" % (len(items) - 12)] if len(items) > 12 else []))
        elif ok_msg:
            rep.add("PASS", rule, ok_msg)

    verdict(alt_fail, "FAIL", "alt-text", "%d pictures/objects: all have alt text or are decorative" % n_images,
            "%d pictures or objects without useful alt text")
    verdict(alt_review, "WARN", "alt-text-review", None, "%d alt texts to review")
    verdict(floating, "WARN", "floating", None, "%d objects not in line with text (Wrap Text > In Line with Text)")
    verdict(textboxes, "WARN", "floating", None, "%d text boxes: their text can be skipped or read out of order; use normal paragraphs")
    n_data = n_tables - len(tbl_layout)
    verdict(tbl_noheader, "FAIL", "table-header", "%d data tables: header rows marked" % n_data if n_data else None,
            "%d data tables without a header row (Table Design > Header Row, and Layout > Repeat Header Rows)")
    verdict(tbl_emptyhdr, "FAIL", "table-header", None, "%d tables with an empty header cell")
    verdict(tbl_nested, "FAIL", "table-header", None, "%d nested tables")
    verdict(tbl_merged, "WARN", "table-merged", None, "%d tables with merged or split cells")
    verdict(tbl_layout, "WARN", "table-merged", None, "%d tables of one row or column, or in a page header/footer: layout tables? use paragraphs or tab stops")
    verdict(untitled_cc, "FAIL", "content-control", None, "%d content controls without a title (Developer > Properties > Title)")
    typed = ["bullet: %r" % t for t in typed_bullets] + ["number: %r" % t for t in typed_numbers]
    verdict(typed, "FAIL", "typed-list", "%d list items, all in real lists" % n_list,
            "%d paragraphs typed as list items; use Home > Bullets or Numbering")
    if blank_runs:
        rep.add("WARN", "blank-spacing", "%d places with two or more empty paragraphs used as spacing; use Paragraph > Spacing" % blank_runs)
    verdict(fake_heads, "WARN", "fake-heading", None, "%d bold lines that may be headings without a heading style")
    verdict(links_empty, "FAIL", "link-text", None, "%d links with no text")
    verdict(links_vague, "FAIL", "link-text", "%d links: text is meaningful" % n_links if n_links else None,
            "%d links with vague text; name the destination")
    verdict(links_url, "WARN", "link-url", None, "%d links whose text is a long web address or a file name")
    verdict(links_tracking, "WARN", "link-url", None, "%d links through redirect or tracking addresses; link to the real page")
    verdict(contrast_fail, "FAIL", "contrast", "text contrast: all readable colours pass",
            "%d text runs below the contrast threshold")
    verdict(sorted(set(color_only)), "WARN", "color-only", None,
            "%d coloured words with no other cue; if the colour means something, add a word, bold or a symbol")
    verdict(color_words, "WARN", "color-only", None, "%d places where the text points at a colour")
    verdict(small, "WARN", "small-text", None, "%d text runs smaller than " + ("%g pt" % opts.min_size))
    verdict(sorted(set(fallback)), "WARN", "font-fallback", None,
            "%d styles fall back to the document defaults instead of Normal's font and size")
    if markers:
        rep.add("INFO" if opts.allow_markers else "FAIL", "markers",
                "%d paragraphs still hold notes for the instructor" % len(markers), markers[:12])
    if placeholders:
        rep.add("INFO" if opts.allow_markers else "WARN", "placeholders",
                "%d bracketed placeholders left" % len(placeholders), sorted(set(placeholders))[:12])
    if highlights:
        rep.add("INFO" if opts.allow_markers else "WARN", "placeholders",
                "%d yellow-highlighted runs (highlighting prints; remove it when done)" % highlights)
    if ins_del:
        rep.add("WARN", "format", "%d tracked changes left (Review > Accept or Reject)" % ins_del)
    if "word/comments.xml" in names and b"<w:comment " in (part("word/comments.xml") or b""):
        rep.add("WARN", "format", "comments left in the document (Review > Delete All Comments)")
    if n_math:
        rep.add("INFO", "equations", "%d Word equations: check how they read in the exported PDF" % n_math)
    if n_ole:
        rep.add("WARN", "alt-text", "%d embedded objects (old equations, OLE): give them alt text or replace them" % n_ole)
    if opts.quotes:
        roots = [body_root if n == "word/document.xml" else ET.fromstring(part(n)) for _, n in parts]
        everything = " ".join(text_of(pel) for r in roots for pel in r.iter(q("w:p")))
        hay = normalise(everything)
        missing, total = [], 0
        for line in Path(opts.quotes).read_text(encoding="utf-8-sig").splitlines():
            quote = line.strip()
            if not quote or quote.startswith("#"):
                continue
            quote = re.sub(r"^\s*\d{1,2}\s*[|:\t]\s*", "", quote)      # "7: quote" or "7 | quote"
            total += 1
            if normalise(quote) not in hay:
                missing.append(quote[:80])
        rep.add("FAIL" if missing else "PASS", "quotes",
                "%d of %d quotes found word for word" % (total - len(missing), total), missing)
    return rep, stats


def normalise(t):
    t = t.replace("\u00a0", " ").replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"')
    t = t.replace("\u201d", '"').replace("\u2013", "-").replace("\u2014", "-").replace("\u00ad", "")
    return " ".join(t.split()).lower()


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("files", nargs="+", help=".docx files")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--strict", action="store_true",
                    help="WARN counts as an issue, and all text needs 4.5:1 (as the strictest checkers do)")
    ap.add_argument("--lang", help="expected language prefix, e.g. en or en-US")
    ap.add_argument("--allow-markers", action="store_true",
                    help="draft mode: instructor notes and placeholders are INFO, not FAIL")
    ap.add_argument("--min-size", type=float, default=9.0, help="smallest text size in points (default 9)")
    ap.add_argument("--quotes", help="file of quotes (one per line, optionally 'N: quote') that must appear verbatim")
    opts = ap.parse_args(argv)
    results, worst = [], 0
    for f in opts.files:
        p = Path(f)
        if not p.is_file():
            print("error: no such file: %s" % f, file=sys.stderr)
            return 2
        if p.suffix.lower() == ".doc":
            print("error: %s is an old .doc; open it in Word and save as .docx first" % f, file=sys.stderr)
            return 2
        if opts.quotes and not Path(opts.quotes).is_file():
            print("error: no such quotes file: %s" % opts.quotes, file=sys.stderr)
            return 2
        try:
            rep, stats = check(f, opts)
        except (ValueError, ET.ParseError) as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
        n = {k: sum(1 for i in rep.items if i["level"] == k) for k in ("PASS", "WARN", "FAIL")}
        bad = n["FAIL"] > 0 or (opts.strict and n["WARN"] > 0)
        worst = max(worst, 1 if bad else 0)
        results.append({"file": f, "summary": n, "stats": stats, "results": rep.items})
    if opts.json:
        print(json.dumps({"results": results}, indent=2))
    else:
        for r in results:
            print("== %s" % r["file"])
            order = {"FAIL": 0, "WARN": 1, "INFO": 2, "PASS": 3}
            for i in sorted(r["results"], key=lambda i: order[i["level"]]):
                print("  %-4s %-16s %s" % (i["level"], i["rule"], i["message"]))
                for d in i["details"]:
                    print("         - %s" % d)
            s = r["stats"]
            if s:
                print("  INFO counts: %s" % ", ".join("%s %d" % kv for kv in s.items()))
            print("  -> %d pass, %d warn, %d fail" % (r["summary"]["PASS"], r["summary"]["WARN"], r["summary"]["FAIL"]))
    return worst


if __name__ == "__main__":
    sys.exit(main())
