#!/usr/bin/env python3
"""fidelity.py - check that a re-typeset PDF says what the original says, word for word.

Usage:
    python fidelity.py ORIGINAL.pdf NEW.pdf [--pages 3-12] [--new-pages 2-]
                       [--min-chunk 5] [--ignore REGEX ...] [--phrases phrases.txt]
                       [--no-edges] [--strict] [--json]

Use it after re-typesetting a PDF that has no source (playbooks/pdf-without-source.md). It
compares the words of a page range of the original with the words of the new PDF and lists:

  missing   runs of at least --min-chunk original words that are not in the new PDF
            (dropped sentences, paragraphs lost at a page break, skipped list items)
  added     runs of at least --min-chunk new words that are not in the original
            (text an agent invented, "clarified" or duplicated)
  edges     for each original page, whether its first and last full prose lines appear in
            the new PDF (the place where transcription most often loses text)
  phrases   with --phrases FILE, whether each line of FILE appears in the new PDF (use it for
            numbers, names and sentences that must survive exactly)

Words are compared lower-cased, without punctuation, with ligatures (fi, fl) expanded and
line-end hyphens joined. Use --ignore for running heads, page numbers and margin notes that
were left out on purpose, and --new-pages to skip a cover or "about this document" page.

What it cannot check: math (the text layer of a formula differs between typesetters, so
formula text shows up as small missing/added runs to review by eye), figures, tables'
layout, or anything that is not text. A clean run means the words match, not that the
document is faithful in every respect: compare page renders as well.

Text comes from pdftotext (Poppler) when it is on PATH, otherwise from pypdf.

Exit status: 0 no missing text (and, with --strict, no added text), 1 differences to review,
2 usage or input error.
"""
from __future__ import annotations

import argparse
import difflib
import json
import logging
import re
import shutil
import subprocess
import sys
from pathlib import Path

logging.getLogger("pypdf").setLevel(logging.ERROR)

LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
             "’": "'", "‘": "'", "­": ""}


def page_range(spec, n):
    """'3-12', '5', '2-' or None -> list of 1-based page numbers within 1..n."""
    if not spec:
        return list(range(1, n + 1))
    pages = []
    for part in spec.split(","):
        part = part.strip()
        m = re.fullmatch(r"(\d+)?\s*-\s*(\d+)?", part)
        if m:
            a = int(m.group(1) or 1)
            b = int(m.group(2) or n)
            pages.extend(range(a, min(b, n) + 1))
        elif part.isdigit():
            pages.append(int(part))
        else:
            raise ValueError(f"bad page range {spec!r}")
    return [p for p in pages if 1 <= p <= n]


def extract_pages(pdf: Path, engine: str):
    """List of page texts (index 0 = page 1)."""
    if engine in ("auto", "pdftotext") and shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"],
                             capture_output=True, check=False)
        if out.returncode == 0:
            pages = out.stdout.decode("utf-8", "replace").split("\f")
            if pages and not pages[-1].strip():
                pages = pages[:-1]
            return pages
        if engine == "pdftotext":
            raise RuntimeError(out.stderr.decode("utf-8", "replace"))
    from pypdf import PdfReader
    reader = PdfReader(str(pdf), strict=False)
    texts = []
    for page in reader.pages:
        try:
            texts.append(page.extract_text() or "")
        except Exception:  # noqa: BLE001
            texts.append("")
    return texts


def clean_lines(text, ignore):
    lines = text.split("\n")
    return [ln for ln in lines if not any(p.search(ln) for p in ignore)]


def normalize(text):
    for a, b in LIGATURES.items():
        text = text.replace(a, b)
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)  # join line-end hyphens
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return [w for w in text.split() if len(w) > 1 or w.isdigit()]


