#!/usr/bin/env python3
"""structdump.py - print a PDF's tag tree so a person or an agent can read it.

Usage:
    python structdump.py FILE.pdf                      # document facts, tag counts, tree
    python structdump.py FILE.pdf --text               # add each element's own text
    python structdump.py FILE.pdf --roles Figure,Formula   # just these roles, with page and Alt
    python structdump.py FILE.pdf --rolemap            # also the RoleMap and PDF 2.0 namespaces
    python structdump.py FILE.pdf --json               # elements as JSON

What it shows: PDF version, title (Info and XMP), /Lang, MarkInfo, DisplayDocTitle, bookmarks,
counts of structure types (each custom type shown with the standard type it maps to), and the
tree in document order with page numbers, /Alt, /ActualText, /T, /Lang and table attributes.
With --text it adds the text inside each element's marked content, which is how to read the
reading order page by page and spot text that is missing from the tags.

What it cannot do: judge whether the order or the descriptions are right (that is the reader's
job), or show text that is drawn outside marked content (artifacts are skipped). The --text
mapping uses pypdf's text extraction and can attach a few characters to a neighbouring element.

Exit status: 0 printed, 1 the PDF has no structure tree, 2 usage or input error.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

try:
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject
except ImportError:  # pragma: no cover
    sys.stderr.write("structdump.py needs pypdf: pip install -r requirements.txt\n")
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


def short(s, n):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 3] + "..."


def mcid_text(reader):
    """{(page_number, mcid): text} from each page's marked content."""
    found = {}
    for pno, page in enumerate(reader.pages, 1):
        stack = []

        def before(op, args, cm, tm):
            if op == b"BDC":
                props = res(args[1]) if len(args) > 1 else None
                mcid = None
                if isinstance(props, DictionaryObject) and "/MCID" in props:
                    try:
                        mcid = int(props["/MCID"])
                    except (TypeError, ValueError):
                        mcid = None
                stack.append(mcid)
            elif op == b"BMC":
                stack.append(None)
            elif op == b"EMC" and stack:
                stack.pop()

        def text(t, cm, tm, fd, fs):
            cur = next((m for m in reversed(stack) if m is not None), None)
            if cur is not None:
                found[(pno, cur)] = found.get((pno, cur), "") + t

        try:
            page.extract_text(visitor_operand_before=before, visitor_text=text)
        except Exception:  # noqa: BLE001 - a page that fails to parse just has no text here
            pass
    return found


