"""Writes what one job delivers: Report.docx, the register and the checkers' output.

Not run directly. Report.docx is made with the standard library and must pass
`tools/word/check_docx.py --strict`; the runner checks that before anything is uploaded.
Wording follows knowledge/limits.md: what was checked, with which tool, and what was not.
"""
import json
import zipfile
from xml.sax.saxutils import escape

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
# Everything a job may upload, with its type. The runner refuses any other name.
OUTPUTS = {"Report.docx": DOCX_MIME, "Details/accessibility-register.md": "text/markdown",
           "Details/checker-output.json": "application/json"}
CORRECTED = "Corrected files"
COPY_MIME = {".docx": DOCX_MIME, ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation"}

LABELS = {
    "alt-text": "images or objects without a usable description", "figure-alt": "figures without a description",
    "image-alt": "images without a description", "alt-quality": "descriptions that say nothing",
    "formula-alt": "formulas without a description",
    "title": "no document title", "document-title": "no page title", "slide-title": "slides without a title",
    "language": "no language set", "lang": "no language set", "html-has-lang": "no language set",
    "headings": "headings missing or out of order", "heading-start": "the first heading is not level 1",
    "heading-order": "heading levels skipped", "table-header": "tables without header cells",
    "table-headers": "tables without header cells", "typed-list": "lists typed by hand",
    "link-text": "vague link text", "link-name": "links with no text", "contrast": "low colour contrast",
    "color-contrast": "low colour contrast", "tagged": "untagged PDF", "text": "no readable text (a scan?)",
    "open": "the PDF cannot be opened properly", "placeholders": "leftover placeholders", "markers": "leftover notes",
    "duration": "captions with wrong times", "order": "captions out of order", "overlap": "captions that overlap",
    "empty": "empty captions", "button-name": "buttons with no name", "label": "form fields with no label",
    "external-request": "the page loads files from other sites",
}
NOT_CHECKED = [
    "Whether each description, heading and link says the right thing. The checks only see that it is there.",
    "The reading order, and how the files sound with a screen reader.",
    "Conformance to PDF/UA, and the Ally score in Canvas.",
    "Whether captions match what is said.",
]


def label(issue):
    return LABELS.get(issue["rule"]) or issue["message"].split(":")[0].strip()[:80]


def summary(results):
    """Counts for the e-mail and the report, from the files' results."""
    s = [r["status"] for r in results]
    return {"files": len(s), "pass": s.count("pass"), "issues": s.count("issues"), "not_checked": s.count("not checked")}


def count(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else many or one + "s")


# ---------------------------------------------------------------------- Word
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG = "http://schemas.openxmlformats.org/package/2006"
MAIN = "application/vnd.openxmlformats-officedocument.wordprocessingml."


def _clean(text):
    return escape("".join(c for c in str(text) if c in "\t" or ord(c) >= 32 and ord(c) not in (0xFFFE, 0xFFFF)
                          and not 0xD800 <= ord(c) <= 0xDFFF))


def _p(text, style=None, bold=False):
    return "<w:p>%s<w:r>%s<w:t xml:space=\"preserve\">%s</w:t></w:r></w:p>" % (
        '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else "",
        "<w:rPr><w:b/></w:rPr>" if bold else "", _clean(text))


def _table(header, rows, widths):
    def row(cells, head):
        return "<w:tr>%s%s</w:tr>" % (
            "<w:trPr><w:cantSplit/><w:tblHeader/></w:trPr>" if head else "<w:trPr><w:cantSplit/></w:trPr>",
            "".join('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/></w:tcPr>%s</w:tc>' % (w, _p(c, bold=head))
                    for c, w in zip(cells, widths)))
    edge = "".join('<w:%s w:val="single" w:sz="4" w:space="0" w:color="595959"/>' % e
                   for e in ("top", "left", "bottom", "right", "insideH", "insideV"))
    return ('<w:tbl><w:tblPr><w:tblW w:w="%d" w:type="dxa"/><w:tblBorders>%s</w:tblBorders>'
            '<w:tblLayout w:type="fixed"/><w:tblLook w:val="0020" w:firstRow="1"/></w:tblPr><w:tblGrid>%s</w:tblGrid>%s</w:tbl>' % (
                sum(widths), edge, "".join('<w:gridCol w:w="%d"/>' % w for w in widths),
                row(header, True) + "".join(row(r, False) for r in rows)))


def _styles():
    def heading(n, size):
        return ('<w:style w:type="paragraph" w:styleId="Heading%d"><w:name w:val="heading %d"/><w:basedOn w:val="Normal"/>'
                '<w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="240" w:after="80"/>'
                '<w:outlineLvl w:val="%d"/></w:pPr><w:rPr><w:b/><w:sz w:val="%d"/></w:rPr></w:style>' % (n, n, n - 1, size))
    return (XML + '<w:styles %s><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" '
            'w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="en-US"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr>'
            '<w:spacing w:after="80"/></w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>%s%s'
            '<w:style w:type="paragraph" w:styleId="ListBullet"><w:name w:val="List Bullet"/><w:basedOn w:val="Normal"/>'
            '<w:pPr><w:numPr><w:numId w:val="1"/></w:numPr><w:contextualSpacing/></w:pPr></w:style></w:styles>'
            % (W, heading(1, 32), heading(2, 26) + heading(3, 23)))


def write_docx(path, title, body, date):
    types = "".join('<Override PartName="%s" ContentType="%s"/>' % (n, t) for n, t in [
        ("/word/document.xml", MAIN + "document.main+xml"), ("/word/styles.xml", MAIN + "styles+xml"),
        ("/word/numbering.xml", MAIN + "numbering+xml"), ("/word/settings.xml", MAIN + "settings+xml"),
        ("/docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml")])
    parts = {
        "[Content_Types].xml": XML + '<Types xmlns="%s/content-types"><Default Extension="rels" ContentType='
        '"application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType='
        '"application/xml"/>%s</Types>' % (PKG, types),
        "_rels/.rels": XML + '<Relationships xmlns="%s/relationships"><Relationship Id="r1" Type="%s/officeDocument" '
        'Target="word/document.xml"/><Relationship Id="r2" Type="%s/relationships/metadata/core-properties" '
        'Target="docProps/core.xml"/></Relationships>' % (PKG, REL, PKG),
        "word/_rels/document.xml.rels": XML + '<Relationships xmlns="%s/relationships">%s</Relationships>' % (
            PKG, "".join('<Relationship Id="r%d" Type="%s/%s" Target="%s.xml"/>' % (i, REL, n, n)
                         for i, n in enumerate(("styles", "numbering", "settings"), 1))),
        "word/styles.xml": _styles(),
        "word/numbering.xml": XML + '<w:numbering %s><w:abstractNum w:abstractNumId="0"><w:multiLevelType '
        'w:val="hybridMultilevel"/><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText '
        'w:val="\u2022"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:lvl>'
        '</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>' % W,
        "word/settings.xml": XML + '<w:settings %s><w:compat><w:compatSetting w:name="compatibilityMode" w:uri='
        '"http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>' % W,
        "docProps/core.xml": XML + '<cp:coreProperties xmlns:cp="%s/metadata/core-properties" xmlns:dc='
        '"http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi='
        '"http://www.w3.org/2001/XMLSchema-instance"><dc:title>%s</dc:title><dc:language>en-US</dc:language>'
        '<dcterms:created xsi:type="dcterms:W3CDTF">%sT00:00:00Z</dcterms:created></cp:coreProperties>' % (
            PKG, _clean(title), date),
        "word/document.xml": XML + '<w:document %s><w:body>%s<w:sectPr><w:pgSz w:w="12240" w:h="15840"/><w:pgMar '
        'w:top="1080" w:right="1080" w:bottom="1080" w:left="1080" w:header="720" w:footer="720" w:gutter="0"/>'
        '</w:sectPr></w:body></w:document>' % (W, "".join(body)),
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, text)


# ---------------------------------------------------------------------- the three files
def main_problems(result, limit=4):
    if result["status"] == "not checked":
        return "Not checked: " + result["note"]
    fails, warns = ([i for i in result["issues"] if i["level"] == level] for level in ("FAIL", "WARN"))
    names = list(dict.fromkeys(label(i) for i in fails))
    text = "; ".join(names[:limit]) + ("; and %d more" % (len(names) - limit) if len(names) > limit else "")
    if warns:
        text += ("; " if text else "") + count(len(warns), "point") + " to look at"
    text = text[:1].upper() + text[1:] + "." if text else "None found."
    return (text + " " + result["note"]).strip()


def review(job, files, rows, here):
    """What a person looks over before `approve`: every change, next to where the files are."""
    path = {f["drive_id"]: f for f in files}
    lines = ["# Look over: job %s" % job["code"], "",
             "Open each pair. Read every description next to its picture. Then approve, or change the answers and apply again.", ""]
    for r in rows:
        d, f = r["data"], path[r["drive_id"]]
        lines += ["## %s %s" % (r["n"], f["path"]), "", "- Original: `%s`" % (here / "in" / f["local"]),
                  "- Corrected: `%s`" % (here / "out" / r["local"]) if r.get("local") else "- No corrected copy"]
        lines += ["- Change: " + x for x in d["changes"]] + ["- Question for the owner: " + x for x in d["questions"]]
        if d.get("after"):
            lines.append("- Still open: " + main_problems(d["after"], 20))
        lines.append("")
    return "\n".join(lines)


def write(out, job, files, date, fixes=None):
    """files: dicts from jobs.files, each with "result" as a dict for the checked ones.
    fixes: {drive_id: row of jobs.fixes} for the files that were corrected or have questions."""
    fixes = fixes or {}
    copies = {k: x["data"] for k, x in fixes.items() if x["local"]}
    out.mkdir(parents=True, exist_ok=True)
    (out / "Details").mkdir(exist_ok=True)
    checked = [f for f in files if f["handling"] == "check"]
    skipped = [f for f in files if f["handling"] == "skip"]
    s = summary([f["result"] for f in checked])
    s["corrected"] = len(copies)
    title = "Accessibility check: %s" % (job["folder_name"] or "shared folder")
    words = {"pass": "No problems found", "issues": "Needs work", "not checked": "Not checked"}

    def row(f):
        d = copies.get(f["drive_id"])
        if not d:
            return [f["path"], words[f["result"]["status"]], main_problems(f["result"])]
        return [f["path"], "Corrected copy", "Found: %s Still open: %s" % (main_problems(f["result"]), main_problems(d["after"]))]
    b = [_p(title, "Heading1"),
         _p("Draft report, %s, job %s. %s This lists what automatic checks found; "
            "it does not say whether the materials meet a standard." % (
                date, job["code"], "Your own files were not changed." if copies else "No file was changed.")),
         _p("Summary", "Heading2"),
         _p("%s checked." % count(s["files"], "file"), "ListBullet"),
         _p("%s with problems to fix." % count(s["issues"], "file"), "ListBullet"),
         _p("%s where the checks found no problems." % count(s["pass"], "file"), "ListBullet")]
    if s["not_checked"]:
        b.append(_p("%s that could not be checked." % count(s["not_checked"], "file"), "ListBullet"))
    if copies:
        b.append(_p('%s corrected; the copies are in "%s".' % (count(len(copies), "file"), CORRECTED), "ListBullet"))
    if skipped:
        b.append(_p("%s left out; the reasons are below." % count(len(skipped), "file"), "ListBullet"))
    if checked:
        b += [_p("Files", "Heading2"),
              _table(["File", "Result", "Main problems"],
                     [row(f) for f in checked],
                     [3400, 1500, 5180])]
    if copies:
        b += [_p("Please look over the corrected copies", "Heading2"),
              _p("They are drafts. The wording is the same as in your files. An AI model proposed the changes and a person looked "
                 "them over, but you know the material best.")]
        for f in checked:
            d = copies.get(f["drive_id"])
            if d:
                b.append(_p(f["path"], "Heading3"))
                b += [_p(x[:1].upper() + x[1:], "ListBullet") for x in d["changes"]]
    asked = [(f["path"], x) for f in checked for x in fixes.get(f["drive_id"], {"data": {}})["data"].get("questions", [])]
    if asked:
        b += [_p("Questions for you", "Heading2")] + [_p("%s: %s" % x, "ListBullet") for x in asked]
    if skipped:
        b.append(_p("Left out", "Heading2"))
        b += [_p("%s: %s." % (f["path"], f["reason"]), "ListBullet") for f in skipped]
    b.append(_p("What was not checked", "Heading2"))
    b += [_p(t, "ListBullet") for t in NOT_CHECKED]
    b += [_p("Next", "Heading2"),
          _p("The Details folder lists every finding, file by file. You can stop sharing the folder now.")]
    write_docx(out / "Report.docx", title, b, date)

    def cell(text):
        return str(text).replace("|", "\\|").replace("\n", " ")
    lines = ["# Accessibility register: %s" % cell(job["folder_name"]), "",
             "Job %s, %s. Automatic checks%s." % (job["code"], date, "; corrected copies are drafts, the originals were not changed"
                                                  if copies else " only; no file was changed"), "",
             "## Items", "", "| # | Item | Format | Baseline | Status | Evidence |", "|---|---|---|---|---|---|"]
    for n, f in enumerate(files, 1):
        ext = f["path"].rpartition(".")[2] if "." in f["path"] else ""
        if f["handling"] == "check":
            r = f["result"]
            fails = sum(i["level"] == "FAIL" for i in r["issues"])
            row_ = [n, f["path"], ext, "%s: %s" % (r["tool"] or "no tool", r["status"] if r["status"] != "issues"
                                                  else count(fails, "problem")), "to do" if r["status"] != "pass" else
                   "look over", "checker-output.json"]
            if f["drive_id"] in copies:
                after = copies[f["drive_id"]]["after"]
                row_[4:] = ["corrected copy, %s" % (after["status"] if after["status"] != "issues" else count(
                    sum(i["level"] == "FAIL" for i in after["issues"]), "problem") + " left"), "checker-output.json, " + fixes[f["drive_id"]]["upload"]]
        else:
            row_ = [n, f["path"], ext, "", {"skip": "left out", "unpacked": "unpacked"}.get(
                f["handling"], "used by other files"), f["reason"]]
        lines.append("| %s |" % " | ".join(cell(c) for c in row_))
    lines += ["", "## Not checked", ""] + ["- " + t for t in NOT_CHECKED] + [""]
    (out / "Details" / "accessibility-register.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
    data = {"job": job["code"], "date": date,
            "files": [{"path": f["path"], "sha256": f["sha256"], **f["result"],
                       **({"corrected": {"path": fixes[f["drive_id"]]["upload"], "sha256": fixes[f["drive_id"]]["sha256"],
                                         "changes": copies[f["drive_id"]]["changes"], "after": copies[f["drive_id"]]["after"]}}
                          if f["drive_id"] in copies else {})} for f in checked]}
    (out / "Details" / "checker-output.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n",
                                                         encoding="utf-8", newline="\n")
    return s
