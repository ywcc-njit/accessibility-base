#!/usr/bin/env python3
"""Quality checks for caption files (WebVTT .vtt and SubRip .srt).

Usage:
    python check_captions.py FILE [FILE ...] [--json] [--strict] [--terms TERMS.txt]
                             [--max-line 42] [--max-lines 2] [--max-cps 20]
                             [--min-duration 0.7] [--max-duration 7] [--max-gap 10]
                             [--transcript OUT.txt]

What it checks
    FAIL  timestamps that cannot be read; cues with zero or negative duration; cues that start
          before the previous one (out of order); cues that overlap the next one; empty cues.
    WARN  lines longer than --max-line characters; more than --max-lines lines in a cue;
          reading speed above --max-cps characters per second; cues shorter than --min-duration
          or longer than --max-duration seconds; silences longer than --max-gap seconds between
          cues; a speaker change (">>") that does not start its own line; SRT numbers out
          of sequence; text not in UTF-8; terms spelled differently from --terms.
    INFO  words marked as unclear ([inaudible], [?], (?)), cue count, total duration.

--terms reads one entry per line: a bare term (e.g. "PyTorch") flags occurrences in another
letter case; "wrong -> right" flags each occurrence of the wrong form (whole words, any case).

--transcript writes a plain-text transcript (a timestamp at the start of each paragraph) to a new
file. It refuses to overwrite an existing file.

What it cannot check
    Whether the words match the audio, whether speakers are identified correctly, whether sound
    effects that matter are described, and whether captions are actually turned on in the player
    (Panopto, Zoom, YouTube). A person has to listen to a sample.

Exit codes: 0 no FAIL (and no WARN with --strict), 1 issues found, 2 usage or input error.
"""
import argparse
import json
import re
import sys
from pathlib import Path

TS = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{1,3})")
ARROW = re.compile(r"^\s*(\S+)\s+-->\s+(\S+)")
UNCLEAR = re.compile(r"\[(?:inaudible|unintelligible|crosstalk|\?)[^\]]*\]|\(\?\)|\[\w+\?\]", re.I)


def seconds(stamp):
    m = TS.fullmatch(stamp.strip())
    if not m:
        return None
    h, mi, s, frac = m.groups()
    return int(h or 0) * 3600 + int(mi) * 60 + int(s) + int(frac.ljust(3, "0")) / 1000.0


def clock(t):
    t = max(0.0, t)
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    return "%d:%02d:%02d" % (h, m, s) if h else "%d:%02d" % (m, s)


def read_text(path):
    data = Path(path).read_bytes()
    try:
        return data.decode("utf-8-sig"), None
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace"), "file is not UTF-8 (read as Windows-1252); save it as UTF-8"


def parse(text):
    """Return (cues, problems). A cue: dict(n, number, start, end, lines, line_no)."""
    text = re.sub(r"\r*\n|\r", "\n", text)          # CRLF, CR, and doubled CR CR LF
    blocks = re.split(r"\n[ \t]*\n", text.strip("\n"))
    cues, problems = [], []
    line_no = 1
    for block in blocks:
        lines = block.split("\n")
        start_line = line_no
        line_no += len(lines) + 1
        first = lines[0].strip()
        if first.startswith("WEBVTT") or first.startswith(("NOTE", "STYLE", "REGION")):
            continue
        idx = next((i for i, l in enumerate(lines) if "-->" in l), None)
        if idx is None:
            if any(l.strip() for l in lines):
                problems.append(("FAIL", "unreadable", start_line, "block without a timestamp line: %r" % first[:60]))
            continue
        number = lines[0].strip() if idx == 1 else None
        m = ARROW.match(lines[idx])
        start = seconds(m.group(1)) if m else None
        end = seconds(m.group(2)) if m else None
        if start is None or end is None:
            problems.append(("FAIL", "unreadable", start_line + idx, "cannot read the timestamps: %r" % lines[idx].strip()[:60]))
            continue
        body = [l for l in lines[idx + 1:]]
        while body and not body[-1].strip():
            body.pop()
        cues.append({"n": len(cues) + 1, "number": number, "start": start, "end": end,
                     "lines": body, "line_no": start_line})
    return cues, problems


def plain(line):
    """Caption line without markup (<v Name>, <i>, <c.x>, {\\an8})."""
    return re.sub(r"\{\\[^}]*\}", "", re.sub(r"<[^>]+>", "", line)).strip()