def collect(reader):
    root = res(reader.trailer["/Root"])
    tree = res(root.get("/StructTreeRoot"))
    pages = {p.indirect_reference.idnum: i for i, p in enumerate(reader.pages, 1)
             if p.indirect_reference is not None}
    rolemap, nsmaps = {}, {}
    if isinstance(tree, DictionaryObject):
        rm = res(tree.get("/RoleMap"))
        if isinstance(rm, DictionaryObject):
            rolemap = {str(k)[1:]: str(res(v))[1:] for k, v in rm.items()}
        nss = res(tree.get("/Namespaces"))
        if isinstance(nss, ArrayObject):
            for ns in nss:
                ref = ns.idnum if isinstance(ns, IndirectObject) else None
                ns = res(ns)
                rmns = res(ns.get("/RoleMapNS")) if isinstance(ns, DictionaryObject) else None
                m = {}
                if isinstance(rmns, DictionaryObject):
                    for k, v in rmns.items():
                        v = res(v)
                        t = res(v[0]) if isinstance(v, ArrayObject) and v else v
                        m[str(k)[1:]] = str(t)[1:]
                nsmaps[ref] = {"ns": str(res(ns.get("/NS"))) if isinstance(ns, DictionaryObject) else "",
                               "map": m}

    def resolve(raw, nskey):
        role, seen = raw, set()
        while role not in STANDARD and role not in seen:
            seen.add(role)
            nm = nsmaps.get(nskey, {}).get("map", {})
            role = nm.get(role) or rolemap.get(role) or role
            if role in seen:
                break
        return role

    elements, visited = [], set()

    def walk(k, page, depth):
        if isinstance(k, IndirectObject):
            if k.idnum in visited:
                return
            visited.add(k.idnum)
        node = res(k)
        if isinstance(node, ArrayObject):
            for kid in node:
                walk(kid, page, depth)
            return
        if not isinstance(node, DictionaryObject) or "/S" not in node:
            return
        pg = node.get("/Pg")
        if isinstance(pg, IndirectObject):
            page = pages.get(pg.idnum, page)
        raw = str(node["/S"])[1:]
        ns = node.get("/NS")
        el = {"depth": depth, "raw": raw, "role": resolve(raw, ns.idnum if isinstance(ns, IndirectObject) else None),
              "page": page, "mcids": []}
        for key in ("/Alt", "/ActualText", "/T", "/Lang", "/E", "/ID"):
            if key in node:
                el[key[1:].lower()] = str(res(node[key]))
        attrs = res(node.get("/A"))
        attrs = list(attrs) if isinstance(attrs, ArrayObject) else [attrs]
        shown = {}
        for a in attrs:
            a = res(a)
            if isinstance(a, DictionaryObject):
                for k2 in ("/O", "/Scope", "/Headers", "/RowSpan", "/ColSpan", "/ListNumbering"):
                    if k2 in a:
                        shown[k2[1:]] = str(res(a[k2])).lstrip("/")
        if shown:
            el["attributes"] = shown
        kids = res(node.get("/K"))
        kid_list = list(kids) if isinstance(kids, ArrayObject) else ([] if kids is None else [kids])
        for kid in kid_list:
            kr = res(kid)
            if isinstance(kr, int) and page is not None:
                el["mcids"].append((page, int(kr)))
            elif isinstance(kr, DictionaryObject) and "/MCID" in kr:
                kpg = kr.get("/Pg")
                kpage = pages.get(kpg.idnum, page) if isinstance(kpg, IndirectObject) else page
                el["mcids"].append((kpage, int(kr["/MCID"])))
        elements.append(el)
        for kid in kid_list:
            if not isinstance(res(kid), int):
                walk(kid, page, depth + 1)

    if isinstance(tree, DictionaryObject):
        walk(tree.get("/K"), None, 0)
    # elements without /Pg take the page of their first marked content or first descendant
    for i, el in enumerate(elements):
        if el["page"] is None and el["mcids"]:
            el["page"] = el["mcids"][0][0]
    for i, el in enumerate(elements):
        if el["page"] is None:
            for later in elements[i + 1:]:
                if later["depth"] <= el["depth"]:
                    break
                if later["page"] is not None:
                    el["page"] = later["page"]
                    break
    return root, tree, rolemap, nsmaps, elements


