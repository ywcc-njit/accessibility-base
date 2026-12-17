#!/usr/bin/env python3
"""Tests for tools/contrast/contrast.py. Builds tiny inputs in a temporary folder.

    python tools/contrast/tests/run.py

Prints PASS/FAIL per case; exit code 0 only if all pass.
"""
import colorsys
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True          # keep __pycache__ out of the repository
TOOL = HERE.parent / "contrast.py"
sys.path.insert(0, str(HERE.parent))
import contrast as C  # noqa: E402

RESULTS = []


def case(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print("%s %s%s" % ("PASS" if ok else "FAIL", name, ("  [%s]" % detail) if detail and not ok else ""))


def run(*args):
    p = subprocess.run([sys.executable, str(TOOL)] + list(args), capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def main():
    # ---- the formula
    case("black on white is 21:1", abs(C.ratio("000000", "FFFFFF") - 21.0) < 1e-9)
    for fg, want in (("E03E2D", 4.29), ("0033CC", 8.95), ("CC0033", 5.81), ("FFCC00", 1.51), ("767676", 4.54)):
        got = round(C.ratio(fg, "FFFFFF"), 2)
        case("#%s on white = %.2f:1" % (fg, want), got == want, str(got))
    case("parse #abc, rgb(), hsl(), names", C.parse_colour("#abc") == "AABBCC" and
         C.parse_colour("rgb(255, 0, 0)") == "FF0000" and C.parse_colour("hsl(0, 100%, 50%)") == "FF0000"
         and C.parse_colour("rebeccapurple") == "663399")
    # ---- suggestions
    s = C.suggest("FFCC00", "FFFFFF", 4.7)
    case("suggestion for #FFCC00 passes 4.5:1", s and C.ratio(s, "FFFFFF") >= 4.5, s)
    h1 = colorsys.rgb_to_hls(*C.rgb01("FFCC00"))[0]
    h2 = colorsys.rgb_to_hls(*C.rgb01(s))[0]
    case("suggestion keeps the hue", abs(h1 - h2) < 0.02, "%s %s" % (h1, h2))
    s = C.suggest("333333", "000000", 4.7)
    case("on a dark background the suggestion is lighter", s and C.ratio(s, "000000") >= 4.5 and
         C.luminance(s) > C.luminance("333333"), s)
    case("a passing colour is returned unchanged", C.suggest("000000", "FFFFFF", 4.5) == "000000")

    # ---- ratio command
    code, out = run("ratio", "#000", "#fff")
    case("ratio: passing pair exits 0", code == 0, out)
    code, out = run("ratio", "#777777")
    case("ratio: 4.48:1 fails (no rounding up), exit 1", code == 1 and "4.48" in out, out)
    code, out = run("ratio", "#E03E2D", "--need", "3")
    case("ratio: --need 3 passes a large-text colour", code == 0, out)
    code, out = run("ratio", "FFCC00", "--json")
    d = json.loads(out)
    case("ratio --json gives a suggestion", code == 1 and d["suggest"] and d["suggest_ratio"] >= 4.5, out)
    code, out = run("ratio", "notacolour")
    case("ratio: bad colour exits 2", code == 2, out)

    tmp = Path(tempfile.mkdtemp(prefix="contrast-tests-"))
    try:
        # ---- palettes
        pj = tmp / "palette.json"
        pj.write_text(json.dumps({"light": {"bg": "#FFFFFF", "ink": "#24384B", "muted": "#98ABC1", "line": "#D7E1E7"},
                                  "dark": {"background": "#111111", "ink": "#EEEEEE", "accent": "#333399"}}))
        code, out = run("palette", str(pj), "--json")
        d = json.loads(out)
        by = {r["name"]: r for r in d["results"]}
        case("palette: nested groups use their own background", by["dark.ink"]["bg"] == "#111111", str(by.keys()))
        case("palette: light muted fails, dark accent fails", by["light.muted"]["status"] == "FAIL" and
             by["dark.accent"]["status"] == "FAIL", out[:300])
        case("palette: background-like names skipped", "light.line" in d["skipped"] and "light.bg" in d["skipped"], str(d["skipped"]))
        case("palette: exit 1 on a failure", code == 1)
        series = tmp / "series.json"
        series.write_text(json.dumps({"series": ["#1F77B4", "#2CA02C", "#D62728"]}))
        code, out = run("palette", str(series), "--min", "3", "--pairs", "--json")
        d = json.loads(out)
        case("palette --pairs reports series that are hard to tell apart", any(p["status"] == "WARN" for p in d["pairs"]), out[:300])
        pt = tmp / "palette.txt"
        pt.write_text("ink #222222\nfaint: #dddddd\n#777777 muted\n% comment line\n")
        code, out = run("palette", str(pt), "--json")
        d = json.loads(out)
        case("palette: text format read, faint skipped, muted fails",
             [r["name"] for r in d["results"]] == ["ink", "muted"] and d["summary"]["FAIL"] == 1, out[:300])

        # ---- scanning
        sty = tmp / "colors.sty"
        sty.write_text("\\definecolor{brand}{HTML}{CC0033}\n"
                       "\\definecolor{gold}{HTML}{F5A623} % badge\n"
                       "% \\definecolor{ignored}{HTML}{FFFFFF}\n"
                       "\\definecolor{mid}{rgb}{0.55,0.55,0.55}\n"
                       "\\definecolor{ink}{gray}{0.1}\n"
                       "\\colorlet{soft}{brand!40}\n"
                       "\\newcommand\\note[1]{\\textcolor{blue!30}{#1}}\n")
        code, out = run("scan", str(sty), "--json")
        d = json.loads(out)
        by = {r["context"]: r for r in d["results"]}
        case("sty: definitions found, comment skipped", set(by) >= {"brand", "gold", "mid", "ink", "soft"} and "ignored" not in by, str(by.keys()))
        case("sty: gold #F5A623 fails, brand passes", by["gold"]["status"] == "FAIL" and by["brand"]["status"] == "PASS")
        case("sty: unknown-use colour between 3 and 4.5 is WARN", by["mid"]["status"] == "WARN", str(by["mid"]))
        case("sty: colorlet brand!40 mixes with white", by["soft"]["fg"] == "#" + C._xcolor_mix("brand!40", {"brand": "CC0033"}))
        case("sty: \\textcolor{blue!30} checked as text", any(r["kind"] == "text" and r["status"] == "FAIL" for r in d["results"]))
        html = tmp / "page.html"
        html.write_text("<html><head><style>:root{--muted:#98abc1}.note{color:var(--muted)}"
                        ".box{color:#fff;background-color:#1a1a1a}h2{color:#e03e2d;font-size:24px}</style></head>"
                        "<body><p style=\"color:#e03e2d\">red</p><svg width=\"10\" height=\"10\"><text fill=\"#999\">x</text></svg></body></html>")
        code, out = run("scan", str(html), "--json")
        d = json.loads(out)
        by = {r["context"]: r for r in d["results"]}
        case("html: CSS variable resolved and fails", by[".note"]["status"] == "FAIL", str(by.get(".note")))
        case("html: colour with its own background passes", by[".box"]["status"] == "PASS")
        case("html: 24px heading judged as large text (3:1)", by["h2"]["need"] == 3.0 and by["h2"]["status"] == "PASS")
        case("html: inline style at 4.29:1 fails", by["<p style>"]["status"] == "FAIL")
        case("html: SVG text inside HTML found", any(k.startswith("<text>") for k in by), str(by.keys()))
        svg = tmp / "fig.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
                       '<rect x="0" y="0" width="200" height="100" fill="#000000"/>'
                       '<line x1="0" y1="0" x2="9" y2="9" stroke="#222222"/>'
                       '<text x="1" y="9" fill="#FFFFFF">ok</text><text x="1" y="20" fill="#444444">dim</text></svg>')
        code, out = run("scan", str(svg), "--json")
        d = json.loads(out)
        kinds = {(r["kind"], r["status"]) for r in d["results"]}
        case("svg: full-size rect is the background", all(r["bg"] == "#000000" for r in d["results"]), out[:200])
        case("svg: dim text fails, low-contrast line only WARNs", ("text", "FAIL") in kinds and ("graphic", "WARN") in kinds, str(kinds))
        grouped = tmp / "grouped.svg"
        grouped.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
                           '<rect width="200" height="100" fill="#ffffff"/>'
                           '<g fill="#bbbbbb" stroke="#cccccc"><text x="1" y="9">pale</text>'
                           '<g style="fill:#333333"><text x="1" y="20">dark</text></g>'
                           '<line x1="0" y1="0" x2="9" y2="9"/></g>'
                           '<text x="1" y="40">plain</text></svg>')
        code, out = run("scan", str(grouped), "--json")
        rows = json.loads(out)["results"]
        by = {r["context"]: r for r in rows}
        case("svg: text takes its colour from an enclosing <g>",
             by.get("<text> pale", {}).get("fg") == "#BBBBBB" and by["<text> pale"]["status"] == "FAIL", out[:300])
        case("svg: an inner <g> style overrides the outer one",
             by.get("<text> dark", {}).get("fg") == "#333333" and by["<text> dark"]["status"] == "PASS", out[:300])
        case("svg: after the group closes, text is black again",
             by.get("<text> plain", {}).get("fg") == "#000000", out[:300])
        case("svg: a line takes its stroke from the group, and is not judged on fill",
             [(r["context"], r["fg"]) for r in rows if r["context"].startswith("<line>")] == [("<line> stroke", "#CCCCCC")],
             str([(r["context"], r["fg"]) for r in rows]))
        axis = tmp / "axis.svg"
        axis.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">\n'
                        '<g fill="#737373" font-size="12"><text x="1" y="9">tick</text>'
                        '<text x="1" y="20" fill="inherit">said inherit</text>'
                        '<text x="1" y="30" fill="#222222">own fill</text></g>\n'
                        '<g style="fill:#737373;stroke:#737373"><g font-size="12"><text x="1" y="40">deep</text>'
                        '<circle cx="5" cy="5" r="3"/></g></g>\n'
                        '<!-- <g fill="#BBBBBB"> -->\n'
                        '<g fill="#737373"><!-- </g> --><text x="1" y="50">after a comment</text></g></svg>')
        code, out = run("scan", str(axis), "--json")
        rows = json.loads(out)["results"]
        by = {r["context"]: r for r in rows}
        tick = by.get("<text> tick", {})
        case("svg: text in <g fill=\"#737373\"> is measured at 4.74:1, not as black",
             tick.get("fg") == "#737373" and tick.get("ratio") == 4.74 and tick.get("status") == "PASS", str(tick))
        case("svg: fill=\"inherit\" on the text takes the group's colour",
             by.get("<text> said inherit", {}).get("fg") == "#737373", out[:300])
        case("svg: the text's own fill wins over the group's", by.get("<text> own fill", {}).get("fg") == "#222222", out[:300])
        case("svg: style=\"fill:...\" on a <g> reaches text two groups down",
             by.get("<text> deep", {}).get("fg") == "#737373" and by["<text> deep"]["ratio"] == 4.74, out[:300])
        case("svg: a shape takes both fill and stroke from an ancestor <g style>",
             sorted((r["context"], r["fg"]) for r in rows if r["context"].startswith("<circle>"))
             == [("<circle> fill", "#737373"), ("<circle> stroke", "#737373")], str([(r["context"], r["fg"]) for r in rows]))
        case("svg: <g> and </g> inside comments are ignored",
             by.get("<text> after a comment", {}).get("fg") == "#737373", out[:300])
        dark = tmp / "dark.svg"
        dark.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100">'
                        '<g fill="#000000"><rect width="200" height="100"/></g>'
                        '<text x="1" y="9" fill="#FFFFFF">light</text></svg>')
        code, out = run("scan", str(dark), "--json")
        rows = json.loads(out)["results"]
        case("svg: a full-size background rect may take its fill from a <g>",
             [(r["context"], r["bg"], r["status"]) for r in rows] == [("<text> light", "#000000", "PASS")] and code == 0,
             str([(r["context"], r["bg"], r["status"]) for r in rows]))
        bad = tmp / "notes.docx"
        bad.write_text("x")
        code, out = run("scan", str(bad))
        case("scan: unsupported file type exits 2", code == 2, out)
        code, out = run("scan", str(tmp / "missing.css"))
        case("scan: missing file exits 2", code == 2, out)
        css = tmp / "ok.css"
        css.write_text("body { color: #222; background: #fff; }\n")
        code, out = run("scan", str(css))
        case("scan: a passing stylesheet exits 0", code == 0, out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("%d/%d passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
