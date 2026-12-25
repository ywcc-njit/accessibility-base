#!/usr/bin/env python3
"""Accessibility checks for PowerPoint presentations (.pptx).

Usage:
    python check_pptx.py FILE.pptx [FILE.pptx ...] [--json] [--strict] [--lang en] [--min-size 12]

Reads the .pptx package directly (standard library only; python-pptx is not needed).

What it checks (rule names as in the --json output; s3 means slide 3)
    FAIL title              presentation title (File > Info > Properties) missing or a placeholder
    FAIL language           no proofing language on any text; WARN when it is not the one given by --lang
    FAIL slide-title        slides without a title placeholder, or with an empty one
    FAIL alt-text           pictures, charts, SmartArt, video, objects, groups and text-free shapes
                            without alt text (or "decorative"), or alt text that is a file name or a
                            placeholder ("Picture 3")
    FAIL table-header       tables without Header Row; empty header cells
    FAIL typed-list         paragraphs that start with a typed bullet
    FAIL link-text          links with vague text ("click here"); linked objects with no text or alt text
    FAIL contrast           text below 4.5:1 (3:1 from 18 pt, or 14 pt bold), with colours and sizes
                            followed through layout, master and theme
    WARN contrast-unknown   text over a picture, gradient, partly covered or see-through background, or
                            in a table styled by PowerPoint: look at the slide
    WARN slide-title-same   several slides with the same title
    WARN reading-order      the title is not read first, or an object is read before one above it
    WARN alt-text-review    alt text that PowerPoint generated automatically; long alt text
    WARN connectors         lines and arrows without alt text: describe the diagram, or mark decorative
    WARN picture-slide      slides that are mostly one picture and little text (text inside a picture?)
    WARN empty-placeholder  empty placeholders left on a slide (screen readers announce them)
    WARN table-merged       merged cells
    WARN typed-numbers      two or more typed numbers in a row instead of a numbered list
    WARN link-url           links whose text is a long web address
    WARN color-only         text that points at a colour ("shown in red")
    WARN small-text         text smaller than --min-size points (default 12)
    WARN media              video or audio: check captions or a transcript
    WARN timing             slides that advance by themselves
    WARN format             comments left in the file
    INFO                    counts of slides, pictures, tables, links, equations, notes, hidden slides

What it cannot check: whether alt text describes the picture, text inside pictures, whether an
animation makes sense, or whether the reading order is the intended one. It is not PowerPoint's own
Check Accessibility and not an Ally score.

Exit codes: 0 no FAIL (and no WARN with --strict), 1 issues found, 2 usage or input error.
"""
import argparse
import colorsys
import json
import posixpath
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "rel": "http://schemas.openxmlformats.org/package/2006/relationships",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "dc": "http://purl.org/dc/elements/1.1/",
    "adec": "http://schemas.microsoft.com/office/drawing/2017/decorative",
}
VAGUE = {"here", "click here", "click", "link", "this link", "read more", "more", "learn more", "this",
         "click this link", "go", "details", "download"}
FILENAME = re.compile(r"^[^/\\]+\.(png|jpe?g|gif|bmp|svg|emf|wmf|tiff?|pdf|docx?|pptx?|xlsx?|mp4|mov|wav|mp3)$", re.I)
GENERIC_ALT = re.compile(r"^(image|picture|photo|graphic|figure|chart|diagram|logo|icon|screenshot|shape|table|"
                         r"group|text ?box|rectangle|untitled|placeholder|alt text)(\s*\d+)?\.?$", re.I)
AUTO_ALT = re.compile(r"description automatically generated|ai-generated content may be incorrect", re.I)
BULLET = re.compile(r"^\s*[•●○◦▪■·▸►➢✓✔]\s*\S|^\s*[-*–—]\s+\S")
NUMBERED = re.compile(r"^\s*\(?(\d{1,2}|[a-hA-H])[.)]\s+\S")
COLOR_WORDS = re.compile(r"\b(?:in|marked|shown|highlighted|coloured|colored|written|printed)\s+(?:in\s+)?"
                         r"(red|green|blue|orange|yellow|purple|pink|grey|gray)\b", re.I)
TITLE_PLACEHOLDER = re.compile(r"^(powerpoint presentation|presentation\d*|untitled|slide \d+|"
                               r"microsoft powerpoint\b.*|.*\.(pptx?|pdf))$", re.I)
SMALL_PH = ("dt", "ftr", "sldNum", "hdr")


def q(tag):
    p, t = tag.split(":")
    return "{%s}%s" % (NS[p], t)


# ---------------------------------------------------------------- package

