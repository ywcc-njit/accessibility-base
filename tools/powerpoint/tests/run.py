#!/usr/bin/env python3
"""Tests for tools/powerpoint: builds tiny .pptx files with the standard library and runs the tools.

    python tools/powerpoint/tests/run.py [--no-powerpoint]

The export_pdf.ps1 cases run only on Windows with PowerPoint installed and closed.
Prints PASS/FAIL per case; exit code 0 only if all pass.
"""
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHECK, FIX, EXPORT = HERE.parent / "check_pptx.py", HERE.parent / "fix_pptx.py", HERE.parent / "export_pdf.ps1"
RESULTS = []
NSX = ('xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
       'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
       'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"')
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
RT = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
CT = "application/vnd.openxmlformats-officedocument."
IN = 914400


def case(name, ok, info=""):
    RESULTS.append(bool(ok))
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, "" if ok else "\n     %s" % str(info)[:600]))


def png():
    raw = b"".join(b"\x00" + bytes((31, 95, 168)) * 4 for _ in range(4))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def xf(x, y, w, h, tag="a"):
    return '<%s:xfrm><a:off x="%d" y="%d"/><a:ext cx="%d" cy="%d"/></%s:xfrm>' % (
        tag, x * IN, y * IN, w * IN, h * IN, tag)


def run(text, attrs='lang="en-US"', inner=""):
    return '<a:r><a:rPr %s>%s</a:rPr><a:t>%s</a:t></a:r>' % (attrs, inner, text)


def rgb(h):
    return '<a:solidFill><a:srgbClr val="%s"/></a:solidFill>' % h


def sp(i, paras, box=None, ph=None, fill="", name="Shape", alt=None):
    ps = "".join("<a:p>%s</a:p>" % p for p in (paras if isinstance(paras, list) else [paras]))
    return ('<p:sp><p:nvSpPr><p:cNvPr id="%d" name="%s %d"%s/><p:cNvSpPr/><p:nvPr>%s</p:nvPr></p:nvSpPr><p:spPr>%s%s</p:spPr>'
            '<p:txBody><a:bodyPr/><a:lstStyle/>%s</p:txBody></p:sp>' % (
                i, name, i, ' descr="%s"' % alt if alt else "", "<p:ph %s/>" % ph if ph else "",
                (xf(*box) if box else "") + ('<a:prstGeom prst="rect"><a:avLst/></a:prstGeom>' if box and not ph else ""), fill, ps))