def main(argv=None):
    ap = argparse.ArgumentParser(description="Print a PDF's tag tree for review.")
    ap.add_argument("file", type=Path)
    ap.add_argument("--text", action="store_true", help="show the text inside each element")
    ap.add_argument("--roles", help="comma-separated roles to list flat (e.g. Figure,Formula,H1)")
    ap.add_argument("--rolemap", action="store_true", help="print the RoleMap and namespaces")
    ap.add_argument("--max-lines", type=int, default=400, help="tree lines to print (default 400; 0 = all)")
    ap.add_argument("--depth", type=int, default=0, help="deepest tree level to print (0 = all)")
    ap.add_argument("--json", action="store_true", help="print the elements as JSON")
    opts = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    if not opts.file.is_file():
        sys.stderr.write(f"no such file: {opts.file}\n")
        return 2
    try:
        reader = PdfReader(str(opts.file), strict=False)
        if reader.is_encrypted:
            reader.decrypt("")
        root, tree, rolemap, nsmaps, elements = collect(reader)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"cannot read {opts.file}: {exc}\n")
        return 2
    texts = mcid_text(reader) if (opts.text or opts.json or opts.roles) else {}
    for el in elements:
        if texts:
            el["text"] = "".join(texts.get(m, "") for m in el["mcids"]).strip()
    wanted = {r.strip() for r in opts.roles.split(",")} if opts.roles else None

    if opts.json:
        out = [{k: v for k, v in el.items() if k != "mcids"} for el in elements
               if not wanted or el["role"] in wanted or el["raw"] in wanted]
        print(json.dumps({"file": str(opts.file), "elements": out}, indent=1, ensure_ascii=True))
        return 0 if isinstance(tree, DictionaryObject) else 1

    meta = None
    try:
        meta = reader.metadata
    except Exception:  # noqa: BLE001
        pass
    xmp_title = ""
    try:
        xmp = reader.xmp_metadata
        if xmp is not None and xmp.dc_title:
            xmp_title = next(iter(xmp.dc_title.values()), "")
    except Exception:  # noqa: BLE001
        pass
    vp = res(root.get("/ViewerPreferences"))
    mi = res(root.get("/MarkInfo"))
    try:
        nbook = len(reader.outline)
    except Exception:  # noqa: BLE001
        nbook = 0
    print(f"File:            {opts.file}")
    print(f"PDF version:     {reader.pdf_header.lstrip('%')}    pages: {len(reader.pages)}")
    print(f"Title (Info):    {meta.title if meta else None!r}")
    if xmp_title:
        print(f"Title (XMP):     {xmp_title!r}")
    print(f"Lang:            {res(root.get('/Lang'))}")
    print(f"MarkInfo Marked: {bool(res(mi.get('/Marked'))) if isinstance(mi, DictionaryObject) else False}")
    print(f"DisplayDocTitle: {bool(res(vp.get('/DisplayDocTitle'))) if isinstance(vp, DictionaryObject) else False}")
    print(f"Bookmarks:       {nbook} top-level")
    if not isinstance(tree, DictionaryObject):
        print("NO STRUCTURE TREE: the PDF is untagged.")
        return 1

    counts = Counter((el["raw"], el["role"]) for el in elements)
    print("--- structure types (count  type -> standard type) ---")
    for (raw, role), n in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {n:6}  {raw}" + (f" -> {role}" if role != raw else ""))

    if wanted:
        print(f"--- elements with role {', '.join(sorted(wanted))} ---")
        for i, el in enumerate(e for e in elements if e["role"] in wanted or e["raw"] in wanted):
            alt = el.get("alt", el.get("actualtext", ""))
            print(f"  #{i + 1:<4} p.{el['page'] or '?':<4} {el['role']:<8} alt: {short(alt, 160)!r}"
                  + (f"\n          text: {short(el.get('text', ''), 120)!r}" if opts.text else ""))
    else:
        print("--- tree (page, type [standard type], properties) ---")
        printed = 0
        for el in elements:
            if opts.depth and el["depth"] >= opts.depth:
                continue
            if opts.max_lines and printed >= opts.max_lines:
                print(f"  ... {len(elements) - printed} more elements (use --max-lines 0)")
                break
            bits = [f"p.{el['page']}" if el["page"] else "p.?", el["raw"] + (f" [{el['role']}]" if el["role"] != el["raw"] else "")]
            for key in ("alt", "actualtext", "t", "lang"):
                if key in el:
                    bits.append(f"{key}={short(el[key], 70)!r}")
            if "attributes" in el:
                bits.append("A:" + ",".join(f"{k}={v}" for k, v in el["attributes"].items()))
            if opts.text and el.get("text"):
                bits.append(f"text={short(el['text'], 80)!r}")
            print("  " + "  " * el["depth"] + "  ".join(bits))
            printed += 1

    if opts.rolemap:
        print("--- RoleMap ---")
        for k, v in sorted(rolemap.items()):
            print(f"  {k} -> {v}")
        if not rolemap:
            print("  (none)")
        print("--- Namespaces (PDF 2.0) ---")
        for info in nsmaps.values():
            print(f"  {info['ns']}")
            for k, v in sorted(info["map"].items()):
                print(f"     {k} -> {v}")
        if not nsmaps:
            print("  (none)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
