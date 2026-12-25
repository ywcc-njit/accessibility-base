#!/usr/bin/env python3
"""Fix the mechanical accessibility problems of a PowerPoint presentation (.pptx), from a plan.

Usage:
    python fix_pptx.py FILE.pptx --export-plan PLAN.json        1. write what can be fixed
    (fill in the plan)                                          2. the agent and the instructor
    python fix_pptx.py FILE.pptx --plan PLAN.json               3. dry run: list the changes
    python fix_pptx.py FILE.pptx --plan PLAN.json --go [--out NEW.pptx] [--force]     4. write a new file

It never changes FILE.pptx. The new file is "FILE (accessible).pptx" unless --out says otherwise.
Standard library only.

The plan. Every "new", "set", "from" and similar key starts as null, which means "leave it alone".
    document_title.new          the presentation title in the file's properties
    language.set_missing_to     e.g. "en-US": marks text that has no language; never changes one that is set
    recolor_text                {"F5B700": "936D00"}: changes this text colour wherever it is written as
                                a hex value (slides, layouts, masters). Theme colours: change them in PowerPoint
    slides[].title.from         id of the text box that already works as the title: it becomes the real
                                title, keeping its place and look
    slides[].title.offslide     title text for a slide with no visible title: added above the slide, where
                                screen readers and the outline find it and viewers do not
    slides[].objects[].new_alt  alt text; or "decorative": true
    slides[].tables[].header_row  true switches Header Row on (the table style may then change its look)
    slides[].order.new          object ids in reading order. The order is also the stacking order, so a
                                change that would swap two overlapping objects is refused

What it does not do: wording, link text, typed lists, small text, theme colours, layouts, splitting
merged cells, text inside pictures. Those are edits in PowerPoint (playbooks/powerpoint.md).

After --go, run check_pptx.py on the new file and compare the slides by eye.

Exit codes: 0 done (or a clean dry run), 1 something in the plan was refused (nothing is written),
2 usage or input error.
"""
import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path
from xml.dom import minidom
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_pptx as C  # noqa: E402

