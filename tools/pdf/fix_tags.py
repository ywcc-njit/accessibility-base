#!/usr/bin/env python3
"""fix_tags.py - repair the document properties and tag descriptions of an already-tagged PDF.

Usage:
    python fix_tags.py IN.pdf [--lang en-US] [--title "Week 3 notes"] [--display-doc-title]
                       [--formula-prefix "Mathematical expression: "] [--single-h1]
                       [--unwrap-figures] [--alts alts.json] [-o OUT.pdf | --in-place] [--go]
    python fix_tags.py IN.pdf --export-alts alts.json      # write descriptions out for editing

What it does (each only when asked):
  --lang            set the document language (/Lang)
  --title           set the title (Info, and XMP dc:title when present) and DisplayDocTitle
  --display-doc-title  make viewers show the title instead of the file name
  --formula-prefix  retag Figures whose /Alt starts with this prefix as Formula, with the rest
                    of the text as /Alt and /ActualText. This is the Chrome/Edge route: an
                    HTML page marks math as role="img" aria-label="Mathematical expression: ...",
                    the browser prints it as a Figure, and this turns it into a Formula.
  --single-h1       keep the first H1 and make every later H1 an H2 (browser-printed slide
                    decks give every slide an H1)
  --unwrap-figures  an HTML <figure> around an <img alt="..."> prints as a Figure with no
                    /Alt holding the described Figure; retag the empty wrapper as Div
  --export-alts     write every Figure and Formula description to a JSON file. Figures and
                    undescribed formulas get one entry each; described formulas are grouped by
                    their current text, so a formula used ten times is described once.
  --alts            apply the "new_alt" values of an edited export. Entries are matched by
                    role and current text (and by position for single entries); a mismatch
                    stops the run, so an export from another version of the PDF cannot be
                    applied by mistake.

Safety: dry run unless --go. The output keeps every page's content stream byte for byte; the
tool checks this after writing and fails if anything visible could have changed. Default
output is IN-fixed.pdf; --in-place replaces IN.pdf.

What it cannot do: tag an untagged PDF, fix reading order, split or merge structure, or judge
whether a description is right. Re-check the result with check_pdf.py.

Exit status: 0 done (or dry run planned), 1 a problem (mismatched alts file, failed
verification), 2 usage or input error.
"""
from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from xml.sax.saxutils import escape

try:
    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import (ArrayObject, BooleanObject, DictionaryObject, IndirectObject,
                               NameObject, TextStringObject)
except ImportError:  # pragma: no cover
    sys.stderr.write("fix_tags.py needs pypdf: pip install -r requirements.txt\n")
    sys.exit(2)

logging.getLogger("pypdf").setLevel(logging.ERROR)

STANDARD = {
    "Document", "Part", "Art", "Sect", "Div", "BlockQuote", "Caption", "TOC", "TOCI", "Index",
    "NonStruct", "Private", "P", "H", "H1", "H2", "H3", "H4", "H5", "H6", "L", "LI", "Lbl",
    "LBody", "Table", "TR", "TH", "TD", "THead", "TBody", "TFoot", "Span", "Quote", "Note",
    "Reference", "BibEntry", "Code", "Link", "Annot", "Ruby", "RB", "RT", "RP", "Warichu", "WT",
    "WP", "Figure", "Formula", "Form",
}


def res(o):
    while isinstance(o, IndirectObject):
        o = o.get_object()
    return o


def text_of(o):
    o = res(o)
    return "" if o is None else str(o).strip()