def pic(i, box, alt="", extra=""):
    return ('<p:pic><p:nvPicPr><p:cNvPr id="%d" name="Picture %d" descr="%s">%s</p:cNvPr><p:cNvPicPr/><p:nvPr/></p:nvPicPr>'
            '<p:blipFill><a:blip r:embed="rIdImg"/><a:stretch><a:fillRect/></a:stretch></p:blipFill><p:spPr>%s'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></p:spPr></p:pic>' % (i, i, alt, extra, xf(*box)))


def table(i, first_row, rows, span=False):
    cell = '<a:tc%s><a:txBody><a:bodyPr/><a:lstStyle/><a:p>%s</a:p></a:txBody><a:tcPr/></a:tc>'
    trs = "".join('<a:tr h="370840">%s</a:tr>' % "".join(cell % ("", run(c) if c else "") for c in r) for r in rows)
    return ('<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="%d" name="Table %d"/><p:cNvGraphicFramePr/><p:nvPr/></p:nvGraphicFramePr>'
            '%s<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/table"><a:tbl><a:tblPr%s/>'
            '<a:tblGrid>%s</a:tblGrid>%s</a:tbl></a:graphicData></a:graphic></p:graphicFrame>' % (
                i, i, xf(1, 3, 4, 1, "p"), ' firstRow="1"' if first_row else "",
                '<a:gridCol w="1828800"/>' * len(rows[0]), trs))


DECO = ('<a:extLst><a:ext uri="{C183D7F6-B498-43B3-948B-1728B52AA6E4}"><adec:decorative '
        'xmlns:adec="http://schemas.microsoft.com/office/drawing/2017/decorative" val="1"/></a:ext></a:extLst>')
TREE = '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
FILLS = '<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>' * 3
THEME = HEAD + ('<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="T"><a:themeElements><a:clrScheme name="T">'
                + "".join('<a:%s><a:srgbClr val="%s"/></a:%s>' % (k, v, k) for k, v in (
                    ("dk1", "000000"), ("lt1", "FFFFFF"), ("dk2", "1F3864"), ("lt2", "EEEEEE"), ("accent1", "1F5FA8"),
                    ("accent2", "F5B700"), ("accent3", "2E7D32"), ("accent4", "C62828"), ("accent5", "555555"),
                    ("accent6", "777777"), ("hlink", "0563C1"), ("folHlink", "954F72")))
                + '</a:clrScheme><a:fontScheme name="T"><a:majorFont><a:latin typeface="Georgia"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
                '<a:minorFont><a:latin typeface="Arial"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont></a:fontScheme><a:fmtScheme name="T"><a:fillStyleLst>'
                + FILLS + '</a:fillStyleLst><a:lnStyleLst>' + ('<a:ln w="6350">%s</a:ln>' % FILLS[:len(FILLS) // 3]) * 3
                + '</a:lnStyleLst><a:effectStyleLst>' + '<a:effectStyle><a:effectLst/></a:effectStyle>' * 3
                + '</a:effectStyleLst><a:bgFillStyleLst>' + FILLS + '</a:bgFillStyleLst></a:fmtScheme></a:themeElements></a:theme>')


def lvl(sz, clr, algn="l"):
    return '<a:lvl1pPr algn="%s"><a:defRPr sz="%d"><a:solidFill><a:schemeClr val="%s"/></a:solidFill></a:defRPr></a:lvl1pPr>' % (algn, sz, clr)


def make(path, slides, title="Widgets, week 1", master_extra="", attrs=None):
    """slides: list of shape XML strings. attrs: {index: xml placed after the slide's shape tree}."""
    def rels(items):
        return HEAD + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>' % "".join(
            '<Relationship Id="%s" Type="%s" Target="%s"%s/>' % (i, t if t.startswith("http") else RT + t, g,
                                                                 ' TargetMode="External"' if g.startswith("http") else "")
            for i, t, g in items)
    n = len(slides)
    ct = "".join('<Override PartName="/%s" ContentType="%s"/>' % x for x in [
        ("ppt/presentation.xml", CT + "presentationml.presentation.main+xml"),
        ("ppt/slideMasters/slideMaster1.xml", CT + "presentationml.slideMaster+xml"),
        ("ppt/slideLayouts/slideLayout1.xml", CT + "presentationml.slideLayout+xml"),
        ("ppt/theme/theme1.xml", CT + "theme+xml"),
        ("docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml")]
        + [("ppt/slides/slide%d.xml" % (k + 1), CT + "presentationml.slide+xml") for k in range(n)])
    core = HEAD + ('<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
                   'xmlns:dc="http://purl.org/dc/elements/1.1/">%s</cp:coreProperties>' % ("<dc:title>%s</dc:title>" % title if title else ""))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", HEAD + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" '
                   'ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Default Extension="png" ContentType="image/png"/>%s</Types>' % ct)
        z.writestr("_rels/.rels", rels([("rId1", "officeDocument", "ppt/presentation.xml"),
                                        ("rId2", "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties", "docProps/core.xml")]))
        z.writestr("docProps/core.xml", core)
        z.writestr("ppt/presentation.xml", HEAD + '<p:presentation %s><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rIdM"/></p:sldMasterIdLst><p:sldIdLst>%s</p:sldIdLst>'
                   '<p:sldSz cx="9144000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/><p:defaultTextStyle>%s</p:defaultTextStyle></p:presentation>' % (
                       NSX, "".join('<p:sldId id="%d" r:id="rId%d"/>' % (256 + k, k + 1) for k in range(n)), lvl(1800, "tx1")))
        z.writestr("ppt/_rels/presentation.xml.rels", rels([("rIdM", "slideMaster", "slideMasters/slideMaster1.xml"), ("rIdT", "theme", "theme/theme1.xml")]
                                                           + [("rId%d" % (k + 1), "slide", "slides/slide%d.xml" % (k + 1)) for k in range(n)]))
        z.writestr("ppt/theme/theme1.xml", THEME)
        phs = sp(2, run("Title"), (0.5, 0.3, 9, 1), 'type="title"') + sp(3, run("Body"), (0.5, 1.6, 9, 5), 'type="body" idx="1"')
        z.writestr("ppt/slideMasters/slideMaster1.xml", HEAD + '<p:sldMaster %s><p:cSld><p:bg><p:bgPr><a:solidFill><a:schemeClr val="bg1"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
                   '<p:spTree>%s%s%s</p:spTree></p:cSld><p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" '
                   'accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
                   '<p:txStyles><p:titleStyle>%s</p:titleStyle><p:bodyStyle>%s</p:bodyStyle><p:otherStyle>%s</p:otherStyle></p:txStyles></p:sldMaster>' % (
                       NSX, TREE, master_extra, phs, lvl(4400, "tx2", "ctr"), lvl(1600, "accent6"), lvl(1800, "tx1")))
        z.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", rels([("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rId2", "theme", "../theme/theme1.xml")]))
        z.writestr("ppt/slideLayouts/slideLayout1.xml", HEAD + '<p:sldLayout %s type="obj"><p:cSld name="Title and Content"><p:spTree>%s%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>' % (
            NSX, TREE, sp(2, run("Title"), None, 'type="title"') + sp(3, run("Body"), None, 'idx="1"')))
        z.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", rels([("rId1", "slideMaster", "../slideMasters/slideMaster1.xml")]))
        z.writestr("ppt/media/image1.png", png())
        for k, body in enumerate(slides):
            z.writestr("ppt/slides/slide%d.xml" % (k + 1), HEAD + '<p:sld %s><p:cSld><p:spTree>%s%s</p:spTree></p:cSld><p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>%s</p:sld>' % (
                NSX, TREE, body, (attrs or {}).get(k, "")))
            z.writestr("ppt/slides/_rels/slide%d.xml.rels" % (k + 1), rels([
                ("rId1", "slideLayout", "../slideLayouts/slideLayout1.xml"), ("rIdImg", "image", "../media/image1.png"),
                ("rIdLink", "hyperlink", "https://www.example.edu/calendar")]))


def T(text, i=2):
    return sp(i, run(text), None, 'type="title"', name="Title")


def tool(script, *args):
    r = subprocess.run([sys.executable, str(script)] + [str(a) for a in args], capture_output=True, text=True, encoding="utf-8")
    return r.returncode, r.stdout, r.stderr


def check(path, *args):
    code, out, err = tool(CHECK, path, "--json", *args)
    try:
        res = json.loads(out)["results"][0]
    except (ValueError, KeyError, IndexError):
        return code, {}, out + err
    rules = {}
    for i in res["results"]:
        rules.setdefault(i["rule"], []).append(i)
    return code, rules, out + err


def level(rules, rule):
    ls = [i["level"] for i in rules.get(rule, [])]
    return "FAIL" if "FAIL" in ls else "WARN" if "WARN" in ls else ls[0] if ls else None


def details(rules, rule):
    return " | ".join(d for i in rules.get(rule, []) for d in i["details"])


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    tmp = Path(tempfile.mkdtemp(prefix="pptx-tests-"))
    link = '<a:hlinkClick r:id="rIdLink"/>'
    try:
        # ---- a clean deck
        good = tmp / "good.pptx"
        make(good, [T("Widgets and weights") + sp(3, run("A widget has a weight.", inner=rgb("333333")), None, 'idx="1"'),
                    T("One widget") + pic(4, (1, 2, 3, 2), "A blue widget") + pic(5, (6, 2, 1, 1), "", DECO)
                    + table(6, True, [["Widget", "Weight"], ["A", "2"]]).replace('<a:tcPr/>', '<a:tcPr>%s</a:tcPr>' % rgb("FFFFFF")).replace(
                        '<a:rPr lang="en-US">', '<a:rPr lang="en-US">' + rgb("000000")),
                    T("Dates") + sp(3, run("Course ", inner=rgb("333333")) + run("calendar", inner=link), None, 'idx="1"')])
        code, r, out = check(good, "--strict", "--lang", "en")
        case("clean deck passes --strict", code == 0, out)

        # ---- structure
        bad = tmp / "bad.pptx"
        make(bad, [sp(3, run("No title here", inner=rgb("333333")), None, 'idx="1"'),
                   T("Same") + pic(4, (1, 2, 3, 2)) + pic(5, (5, 2, 3, 2), "Picture 5"),
                   T("Same") + table(6, False, [["Widget", "Weight"], ["A", "2"]]),
                   T("Lists") + sp(7, [run("• one"), run("- two"), run("1. a"), run("2. b")], (1, 2, 4, 2)) + sp(3, "", None, 'idx="1"'),
                   T("Links") + sp(7, run("click ", inner=link) + run("here", inner=link) + run(" now"), (1, 2, 4, 1))
                   + sp(8, run("shown in red", 'lang="en-US" sz="900"'), (1, 4, 4, 1)),
                   T("Empty header") + table(6, True, [["Widget", ""], ["A", "2"]])],
             title="", attrs={5: '<p:transition advTm="5000"/>'})
        code, r, out = check(bad)
        case("problems give exit 1", code == 1, out)
        for rule, want in (("title", "FAIL"), ("slide-title", "FAIL"), ("alt-text", "FAIL"), ("table-header", "FAIL"), ("typed-list", "FAIL"),
                           ("link-text", "FAIL"), ("slide-title-same", "WARN"), ("empty-placeholder", "WARN"), ("typed-numbers", "WARN"),
                           ("color-only", "WARN"), ("small-text", "WARN"), ("timing", "WARN")):
            case("%s is %s" % (rule, want), level(r, rule) == want, r.get(rule))
        case("alt text: missing and placeholder both found", "Picture 4" in details(r, "alt-text") and "'Picture 5'" in details(r, "alt-text"), details(r, "alt-text"))
        case("a link split over two runs is read as one", "'click here'" in details(r, "link-text"), details(r, "link-text"))
        case("table: Header Row off and empty header cell", "s3" in details(r, "table-header") and "s6" in details(r, "table-header"), details(r, "table-header"))
        case("typed list: both bullets", details(r, "typed-list").count("s4") == 2, details(r, "typed-list"))

        # ---- contrast
        con = tmp / "contrast.pptx"
        scheme = '<a:solidFill><a:schemeClr val="accent2"/></a:solidFill>'
        dark = '<a:solidFill><a:schemeClr val="tx1"><a:lumMod val="50000"/><a:lumOff val="50000"/></a:schemeClr></a:solidFill>'
        make(con, [T("Inherited") + sp(3, run("grey body from the master"), None, 'idx="1"'),
                   T("Theme") + sp(7, run("gold", inner=scheme), (1, 2, 4, 1)) + sp(8, run("tinted black", inner=dark), (1, 4, 4, 1)),
                   T("Boxes") + sp(7, run("x"), (1, 2, 4, 2), fill=rgb("222222")).replace("<a:t>x</a:t>", "<a:t>dark on dark</a:t>")
                   + sp(8, run("white text", inner=rgb("FFFFFF")), (1.5, 2.5, 2, 0.5)),
                   T("Picture") + pic(4, (1, 2, 5, 3), "A widget") + sp(8, run("over a picture"), (2, 3, 2, 0.5)),
                   T("Large") + sp(7, run("large", 'lang="en-US" sz="2400"', rgb("888888")), (1, 2, 4, 1))
                   + sp(8, run("small", 'lang="en-US" sz="1400"', rgb("888888")), (1, 4, 4, 1))])
        code, r, out = check(con)
        d = details(r, "contrast")
        case("colour and size inherited from the master: #777777 at 16 pt fails", "s1" in d and "#777777 on #FFFFFF" in d, d)
        case("theme colour resolved: accent2 fails", "#F5B700 on #FFFFFF" in d, d)
        case("lumMod/lumOff resolved: 50% black is #808080", "'tinted black'" not in d, d)
        case("the shape's own fill is the background", "#000000 on #222222" in d, d)
        case("a filled shape behind an unfilled box is its background", "'white text'" not in d and "white text" not in details(r, "contrast-unknown"), d)
        case("text over a picture is reported as unknown, not passed", "s4" in details(r, "contrast-unknown"), details(r, "contrast-unknown"))
        case("3:1 from 18 pt, 4.5:1 below", "'small'" in d and "'large'" not in d, d)

        # ---- groups, order, media, alternate content
        grp = ('<p:grpSp><p:nvGrpSpPr><p:cNvPr id="20" name="Group 20"%s/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr><a:xfrm><a:off x="914400" y="1828800"/>'
               '<a:ext cx="1828800" cy="1828800"/><a:chOff x="0" y="0"/><a:chExt cx="914400" cy="914400"/></a:xfrm></p:grpSpPr>%s</p:grpSp>')
        alt = ('<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:Choice xmlns:p14="http://schemas.microsoft.com/office/powerpoint/2010/main" Requires="p14">%s'
               '</mc:Choice><mc:Fallback>%s</mc:Fallback></mc:AlternateContent>')
        more = tmp / "more.pptx"
        make(more, [T("Bare group") + grp % ("", pic(21, (0, 0, 1, 1)) + pic(22, (0, 0, 1, 1))),
                    T("Described group") + grp % (' descr="Two widgets joined"', pic(21, (0, 0, 1, 1)) + pic(22, (0, 0, 1, 1))),
                    sp(7, run("lower"), (1, 5, 4, 1)) + sp(8, run("upper"), (1, 2, 4, 1)) + T("Order"),
                    T("Alternate") + alt % (pic(9, (1, 2, 2, 2)), pic(9, (1, 2, 2, 2)))])
        code, r, out = check(more)
        d = details(r, "alt-text")
        case("a bare group is reported once, as the group", d.count("s1:") == 1 and "Group 20" in d, d)
        case("alt text on a group covers its pictures", "s2:" not in d, d)
        case("reading order: title last, and lower before upper", "before the title" in details(r, "reading-order") and "above it" in details(r, "reading-order"), details(r, "reading-order"))
        case("AlternateContent is counted once", d.count("s4:") == 1, d)

        # ---- the fixer
        src = tmp / "fix me.pptx"
        make(src, [pic(4, (1, 3, 3, 2)) + sp(7, run("What a widget does", 'lang="en-US" sz="3000"'), (0.5, 0.3, 6, 0.8)) + sp(8, run("gold", inner=rgb("F5B700")), (5, 3, 3, 1)),
                   pic(4, (1, 1, 3, 2)) + alt % (pic(9, (5, 1, 2, 2)), pic(9, (5, 1, 2, 2))) + sp(2, "", None, 'type="title"'),
                   T("Table") + table(6, False, [["Widget", "Weight"], ["A", "2"]]) + sp(7, "<a:r><a:t>no language</a:t></a:r>", (1, 5, 4, 1)),
                   T("Overlap") + sp(7, run("under"), (1, 2, 4, 2), fill=rgb("FFFFFF")) + sp(8, run("over"), (2, 3, 4, 2), fill=rgb("EEEEEE"))], title="")
        before = src.read_bytes()
        plan = tmp / "plan.json"
        code, out, err = tool(FIX, src, "--export-plan", plan)
        p = json.loads(plan.read_text(encoding="utf-8"))
        case("plan: exported, with title candidates", code == 0 and p["slides"][0]["title"]["candidates"][0]["id"] == "7", out + err)
        code, out, err = tool(FIX, src, "--plan", plan)
        case("an untouched plan changes nothing", code == 0 and "nothing to do" in out, out + err)

        def save(q):
            plan.write_text(json.dumps(q), encoding="utf-8")
        p["document_title"]["new"] = "Widgets & weights"
        p["language"]["set_missing_to"] = "en-US"
        p["recolor_text"] = {"#f5b700": "#936D00"}
        p["slides"][0]["title"]["from"] = "7"
        p["slides"][0]["objects"][0]["new_alt"] = 'A "blue" widget & its <weight>'
        p["slides"][1]["title"]["offslide"] = "Two widgets"
        for o in p["slides"][1]["objects"]:
            o.update({"decorative": True} if o["id"] == "9" else {"new_alt": "A widget"})
        p["slides"][2]["tables"][0]["header_row"] = True
        save(p)
        new = tmp / "fix me (accessible).pptx"
        code, out, err = tool(FIX, src, "--plan", plan)
        case("dry run: exit 0, nothing written", code == 0 and not new.exists() and "dry run" in out, out + err)
        code, out, err = tool(FIX, src, "--plan", plan, "--go")
        case("--go writes the new file", code == 0 and new.is_file(), out + err)
        case("the original is unchanged", src.read_bytes() == before)
        code, r, out = check(new, "--lang", "en")
        for rule in ("title", "slide-title", "alt-text", "table-header", "reading-order", "language"):
            case("after fixing: %s passes" % rule, level(r, rule) == "PASS", r.get(rule))
        case("after fixing: gold text is gone", "F5B700" not in out, out)
        with zipfile.ZipFile(new) as z:
            s1, s2, s3 = (z.read("ppt/slides/slide%d.xml" % k).decode("utf-8") for k in (1, 2, 3))
            same = z.read("ppt/media/image1.png") == png() and z.testzip() is None
        case("title from a text box keeps its size, colour and alignment", 'sz="3000"' in s1 and 'val="000000"' in s1 and 'algn="l"' in s1, s1)
        case("alt text is escaped", "&quot;blue&quot;" in s1 and "&lt;weight" in s1, s1)
        case("decorative set in both Choice and Fallback", s2.count("adec:decorative ") == 2, s2)
        case("the empty title placeholder is replaced, not doubled", s2.count("<p:ph ") == 1, s2)
        case("language added to the run without one", "no language" in s3 and s3.count('lang="en-US"') == s3.count("<a:t>"), s3)
        case("other parts are copied as they were", same)
        code, out, err = tool(FIX, src, "--plan", plan, "--go")
        case("refuses to overwrite without --force", code == 2, out + err)
        code, out, err = tool(FIX, src, "--plan", plan, "--go", "--force", "--out", src)
        case("refuses to write over the original", code == 2 and src.read_bytes() == before, out + err)
        p2 = json.loads(json.dumps(p))
        p2["slides"][3]["order"]["new"] = ["2", "8", "7"]
        save(p2)
        code, out, err = tool(FIX, src, "--plan", plan, "--go", "--out", tmp / "no.pptx")
        case("swapping overlapping objects is refused, nothing written", code == 1 and "overlap" in out and not (tmp / "no.pptx").exists(), out + err)
        p2["slides"][3]["order"]["new"] = ["2", "7"]
        save(p2)
        case("an incomplete order is refused", tool(FIX, src, "--plan", plan)[0] == 1)
        p2["sha256"] = "0"
        save(p2)
        case("a plan for another version is refused", tool(FIX, src, "--plan", plan)[0] == 2)

        # ---- input errors
        (tmp / "old.ppt").write_bytes(b"\xd0\xcf\x11\xe0")
        (tmp / "junk.pptx").write_bytes(b"not a zip")
        case("old .ppt, junk and missing files exit 2", [tool(CHECK, tmp / f)[0] for f in ("old.ppt", "junk.pptx", "none.pptx")] == [2, 2, 2])

        # ---- PowerPoint itself
        if os.name != "nt" or "--no-powerpoint" in sys.argv:
            print("SKIP export_pdf.ps1")
        else:
            ps = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(EXPORT)]
            running = subprocess.run(["tasklist"], capture_output=True, text=True).stdout.upper()
            pdf = tmp / "fixed.pdf"
            r = subprocess.run(ps + [str(new), str(pdf)], capture_output=True, text=True)
            if r.returncode == 2 and ("not installed" in r.stdout or "is open" in r.stdout):
                print("SKIP export_pdf.ps1: %s" % r.stdout.strip())
            else:
                case("export: PowerPoint opens the fixed file and writes a PDF", r.returncode == 0 and pdf.is_file(), r.stdout + r.stderr)
                after = subprocess.run(["tasklist"], capture_output=True, text=True).stdout.upper()
                case("export: no PowerPoint left running", "POWERPNT" in running or "POWERPNT" not in after)
                r = subprocess.run([sys.executable, str(HERE.parents[1] / "pdf" / "check_pdf.py"), str(pdf)], capture_output=True, text=True)
                # the tiny slides have too little text for its "looks scanned" test, so look at the tag checks
                case("export: titles, alt text and header cells reach the PDF's tags",
                     all("pass  [major] %s:" % k in r.stdout for k in ("tagged", "headings", "figure-alt", "table-headers")), r.stdout + r.stderr)
                r = subprocess.run(ps + [str(new), str(pdf)], capture_output=True, text=True)
                case("export: refuses to overwrite without -Force", r.returncode == 2, r.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d/%d passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
