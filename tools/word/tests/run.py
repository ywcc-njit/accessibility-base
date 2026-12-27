#!/usr/bin/env python3
"""Tests for tools/word: builds tiny .docx files with the standard library and runs the tools.

    python tools/word/tests/run.py [--no-word]

The export_pdf.ps1 cases run only on Windows with Microsoft Word installed (skip with --no-word).
They check that the PDF is tagged when pypdf is available, and that no Word process is left behind.
Prints PASS/FAIL per case; exit code 0 only if all pass.
"""
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "check_docx.py"
EXPORT = HERE.parent / "export_pdf.ps1"
RESULTS = []

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
R = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
WP = 'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"'
A = 'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'
PIC = 'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"'


def png(w=4, h=4, rgb=(31, 95, 168)):
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


STYLES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles %s>
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>%s</w:rPr></w:rPrDefault><w:pPrDefault/></w:docDefaults>
<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri"/><w:sz w:val="22"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:rPr><w:sz w:val="48"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="0"/></w:pPr><w:rPr><w:b/><w:color w:val="1F3864"/><w:sz w:val="32"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="1"/></w:pPr><w:rPr><w:b/><w:sz w:val="28"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/><w:pPr><w:outlineLvl w:val="2"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style>
<w:style w:type="paragraph" w:styleId="ListParagraph"><w:name w:val="List Paragraph"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="720"/></w:pPr></w:style>
<w:style w:type="paragraph" w:styleId="Loose"><w:name w:val="Loose"/></w:style>
<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:rPr><w:color w:val="0563C1"/><w:u w:val="single"/></w:rPr></w:style>
<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/></w:style>
</w:styles>"""

NUMBERING = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering %s><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="\u2022"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="720" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>""" % W