def elements(root, page_numbers):
    """Structure elements in document order: (node, resolved role, page)."""
    tree = res(root.get("/StructTreeRoot"))
    if not isinstance(tree, DictionaryObject):
        return []
    rm = res(tree.get("/RoleMap"))
    rolemap = {str(k)[1:]: str(res(v))[1:] for k, v in rm.items()} if isinstance(rm, DictionaryObject) else {}

    def resolve(raw):
        role, seen = raw, set()
        while role not in STANDARD and role in rolemap and role not in seen:
            seen.add(role)
            role = rolemap[role]
        return role

    out, visited = [], set()
    stack = [(tree.get("/K"), None)]
    while stack:
        k, page = stack.pop()
        if isinstance(k, IndirectObject):
            if k.idnum in visited:
                continue
            visited.add(k.idnum)
        node = res(k)
        if isinstance(node, ArrayObject):
            stack.extend((kid, page) for kid in reversed(node))
            continue
        if not isinstance(node, DictionaryObject) or "/S" not in node:
            continue
        pg = node.get("/Pg")
        if isinstance(pg, IndirectObject):
            page = page_numbers.get(pg.idnum, page)
        if page is None:
            kids = res(node.get("/K"))
            for kid in (kids if isinstance(kids, ArrayObject) else [kids]):
                kid = res(kid)
                if isinstance(kid, DictionaryObject) and isinstance(kid.get("/Pg"), IndirectObject):
                    page = page_numbers.get(kid.get("/Pg").idnum)
                    break
        out.append((node, resolve(str(node["/S"])[1:]), page))
        if node.get("/K") is not None:
            stack.append((node.get("/K"), page))
    return out


def elements_below(node, els):
    """The structure elements inside node (from the document-order list)."""
    ids = set()
    todo = [node.get("/K")]
    while todo:
        k = todo.pop()
        r = res(k)
        if isinstance(r, ArrayObject):
            todo.extend(r)
        elif isinstance(r, DictionaryObject) and "/S" in r:
            ids.add(id(r))
            if r.get("/K") is not None:
                todo.append(r.get("/K"))
    return [e for e in els if id(e[0]) in ids]


def export_alts(els):
    items, grouped = [], defaultdict(lambda: {"count": 0, "pages": set()})
    fig_i = form_i = 0
    for node, role, page in els:
        if role == "Figure":
            fig_i += 1
            items.append({"role": "Figure", "index": fig_i, "page": page,
                          "alt": text_of(node.get("/Alt")), "new_alt": ""})
        elif role == "Formula":
            form_i += 1
            alt = text_of(node.get("/Alt")) or text_of(node.get("/ActualText"))
            if not alt:
                items.append({"role": "Formula", "index": form_i, "page": page, "alt": "", "new_alt": ""})
            else:
                g = grouped[alt]
                g["count"] += 1
                if page:
                    g["pages"].add(page)
    for alt, g in grouped.items():
        items.append({"role": "Formula", "alt": alt, "count": g["count"],
                      "pages": sorted(g["pages"]), "new_alt": ""})
    return items


def apply_alts(els, items, log):
    """Set /Alt from items with a non-empty new_alt. Returns (counts, errors)."""
    by_role = {"Figure": [], "Formula": []}
    for node, role, page in els:
        if role in by_role:
            by_role[role].append(node)
    done, errors = Counter(), []
    for item in items:
        new = (item.get("new_alt") or "").strip()
        role = item.get("role")
        if not new or role not in by_role:
            continue
        old = (item.get("alt") or "").strip()
        if "index" in item:
            i = int(item["index"]) - 1
            if not 0 <= i < len(by_role[role]):
                errors.append(f"{role} #{item['index']} does not exist in this PDF")
                continue
            node = by_role[role][i]
            cur = text_of(node.get("/Alt")) or (text_of(node.get("/ActualText")) if role == "Formula" else "")
            if cur != old:
                errors.append(f"{role} #{item['index']}: current text {cur[:50]!r} is not {old[:50]!r}")
                continue
            targets = [node]
        else:
            targets = [n for n in by_role[role]
                       if (text_of(n.get("/Alt")) or (text_of(n.get("/ActualText")) if role == "Formula" else "")) == old]
            if not targets:
                errors.append(f"{role} with text {old[:60]!r} not found")
                continue
            if item.get("count") and int(item["count"]) != len(targets):
                log.append(f"note: {role} {old[:40]!r} found {len(targets)} times, export said {item['count']}")
        for node in targets:
            node[NameObject("/Alt")] = TextStringObject(new)
            if role == "Formula" and "/ActualText" in node:
                node[NameObject("/ActualText")] = TextStringObject(new)
            done[role] += 1
    return done, errors


