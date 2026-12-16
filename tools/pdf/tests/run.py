#!/usr/bin/env python3
"""Tests for tools/pdf: builds tiny synthetic PDFs with pypdf, runs each tool, prints PASS/FAIL.

    python tools/pdf/tests/run.py            # exit 0 only if every case passes
    python tools/pdf/tests/run.py --keep     # keep the generated PDFs (path printed)

Needs only Python 3.10+ and pypdf. No TeX, browser or network.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.generic import (ArrayObject, BooleanObject, DecodedStreamObject, DictionaryObject,
                           NameObject, NumberObject, TextStringObject)

TOOLS = Path(__file__).resolve().parent.parent
PY = sys.executable


def esc(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build(path, blocks=(), *, tagged=True, lang="en-US", title="Synthetic test document",
          display_title=True, rolemap=None, pages=1, image_pages=(), untagged_pages=()):
    """Write a small PDF.

    blocks: dicts {role, text?, alt?, actual?, page?, kids?}. A block with text is a leaf with
    one marked-content item; a block with kids is a grouping element (e.g. Table > TR > TH).
    image_pages: pages drawn as one image and no text (a "scan").
    untagged_pages: pages with text outside any tag.
    """
    w = PdfWriter()
    font = w._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
        NameObject("/BaseFont"): NameObject("/Helvetica"),
        NameObject("/Encoding"): NameObject("/WinAnsiEncoding")}))
    image = DecodedStreamObject()
    image.set_data(b"\x80\x80\x80")
    image.update({NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"),
                  NameObject("/Width"): NumberObject(1), NameObject("/Height"): NumberObject(1),
                  NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                  NameObject("/BitsPerComponent"): NumberObject(8)})
    image_ref = w._add_object(image)
    page_objs = []
    for _ in range(pages):
        p = w.add_blank_page(612, 792)
        p[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
            NameObject("/XObject"): DictionaryObject({NameObject("/Im1"): image_ref})})
        page_objs.append(p)

    streams = {i: [] for i in range(pages)}
    y = {i: 740 for i in range(pages)}
    mcid = {i: 0 for i in range(pages)}
    parent_nums = {i: [] for i in range(pages)}
    root_tree = DictionaryObject({NameObject("/Type"): NameObject("/StructTreeRoot")})
    root_ref = w._add_object(root_tree)
    doc = DictionaryObject({NameObject("/Type"): NameObject("/StructElem"), NameObject("/S"): NameObject("/Document"),
                            NameObject("/P"): root_ref, NameObject("/K"): ArrayObject()})
    doc_ref = w._add_object(doc)

    def add(block, parent, parent_ref):
        pg = block.get("page", 0)
        el = DictionaryObject({NameObject("/Type"): NameObject("/StructElem"),
                               NameObject("/S"): NameObject("/" + block["role"]),
                               NameObject("/P"): parent_ref,
                               NameObject("/Pg"): page_objs[pg].indirect_reference})
        for key, pdfkey in (("alt", "/Alt"), ("actual", "/ActualText")):
            if key in block:
                el[NameObject(pdfkey)] = TextStringObject(block[key])
        ref = w._add_object(el)
        parent["/K"].append(ref)
        if "kids" in block:
            el[NameObject("/K")] = ArrayObject()
            for kid in block["kids"]:
                add(dict(kid, page=pg), el, ref)
        else:
            m = mcid[pg]
            mcid[pg] += 1
            el[NameObject("/K")] = NumberObject(m)
            parent_nums[pg].append(ref)
            text = block.get("text", "")
            streams[pg].append(f"/{block['role']} <</MCID {m}>> BDC BT /F1 11 Tf 72 {y[pg]} Td ({esc(text)}) Tj ET EMC")
            y[pg] -= 18

    if tagged:
        for b in blocks:
            add(b, doc, doc_ref)
    else:
        for b in blocks:
            pg = b.get("page", 0)
            texts = [b.get("text", "")] + [k.get("text", "") for k in b.get("kids", [])]
            for t in texts:
                streams[pg].append(f"BT /F1 11 Tf 72 {y[pg]} Td ({esc(t)}) Tj ET")
                y[pg] -= 18
    for pg in image_pages:
        streams[pg] = ["q 400 0 0 500 100 150 cm /Im1 Do Q"]
    for pg in untagged_pages:
        streams[pg].append(f"BT /F1 11 Tf 72 100 Td (Untagged footer text on this page) Tj ET")
    for i, p in enumerate(page_objs):
        s = DecodedStreamObject()
        s.set_data("\n".join(streams[i]).encode("latin-1"))
        p[NameObject("/Contents")] = w._add_object(s)

    cat = getattr(w, "root_object", None) or w._root_object
    if tagged:
        root_tree[NameObject("/K")] = ArrayObject([doc_ref])
        nums = ArrayObject()
        for i, refs in parent_nums.items():
            if refs:
                page_objs[i][NameObject("/StructParents")] = NumberObject(i)
                page_objs[i][NameObject("/Tabs")] = NameObject("/S")
                nums.extend([NumberObject(i), ArrayObject(refs)])
        root_tree[NameObject("/ParentTree")] = w._add_object(DictionaryObject({NameObject("/Nums"): nums}))
        root_tree[NameObject("/ParentTreeNextKey")] = NumberObject(pages)
        if rolemap:
            root_tree[NameObject("/RoleMap")] = DictionaryObject(
                {NameObject("/" + k): NameObject("/" + v) for k, v in rolemap.items()})
        cat[NameObject("/StructTreeRoot")] = root_ref
        cat[NameObject("/MarkInfo")] = DictionaryObject({NameObject("/Marked"): BooleanObject(True)})
    if lang:
        cat[NameObject("/Lang")] = TextStringObject(lang)
    if display_title:
        cat[NameObject("/ViewerPreferences")] = DictionaryObject({NameObject("/DisplayDocTitle"): BooleanObject(True)})
    if title:
        w.add_metadata({"/Title": title})
    with open(path, "wb") as fh:
        w.write(fh)
    return path


GOOD = [
    {"role": "H1", "text": "Averages and spread"},
    {"role": "P", "text": "The mean of a list of numbers is their sum divided by their count."},
    {"role": "Formula", "text": "x = (a + b) / 2", "alt": "x equals a plus b, over 2"},
    {"role": "H2", "text": "An example"},
    {"role": "Figure", "text": "[chart]", "alt": "Bar chart of three groups with heights 2, 5 and 3."},
    {"role": "Table", "kids": [
        {"role": "TR", "kids": [{"role": "TH", "text": "Group"}, {"role": "TH", "text": "Mean"}]},
        {"role": "TR", "kids": [{"role": "TD", "text": "A"}, {"role": "TD", "text": "2.8"}]}]},
]
BAD = [
    {"role": "H2", "text": "Starts at level two"},
    {"role": "H4", "text": "Skips a level"},
    {"role": "P", "text": "TODO write this paragraph"},
    {"role": "Figure", "text": "[picture]"},
    {"role": "Figure", "text": "[picture]", "alt": "Alternative text missing!"},
    {"role": "Figure", "text": "[picture]", "alt": "chart-03.png"},
    {"role": "Formula", "text": "y = mx + b"},
    {"role": "Table", "kids": [{"role": "TR", "kids": [{"role": "TD", "text": "1"}, {"role": "TD", "text": "2"}]}]},
]
CHROME_LIKE = [
    {"role": "H1", "text": "Slide one"},
    {"role": "P", "kids": [{"role": "Span", "text": "The mean is"},
                           {"role": "Figure", "text": "x = sum/n",
                            "alt": "Mathematical expression: x bar equals the sum of the x i over n"}]},
    {"role": "Figure", "kids": [{"role": "Figure", "text": "[img]", "alt": "A dot plot with five dots between 1 and 5."}]},
    {"role": "H1", "text": "Slide two"},
    {"role": "P", "text": "More prose on the second slide."},
]
ORIGINAL_TEXT = [
    {"role": "P", "text": "The quick brown fox jumps over the lazy dog near the river bank today."},
    {"role": "P", "text": "Every student should compute the mean and the median of the sample."},
    {"role": "P", "text": "Standard deviation measures how far the values spread around the mean."},
    {"role": "P", "text": "Outliers can move the mean a long way while the median barely changes."},
]


def run(tool, *args):
    proc = subprocess.run([PY, str(TOOLS / tool), *map(str, args)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode, proc.stdout + proc.stderr


def check_json(pdf, *extra):
    code, out = run("check_pdf.py", pdf, "--json", *extra)
    data = json.loads(out[out.index("{"):])
    return code, {c["id"]: c for c in data["files"][0]["checks"]}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--keep", action="store_true")
    opts = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="pdf-tools-test-"))
    results = []

    def case(name, fn):
        try:
            ok, detail = fn()
        except Exception as exc:  # noqa: BLE001
            ok, detail = False, f"{exc.__class__.__name__}: {exc}"
        results.append(ok)
        print(f"{'PASS' if ok else 'FAIL'}  {name}" + ("" if ok else f"\n      {detail[:600]}"))

    good = build(tmp / "good.pdf", GOOD)
    bad = build(tmp / "bad.pdf", BAD, lang=None, title="lecture3.dvi", display_title=False)
    untagged = build(tmp / "untagged.pdf", GOOD, tagged=False, lang=None, title=None)
    scan = build(tmp / "scan.pdf", [], tagged=False, pages=2, image_pages=(0, 1))
    mapped = build(tmp / "mapped.pdf", [{"role": "section", "text": "Intro"},
                                        {"role": "subsection", "text": "Part"},
                                        {"role": "text", "text": "Body text of the section."}],
                   rolemap={"section": "H1", "subsection": "H2", "text": "P"})
    noheads = build(tmp / "noheads.pdf", [{"role": "P", "text": f"Page {i + 1} text only.", "page": i}
                                          for i in range(3)], pages=3)
    chrome = build(tmp / "chrome.pdf", CHROME_LIKE)
    orig = build(tmp / "orig.pdf", ORIGINAL_TEXT, tagged=False)
    same = build(tmp / "same.pdf", ORIGINAL_TEXT)
    dropped = build(tmp / "dropped.pdf", [b for i, b in enumerate(ORIGINAL_TEXT) if i != 2])
    extra = build(tmp / "extra.pdf", ORIGINAL_TEXT + [
        {"role": "P", "text": "This sentence was invented by the transcriber and is not in the source."}])
    partly = build(tmp / "partly.pdf", [{"role": "P", "text": "Tagged text on page one."}], pages=2,
                   untagged_pages=(1,))

    # ---- check_pdf.py
    def t_good():
        code, c = check_json(good)
        bad_ids = [k for k, v in c.items() if v["status"] == "fail"]
        return code == 0 and not bad_ids, f"exit {code}, failing {bad_ids}"
    case("check_pdf: a well-tagged PDF passes", t_good)

    def t_bad():
        code, c = check_json(bad)
        want = {"lang": "fail", "title": "warn", "display-title": "warn", "heading-start": "fail",
                "heading-order": "fail", "figure-alt": "fail", "alt-quality": "fail",
                "formula-alt": "fail", "table-headers": "fail", "placeholders": "warn"}
        wrong = {k: c.get(k, {}).get("status") for k, v in want.items() if c.get(k, {}).get("status") != v}
        return code == 1 and not wrong, f"exit {code}, unexpected {wrong}"
    case("check_pdf: each planted problem is reported", t_bad)

    def t_untagged():
        code, c = check_json(untagged)
        return (code == 1 and c["tagged"]["status"] == "fail" and c["title"]["status"] == "fail"
                and c["text"]["status"] == "pass"), f"exit {code} {c['tagged']}"
    case("check_pdf: an untagged PDF fails 'tagged' and 'title'", t_untagged)

    def t_scan():
        code, c = check_json(scan)
        return code == 1 and c["text"]["status"] == "fail", f"exit {code} {c['text']}"
    case("check_pdf: an image-only PDF fails the text check", t_scan)

    def t_rolemap():
        code, c = check_json(mapped)
        return code == 0 and "H1 1, H2 1" in c["headings"]["detail"], f"exit {code} {c['headings']}"
    case("check_pdf: custom tags resolve through the RoleMap", t_rolemap)

    def t_noheads():
        code, c = check_json(noheads)
        return code == 1 and c["headings"]["status"] == "fail", f"exit {code} {c['headings']}"
    case("check_pdf: three pages without headings fail", t_noheads)

    def t_partly():
        code, c = check_json(partly)
        return c["page-tags"]["status"] == "warn" and "2" in c["page-tags"]["detail"], f"{c['page-tags']}"
    case("check_pdf: a page whose text is outside the tags is reported", t_partly)

    def t_strict():
        code, _ = run("check_pdf.py", bad.with_name("good.pdf"), "--strict")
        return code == 1, f"exit {code} (Helvetica is not embedded, so --strict must fail)"
    case("check_pdf: --strict turns warnings into failures", t_strict)

    def t_usage():
        code, out = run("check_pdf.py", tmp / "missing.pdf")
        return code == 2, f"exit {code}: {out}"
    case("check_pdf: a missing file is a usage error (exit 2)", t_usage)

    def t_pages():
        code, out = run("check_pdf.py", good, "--pages")
        return code == 0 and "page  chars" in out, out
    case("check_pdf: --pages prints a per-page summary", t_pages)

    # ---- structdump.py
    def t_dump():
        code, out = run("structdump.py", mapped, "--text")
        return code == 0 and "section [H1]" in out and "Body text" in out, out
    case("structdump: prints mapped roles and element text", t_dump)

    def t_dump_untagged():
        code, out = run("structdump.py", untagged)
        return code == 1 and "untagged" in out, out
    case("structdump: reports an untagged PDF (exit 1)", t_dump_untagged)

    def t_dump_roles():
        code, out = run("structdump.py", good, "--roles", "Figure,Formula")
        return code == 0 and "Bar chart of three groups" in out and "x equals a plus b" in out, out
    case("structdump: --roles lists figures and formulas with descriptions", t_dump_roles)

    # ---- fix_tags.py
    def t_fix_dry():
        out_pdf = tmp / "chrome-fixed.pdf"
        code, out = run("fix_tags.py", chrome, "--formula-prefix", "Mathematical expression: ",
                        "--single-h1", "--unwrap-figures", "-o", out_pdf)
        return code == 0 and "dry run" in out and not out_pdf.exists(), out
    case("fix_tags: dry run writes nothing", t_fix_dry)

    def t_fix_go():
        out_pdf = tmp / "chrome-fixed.pdf"
        before = check_json(chrome)[1]
        code, out = run("fix_tags.py", chrome, "--formula-prefix", "Mathematical expression: ",
                        "--single-h1", "--unwrap-figures", "--title", "Slides: averages", "-o", out_pdf, "--go")
        if code != 0 or not out_pdf.exists():
            return False, out
        after_code, after = check_json(out_pdf)
        a = PdfReader(str(chrome)).pages[0].get_contents().get_data()
        b = PdfReader(str(out_pdf)).pages[0].get_contents().get_data()
        ok = (before["figure-alt"]["status"] == "fail" and after_code == 0 and a == b
              and "H1 1, H2 1" in after["headings"]["detail"] and "1 formulas" in after["formula-alt"]["detail"])
        return ok, f"{out}\nafter: {after_code} {after['headings']} {after['formula-alt']}"
    case("fix_tags: Chrome-style PDF repaired, page content byte-identical", t_fix_go)

    def t_alts_roundtrip():
        alts = tmp / "alts.json"
        code, out = run("fix_tags.py", bad, "--export-alts", alts)
        data = json.loads(alts.read_text(encoding="utf-8"))
        for item in data["items"]:
            if item["role"] == "Figure":
                item["new_alt"] = f"A labelled diagram number {item['index']} showing two connected boxes."
            if item["role"] == "Formula":
                item["new_alt"] = "y equals m x plus b"
        alts.write_text(json.dumps(data), encoding="utf-8")
        out_pdf = tmp / "bad-fixed.pdf"
        code, out = run("fix_tags.py", bad, "--alts", alts, "-o", out_pdf, "--go")
        _, c = check_json(out_pdf)
        ok = (code == 0 and c["figure-alt"]["status"] == "pass" and c["formula-alt"]["status"] == "pass"
              and c["alt-quality"]["status"] == "pass")
        return ok, f"{out}\n{c['figure-alt']} {c['alt-quality']}"
    case("fix_tags: --export-alts then --alts sets every description", t_alts_roundtrip)

    def t_alts_mismatch():
        alts = tmp / "wrong.json"
        alts.write_text(json.dumps({"items": [{"role": "Figure", "index": 1, "alt": "something else",
                                               "new_alt": "A new description of the figure."}]}), encoding="utf-8")
        code, out = run("fix_tags.py", good, "--alts", alts, "-o", tmp / "never.pdf", "--go")
        return code == 1 and not (tmp / "never.pdf").exists(), out
    case("fix_tags: an alts file from another PDF is refused", t_alts_mismatch)

    def t_fix_untagged():
        code, out = run("fix_tags.py", untagged, "--single-h1")
        return code == 1 and "untagged" in out, out
    case("fix_tags: refuses to retag an untagged PDF", t_fix_untagged)

    def t_fix_props_untagged():
        out_pdf = tmp / "untagged-props.pdf"
        code, out = run("fix_tags.py", untagged, "--lang", "en-US", "--title", "Real title", "-o", out_pdf, "--go")
        _, c = check_json(out_pdf)
        return code == 0 and c["lang"]["status"] == "pass" and c["title"]["status"] == "pass", out
    case("fix_tags: sets language and title even on an untagged PDF", t_fix_props_untagged)

    # ---- fidelity.py
    def t_fid_same():
        code, out = run("fidelity.py", orig, same, "--engine", "pypdf")
        return code == 0 and "PASS" in out, out
    case("fidelity: identical text passes", t_fid_same)

    def t_fid_dropped():
        code, out = run("fidelity.py", orig, dropped, "--engine", "pypdf")
        return code == 1 and "standard deviation measures" in out, out
    case("fidelity: a dropped sentence is reported", t_fid_dropped)

    def t_fid_added():
        code, out = run("fidelity.py", orig, extra, "--engine", "pypdf")
        code2, _ = run("fidelity.py", orig, extra, "--engine", "pypdf", "--strict")
        return code == 0 and code2 == 1 and "invented by the transcriber" in out, out
    case("fidelity: added text is listed (a failure only with --strict)", t_fid_added)

    def t_fid_phrases():
        phrases = tmp / "phrases.txt"
        phrases.write_text("compute the mean and the median\nthis phrase is absent\n", encoding="utf-8")
        code, out = run("fidelity.py", orig, same, "--engine", "pypdf", "--phrases", phrases)
        return code == 1 and "1 of 2 found" in out and "this phrase is absent" in out, out
    case("fidelity: --phrases reports a missing phrase", t_fid_phrases)

    passed = sum(results)
    print(f"\n{passed} of {len(results)} cases pass.")
    if opts.keep:
        print(f"test files kept in {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