class Package:
    """Parts and relationships of a .pptx."""

    def __init__(self, path):
        try:
            self.zip = zipfile.ZipFile(path)
            self.names = set(self.zip.namelist())
            self.zip.getinfo("ppt/presentation.xml")
        except (zipfile.BadZipFile, KeyError):
            raise ValueError("%s: not a readable .pptx (an old .ppt, or protected by a password? "
                             "Save it as an unrestricted .pptx)" % path)
        self._xml = {}

    def xml(self, name):
        if name not in self._xml:
            self._xml[name] = ET.fromstring(self.zip.read(name)) if name in self.names else None
        return self._xml[name]

    def rels(self, name):
        """{id: (type, target, external)} for a part."""
        folder, base = posixpath.split(name)
        root = self.xml("%s/_rels/%s.rels" % (folder, base))
        out = {}
        for r in (root if root is not None else []):
            ext = r.get("TargetMode") == "External"
            target = r.get("Target", "")
            if not ext:
                target = target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(folder, target))
            out[r.get("Id")] = (r.get("Type", "").rsplit("/", 1)[-1], target, ext)
        return out

    def related(self, name, kind):
        return next((t for k, t, _ in self.rels(name).values() if k == kind), None)

    def slides(self):
        """Slide part names in presentation order."""
        rels = self.rels("ppt/presentation.xml")
        ids = self.xml("ppt/presentation.xml").findall("p:sldIdLst/p:sldId", NS)
        return [rels[s.get(q("r:id"))][1] for s in ids if s.get(q("r:id")) in rels]


# ---------------------------------------------------------------- colour

def lum(h):
    def lin(c):
        c /= 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(int(h[i:i + 2], 16)) for i in (0, 2, 4))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


PRESET = {"white": "FFFFFF", "black": "000000", "red": "FF0000", "green": "008000", "blue": "0000FF",
          "yellow": "FFFF00", "gray": "808080", "grey": "808080", "orange": "FFA500", "purple": "800080"}


class Context:
    """Theme, colour map and inheritance chain of one slide."""

    def __init__(self, pkg, slide):
        self.pkg = pkg
        self.slide = pkg.xml(slide)
        lay = pkg.related(slide, "slideLayout")
        self.layout = pkg.xml(lay) if lay else None
        mas = pkg.related(lay, "slideMaster") if lay else None
        self.master = pkg.xml(mas) if mas else None
        the = pkg.related(mas, "theme") if mas else None
        theme = pkg.xml(the) if the else None
        self.scheme = {}
        clrs = theme.find("a:themeElements/a:clrScheme", NS) if theme is not None else None
        for c in (clrs if clrs is not None else []):
            v = c[0] if len(c) else None
            if v is not None:
                self.scheme[c.tag.split("}")[1]] = (v.get("lastClr") or v.get("val") or "").upper()
        self.map = {"bg1": "lt1", "tx1": "dk1", "bg2": "lt2", "tx2": "dk2"}
        cm = self.master.find("p:clrMap", NS) if self.master is not None else None
        if cm is not None:
            self.map.update(cm.attrib)
        for part in (self.layout, self.slide):
            o = part.find("p:clrMapOvr/a:overrideClrMapping", NS) if part is not None else None
            if o is not None:
                self.map.update(o.attrib)

    def color(self, holder, ph=None):
        """Hex of the colour inside an element such as a:solidFill; None if it cannot be told."""
        el = next((c for c in holder if c.tag.startswith("{%s}" % NS["a"]) and c.tag.endswith("Clr")), None)
        if el is None:
            return None
        kind, val = el.tag.split("}")[1], el.get("val", "")
        if kind == "srgbClr":
            h = val.upper()
        elif kind == "sysClr":
            h = (el.get("lastClr") or "").upper()
        elif kind == "prstClr":
            h = PRESET.get(val)
        elif kind == "schemeClr":
            h = ph if val == "phClr" else self.scheme.get(self.map.get(val, val))
        else:
            h = None
        if not h or not re.fullmatch(r"[0-9A-F]{6}", h):
            return None
        for t in el:
            name, v = t.tag.split("}")[1], t.get("val", "")
            try:
                v = float(v.rstrip("%")) / (100.0 if v.endswith("%") else 100000.0)
            except ValueError:
                return None
            rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
            if name == "alpha":
                if v < 0.99:
                    return None
                continue
            if name in ("lumMod", "lumOff", "satMod"):
                hh, l, s = colorsys.rgb_to_hls(*rgb)
                l = l * v if name == "lumMod" else l + v if name == "lumOff" else l
                s = s * v if name == "satMod" else s
                rgb = colorsys.hls_to_rgb(hh, min(1, max(0, l)), min(1, max(0, s)))
            elif name in ("tint", "shade"):
                lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
                lin = [c * v + (1 - v if name == "tint" else 0) for c in lin]
                rgb = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in lin]
            else:
                return None
            h = "".join("%02X" % round(min(1, max(0, c)) * 255) for c in rgb)
        return h

    def placeholder(self, part, ph):
        """The layout's or master's placeholder that a slide placeholder inherits from."""
        if part is None:
            return None
        typ, idx = ph.get("type", "obj"), ph.get("idx")
        group = {"ctrTitle": "title", "subTitle": "body", "obj": "body"}
        best = None
        for sp in part.iter(q("p:sp")):
            o = sp.find("p:nvSpPr/p:nvPr/p:ph", NS)
            if o is None:
                continue
            if part is self.layout and idx is not None and o.get("idx") == idx:
                return sp
            ot = o.get("type", "obj")
            if best is None and group.get(ot, ot) == group.get(typ, typ) and (part is self.master or idx is None):
                best = sp
        return best

    def background(self):
        for part in (self.slide, self.layout, self.master):
            bg = part.find("p:cSld/p:bg", NS) if part is not None else None
            if bg is None:
                continue
            f = bg.find("p:bgPr/a:solidFill", NS)
            if f is not None:
                return self.color(f)
            ref = bg.find("p:bgRef", NS)
            return self.color(ref) if ref is not None and ref.get("idx") == "1001" else None
        return "FFFFFF"