def set_xmp_title(root, title):
    meta = res(root.get("/Metadata"))
    if meta is None or not hasattr(meta, "get_data"):
        return False
    data = meta.get_data().decode("utf-8", "replace")
    block = re.search(r"<dc:title>(.*?)</dc:title>", data, re.S)
    if not block:
        return False
    inner = re.sub(r"(<rdf:li[^>]*>)(.*?)(</rdf:li>)", lambda m: m.group(1) + escape(title) + m.group(3),
                   block.group(1), flags=re.S)
    meta.set_data((data[: block.start(1)] + inner + data[block.end(1):]).encode("utf-8"))
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Repair document properties and tag descriptions of a tagged PDF.")
    ap.add_argument("pdf", type=Path)
    ap.add_argument("-o", "--output", type=Path, help="output file (default IN-fixed.pdf)")
    ap.add_argument("--in-place", action="store_true", help="replace the input file")
    ap.add_argument("--go", action="store_true", help="write the output (otherwise a dry run)")
    ap.add_argument("--lang", help="set /Lang, e.g. en-US")
    ap.add_argument("--title", help="set the document title")
    ap.add_argument("--display-doc-title", action="store_true", help="set DisplayDocTitle true")
    ap.add_argument("--formula-prefix", help='retag Figures whose /Alt starts with this, e.g. "Mathematical expression: "')
    ap.add_argument("--single-h1", action="store_true", help="make every H1 after the first an H2")
    ap.add_argument("--unwrap-figures", action="store_true",
                    help="retag an undescribed Figure that only wraps a described Figure as Div")
    ap.add_argument("--export-alts", type=Path, metavar="JSON", help="write Figure/Formula descriptions for editing")
    ap.add_argument("--alts", type=Path, metavar="JSON", help="apply new_alt values from an edited export")
    ap.add_argument("--json", action="store_true", help="print the summary as JSON")
    opts = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass

    if not opts.pdf.is_file():
        sys.stderr.write(f"no such file: {opts.pdf}\n")
        return 2
    if opts.in_place and opts.output:
        sys.stderr.write("use either -o or --in-place, not both\n")
        return 2
    try:
        reader = PdfReader(str(opts.pdf), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            sys.stderr.write("the PDF is password-protected\n")
            return 2
        writer = PdfWriter(clone_from=reader)
        header = reader.pdf_header  # keep the version; pypdf would otherwise write %PDF-1.3
        if isinstance(writer.pdf_header, bytes) and isinstance(header, str):
            header = header.encode("ascii")  # older pypdf keeps the writer's header as bytes
        writer.pdf_header = header
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"cannot read {opts.pdf}: {exc}\n")
        return 2

    root = getattr(writer, "root_object", None) or writer._root_object  # pypdf < 5 has no root_object
    pages = {p.indirect_reference.idnum: i for i, p in enumerate(writer.pages, 1)}
    els = elements(root, pages)
    log, summary, problems = [], {}, []
    tagged = bool(els)

    if opts.export_alts:
        items = export_alts(els)
        opts.export_alts.write_text(json.dumps(
            {"file": opts.pdf.name,
             "how": "Fill in new_alt for the entries to change, leave the rest empty, then run "
                    "fix_tags.py PDF --alts THIS.json --go. Do not edit alt, index or role.",
             "items": items}, indent=1, ensure_ascii=False), encoding="utf-8")
        log.append(f"wrote {len(items)} entries to {opts.export_alts}")
        summary["exported"] = len(items)

    if opts.lang:
        old = text_of(root.get("/Lang"))
        if old != opts.lang:
            root[NameObject("/Lang")] = TextStringObject(opts.lang)
            log.append(f"/Lang: {old or '(none)'} -> {opts.lang}")
            summary["lang"] = opts.lang
    if opts.title:
        meta = reader.metadata
        old = (meta.title or "") if meta else ""
        writer.add_metadata({"/Title": opts.title})
        xmp = set_xmp_title(root, opts.title)
        log.append(f"title: {old!r} -> {opts.title!r}" + (" (Info and XMP)" if xmp else " (Info)"))
        summary["title"] = opts.title
    if opts.title or opts.display_doc_title:
        vp = res(root.get("/ViewerPreferences"))
        if not isinstance(vp, DictionaryObject):
            vp = DictionaryObject()
            root[NameObject("/ViewerPreferences")] = vp
        if not bool(res(vp.get("/DisplayDocTitle"))):
            vp[NameObject("/DisplayDocTitle")] = BooleanObject(True)
            log.append("DisplayDocTitle: on")
            summary["display_doc_title"] = True

    if (opts.formula_prefix or opts.single_h1 or opts.unwrap_figures or opts.alts) and not tagged:
        sys.stderr.write("the PDF is untagged: there are no tags to repair (see playbooks/pdf-without-source.md)\n")
        return 1
    if opts.formula_prefix:
        n = 0
        for node, role, page in els:
            alt = text_of(node.get("/Alt"))
            if role == "Figure" and alt.startswith(opts.formula_prefix.strip()):
                spoken = alt[len(opts.formula_prefix.strip()):].strip()
                node[NameObject("/S")] = NameObject("/Formula")
                node[NameObject("/Alt")] = TextStringObject(spoken)
                node[NameObject("/ActualText")] = TextStringObject(spoken)
                n += 1
        log.append(f"figures retagged as formulas: {n}")
        summary["formulas_from_figures"] = n
        if n == 0:
            problems.append(f"no Figure /Alt starts with {opts.formula_prefix!r}")
        els = elements(root, pages)
    if opts.unwrap_figures:
        n = 0
        for node, role, page in els:
            if role != "Figure" or text_of(node.get("/Alt")):
                continue
            inner = [(c, r) for c, r, _ in elements_below(node, els)]
            if inner and any(r == "Figure" and text_of(c.get("/Alt")) for c, r in inner):
                node[NameObject("/S")] = NameObject("/Div")
                n += 1
        log.append(f"undescribed Figure wrappers around described figures made Div: {n}")
        summary["figure_wrappers"] = n
        els = elements(root, pages)
    if opts.single_h1:
        n, first = 0, True
        for node, role, page in els:
            if role == "H1":
                if first:
                    first = False
                else:
                    node[NameObject("/S")] = NameObject("/H2")
                    n += 1
        log.append(f"H1 after the first made H2: {n}")
        summary["h1_demoted"] = n
    if opts.alts:
        try:
            data = json.loads(opts.alts.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            sys.stderr.write(f"cannot read {opts.alts}: {exc}\n")
            return 2
        done, errors = apply_alts(els, data.get("items", data if isinstance(data, list) else []), log)
        log.append(f"descriptions set: {dict(done) or 'none'}")
        summary["alts_applied"] = dict(done)
        problems.extend(errors)

    changes = [line for line in log if not line.startswith(("wrote", "note"))]
    out = opts.pdf if opts.in_place else (opts.output or opts.pdf.with_name(opts.pdf.stem + "-fixed.pdf"))
    if problems:
        log.extend("PROBLEM: " + p for p in problems)
    elif not opts.go:
        if changes:
            log.append(f"dry run: nothing written. Add --go to write {out}")
    elif changes:
        tmp = out.with_name(out.name + ".tmp")
        try:
            with tmp.open("wb") as fh:
                writer.write(fh)
            with tmp.open("rb") as fh:
                check = PdfReader(fh)
                npages = len(check.pages)
                same = npages == len(reader.pages) and all(
                    (a.get_contents().get_data() if a.get_contents() else b"")
                    == (b.get_contents().get_data() if b.get_contents() else b"")
                    for a, b in zip(reader.pages, check.pages))
        except Exception as exc:  # noqa: BLE001
            same, npages = False, 0
            problems.append(f"writing failed ({exc.__class__.__name__}: {exc})")
        if not same:
            tmp.unlink(missing_ok=True)
            if not problems:
                problems.append("verification failed: page content changed; nothing written")
            log.append("PROBLEM: " + problems[-1] + "; nothing written")
        else:
            tmp.replace(out)
            log.append(f"wrote {out} ({npages} pages, page content unchanged)")
            summary["output"] = str(out)

    if opts.json:
        print(json.dumps({"file": str(opts.pdf), "changes": summary, "log": log,
                          "dry_run": not opts.go, "problems": problems}, indent=1, ensure_ascii=True))
    else:
        print(f"fix_tags.py: {opts.pdf}")
        for line in log or ["nothing to do"]:
            print("  " + line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