SETTINGS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:settings %s><w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>""" % W


def core(title):
    t = "<dc:title>%s</dc:title>" % title if title else ""
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties '
            'xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/">%s</cp:coreProperties>' % t)


def p(text, style=None, rpr="", ppr=""):
    st = '<w:pStyle w:val="%s"/>' % style if style else ""
    pp = "<w:pPr>%s%s</w:pPr>" % (st, ppr) if (st or ppr) else ""
    run = '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ("<w:rPr>%s</w:rPr>" % rpr if rpr else "", text) if text else ""
    return "<w:p>%s%s</w:p>" % (pp, run)


def bullet(text):
    return p(text, "ListParagraph", ppr='<w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/></w:numPr>')


def link(rid, text):
    return ('<w:p><w:r><w:t xml:space="preserve">See </w:t></w:r><w:hyperlink r:id="%s"><w:r><w:rPr><w:rStyle w:val="Hyperlink"/></w:rPr>'
            '<w:t>%s</w:t></w:r></w:hyperlink></w:p>' % (rid, text))


def picture(alt, pid, anchor=False, rid="rIdImg"):
    descr = ' descr="%s"' % alt if alt is not None else ""
    graphic = ('<a:graphic %s><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
               '<pic:pic %s><pic:nvPicPr><pic:cNvPr id="%d" name="img.png"/><pic:cNvPicPr/></pic:nvPicPr>'
               '<pic:blipFill><a:blip r:embed="%s"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
               '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="457200" cy="457200"/></a:xfrm>'
               '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic>'
               % (A, PIC, pid, rid))
    if anchor:
        frame = ('<wp:anchor distT="0" distB="0" distL="114300" distR="114300" simplePos="0" relativeHeight="1" '
                 'behindDoc="0" locked="0" layoutInCell="1" allowOverlap="1"><wp:simplePos x="0" y="0"/>'
                 '<wp:positionH relativeFrom="column"><wp:posOffset>0</wp:posOffset></wp:positionH>'
                 '<wp:positionV relativeFrom="paragraph"><wp:posOffset>0</wp:posOffset></wp:positionV>'
                 '<wp:extent cx="457200" cy="457200"/><wp:wrapSquare wrapText="bothSides"/>'
                 '<wp:docPr id="%d" name="Picture %d"%s/>%s</wp:anchor>' % (pid, pid, descr, graphic))
    else:
        frame = ('<wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="457200" cy="457200"/>'
                 '<wp:docPr id="%d" name="Picture %d"%s/>%s</wp:inline>' % (pid, pid, descr, graphic))
    return "<w:p><w:r><w:drawing>%s</w:drawing></w:r></w:p>" % frame


def table(rows, header=True, merge=False, nested=""):
    out = ['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/></w:tblPr><w:tblGrid>']
    out += ['<w:gridCol w:w="2000"/>' for _ in rows[0]]
    out.append("</w:tblGrid>")
    for i, row in enumerate(rows):
        trpr = "<w:trPr><w:tblHeader/></w:trPr>" if (i == 0 and header) else ""
        cells = []
        for j, c in enumerate(row):
            tcpr = '<w:tcPr><w:gridSpan w:val="2"/></w:tcPr>' if (merge and i == len(rows) - 1 and j == 0) else ""
            inner = nested if (nested and i == 1 and j == 0) else ""
            cells.append("<w:tc>%s%s%s</w:tc>" % (tcpr, p(c), inner))
            if merge and i == len(rows) - 1 and j == 0:
                break
        out.append("<w:tr>%s%s</w:tr>" % (trpr, "".join(cells)))
    out.append("</w:tbl>")
    return "".join(out)


def make_docx(path, body, title="Course notes, week 1", lang=True, links=None, external_image=False):
    rels = ['<Relationship Id="rIdStyles" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>',
            '<Relationship Id="rIdSettings" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/>',
            '<Relationship Id="rIdNum" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>',
            '<Relationship Id="rIdImg" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/img.png"/>']
    if external_image:
        rels.append('<Relationship Id="rIdExt" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" '
                    'Target="file:///C:/does-not-exist/picture.png" TargetMode="External"/>')
    for rid, url in (links or {}).items():
        rels.append('<Relationship Id="%s" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
                    'Target="%s" TargetMode="External"/>' % (rid, url))
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s %s %s>'
           '<w:body>%s<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar w:top="1440" w:right="1440" '
           'w:bottom="1440" w:left="1440" w:header="720" w:footer="720" w:gutter="0"/></w:sectPr></w:body></w:document>'
           % (W, R, WP, body))
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                   '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                   '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
                   '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
                   '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
                   '</Relationships>')
        z.writestr("word/_rels/document.xml.rels",
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(rels) + "</Relationships>")
        z.writestr("word/document.xml", doc)
        z.writestr("word/styles.xml", STYLES % (W, '<w:lang w:val="en-US"/>' if lang else ""))
        z.writestr("word/numbering.xml", NUMBERING)
        z.writestr("word/settings.xml", SETTINGS)
        z.writestr("docProps/core.xml", core(title))
        z.writestr("word/media/img.png", png())


def good_body():
    return "".join([
        p("Course notes, week 1", "Title"),
        p("Introduction", "Heading1"),
        p("This week covers sets and relations."),
        picture("Venn diagram of two overlapping circles labelled A and B; the overlap is shaded.", 1),
        p("Reading list", "Heading2"),
        bullet("Chapter 1, sections 1 to 3"),
        bullet("Chapter 2, section 1"),
        p("Schedule", "Heading2"),
        table([["Week", "Topic"], ["1", "Sets"], ["2", "Relations"]]),
        link("rIdL1", "the course calendar"),
        p("Due dates are marked with a star.", rpr='<w:color w:val="1F5FA8"/>'),
    ])


def bad_body():
    sdt = ('<w:p><w:sdt><w:sdtPr><w:text/></w:sdtPr><w:sdtContent><w:r><w:t>Enter office hours</w:t></w:r>'
           '</w:sdtContent></w:sdt></w:p>')
    return "".join([
        p("Overview", "Heading1"),
        p("Details", "Heading3"),
        p("", "Heading2"),
        picture(None, 1),
        picture("image1.png", 2),
        picture("A blue square.", 3, anchor=True),
        table([["Week", "Topic"], ["1", "Sets"]], header=False),
        table([["Item", "Weight", "Due"], ["Homework", "20%", "Weekly"], ["Final exam", "Dec 18"]], merge=True),
        table([["Outer", "Table"], ["x", "y"]], nested=table([["a", "b"], ["c", "d"]])),
        p("\u2022 first typed bullet"), p("\u2022 second typed bullet"),
        p("1. typed number one"), p("2. typed number two"),
        p(""), p(""), p(""),
        p("Important dates", rpr="<w:b/>"),
        p("The midterm is in week 7."),
        link("rIdL1", "click here"),
        link("rIdL2", "https://www.example.edu/a/very/long/path/to/a/page.html"),
        p("This light grey sentence is hard to read.", rpr='<w:color w:val="BBBBBB"/>'),
        sdt,
        p("Office hours: [Fill in: days and times]"),
        p("Optional problems are shown in red."),
        p("Tiny footnote-sized text.", rpr='<w:sz w:val="14"/>'),
        p("Highlighted", rpr='<w:highlight w:val="yellow"/>'),
    ])


def run(args):
    proc = subprocess.run([sys.executable, str(TOOL)] + args, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def case(name, ok, detail=""):
    RESULTS.append(ok)
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("  [%s]" % detail) if detail and not ok else ""))


def levels(out_json, path_index=0):
    data = json.loads(out_json)
    res = data["results"][path_index]["results"]
    found = {}
    for r in res:
        found.setdefault(r["rule"], set()).add(r["level"])
    return found


def fixer(*args):
    r = subprocess.run([sys.executable, str(TOOL.with_name("fix_docx.py"))] + [str(a) for a in args], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout + r.stderr


def fix(tmp, src, name, edit):
    """Exports a plan, lets `edit` fill it in, applies it. (exit code, output, new file)"""
    plan, new = tmp / (name + ".json"), tmp / (name + ".docx")
    fixer(src, "--export-plan", plan, "--force")
    data = json.loads(plan.read_text(encoding="utf-8"))
    edit(data)
    plan.write_text(json.dumps(data), encoding="utf-8")
    code, out = fixer(src, "--plan", plan, "--go", "--out", new, "--force", "--json")
    return code, out, new


def part(path, name="word/document.xml"):
    with zipfile.ZipFile(path) as z:
        return z.read(name).decode("utf-8") if name in z.namelist() else ""


def fix_tests(tmp, bad):
    """fix_docx.py. Returns a corrected file for Word to open."""
    before = bad.read_bytes()

    def everything(plan):
        plan["document_title"]["new"] = "Course notes & <more>"
        plan["language"]["new"] = "en-US"
        plan["recolor_text"] = {"bbbbbb": "#595959"}
        for x in plan["paragraphs"]:
            if x["text"] in ("Important dates", "Details"):
                x["heading"] = 2
        for x in plan["pictures"]:
            if x["alt"] in ("", "image1.png"):
                x["new_alt"] = 'Blue square, "A" & B'
            else:
                x["decorative"] = True
        for x in plan["tables"]:
            x["header_row"] = True
        for x in plan["typed_lists"]:
            x["convert"] = True
    code, out, new = fix(tmp, bad, "fixed", everything)
    case("fix_docx: a full plan is applied", code == 0 and bool(json.loads(out)["written"]), out)
    case("fix_docx: the original is not changed", bad.read_bytes() == before)
    code, out = run([str(new), "--json"])
    f = levels(out)
    for rule in ("title", "language", "alt-text", "typed-list", "contrast"):
        case("fix_docx: %s passes afterwards" % rule, "FAIL" not in f.get(rule, {"FAIL"}), str(f.get(rule)))
    case("fix_docx: the bold line is a heading now", "fake-heading" not in f, str(f))
    xml = part(new)
    case("fix_docx: typed marks are gone, their text is not", "\u2022 first" not in xml and "first typed bullet" in xml
         and "1. typed" not in xml and "typed number two" in xml)
    case("fix_docx: a second fix finds nothing left to convert", True if fixer(new, "--export-plan", tmp / "again.json", "--force")[0] == 0
         and json.loads((tmp / "again.json").read_text(encoding="utf-8"))["typed_lists"] == [] else False)

    look = tmp / "look.docx"
    make_docx(look, p("Plain start.") + p("Section", rpr='<w:b/><w:sz w:val="26"/>') + p("Text.") + p("Another"))
    code, out, done = fix(tmp, look, "look-fixed", lambda plan: [x.update(heading=1) for x in plan["paragraphs"] if x["text"] in ("Section", "Another")])
    xml = part(done)
    section, another = (xml[xml.rfind("<w:p>", 0, xml.index(s)):xml.index(s)] for s in ("Section<", "Another<"))
    case("fix_docx: a heading keeps its look", code == 0 and 'w:val="Heading1"' in section and 'w:val="26"' in section and 'w:val="auto"' in section
         and 'w:val="22"' in another and '<w:b w:val="0"/>' in another, section + another)

    bare = tmp / "bare.docx"                            # no numbering part, no Heading 4 style, no title element
    make_docx(bare, p("- one") + p("- two") + p("a) x") + p("b) y") + p("3. alone") + p("Deep"), title=None)
    with zipfile.ZipFile(bare) as z:
        parts = {n: z.read(n) for n in z.namelist() if n != "word/numbering.xml"}
    parts["[Content_Types].xml"] = re.sub(rb'<Override PartName="/word/numbering.xml"[^>]*>', b"", parts["[Content_Types].xml"])
    parts["word/_rels/document.xml.rels"] = re.sub(rb'<Relationship Id="rIdNum"[^>]*>', b"", parts["word/_rels/document.xml.rels"])
    with zipfile.ZipFile(bare, "w") as z:
        for n, d in parts.items():
            z.writestr(n, d)

    def bare_plan(plan):
        plan["paragraphs"][-1]["heading"] = 4
        for x in plan["typed_lists"]:
            x["convert"] = True
    code, out, done2 = fix(tmp, bare, "bare-fixed", bare_plan)
    nums = part(done2, "word/numbering.xml")
    case("fix_docx: makes the numbering part and the style when they are missing", code == 0 and nums.count("<w:num ") == 2
         and "lowerLetter" in nums and "numbering" in part(done2, "word/_rels/document.xml.rels")
         and "numbering" in part(done2, "[Content_Types].xml") and 'w:styleId="Heading4"' in part(done2, "word/styles.xml"), out + nums)
    case("fix_docx: a lone typed number is left alone", "3. alone" in part(done2))

    for name, edit in (("no such paragraph", lambda x: x["paragraphs"].append({"p": 999, "heading": 1})),
                       ("level 9", lambda x: x["paragraphs"][0].update(heading=9)),
                       ("no such picture", lambda x: x["pictures"].append({"id": "word/document.xml#99", "new_alt": "x"})),
                       ("picture in another part", lambda x: x["pictures"].append({"id": "docProps/core.xml#0", "new_alt": "x"})),
                       ("no such table", lambda x: x["tables"].append({"id": 99, "header_row": True})),
                       ("alt and decorative", lambda x: x["pictures"][0].update(new_alt="x", decorative=True)),
                       ("a colour that is not there", lambda x: x.update(recolor_text={"123456": "000000"}))):
        code, out, never = fix(tmp, bad, "refused", edit)
        case("fix_docx: refused, nothing written: %s" % name, code == 1 and not never.exists(), out)
    plan = tmp / "stale.json"
    fixer(bad, "--export-plan", plan)
    case("fix_docx: a plan for another file is exit 2", fixer(look, "--plan", plan)[0] == 2)
    case("fix_docx: no overwriting without --force", fixer(bad, "--export-plan", plan)[0] == 2)
    # bad.docx has a malformed nested table that Word refuses, so Word gets a valid file with the same problems.
    valid = tmp / "valid.docx"
    make_docx(valid, p("Overview", rpr="<w:b/>") + p("Some text.") + picture(None, 1) + picture("image1.png", 2, anchor=True)
              + table([["Week", "Topic"], ["1", "Sets"]], header=False) + p("\u2022 one") + p("\u2022 two") + p("1. first") + p("2. second")
              + p("Important dates", rpr="<w:b/>") + p("Light grey.", rpr='<w:color w:val="BBBBBB"/>'), title=None, lang=False)

    def all_kinds(plan):
        everything(plan)
        plan["paragraphs"][0]["heading"] = 1
        plan["pictures"][1].update(new_alt=None, decorative=True)
    code, out, done3 = fix(tmp, valid, "valid-fixed", all_kinds)
    case("fix_docx: a valid file with every kind of fix passes check_docx --strict", code == 0 and "FAIL" not in run([str(done3), "--strict"])[1],
         out + run([str(done3), "--strict"])[1])
    return [done, done2, done3]


def word_processes():
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          "Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id }"],
                         capture_output=True, text=True).stdout
    return {int(x) for x in out.split() if x.strip().isdigit()}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="word-tests-"))
    try:
        good, bad = tmp / "good.docx", tmp / "bad.docx"
        make_docx(good, good_body(), links={"rIdL1": "https://www.example.edu/calendar"})
        make_docx(bad, bad_body(), title=None, lang=False,
                  links={"rIdL1": "https://www.example.edu/calendar",
                         "rIdL2": "https://www.example.edu/a/very/long/path/to/a/page.html"})

        code, out = run([str(good)])
        case("good document passes (exit 0)", code == 0, out)
        code, out = run([str(good), "--json"])
        f = levels(out)
        case("good document: no FAIL in any rule", all("FAIL" not in v for v in f.values()), str(f))
        case("good document: no WARN either", all("WARN" not in v for v in f.values()), str(f))

        code, out = run([str(bad), "--json"])
        f = levels(out)
        case("bad document fails (exit 1)", code == 1, out[-300:])
        for rule in ("title", "language", "headings", "alt-text", "table-header", "typed-list", "link-text",
                     "contrast", "content-control", "markers"):
            case("bad document: %s FAIL" % rule, "FAIL" in f.get(rule, set()), str(f.get(rule)))
        for rule in ("floating", "table-merged", "blank-spacing", "fake-heading", "link-url", "color-only",
                     "small-text", "placeholders"):
            case("bad document: %s WARN" % rule, "WARN" in f.get(rule, set()), str(f.get(rule)))
        data = json.loads(out)["results"][0]["results"]
        heads = next(r for r in data if r["rule"] == "headings" and r["level"] == "FAIL")
        case("skipped heading level is named", any("Heading 3 after Heading 1" in d for d in heads["details"]), str(heads))
        alts = next(r for r in data if r["rule"] == "alt-text" and r["level"] == "FAIL")
        case("alt text: missing and file-name alt both reported", len(alts["details"]) == 2, str(alts["details"]))

        code, out = run([str(bad), "--json", "--allow-markers"])
        f = levels(out)
        case("--allow-markers turns markers into INFO", f.get("markers") == {"INFO"}, str(f.get("markers")))

        code, out = run([str(good), "--lang", "de"])
        case("--lang de fails an en-US document", code == 1 and "expected de" in out, out[-200:])

        fb = tmp / "fallback.docx"
        make_docx(fb, p("Heading", "Heading1") + p("Plain paragraph.") + p("Loose text in an unrelated style.", "Loose"))
        code, out = run([str(fb), "--json"])
        f = levels(out)
        case("style not based on Normal: font-fallback WARN", "WARN" in f.get("font-fallback", set()), str(f))

        code, out = run([str(good), "--strict"])
        case("--strict on the good document still passes", code == 0, out[-300:])

        fixed = fix_tests(tmp, bad)

        quotes = tmp / "quotes.txt"
        quotes.write_text("# evidence for the checklist\n1: This week covers sets and relations.\n"
                          "Week Topic 1 Sets\n7 | This sentence is not in the document.\n", encoding="utf-8")
        code, out = run([str(good), "--quotes", str(quotes), "--json"])
        q = next(r for r in json.loads(out)["results"][0]["results"] if r["rule"] == "quotes")
        case("--quotes: found quotes pass, a missing one fails", q["level"] == "FAIL" and q["details"] ==
             ["This sentence is not in the document."] and q["message"].startswith("2 of 3"), str(q))
        quotes.write_text("This week covers \u201csets\u201d and relations.\n".replace("\u201csets\u201d", "sets"), encoding="utf-8")
        code, out = run([str(good), "--quotes", str(quotes)])
        case("--quotes: all found, exit 0", code == 0, out[-200:])
        code, out = run([str(good), "--quotes", str(tmp / "none.txt")])
        case("--quotes: missing quotes file exits 2", code == 2, out)

        ole = tmp / "protected.docx"
        ole.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 600)
        code, out = run([str(ole)])
        case("protected or old binary file: FAIL format, exit 1", code == 1 and "format" in out, out)
        old = tmp / "old.doc"
        old.write_bytes(b"\xd0\xcf\x11\xe0" + b"\x00" * 100)
        code, out = run([str(old)])
        case(".doc input: exit 2", code == 2, out)
        code, out = run([str(tmp / "missing.docx")])
        case("missing file: exit 2", code == 2, out)
        junk = tmp / "junk.docx"
        junk.write_text("not a zip")
        code, out = run([str(junk)])
        case("not a zip: exit 2", code == 2, out)

        # ---------------- export_pdf.ps1 (Windows with Word only)
        if "--no-word" in sys.argv or os.name != "nt":
            print("SKIP export_pdf.ps1 tests (--no-word or not Windows)")
        else:
            has_word = subprocess.run(["powershell", "-NoProfile", "-Command",
                                       "if ([Type]::GetTypeFromProgID('Word.Application')) { 'yes' } else { 'no' }"],
                                      capture_output=True, text=True).stdout.strip() == "yes"
            if not has_word:
                print("SKIP export_pdf.ps1 tests (Microsoft Word is not installed)")
            else:
                ps = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(EXPORT)]
                before = word_processes()
                out_pdf = tmp / "good.pdf"
                r = subprocess.run(ps + [str(good), str(out_pdf), "-Json", "-TimeoutSeconds", "120"],
                                   capture_output=True, text=True)
                case("export_pdf: exit 0 and a PDF written", r.returncode == 0 and out_pdf.is_file(), r.stdout + r.stderr)
                after = word_processes()
                case("export_pdf: no Word process of its own left running", not (after - before), str(after - before))
                if out_pdf.is_file():
                    try:
                        from pypdf import PdfReader
                        rd = PdfReader(str(out_pdf))
                        cat = rd.trailer["/Root"]
                        case("export_pdf: PDF is tagged (StructTreeRoot)", "/StructTreeRoot" in cat)
                        case("export_pdf: PDF has a language", "/Lang" in cat, str(cat.get("/Lang")))
                        case("export_pdf: PDF title comes from the document properties",
                             (rd.metadata or {}).get("/Title") == "Course notes, week 1", str(rd.metadata))
                    except ImportError:
                        print("SKIP PDF tag checks (pypdf not installed)")
                r = subprocess.run(ps + [str(good), str(out_pdf)], capture_output=True, text=True)
                case("export_pdf: refuses to overwrite without -Force (exit 2)", r.returncode == 2, r.stdout)
                ext = tmp / "external.docx"
                make_docx(ext, good_body(), links={"rIdL1": "https://www.example.edu/calendar"}, external_image=True)
                r = subprocess.run(ps + [str(ext), str(tmp / "external.pdf")], capture_output=True, text=True)
                case("export_pdf: refuses outside parts (exit 2)", r.returncode == 2 and "outside parts" in r.stdout, r.stdout)
                for n in fixed:
                    r = subprocess.run(ps + [str(n)], capture_output=True, text=True)
                    case("fix_docx: Word opens the corrected file (%s)" % n.stem, r.returncode == 0, r.stdout + r.stderr)
                r = subprocess.run(ps + [str(old)], capture_output=True, text=True)
                case("export_pdf: refuses a .doc (exit 2)", r.returncode == 2, r.stdout)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d/%d passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