# ---------------------------------------------------------------- objects on a slide

class Obj:
    """One object of a slide, layout or master, flattened out of its groups."""

    def __init__(self, el, kind, box, groups):
        self.el, self.kind, self.box, self.groups = el, kind, box, groups
        nv = next((c for c in el if c.tag.split("}")[1].startswith("nv")), None)
        self.c = nv.find("p:cNvPr", NS) if nv is not None else None
        self.nvpr = nv.find("p:nvPr", NS) if nv is not None else None
        self.ph = self.nvpr.find("p:ph", NS) if self.nvpr is not None else None
        self.id = self.c.get("id") if self.c is not None else None
        self.name = self.c.get("name", "") if self.c is not None else ""
        self.alt = (self.c.get("descr") or "").strip() if self.c is not None else ""
        d = self.c.find(".//adec:decorative", NS) if self.c is not None else None
        self.decorative = d is not None and d.get("val", "1") in ("1", "true")
        self.text = body_text(el) if kind == "sp" else ""

    @property
    def is_title(self):
        return self.ph is not None and self.ph.get("type") in ("title", "ctrTitle")

    @property
    def label(self):
        return "%s (id %s)" % (self.name or self.kind, self.id)


def para_text(p):
    out = []
    for n in p.iter():
        if n.tag in (q("a:t"), q("m:t")):
            out.append(n.text or "")
        elif n.tag == q("a:br"):
            out.append(" ")
    return "".join(out)


def body_text(el):
    body = el.find("p:txBody", NS)
    return "\n".join(para_text(p) for p in body.findall("a:p", NS)).strip() if body is not None else ""


def xfrm_of(el):
    x = el.find("p:xfrm", NS)
    if x is None:
        x = el.find("p:spPr/a:xfrm", NS)
    if x is None:
        x = el.find("p:grpSpPr/a:xfrm", NS)
    if x is None or x.find("a:off", NS) is None or x.find("a:ext", NS) is None:
        return None, None
    o, e = x.find("a:off", NS), x.find("a:ext", NS)
    return (int(float(o.get("x"))), int(float(o.get("y"))), int(float(e.get("cx"))), int(float(e.get("cy")))), x


def objects(tree, ctx=None, move=None, groups=()):
    """Objects in drawing order, which is also the reading order. Groups come before their members.

    Of an mc:AlternateContent only the Choice (what current PowerPoint shows) is taken.
    """
    move = move or (lambda b: b)
    for el in tree:
        tag = el.tag
        if tag == q("mc:AlternateContent"):
            ch = el.find("mc:Choice", NS)
            if ch is not None:
                yield from objects(ch, ctx, move, groups)
            continue
        kind = {q("p:sp"): "sp", q("p:pic"): "pic", q("p:graphicFrame"): "frame", q("p:cxnSp"): "line",
                q("p:grpSp"): "group", q("p:contentPart"): "ink"}.get(tag)
        if kind is None:
            continue
        box, x = xfrm_of(el)
        if box is None and ctx is not None and kind in ("sp", "pic"):
            ph = el.find("*/p:nvPr/p:ph", NS)
            for part in (ctx.layout, ctx.master):
                src = ctx.placeholder(part, ph) if ph is not None and box is None else None
                box = xfrm_of(src)[0] if src is not None else box
        ob = Obj(el, kind, move(box) if box else None, groups)
        yield ob
        if kind == "group":
            inner = move
            co, ce = (x.find("a:chOff", NS), x.find("a:chExt", NS)) if x is not None else (None, None)
            if box and co is not None and ce is not None:
                ox, oy = float(co.get("x")), float(co.get("y"))
                sx = box[2] / float(ce.get("cx")) if float(ce.get("cx")) else 1
                sy = box[3] / float(ce.get("cy")) if float(ce.get("cy")) else 1

                def inner(b, ox=ox, oy=oy, sx=sx, sy=sy, box=box):
                    return move((box[0] + (b[0] - ox) * sx, box[1] + (b[1] - oy) * sy, b[2] * sx, b[3] * sy))
            yield from objects(el, ctx, inner, groups + (ob,))