A, P, DC = C.NS["a"], C.NS["p"], C.NS["dc"]
DECO_URI = "{C183D7F6-B498-43B3-948B-1728B52AA6E4}"
KINDS = {"sp": "shape", "pic": "picture", "line": "line", "group": "group", "ink": "ink"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def kind_name(o):
    return C.frame_kind(o) if o.kind == "frame" else KINDS[o.kind]


# ---------------------------------------------------------------- the plan

def suggest_order(obs):
    """Current order with the title first; None if it already is."""
    top = [o for o in obs if not o.groups]
    t = next((o for o in top if o.is_title and o.text), None)
    if t is None or top[0] is t:
        return None
    return [t.id] + [o.id for o in top if o is not t]


def make_plan(path):
    pkg = C.Package(path)
    core = pkg.xml("docProps/core.xml")
    t = core.find("dc:title", C.NS) if core is not None else None
    plan = {"file": Path(path).name, "sha256": sha(path),
            "document_title": {"current": (t.text or "") if t is not None else "", "new": None},
            "language": {"runs_without": 0, "set_missing_to": None}, "recolor_text": {}, "slides": []}
    for num, part in enumerate(pkg.slides(), 1):
        ctx, obs = C.load(pkg, part)
        for r in ctx.slide.iter(C.q("a:r")):
            rp = r.find("a:rPr", C.NS)
            plan["language"]["runs_without"] += rp is None or rp.get("lang") is None
        tit = next((o for o in obs if o.is_title and o.text), None)
        entry = {"slide": num, "title": {"current": tit.text if tit else None}}
        if tit is None:
            boxes = sorted((o for o in obs if o.kind == "sp" and o.text and o.ph is None and not o.groups and o.box),
                           key=lambda o: (o.box[1], o.box[0]))
            entry["title"].update({"candidates": [{"id": o.id, "text": o.text[:100]} for o in boxes[:3]],
                                   "from": None, "offslide": None})
        entry["objects"] = [{"id": o.id, "name": o.name, "kind": kind_name(o), "alt": o.alt, "is_decorative": o.decorative,
                             "in_group": o.groups[-1].id if o.groups else None, "new_alt": None, "decorative": None}
                            for o in obs if not o.text and o.ph is None or o.kind in ("pic", "frame", "group")]
        entry["tables"] = []
        for o in obs:
            if o.kind == "frame" and C.frame_kind(o) == "table":
                pr = o.el.find(".//a:tbl/a:tblPr", C.NS)
                on = pr is not None and pr.get("firstRow") in ("1", "true")
                first = o.el.find(".//a:tbl/a:tr", C.NS)
                entry["tables"].append({"id": o.id, "header_row_on": on, "header_row": None,
                                        "first_row": [C.para_text(c).strip() for c in first.findall("a:tc", C.NS)]
                                        if first is not None else []})
        entry["order"] = {"current": [{"id": o.id, "is": (o.text or o.alt or o.name)[:60]} for o in obs if not o.groups],
                          "suggested": suggest_order(obs), "new": None}
        plan["slides"].append(entry)
    return plan


# ---------------------------------------------------------------- editing (minidom keeps prefixes and namespaces)

def kids(el, name=None):
    return [c for c in el.childNodes if c.nodeType == c.ELEMENT_NODE and (name is None or c.localName == name)]


def child(el, *path):
    for name in path:
        el = next(iter(kids(el, name)), None) if el is not None else None
    return el


def make(doc, ns, tag, /, **attrs):
    e = doc.createElementNS(ns, {A: "a:", P: "p:"}[ns] + tag)
    for k, v in attrs.items():
        e.setAttribute(k, v)
    return e


def insert(parent, new, before=()):
    """Insert new before the first child named in before (schema order matters), else at the end."""
    ref = next((c for c in kids(parent) if c.localName in before), None)
    parent.insertBefore(new, ref)
    return new


RPR_TAIL = ("effectLst", "effectDag", "highlight", "uLnTx", "uLn", "uFillTx", "uFill", "latin", "ea", "cs", "sym",
            "hlinkClick", "hlinkMouseOver", "rtl", "extLst")


class Refused(Exception):
    pass


class Slide:
    def __init__(self, xml, pkg, part, num):
        self.doc = minidom.parseString(xml)
        self.ctx, self.obs = C.load(pkg, part)
        self.num = num
        self.tree = child(self.doc.documentElement, "cSld", "spTree")
        ids = [o.id for o in self.obs]
        self.dup = {i for i in ids if ids.count(i) > 1}
        self.by_id = {o.id: o for o in self.obs}

    def obj(self, i):
        i = str(i)
        if i in self.dup:
            raise Refused("slide %d: id %s is used by more than one object; fix this one in PowerPoint" % (self.num, i))
        if i not in self.by_id:
            raise Refused("slide %d: no object with id %s" % (self.num, i))
        return self.by_id[i]

    def cnv(self, i):
        """Every cNvPr with this id (an AlternateContent holds the object twice)."""
        self.obj(i)
        return [e for e in self.doc.getElementsByTagNameNS(P, "cNvPr") if e.getAttribute("id") == str(i)]

    def set_alt(self, i, text):
        for c in self.cnv(i):
            c.setAttribute("descr", text)
            for d in c.getElementsByTagNameNS(C.NS["adec"], "decorative"):
                d.setAttribute("val", "0")

    def set_decorative(self, i):
        for c in self.cnv(i):
            c.setAttribute("descr", "")
            old = c.getElementsByTagNameNS(C.NS["adec"], "decorative")
            if old:
                old[0].setAttribute("val", "1")
                continue
            lst = child(c, "extLst") or c.appendChild(make(self.doc, A, "extLst"))
            ext = lst.appendChild(make(self.doc, A, "ext", uri=DECO_URI))
            d = self.doc.createElementNS(C.NS["adec"], "adec:decorative")
            d.setAttribute("xmlns:adec", C.NS["adec"])
            d.setAttribute("val", "1")
            ext.appendChild(d)

    def header_row(self, i):
        self.obj(i)
        frame = self.cnv(i)[0].parentNode.parentNode
        tbl = next(iter(frame.getElementsByTagNameNS(A, "tbl")), None)
        if tbl is None:
            raise Refused("slide %d: object %s is not a table" % (self.num, i))
        pr = child(tbl, "tblPr")
        if pr is None:
            pr = tbl.insertBefore(make(self.doc, A, "tblPr"), tbl.firstChild)
        pr.setAttribute("firstRow", "1")

    # ---- titles

    def _drop_empty_titles(self):
        for o in self.obs:
            if o.is_title and not o.text:
                for c in self.cnv(o.id):
                    sp = c.parentNode.parentNode
                    sp.parentNode.removeChild(sp)

    def title_from(self, i, defaults):
        o = self.obj(i)
        if o.kind != "sp" or o.ph is not None or o.groups or not o.text or not o.box:
            raise Refused("slide %d: object %s cannot become the title (it must be a text box with text, "
                          "outside groups, not a placeholder)" % (self.num, i))
        sp = self.cnv(i)[0].parentNode.parentNode
        self._pin_look(o, sp, C.TextStyle(self.ctx, o, defaults))
        self._drop_empty_titles()
        cnvsp = child(sp, "nvSpPr", "cNvSpPr")
        if cnvsp.hasAttribute("txBox"):
            cnvsp.removeAttribute("txBox")
        nvpr = child(sp, "nvSpPr", "nvPr")
        nvpr.insertBefore(make(self.doc, P, "ph", type="title"), nvpr.firstChild)

    def _pin_look(self, o, sp, style):
        """Write the inherited look into the shape, so that becoming a title does not restyle it."""
        pr = child(sp, "spPr")
        names = [c.localName for c in kids(pr)]
        if child(sp, "style") is None:
            if not any(n.endswith("Fill") for n in names):
                insert(pr, make(self.doc, A, "noFill"), ("ln", "effectLst", "effectDag", "scene3d", "sp3d", "extLst"))
            if "ln" not in names:
                ln = insert(pr, make(self.doc, A, "ln"), ("effectLst", "effectDag", "scene3d", "sp3d", "extLst"))
                ln.appendChild(make(self.doc, A, "noFill"))
        body = child(sp, "txBody")
        bp = child(body, "bodyPr")
        for k, v in (("lIns", "91440"), ("tIns", "45720"), ("rIns", "91440"), ("bIns", "45720"), ("anchor", "t")):
            if not bp.hasAttribute(k):
                bp.setAttribute(k, v)
        if not any(c.localName in ("noAutofit", "normAutofit", "spAutoFit") for c in kids(bp)):
            insert(bp, make(self.doc, A, "noAutofit"), ("scene3d", "sp3d", "flatTx", "extLst"))
        paras = o.el.findall("p:txBody/a:p", C.NS)
        for et, p in zip(paras, kids(body, "p")):
            ppr = child(p, "pPr")
            if ppr is None:
                ppr = p.insertBefore(make(self.doc, A, "pPr"), p.firstChild)
            if not ppr.hasAttribute("algn"):
                lvl = "a:lvl%dpPr" % (style.level(et) + 1)
                found = [ls.find(lvl, C.NS) for ls in style.lists + [style.tail] if ls is not None]
                ppr.setAttribute("algn", next((f.get("algn") for f in found if f is not None and f.get("algn")), "l"))
            for name, unit, val, before in (("lnSpc", "spcPct", "100000", None), ("spcBef", "spcPts", "0", None)):
                if child(ppr, name) is None:
                    e = make(self.doc, A, name)
                    e.appendChild(make(self.doc, A, unit, val=val))
                    after = [c for c in kids(ppr) if not (name == "spcBef" and c.localName == "lnSpc")]
                    ppr.insertBefore(e, after[0] if after else None)
            et_runs = [r for r in et if r.tag in (C.q("a:r"), C.q("a:fld"))]
            for er, r in zip(et_runs, [c for c in kids(p) if c.localName in ("r", "fld")]):
                erp = er.find("a:rPr", C.NS)
                rp = child(r, "rPr")
                if rp is None:
                    rp = r.insertBefore(make(self.doc, A, "rPr"), r.firstChild)
                if not rp.hasAttribute("sz"):
                    rp.setAttribute("sz", str(int(round(float(style.attr(et, erp, "sz") or 1800)))))
                for k, d in (("b", "0"), ("i", "0"), ("cap", "none"), ("spc", "0")):
                    if not rp.hasAttribute(k):
                        rp.setAttribute(k, style.attr(et, erp, k) or d)
                if not any(c.localName.endswith("Fill") for c in kids(rp)):
                    h = style.color(et, erp)
                    if h is None:
                        raise Refused("slide %d: the colour of object %s cannot be read, so its look cannot be kept; "
                                      "use Accessibility > Slide Title in PowerPoint" % (self.num, o.id))
                    f = insert(rp, make(self.doc, A, "solidFill"), RPR_TAIL)
                    f.appendChild(make(self.doc, A, "srgbClr", val=h))
                if child(rp, "latin") is None:
                    insert(rp, make(self.doc, A, "latin", typeface="+mn-lt"), RPR_TAIL[RPR_TAIL.index("latin") + 1:])

    def title_offslide(self, text, width):
        """PowerPoint's 'Add Hidden Slide Title': a real title placed above the slide."""
        self._drop_empty_titles()
        used = [int(e.getAttribute("id") or 0) for e in self.doc.getElementsByTagNameNS(P, "cNvPr")]
        new = str(max(used + [1]) + 1)
        d = self.doc
        sp = make(d, P, "sp")
        nv = sp.appendChild(make(d, P, "nvSpPr"))
        nv.appendChild(make(d, P, "cNvPr", id=new, name="Title %s" % new))
        nv.appendChild(make(d, P, "cNvSpPr")).appendChild(make(d, A, "spLocks", noGrp="1"))
        nv.appendChild(make(d, P, "nvPr")).appendChild(make(d, P, "ph", type="title"))
        x = sp.appendChild(make(d, P, "spPr")).appendChild(make(d, A, "xfrm"))
        x.appendChild(make(d, A, "off", x="0", y="-914400"))
        x.appendChild(make(d, A, "ext", cx=str(width), cy="640080"))
        tb = sp.appendChild(make(d, P, "txBody"))
        tb.appendChild(make(d, A, "bodyPr")).appendChild(make(d, A, "normAutofit"))
        tb.appendChild(make(d, A, "lstStyle"))
        r = tb.appendChild(make(d, A, "p")).appendChild(make(d, A, "r"))
        lang = next((e.getAttribute("lang") for e in self.doc.getElementsByTagNameNS(A, "rPr") if e.getAttribute("lang")), "en-US")
        r.appendChild(make(d, A, "rPr", lang=lang, sz="2400"))
        r.appendChild(make(d, A, "t")).appendChild(d.createTextNode(text))
        self.tree.insertBefore(sp, self._units()[0][1] if self._units() else child(self.tree, "extLst"))

    # ---- order

    def _units(self):
        """[(id, node)] of the slide's top-level objects."""
        out = []
        for c in kids(self.tree):
            if c.localName in ("nvGrpSpPr", "grpSpPr", "extLst"):
                continue
            e = next(iter(c.getElementsByTagNameNS(P, "cNvPr")), None)
            out.append((e.getAttribute("id") if e is not None else None, c))
        return out

    def reorder(self, ids):
        ids = [str(i) for i in ids]
        units = self._units()
        have = [u[0] for u in units]
        extra = [i for i in have if i not in self.by_id]       # a title just added stays first
        ids = extra + [i for i in ids if i in have or i in self.by_id]
        gone = [i for i in ids if i not in have]
        ids = [i for i in ids if i not in gone]
        if sorted(ids) != sorted(have) or None in have:
            raise Refused("slide %d: the order must list every top-level object once; the slide has %s"
                          % (self.num, ", ".join(str(i) for i in have)))
        for n, a in enumerate(have):
            for b in have[n + 1:]:
                if ids.index(a) < ids.index(b) or a not in self.by_id or b not in self.by_id:
                    continue
                oa, ob = self.by_id[a], self.by_id[b]
                if oa.box and ob.box and C.overlap(oa.box, ob.box) > 0 and not (see_through(self.ctx, oa) and see_through(self.ctx, ob)):
                    raise Refused("slide %d: %s and %s overlap, so changing their order would change which one is on "
                                  "top; move or group them in PowerPoint" % (self.num, oa.label, ob.label))
        nodes = dict(units)
        end = child(self.tree, "extLst")
        for i in ids:
            self.tree.insertBefore(nodes[i], end)

    def bytes(self):
        return self.doc.toxml(encoding="UTF-8", standalone=True)


def see_through(ctx, o):
    """Text on no fill: two of these can change places without a visible change."""
    return o.kind == "sp" and C.fill_of(ctx, o)[0] == "none"


def recolor(xml, table):
    doc = minidom.parseString(xml)
    n = 0
    for name in ("rPr", "defRPr", "endParaRPr"):
        for rp in doc.getElementsByTagNameNS(A, name):
            c = child(rp, "solidFill", "srgbClr")
            if c is not None and c.getAttribute("val").upper() in table:
                c.setAttribute("val", table[c.getAttribute("val").upper()])
                n += 1
    return doc.toxml(encoding="UTF-8", standalone=True), n


def set_language(xml, lang):
    doc = minidom.parseString(xml)
    n = 0
    for name in ("r", "fld"):
        for r in doc.getElementsByTagNameNS(A, name):
            rp = child(r, "rPr")
            if rp is None:
                rp = r.insertBefore(make(doc, A, "rPr"), r.firstChild)
            if not rp.hasAttribute("lang"):
                rp.setAttribute("lang", lang)
                n += 1
    return doc.toxml(encoding="UTF-8", standalone=True), n


def apply(path, plan):
    """({part: new bytes}, [change], [refusal])."""
    pkg = C.Package(path)
    out, log, bad = {}, [], []

    def cur(name):
        return out.get(name) or pkg.zip.read(name)

    new = (plan.get("document_title") or {}).get("new")
    if new:
        if "docProps/core.xml" not in pkg.names:
            bad.append("the file has no properties part; set the title in PowerPoint")
        else:
            doc = minidom.parseString(cur("docProps/core.xml"))
            t = next(iter(doc.getElementsByTagNameNS(DC, "title")), None)
            if t is None:
                t = doc.createElementNS(DC, "dc:title")
                if not doc.documentElement.hasAttribute("xmlns:dc"):
                    t.setAttribute("xmlns:dc", DC)
                doc.documentElement.appendChild(t)
            while t.firstChild:
                t.removeChild(t.firstChild)
            t.appendChild(doc.createTextNode(new))
            out["docProps/core.xml"] = doc.toxml(encoding="UTF-8", standalone=True)
            log.append("presentation title: %r" % new)

    pres = pkg.xml("ppt/presentation.xml")
    defaults = pres.find("p:defaultTextStyle", C.NS)
    sz = pres.find("p:sldSz", C.NS)
    width = int(sz.get("cx")) if sz is not None else 9144000
    parts = pkg.slides()
    for entry in plan.get("slides", []):
        num = entry.get("slide")
        if not isinstance(num, int) or not 1 <= num <= len(parts):
            bad.append("the plan names slide %r; the file has %d slides" % (num, len(parts)))
            continue
        sl, before = Slide(pkg.zip.read(parts[num - 1]), pkg, parts[num - 1], num), len(log)

        def attempt(message, fn, *args):
            try:
                fn(*args)
                log.append("slide %d: %s" % (num, message))
            except Refused as e:
                bad.append(str(e))

        for o in entry.get("objects") or []:
            if o.get("new_alt") and o.get("decorative"):
                bad.append("slide %d: object %s has both new_alt and decorative" % (num, o.get("id")))
            elif o.get("new_alt"):
                attempt("alt text on %s (id %s): %r" % (o.get("name", ""), o["id"], o["new_alt"]), sl.set_alt, o["id"], o["new_alt"])
            elif o.get("decorative"):
                attempt("%s (id %s) marked decorative" % (o.get("name", ""), o["id"]), sl.set_decorative, o["id"])
        for t in entry.get("tables") or []:
            if t.get("header_row"):
                attempt("Header Row on for table %s" % t["id"], sl.header_row, t["id"])
        title = entry.get("title") or {}
        has = any(o.is_title and o.text for o in sl.obs)
        if title.get("from") and title.get("offslide"):
            bad.append("slide %d: give title.from or title.offslide, not both" % num)
        elif (title.get("from") or title.get("offslide")) and has:
            bad.append("slide %d already has a title; change its wording in PowerPoint" % num)
        elif title.get("from"):
            i = str(title["from"])
            attempt("object %s becomes the title" % i, sl.title_from, i, defaults)
            if not (entry.get("order") or {}).get("new") and i in sl.by_id and [u[0] for u in sl._units()][:1] != [i]:
                attempt("the title is read first", sl.reorder, [i] + [u[0] for u in sl._units() if u[0] != i])
        elif title.get("offslide"):
            attempt("title %r added above the slide" % title["offslide"], sl.title_offslide, title["offslide"], width)
        order = (entry.get("order") or {}).get("new")
        if order:
            attempt("reading order %s" % ", ".join(str(i) for i in order), sl.reorder, order)
        if len(log) > before:
            out[parts[num - 1]] = sl.bytes()

    table = {str(k).lstrip("#").upper(): str(v).lstrip("#").upper() for k, v in (plan.get("recolor_text") or {}).items()}
    if any(len(x) != 6 or set(x) - set("0123456789ABCDEF") for kv in table.items() for x in kv):
        bad.append("recolor_text: colours must be 6-digit hex values")
        table = {}
    where = [n for n in sorted(pkg.names) if n.startswith(("ppt/slides/slide", "ppt/slideLayouts/slideLayout",
                                                           "ppt/slideMasters/slideMaster")) and n.endswith(".xml")]
    if table:
        total = 0
        for n in where:
            xml, k = recolor(cur(n), table)
            if k:
                out[n], total = xml, total + k
        log.append("text colour %s: %d places" % (", ".join("#%s -> #%s" % kv for kv in table.items()), total))
        if not total:
            bad.append("recolor_text: none of these colours is written as a hex value on text (a theme colour?)")
    lang = (plan.get("language") or {}).get("set_missing_to")
    if lang:
        total = 0
        for n in parts:
            xml, k = set_language(cur(n), lang)
            if k:
                out[n], total = xml, total + k
        log.append("language %s on %d runs that had none" % (lang, total))
    return out, log, bad


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("file", help=".pptx file; never changed")
    ap.add_argument("--export-plan", metavar="PLAN.json", help="write an empty plan listing what can be fixed")
    ap.add_argument("--plan", metavar="PLAN.json", help="apply this plan (dry run unless --go)")
    ap.add_argument("--out", help='new file (default "NAME (accessible).pptx" next to the original)')
    ap.add_argument("--go", action="store_true", help="write the new file")
    ap.add_argument("--force", action="store_true", help="replace the output (or plan) if it exists")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    opts = ap.parse_args(argv)

    def stop(msg):
        print("error: %s" % msg, file=sys.stderr)
        return 2

    src = Path(opts.file)
    if not src.is_file() or src.suffix.lower() != ".pptx":
        return stop("%s is not an existing .pptx file" % src)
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
    except (OSError, ValueError, ET.ParseError) as e:
        return stop(e)
    out = Path(opts.out) if opts.out else src.with_name(src.stem + " (accessible).pptx")
    if opts.go and not bad and parts:
        if out.resolve() == src.resolve():
            return stop("the output must not be the original")
        if out.exists() and not opts.force:
            return stop("%s exists; use --force to replace it" % out)
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
            for i in zin.infolist():
                zout.writestr(i, parts.get(i.filename) or zin.read(i.filename), compress_type=i.compress_type)
    wrote = str(out) if opts.go and not bad and parts else None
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