def load_terms(path):
    case_terms, wrong = [], []
    for raw in Path(path).read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "->" in line:
            a, b = (x.strip() for x in line.split("->", 1))
            if a:
                wrong.append((re.compile(r"(?<!\w)%s(?!\w)" % re.escape(a), re.I), a, b))
        else:
            case_terms.append((re.compile(r"(?<!\w)%s(?!\w)" % re.escape(line), re.I), line))
    return case_terms, wrong


def check(path, opts):
    text, enc_problem = read_text(path)
    cues, problems = parse(text)
    issues = []

    def add(level, rule, cue, msg):
        issues.append({"level": level, "rule": rule, "cue": cue["n"] if cue else None,
                       "at": clock(cue["start"]) if cue else None,
                       "line": cue["line_no"] if cue else None, "message": msg})

    for level, rule, line, msg in problems:
        issues.append({"level": level, "rule": rule, "cue": None, "at": None, "line": line, "message": msg})
    if enc_problem:
        issues.append({"level": "WARN", "rule": "encoding", "cue": None, "at": None, "line": None, "message": enc_problem})
    if not cues:
        issues.append({"level": "FAIL", "rule": "no-cues", "cue": None, "at": None, "line": None,
                       "message": "no caption cues found"})
    is_srt = Path(path).suffix.lower() == ".srt"
    case_terms, wrong_terms = load_terms(opts.terms) if opts.terms else ([], [])
    unclear = 0
    for i, c in enumerate(cues):
        dur = c["end"] - c["start"]
        words = " ".join(plain(l) for l in c["lines"]).strip()
        if dur <= 0:
            add("FAIL", "duration", c, "zero or negative duration (%.3f s): %r" % (dur, words[:50]))
        elif dur < opts.min_duration:
            add("WARN", "too-short", c, "on screen only %.2f s: %r" % (dur, words[:50]))
        elif dur > opts.max_duration:
            add("WARN", "too-long", c, "on screen %.1f s; split it so text follows the speech" % dur)
        if not words:
            add("FAIL", "empty", c, "cue has no text")
            continue
        if dur > 0 and len(words) / dur > opts.max_cps:
            add("WARN", "reading-speed", c, "%.0f characters per second (limit %g): %r" % (len(words) / dur, opts.max_cps, words[:50]))
        shown = [plain(l) for l in c["lines"] if plain(l)]
        if len(shown) > opts.max_lines:
            add("WARN", "too-many-lines", c, "%d lines (limit %d)" % (len(shown), opts.max_lines))
        for l in shown:
            if len(l) > opts.max_line:
                add("WARN", "line-length", c, "line of %d characters (limit %d): %r" % (len(l), opts.max_line, l[:50]))
        for l in shown:
            if re.search(r"\S\s*>>", l):
                add("WARN", "speaker-change", c, "speaker change (>>) inside a line; start the new speaker on its own line: %r" % l[:50])
                break
        unclear += len(UNCLEAR.findall(words))
        for rx, term in case_terms:
            for m in rx.finditer(words):
                if m.group(0) != term:
                    add("WARN", "term", c, "%r should be written %r" % (m.group(0), term))
        for rx, a, b in wrong_terms:
            for m in rx.finditer(words):
                add("WARN", "term", c, "%r is probably %r" % (m.group(0), b))
        if i + 1 < len(cues):
            nxt = cues[i + 1]
            if nxt["start"] < c["start"]:
                add("FAIL", "order", nxt, "starts at %s, before the previous cue (%s)" % (clock(nxt["start"]), clock(c["start"])))
            elif nxt["start"] < c["end"] - 0.001:
                add("FAIL", "overlap", c, "overlaps the next cue by %.2f s (ends %.3f, next starts %.3f)" % (
                    c["end"] - nxt["start"], c["end"], nxt["start"]))
            elif nxt["start"] - c["end"] > opts.max_gap:
                add("WARN", "gap", c, "%.0f s with no caption after this cue; check for missed speech" % (nxt["start"] - c["end"]))
        if is_srt and c["number"] is not None:
            try:
                if int(c["number"]) != c["n"] and (i == 0 or int(c["number"]) != int(cues[i - 1]["number"] or 0) + 1):
                    add("WARN", "numbering", c, "SRT number %s out of sequence" % c["number"])
            except ValueError:
                add("WARN", "numbering", c, "SRT cue number is not a number: %r" % c["number"])
    total = (cues[-1]["end"] if cues else 0.0)
    info = {"cues": len(cues), "duration": clock(total), "unclear_marks": unclear,
            "characters": sum(len(" ".join(plain(l) for l in c["lines"])) for c in cues)}
    return issues, info, cues