def frame_kind(ob):
    gd = ob.el.find("a:graphic/a:graphicData", NS)
    uri = gd.get("uri", "") if gd is not None else ""
    return ("table" if uri.endswith("/table") else "chart" if "chart" in uri else "SmartArt" if "diagram" in uri
            else "object")


def is_media(ob):
    return ob.nvpr is not None and any(ob.nvpr.find("a:" + t, NS) is not None
                                       for t in ("videoFile", "audioFile", "quickTimeFile", "wavAudioFile", "audioCd"))


def area(b):
    return max(0, b[2]) * max(0, b[3])


def overlap(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0


def fill_of(ctx, ob):
    """('none', None), ('solid', hex) or ('unknown', None) for an object's own fill."""
    if ob.kind == "pic" or ob.kind == "ink":
        return "unknown", None
    if ob.kind != "sp":
        return ("unknown", None) if ob.kind == "frame" else ("none", None)
    sources = [ob.el]
    if ob.ph is not None:
        sources += [s for s in (ctx.placeholder(ctx.layout, ob.ph), ctx.placeholder(ctx.master, ob.ph)) if s is not None]
    for s in sources:
        pr = s.find("p:spPr", NS)
        for c in (pr if pr is not None else []):
            t = c.tag.split("}")[1]
            if t == "noFill":
                return "none", None
            if t == "solidFill":
                h = ctx.color(c)
                return ("solid", h) if h else ("unknown", None)
            if t == "grpFill" or t.endswith("Fill"):
                return "unknown", None
        ref = s.find("p:style/a:fillRef", NS)
        if ref is not None and ref.get("idx") not in (None, "0", "1000"):
            h = ctx.color(ref) if ref.get("idx") == "1" else None
            return ("solid", h) if h else ("unknown", None)
    return "none", None


class TextStyle:
    """Follows a run's properties through shape, layout, master and presentation defaults."""

    def __init__(self, ctx, ob, defaults):
        self.ctx, self.ob = ctx, ob
        self.lists = [ob.el.find("p:txBody/a:lstStyle", NS)]
        self.font_ref = ob.el.find("p:style/a:fontRef", NS)
        self.bodies = [ob.el.find("p:txBody/a:bodyPr", NS)]
        if ob.ph is not None:
            for part in (ctx.layout, ctx.master):
                s = ctx.placeholder(part, ob.ph)
                if s is not None:
                    self.lists.append(s.find("p:txBody/a:lstStyle", NS))
                    self.bodies.append(s.find("p:txBody/a:bodyPr", NS))
            t = ob.ph.get("type", "obj")
            which = "titleStyle" if t in ("title", "ctrTitle") else "otherStyle" if t in SMALL_PH else "bodyStyle"
            self.tail = ctx.master.find("p:txStyles/p:" + which, NS) if ctx.master is not None else None
        else:
            self.tail = defaults
        af = self.bodies[0].find("a:normAutofit", NS) if self.bodies[0] is not None else None
        scale = af.get("fontScale", "100000") if af is not None else "100000"
        self.scale = float(scale.rstrip("%")) / (100.0 if scale.endswith("%") else 100000.0)

    def level(self, para):
        ppr = para.find("a:pPr", NS)
        return int(ppr.get("lvl", "0")) if ppr is not None else 0

    def chain(self, para, run_pr):
        """Property holders from the run outwards; 'ref' marks where the shape style's colour applies."""
        n = self.level(para) + 1
        yield run_pr
        for ls in self.lists:
            yield ls.find("a:lvl%dpPr/a:defRPr" % n, NS) if ls is not None else None
        yield "ref"
        yield self.tail.find("a:lvl%dpPr/a:defRPr" % n, NS) if self.tail is not None else None

    def attr(self, para, run_pr, name):
        for h in self.chain(para, run_pr):
            if h is not None and h != "ref" and h.get(name) is not None:
                return h.get(name)
        return None

    def size(self, para, run_pr):
        return float(self.attr(para, run_pr, "sz") or 1800) / 100.0 * self.scale

    def bold(self, para, run_pr):
        return self.attr(para, run_pr, "b") in ("1", "true")

    def color(self, para, run_pr):
        for h in self.chain(para, run_pr):
            if h == "ref":
                if self.font_ref is not None and len(self.font_ref):
                    return self.ctx.color(self.font_ref)
                continue
            if h is None:
                continue
            for c in h:
                t = c.tag.split("}")[1]
                if t == "solidFill":
                    return self.ctx.color(c)
                if t in ("gradFill", "blipFill", "pattFill", "noFill"):
                    return None
        return self.ctx.scheme.get(self.ctx.map.get("tx1", "dk1"))


def backdrop(ctx, ob, stack):
    """Colour behind an object's text; None if it cannot be told from the file."""
    kind, h = fill_of(ctx, ob)
    if kind != "none":
        return h
    if ob.box is None or area(ob.box) == 0:
        return None
    for o in reversed(stack):
        if o.kind in ("group", "line") or o.box is None:
            continue
        k, h = fill_of(ctx, o)
        if k == "none":
            continue
        share = overlap(ob.box, o.box) / area(ob.box)
        if share < 0.02:
            continue
        return h if k == "solid" and share > 0.95 else None
    return ctx.background()


def runs(body):
    """(paragraph, run properties, text) for every visible run."""
    for p in body.findall("a:p", NS):
        for r in p:
            if r.tag in (q("a:r"), q("a:fld")):
                t = r.find("a:t", NS)
                if t is not None and (t.text or "").strip():
                    yield p, r.find("a:rPr", NS), t.text


def load(pkg, part):
    """(context, objects of the slide in reading order) for one slide part."""
    ctx = Context(pkg, part)
    return ctx, list(objects(ctx.slide.find("p:cSld/p:spTree", NS), ctx))


def out_of_order(obs):
    """Pairs (read first, read later) where the first lies wholly below the second in the same column."""
    seen = [o for o in obs if not o.groups and o.box and not o.decorative and o.kind != "line"
            and not (o.ph is not None and o.ph.get("type") in SMALL_PH) and (o.kind != "sp" or o.text)]
    bad = []
    for i, a in enumerate(seen):
        for b in seen[i + 1:]:
            across = min(a.box[0] + a.box[2], b.box[0] + b.box[2]) - max(a.box[0], b.box[0])
            if (a.box[1] >= b.box[1] + b.box[3] * 0.9 and across > 0.5 * min(a.box[2], b.box[2])
                    and b.box[1] >= 0):
                bad.append((a, b))
    return bad


# ---------------------------------------------------------------- the checker

def check(path, opts):
    items = []

    def add(level, rule, message, details=()):
        details = list(details)
        items.append({"level": level, "rule": rule, "message": message, "details": details})

    pkg = Package(path)
    core = pkg.xml("docProps/core.xml")
    t = core.find("dc:title", NS) if core is not None else None
    title = (t.text or "").strip() if t is not None else ""
    if not title:
        add("FAIL", "title", "no presentation title: set File > Info > Properties > Title")
    elif TITLE_PLACEHOLDER.match(title):
        add("FAIL", "title", "presentation title is a placeholder or file name: %r" % title)
    else:
        add("PASS", "title", "presentation title: %r" % title)

    pres = pkg.xml("ppt/presentation.xml")
    defaults = pres.find("p:defaultTextStyle", NS)
    size = pres.find("p:sldSz", NS)
    slide_area = float(size.get("cx")) * float(size.get("cy")) if size is not None else 9144000.0 * 6858000
    F = {k: [] for k in (
        "no_title", "alt", "alt_review", "connectors", "tbl_head", "tbl_empty", "tbl_merged", "bullets", "numbers",
        "vague", "link_obj", "link_url", "contrast", "unknown", "order", "empty_ph", "picture", "color_words",
        "small", "media", "timing")}
    titles, langs = {}, {}
    stats = {"slides": 0, "hidden": 0, "with_notes": 0, "pictures": 0, "tables": 0, "links": 0, "equations": 0}
    comments = any(re.match(r"ppt/comments/", n) for n in pkg.names)

    for num, part in enumerate(pkg.slides(), 1):
        s = "s%d" % num
        ctx, obs = load(pkg, part)
        stats["slides"] += 1
        stats["hidden"] += ctx.slide.get("show") in ("0", "false")
        stats["with_notes"] += pkg.related(part, "notesSlide") is not None
        stats["equations"] += sum(1 for _ in ctx.slide.iter(q("m:oMath")))
        rels = pkg.rels(part)

        # ---- title
        tit = next((o for o in obs if o.is_title and o.text), None)
        if tit is None:
            has = any(o.is_title for o in obs)
            F["no_title"].append("%s: %s" % (s, "the title placeholder is empty" if has else "no title placeholder"))
        else:
            titles.setdefault(" ".join(tit.text.split()).lower(), []).append((s, " ".join(tit.text.split())))

        # ---- reading order
        reads = [o for o in obs if not o.decorative and (o.text or o.kind in ("pic", "frame"))]
        if tit is not None and reads and reads[0] is not tit:
            F["order"].append("%s: %s is read before the title" % (s, reads[0].label))
        for a, b in out_of_order(obs)[:3]:
            if a is not tit and b is not tit:
                F["order"].append("%s: %s is read before %s, which is above it" % (s, a.label, b.label))

        # ---- what lies behind the slide's own objects
        stack = []
        if ctx.slide.get("showMasterSp") not in ("0", "false"):
            for src in (ctx.master if ctx.layout is None or ctx.layout.get("showMasterSp") not in ("0", "false") else None,
                        ctx.layout):
                if src is not None:
                    stack += [o for o in objects(src.find("p:cSld/p:spTree", NS)) if o.ph is None]

        big, words = 0, 0
        for ob in obs:
            where = "%s: %s" % (s, ob.label)
            covered = any(g.alt or g.decorative for g in ob.groups)
            what = frame_kind(ob) if ob.kind == "frame" else ob.kind
            words += len(ob.text.split()) if not ob.box or ob.box[1] + ob.box[3] > 0 else 0
            if ob.kind == "pic":
                stats["pictures"] += 1
                if ob.box:
                    big = max(big, area(ob.box))

            # ---- empty placeholders
            if ob.ph is not None and ob.kind == "sp" and not ob.text and not ob.is_title \
                    and ob.ph.get("type") not in SMALL_PH:
                F["empty_ph"].append(where)
                stack.append(ob)
                continue

            # ---- alt text
            wants = (ob.kind in ("pic", "ink") or (ob.kind == "frame" and what != "table")
                     or (ob.kind == "sp" and not ob.text and ob.ph is None))
            if ob.kind == "group":
                members = [o for o in obs if ob in o.groups and o.kind != "group"]
                wants = bool(members) and not any(m.text or m.alt or m.decorative for m in members)
            elif wants and ob.groups and not ob.alt and not ob.decorative:
                # a group with neither text nor any alt text is reported once, as the group
                g = ob.groups[0]
                members = [o for o in obs if g in o.groups and o.kind != "group"]
                if not any(m.text or m.alt or m.decorative for m in members):
                    wants = False
            if wants and not covered and not ob.decorative:
                if not ob.alt:
                    F["alt"].append("%s: no alt text" % where)
                elif FILENAME.match(ob.alt) or GENERIC_ALT.match(ob.alt):
                    F["alt"].append("%s: placeholder alt text %r" % (where, ob.alt[:60]))
            if ob.alt and AUTO_ALT.search(ob.alt):
                F["alt_review"].append("%s: generated automatically: %r" % (where, ob.alt[:70]))
            elif len(ob.alt) > 250:
                F["alt_review"].append("%s: %d characters; put the detail on the slide or in the notes" % (where, len(ob.alt)))
            if ob.kind == "line" and not ob.alt and not ob.decorative and not covered:
                F["connectors"].append(where)
            if is_media(ob):
                F["media"].append(where)

            # ---- linked objects
            hl = ob.c.find("a:hlinkClick", NS) if ob.c is not None else None
            if hl is not None and hl.get("action") != "ppaction://media":
                stats["links"] += 1
                if not (ob.text or ob.alt):
                    F["link_obj"].append(where)

            # ---- tables
            bodies = []
            if what == "table":
                stats["tables"] += 1
                tbl = ob.el.find("a:graphic/a:graphicData/a:tbl", NS)
                pr = tbl.find("a:tblPr", NS)
                rows = tbl.findall("a:tr", NS)
                if pr is None or pr.get("firstRow") not in ("1", "true"):
                    F["tbl_head"].append(where)
                elif rows and any(not "".join(para_text(p) for p in c.iter(q("a:p"))).strip()
                                  for c in rows[0].findall("a:tc", NS) if c.get("hMerge") is None):
                    F["tbl_empty"].append(where)
                cells = [c for r in rows for c in r.findall("a:tc", NS)]
                if any(c.get("gridSpan") or c.get("rowSpan") for c in cells):
                    F["tbl_merged"].append(where)
                bodies = [(c.find("a:txBody", NS), c.find("a:tcPr", NS)) for c in cells]
            elif ob.kind == "sp" and ob.text:
                bodies = [(ob.el.find("p:txBody", NS), None)]

            # ---- text
            style = TextStyle(ctx, ob, defaults) if ob.kind == "sp" else None
            behind = backdrop(ctx, ob, stack) if ob.kind == "sp" and ob.text else None
            seen_small = seen_unknown = False
            for body, tc in bodies:
                if body is None:
                    continue
                numbers = 0
                for p in body.findall("a:p", NS):
                    txt = para_text(p)
                    if BULLET.match(txt):
                        F["bullets"].append("%s: %r" % (where, txt[:50]))
                    numbers = numbers + 1 if NUMBERED.match(txt) else 0
                    if numbers == 2:
                        F["numbers"].append("%s: %r" % (where, txt[:50]))
                    m = COLOR_WORDS.search(txt)
                    if m:
                        F["color_words"].append("%s: %r" % (where, m.group(0)))
                    # links: neighbouring runs with the same target are one link
                    last, text = None, ""
                    for r in list(p) + [None]:
                        h = r.find("a:rPr/a:hlinkClick", NS) if r is not None else None
                        key = (h.get(q("r:id")) or h.get("action")) if h is not None else None
                        if key != last and last is not None:
                            stats["links"] += 1
                            clean = " ".join(text.split()).strip(" .:>»→").lower()
                            if clean in VAGUE or not clean:
                                F["vague"].append("%s: %r -> %s" % (where, text.strip(), rels.get(last, ("", last))[1]))
                            elif re.match(r"(https?://|www\.)", clean) and len(clean) > 40:
                                F["link_url"].append("%s: %r" % (where, text.strip()[:70]))
                            text = ""
                        if key is not None:
                            text += (r.findtext("a:t", "", NS) or "")
                        last = key
                for p, rp, txt in runs(body):
                    lang = rp.get("lang") if rp is not None else None
                    if not lang and style is not None:
                        lang = style.attr(p, rp, "lang")
                    langs[lang] = langs.get(lang, 0) + 1
                    if style is not None:
                        pt, bold, fg, bg = style.size(p, rp), style.bold(p, rp), style.color(p, rp), behind
                    else:
                        # table cells: only what the cell itself says; the table style is not followed
                        sz = rp.get("sz") if rp is not None else None
                        pt, bold = float(sz) / 100 if sz else 18.0, rp is not None and rp.get("b") == "1"
                        f = rp.find("a:solidFill", NS) if rp is not None else None
                        b = tc.find("a:solidFill", NS) if tc is not None else None
                        fg = ctx.color(f) if f is not None else None
                        bg = ctx.color(b) if b is not None else None
                    if rp is not None and rp.find("a:hlinkClick", NS) is not None:
                        fg = ctx.scheme.get(ctx.map.get("hlink", "hlink"))
                    if pt < opts.min_size - 0.05 and not seen_small and not (
                            ob.ph is not None and ob.ph.get("type") in SMALL_PH):
                        seen_small = True
                        F["small"].append("%s: %.3g pt: %r" % (where, pt, txt.strip()[:40]))
                    if ob.box and ob.box[1] + ob.box[3] <= 0:
                        continue          # a hidden title above the slide: read aloud, never seen
                    if fg is None or bg is None:
                        if not seen_unknown:
                            seen_unknown = True
                            F["unknown"].append("%s: %r" % (where, txt.strip()[:40]))
                        continue
                    need = 3.0 if pt >= 18 or (pt >= 14 and bold) else 4.5
                    c = contrast(fg, bg)
                    if c < need:
                        d = "%s: #%s on #%s = %.2f:1 (needs %.1f): %r" % (where, fg, bg, c, need, txt.strip()[:30])
                        if not any(x.split(": %r" % txt.strip()[:30])[0] == d.split(": %r" % txt.strip()[:30])[0]
                                   for x in F["contrast"]):
                            F["contrast"].append(d)
            stack.append(ob)

        if big > 0.6 * slide_area and words < 25:
            F["picture"].append("%s: a picture covers %d%% of the slide, with %d words of real text"
                                % (s, min(100, round(100 * big / slide_area)), words))
        for tr in ctx.slide.iter(q("p:transition")):
            if tr.get("advTm") is not None:
                F["timing"].append("%s: advances after %.3g s" % (s, float(tr.get("advTm")) / 1000))
                break

    # ---- verdicts
    n = stats["slides"]

    def verdict(found, level, rule, ok, bad):
        if found:
            add(level, rule, bad % len(found), found[:40] + (["... and %d more" % (len(found) - 40)] if len(found) > 40 else []))
        elif ok:
            add("PASS", rule, ok)

    known = {k: v for k, v in langs.items() if k}
    if langs and not known:
        add("FAIL", "language", "no text has a proofing language (Review > Language > Set Proofing Language)")
    elif known:
        other = {k: v for k, v in known.items() if opts.lang and not k.lower().startswith(opts.lang.lower())}
        if other:
            add("WARN", "language", "text not marked as %s: %s (correct if it is in that language)"
                % (opts.lang, ", ".join("%s in %d runs" % kv for kv in sorted(other.items()))))
        else:
            add("PASS", "language", "text language: %s" % ", ".join(sorted(known)))
    verdict(F["no_title"], "FAIL", "slide-title", "all %d slides have a title" % n, "%d slides without a title")
    same = ["%s: %r" % (", ".join(s for s, _ in v), v[0][1][:60]) for v in titles.values() if len(v) > 1]
    verdict(same, "WARN", "slide-title-same", None, "%d titles used on more than one slide; add \"(1 of 2)\" or what differs")
    verdict(F["alt"], "FAIL", "alt-text", "every picture and object has alt text or is decorative",
            "%d pictures or objects without real alt text")
    verdict(F["alt_review"], "WARN", "alt-text-review", None, "%d alt texts to review")
    verdict(F["connectors"], "WARN", "connectors", None,
            "%d lines or arrows without alt text: group the diagram and describe it, or mark them decorative")
    verdict(F["tbl_head"], "FAIL", "table-header", "%d tables: Header Row is on" % stats["tables"] if stats["tables"] else None,
            "%d tables without Header Row (Table Design > Header Row)")
    verdict(F["tbl_empty"], "FAIL", "table-header", None, "%d tables with an empty header cell")
    verdict(F["tbl_merged"], "WARN", "table-merged", None, "%d tables with merged cells")
    verdict(F["bullets"], "FAIL", "typed-list", "no typed bullets", "%d paragraphs with a typed bullet; use Home > Bullets")
    verdict(F["numbers"], "WARN", "typed-numbers", None, "%d lists with typed numbers; use Home > Numbering")
    verdict(F["vague"], "FAIL", "link-text", "%d links: text is meaningful" % stats["links"] if stats["links"] and not F["link_obj"] else None,
            "%d links with vague text; name the destination")
    verdict(F["link_obj"], "FAIL", "link-text", None, "%d linked objects with no text or alt text")
    verdict(F["link_url"], "WARN", "link-url", None, "%d links whose text is a long web address")
    verdict(F["contrast"], "FAIL", "contrast", "text contrast: all colours that could be read pass",
            "%d kinds of text below the contrast threshold")
    verdict(F["unknown"], "WARN", "contrast-unknown", None,
            "%d text objects whose colours cannot be read from the file; look at the slides")
    verdict(F["order"], "WARN", "reading-order", "titles are read first and nothing is read before what is above it",
            "%d reading-order findings (Review > Check Accessibility > Reading Order Pane)")
    verdict(F["picture"], "WARN", "picture-slide", None, "%d slides that are mostly a picture: is there text inside it?")
    verdict(F["empty_ph"], "WARN", "empty-placeholder", None, "%d empty placeholders; delete them")
    verdict(F["color_words"], "WARN", "color-only", None, "%d places where the text points at a colour")
    verdict(F["small"], "WARN", "small-text", None, "%d text objects smaller than " + "%g pt" % opts.min_size)
    verdict(F["media"], "WARN", "media", None, "%d videos or sounds: check captions or a transcript")
    verdict(F["timing"], "WARN", "timing", None, "%d slides advance by themselves; let the reader set the pace")
    if comments:
        add("WARN", "format", "comments left in the file (Review > Delete)")
    if stats["equations"]:
        add("INFO", "equations", "%d equations: check how they read in PowerPoint and in the exported PDF" % stats["equations"])
    return items, stats


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("files", nargs="+", help=".pptx files")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--strict", action="store_true", help="WARN counts as an issue for the exit code")
    ap.add_argument("--lang", help="expected language prefix, e.g. en or en-US")
    ap.add_argument("--min-size", type=float, default=12.0, help="smallest text size in points (default 12)")
    opts = ap.parse_args(argv)
    results, worst = [], 0
    for f in opts.files:
        if not Path(f).is_file():
            print("error: no such file: %s" % f, file=sys.stderr)
            return 2
        if Path(f).suffix.lower() == ".ppt":
            print("error: %s is an old .ppt; open it in PowerPoint and save as .pptx first" % f, file=sys.stderr)
            return 2
        try:
            items, stats = check(f, opts)
        except (ValueError, ET.ParseError) as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
        n = {k: sum(1 for i in items if i["level"] == k) for k in ("PASS", "WARN", "FAIL")}
        worst = max(worst, 1 if n["FAIL"] or (opts.strict and n["WARN"]) else 0)
        results.append({"file": f, "summary": n, "stats": stats, "results": items})
    if opts.json:
        print(json.dumps({"results": results}, indent=2))
        return worst
    order = {"FAIL": 0, "WARN": 1, "INFO": 2, "PASS": 3}
    for r in results:
        print("== %s" % r["file"])
        for i in sorted(r["results"], key=lambda i: order[i["level"]]):
            print("  %-4s %-17s %s" % (i["level"], i["rule"], i["message"]))
            for d in i["details"]:
                print("         - %s" % d)
        print("  INFO counts: %s" % ", ".join("%s %d" % kv for kv in r["stats"].items()))
        print("  -> %d pass, %d warn, %d fail" % (r["summary"]["PASS"], r["summary"]["WARN"], r["summary"]["FAIL"]))
    return worst


if __name__ == "__main__":
    sys.exit(main())
