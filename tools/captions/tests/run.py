#!/usr/bin/env python3
"""Tests for tools/captions/check_captions.py. Builds tiny caption files in a temporary folder.

    python tools/captions/tests/run.py

Prints PASS/FAIL per case; exit code 0 only if all pass.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE.parent / "check_captions.py"
RESULTS = []

CLEAN_VTT = """WEBVTT

NOTE made up for the tests

00:00:01.000 --> 00:00:03.500
Today we look at gradient descent.

00:00:03.600 --> 00:00:06.400
<v Instructor>Each step moves the weights
a little downhill.

00:00:06.500 --> 00:00:09.000
>> Is the step size fixed?
"""

CLEAN_SRT = """1
00:00:01,000 --> 00:00:03,500
Today we look at gradient descent.

2
00:00:03,600 --> 00:00:06,400
Each step moves the weights
a little downhill.
"""

BROKEN_VTT = """WEBVTT

00:00:01.000 --> 00:00:03.000
First cue.

00:00:03.000 --> 00:00:03.000
right?

00:00:02.500 --> 00:00:04.000
Starts before the previous one.

00:00:05.000 --> 00:00:04.000
Ends before it starts.

00:00:06.000 --> 00:00:08.000

00:00:09.000 --> 00:00:12.000
Overlaps the next cue.

00:00:11.000 --> 00:00:13.000
The next cue.

00:00:aa.000 --> 00:00:14.000
Bad timestamp.
"""

STYLE_VTT = """WEBVTT

00:01.000 --> 00:02.000
This single line is far too long for anyone to read in one go on screen.

00:03.000 --> 00:03.300
Flash.

00:04.000 --> 00:14.500
A cue that stays up for ten and a half seconds.

00:40.000 --> 00:42.000
one
two
three

00:43.000 --> 00:45.000
yes >> no, I think we use pytorch and laura here [inaudible]
"""


def case(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("  [%s]" % detail) if detail and not ok else ""))


def run(*args):
    p = subprocess.run([sys.executable, str(TOOL)] + [str(a) for a in args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def rules(out, level=None):
    issues = json.loads(out)["results"][0]["issues"]
    return {i["rule"] for i in issues if level is None or i["level"] == level}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="captions-tests-"))
    try:
        clean, srt = tmp / "clean.vtt", tmp / "clean.srt"
        clean.write_text(CLEAN_VTT, encoding="utf-8")
        srt.write_bytes(CLEAN_SRT.replace("\n", "\r\n").encode("utf-8"))
        doubled = tmp / "doubled.srt"
        doubled.write_bytes(CLEAN_SRT.replace("\n", "\r\r\n").encode("utf-8"))
        code, out = run(clean, "--json")
        d = json.loads(out)["results"][0]
        case("clean VTT: exit 0, no FAIL or WARN", code == 0 and d["fail"] == 0 and d["warn"] == 0, out[:400])
        case("clean VTT: 3 cues counted (NOTE block skipped)", d["cues"] == 3, str(d["cues"]))
        code, out = run(srt, "--strict")
        case("clean SRT with CRLF: exit 0 even with --strict", code == 0, out)
        code, out = run(doubled, "--strict")
        case("SRT with doubled CR CR LF line ends: exit 0", code == 0, out)

        broken = tmp / "broken.vtt"
        broken.write_text(BROKEN_VTT, encoding="utf-8")
        code, out = run(broken, "--json")
        f = rules(out, "FAIL")
        case("broken: exit 1", code == 1)
        for r in ("duration", "order", "empty", "overlap", "unreadable"):
            case("broken: %s FAIL" % r, r in f, str(f))

        style = tmp / "style.vtt"
        style.write_text(STYLE_VTT, encoding="utf-8")
        terms = tmp / "terms.txt"
        terms.write_text("# terms for the course\nPyTorch\nlaura -> LoRA\n", encoding="utf-8")
        code, out = run(style, "--json", "--terms", terms)
        w = rules(out, "WARN")
        case("style-only problems: exit 0 without --strict", code == 0, out[:300])
        for r in ("line-length", "reading-speed", "too-short", "too-long", "too-many-lines", "gap", "speaker-change", "term"):
            case("style: %s WARN" % r, r in w, str(w))
        msgs = " ".join(i["message"] for i in json.loads(out)["results"][0]["issues"])
        case("terms: wrong case and known mishearing both reported", "'pytorch' should be written 'PyTorch'" in msgs
             and "'laura' is probably 'LoRA'" in msgs, msgs[-300:])
        case("unclear marks counted", json.loads(out)["results"][0]["unclear_marks"] == 1)
        code, out = run(style, "--strict")
        case("--strict: warnings give exit 1", code == 1)
        code, out = run(style, "--max-line", "100", "--max-cps", "100", "--min-duration", "0.1",
                        "--max-duration", "20", "--max-gap", "60", "--max-lines", "3", "--json")
        case("thresholds are options", not ({"line-length", "reading-speed", "too-short", "too-long", "gap", "too-many-lines"} & rules(out)),
             str(rules(out)))

        legacy = tmp / "legacy.srt"
        legacy.write_bytes("1\r\n00:00:01,000 --> 00:00:02,000\r\nCaf\xe9 au lait\r\n".encode("cp1252"))
        code, out = run(legacy, "--json")
        case("non-UTF-8 file: encoding WARN", "encoding" in rules(out, "WARN"), out[:200])

        txt = tmp / "clean.txt"
        code, out = run(clean, "--transcript", txt)
        body = txt.read_text(encoding="utf-8") if txt.exists() else ""
        case("transcript written with a timestamp", code == 0 and body.startswith("[0:01] Today we look"), body[:80])
        case("transcript drops voice tags", "<v" not in body, body)
        code, out = run(clean, "--transcript", txt)
        case("transcript refuses to overwrite (exit 2)", code == 2, out)
        code, out = run(clean, srt, "--transcript", tmp / "two.txt")
        case("transcript needs exactly one input (exit 2)", code == 2, out)

        other = tmp / "notes.txt"
        other.write_text("hello", encoding="utf-8")
        code, out = run(other)
        case("wrong file type: exit 2", code == 2, out)
        code, out = run(tmp / "missing.vtt")
        case("missing file: exit 2", code == 2, out)
        empty = tmp / "empty.vtt"
        empty.write_text("WEBVTT\n", encoding="utf-8")
        code, out = run(empty, "--json")
        case("file with no cues: FAIL", code == 1 and "no-cues" in rules(out, "FAIL"), out[:200])
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d/%d passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