def prose_lines(text):
    out = []
    for ln in text.split("\n"):
        words = ln.split()
        if len(words) < 6:
            continue
        alpha = sum(1 for w in words if re.fullmatch(r"[A-Za-z][a-z]+[,.;:]?", w))
        if alpha / len(words) >= 0.8:
            out.append(ln)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Compare the words of an original PDF with a re-typeset PDF.")
    ap.add_argument("original", type=Path)
    ap.add_argument("new", type=Path)
    ap.add_argument("--pages", help="original pages to compare, e.g. 3-12 or 1,4-6 (default all)")
    ap.add_argument("--new-pages", help="new-PDF pages to compare (default all)")
    ap.add_argument("--min-chunk", type=int, default=5, help="report runs of at least this many words (default 5)")
    ap.add_argument("--ignore", action="append", default=[], metavar="REGEX",
                    help="drop lines matching REGEX from both texts (running heads, page numbers)")
    ap.add_argument("--phrases", type=Path, help="file with one phrase per line that must appear in NEW")
    ap.add_argument("--no-edges", action="store_true", help="skip the first/last-line check per page")
    ap.add_argument("--engine", choices=["auto", "pdftotext", "pypdf"], default="auto")
    ap.add_argument("--strict", action="store_true", help="added text also counts as a difference")
    ap.add_argument("--json", action="store_true")
    opts = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    for f in (opts.original, opts.new) + ((opts.phrases,) if opts.phrases else ()):
        if not f.is_file():
            sys.stderr.write(f"no such file: {f}\n")
            return 2
    try:
        ignore = [re.compile(p) for p in opts.ignore]
        orig_pages = extract_pages(opts.original, opts.engine)
        new_pages = extract_pages(opts.new, opts.engine)
        orig_sel = page_range(opts.pages, len(orig_pages))
        new_sel = page_range(opts.new_pages, len(new_pages))
    except (ValueError, RuntimeError, OSError) as exc:
        sys.stderr.write(f"{exc}\n")
        return 2

    orig_text = {p: "\n".join(clean_lines(orig_pages[p - 1], ignore)) for p in orig_sel}
    new_text = "\n".join("\n".join(clean_lines(new_pages[p - 1], ignore)) for p in new_sel)
    a_words, a_page = [], []
    for p in orig_sel:
        w = normalize(orig_text[p])
        a_words.extend(w)
        a_page.extend([p] * len(w))
    b_words = normalize(new_text)
    sm = difflib.SequenceMatcher(None, a_words, b_words, autojunk=False)
    missing, added = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag in ("delete", "replace") and i2 - i1 >= opts.min_chunk:
            missing.append({"original_page": a_page[i1], "words": i2 - i1,
                            "original": " ".join(a_words[i1:i2])[:400],
                            "new": " ".join(b_words[j1:j2])[:200]})
        if tag in ("insert", "replace") and j2 - j1 >= opts.min_chunk:
            added.append({"near_original_page": a_page[min(i1, len(a_page) - 1)] if a_page else None,
                          "words": j2 - j1, "new": " ".join(b_words[j1:j2])[:400]})

    joined = " " + " ".join(b_words) + " "
    edges = []
    if not opts.no_edges:
        for p in orig_sel:
            lines = prose_lines(orig_text[p])
            for which, ln in (("first", lines[0]), ("last", lines[-1])) if lines else ():
                w = normalize(ln)
                if len(w) < 4:
                    continue
                found = (" " + " ".join(w[:6]) + " ") in joined or (" " + " ".join(w[-6:]) + " ") in joined
                edges.append({"page": p, "line": which, "found": found, "text": ln.strip()[:100]})
    phrases = []
    if opts.phrases:
        for ln in opts.phrases.read_text(encoding="utf-8").splitlines():
            if ln.strip():
                q = " " + " ".join(normalize(ln)) + " "
                phrases.append({"phrase": ln.strip(), "found": q in joined})

    lost_edges = [e for e in edges if not e["found"]]
    lost_phrases = [p for p in phrases if not p["found"]]
    differences = bool(missing or lost_edges or lost_phrases or (opts.strict and added))
    report = {"original": str(opts.original), "new": str(opts.new),
              "original_words": len(a_words), "new_words": len(b_words),
              "similarity": round(sm.ratio(), 4), "missing": missing, "added": added,
              "edges_checked": len(edges), "edges_missing": lost_edges,
              "phrases_checked": len(phrases), "phrases_missing": lost_phrases,
              "status": "review" if differences else "pass"}
    if opts.json:
        print(json.dumps(report, indent=1, ensure_ascii=True))
    else:
        print(f"{'REVIEW' if differences else 'PASS'}  {opts.original.name} (pages {opts.pages or 'all'}) "
              f"vs {opts.new.name}")
        print(f"  words: original {len(a_words)}, new {len(b_words)}, similarity {sm.ratio():.4f}")
        print(f"  missing runs (>= {opts.min_chunk} words): {len(missing)}, "
              f"{sum(m['words'] for m in missing)} original words")
        for m in missing[:40]:
            print(f"    p.{m['original_page']} ({m['words']} words) ORIGINAL: {m['original'][:160]}")
            if m["new"]:
                print(f"         NEW HAS: {m['new'][:120]}")
        print(f"  added runs (>= {opts.min_chunk} words): {len(added)}")
        for m in added[:40]:
            print(f"    near p.{m['near_original_page']} ({m['words']} words) NEW: {m['new'][:160]}")
        if edges:
            print(f"  page edges: {len(edges) - len(lost_edges)} of {len(edges)} found")
            for e in lost_edges[:40]:
                print(f"    p.{e['page']} {e['line']} line MISSING: {e['text']}")
        if phrases:
            print(f"  phrases: {len(phrases) - len(lost_phrases)} of {len(phrases)} found")
            for p in lost_phrases:
                print(f"    MISSING: {p['phrase'][:100]}")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