def write_transcript(cues, out, para_gap=4.0, para_chars=600):
    """Plain transcript: paragraphs break at pauses or every ~600 characters, each with its start time."""
    paras, cur, start, last_end = [], [], None, None
    for c in cues:
        words = " ".join(plain(l) for l in c["lines"]).strip()
        if not words:
            continue
        if cur and (c["start"] - last_end > para_gap or sum(len(w) for w in cur) > para_chars):
            paras.append((start, " ".join(cur)))
            cur = []
        if not cur:
            start = c["start"]
        cur.append(re.sub(r"^\s*(>>|-)\s*", "", words))
        last_end = c["end"]
    if cur:
        paras.append((start, " ".join(cur)))
    Path(out).write_text("\n\n".join("[%s] %s" % (clock(s), t) for s, t in paras) + "\n", encoding="utf-8")
    return len(paras)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("files", nargs="+", help=".vtt or .srt files")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--strict", action="store_true", help="WARN counts as an issue for the exit code")
    ap.add_argument("--terms", help="file of technical terms (see above)")
    ap.add_argument("--max-line", type=int, default=42, help="characters per line (default 42)")
    ap.add_argument("--max-lines", type=int, default=2, help="lines per cue (default 2)")
    ap.add_argument("--max-cps", type=float, default=20, help="characters per second (default 20)")
    ap.add_argument("--min-duration", type=float, default=0.7, help="seconds (default 0.7)")
    ap.add_argument("--max-duration", type=float, default=7.0, help="seconds (default 7)")
    ap.add_argument("--max-gap", type=float, default=10.0, help="seconds of silence before a WARN (default 10)")
    ap.add_argument("--show", type=int, default=15, help="issues listed per file in the text output (default 15)")
    ap.add_argument("--transcript", help="write a plain-text transcript of the (single) input file here")
    opts = ap.parse_args(argv)
    if opts.transcript and len(opts.files) != 1:
        print("error: --transcript takes exactly one input file", file=sys.stderr)
        return 2
    if opts.transcript and Path(opts.transcript).exists():
        print("error: %s exists; choose a new file name" % opts.transcript, file=sys.stderr)
        return 2
    results, worst = [], 0
    for f in opts.files:
        p = Path(f)
        if not p.is_file() or p.suffix.lower() not in (".vtt", ".srt"):
            print("error: not a .vtt or .srt file: %s" % f, file=sys.stderr)
            return 2
        try:
            issues, info, cues = check(f, opts)
        except OSError as e:
            print("error: %s" % e, file=sys.stderr)
            return 2
        counts = {k: sum(1 for i in issues if i["level"] == k) for k in ("FAIL", "WARN")}
        by_rule = {}
        for i in issues:
            by_rule[i["rule"]] = by_rule.get(i["rule"], 0) + 1
        bad = counts["FAIL"] > 0 or (opts.strict and counts["WARN"] > 0)
        worst = max(worst, 1 if bad else 0)
        results.append({"file": f, **info, "fail": counts["FAIL"], "warn": counts["WARN"], "by_rule": by_rule,
                        "issues": issues})
        if opts.transcript:
            n = write_transcript(cues, opts.transcript)
            results[-1]["transcript"] = {"file": opts.transcript, "paragraphs": n}
    if opts.json:
        print(json.dumps({"results": results}, indent=2))
    else:
        for r in results:
            print("== %s: %d cues, %s, %d FAIL, %d WARN" % (r["file"], r["cues"], r["duration"], r["fail"], r["warn"]))
            if r["by_rule"]:
                print("   by rule: " + ", ".join("%s %d" % kv for kv in sorted(r["by_rule"].items())))
            ordered = [i for i in r["issues"] if i["level"] == "FAIL"] + [i for i in r["issues"] if i["level"] == "WARN"]
            for i in ordered[:opts.show]:
                where = "cue %s at %s" % (i["cue"], i["at"]) if i["cue"] else "line %s" % i["line"] if i["line"] else ""
                print("   %-4s %-14s %s  %s" % (i["level"], i["rule"], where, i["message"]))
            if len(ordered) > opts.show:
                print("   ... %d more (use --json for all)" % (len(ordered) - opts.show))
            if r["unclear_marks"]:
                print("   INFO %d words marked as unclear; listen to those spots" % r["unclear_marks"])
            if r.get("transcript"):
                print("   wrote %s (%d paragraphs)" % (r["transcript"]["file"], r["transcript"]["paragraphs"]))
    return worst


if __name__ == "__main__":
    sys.exit(main())
