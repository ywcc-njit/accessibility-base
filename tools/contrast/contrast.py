#!/usr/bin/env python3
"""WCAG 2.x colour contrast: single pairs, palette files, and colours found in CSS, HTML, SVG and LaTeX.

Usage:
    python contrast.py ratio FG [BG] [--need 4.5] [--json]
    python contrast.py palette FILE [--bg #FFFFFF] [--min 4.5] [--pairs] [--json]
    python contrast.py scan FILE [FILE ...] [--bg #FFFFFF] [--json]

What it checks
    ratio    the WCAG contrast ratio of two colours, judged for normal text (4.5:1), large text
             (3:1, i.e. 18 pt, or 14 pt bold), graphics and UI parts (3:1) and AAA text (7:1).
    palette  every colour of a palette file against its background: JSON (any nesting; a "bg" or
             "background" key sets the background of its group), or text lines "name #RRGGBB".
             --pairs also prints the contrast between palette colours, for plot series that must
             be told apart.
    scan     best-effort extraction of colours: CSS rules and style attributes (color with
             background in the same rule), HTML <font color>, SVG text fill (text) and shape
             stroke/fill (graphics), LaTeX \\definecolor, \\colorlet, \\textcolor, \\color and
             \\colorbox. An SVG element with no fill or stroke of its own (or set to inherit)
             takes it from the nearest enclosing <g>, <svg> or <a> that sets one, as an attribute
             or in style=; text with none at all is black. Colours whose use is unknown (palette
             entries, LaTeX definitions, CSS variables) FAIL below 3:1 and WARN between 3:1 and
             4.5:1 ("large text or graphics only").

Every failing colour gets a suggestion: the nearest shade of the same hue (HLS lightness moved
toward black or white) that passes, aimed a little above the threshold (--margin, default 0.2)
because Ally has flagged colours measured just above 4.5:1.

What it cannot check
    Text drawn inside raster images (PNG, JPG, slides exported as pictures), gradients, transparency,
    colours set by scripts or by class rules in an SVG <style> block, inherited colours across
    files, and whether a colour carries meaning on
    its own (WCAG 1.4.1). Pass/fail uses the exact WCAG thresholds without rounding.

Exit codes: 0 all pass, 1 at least one FAIL, 2 usage or input error.
"""
import argparse
import colorsys
import json
import re
import sys
from pathlib import Path

TEXT, LARGE, GRAPHIC, AAA = 4.5, 3.0, 3.0, 7.0

# CSS named colours (CSS Color Module Level 4).
_NAMED = """aliceblue f0f8ff antiquewhite faebd7 aqua 00ffff aquamarine 7fffd4 azure f0ffff beige f5f5dc
bisque ffe4c4 black 000000 blanchedalmond ffebcd blue 0000ff blueviolet 8a2be2 brown a52a2a burlywood deb887
cadetblue 5f9ea0 chartreuse 7fff00 chocolate d2691e coral ff7f50 cornflowerblue 6495ed cornsilk fff8dc
crimson dc143c cyan 00ffff darkblue 00008b darkcyan 008b8b darkgoldenrod b8860b darkgray a9a9a9 darkgreen 006400
darkgrey a9a9a9 darkkhaki bdb76b darkmagenta 8b008b darkolivegreen 556b2f darkorange ff8c00 darkorchid 9932cc
darkred 8b0000 darksalmon e9967a darkseagreen 8fbc8f darkslateblue 483d8b darkslategray 2f4f4f
darkslategrey 2f4f4f darkturquoise 00ced1 darkviolet 9400d3 deeppink ff1493 deepskyblue 00bfff dimgray 696969
dimgrey 696969 dodgerblue 1e90ff firebrick b22222 floralwhite fffaf0 forestgreen 228b22 fuchsia ff00ff
gainsboro dcdcdc ghostwhite f8f8ff gold ffd700 goldenrod daa520 gray 808080 green 008000 greenyellow adff2f
grey 808080 honeydew f0fff0 hotpink ff69b4 indianred cd5c5c indigo 4b0082 ivory fffff0 khaki f0e68c
lavender e6e6fa lavenderblush fff0f5 lawngreen 7cfc00 lemonchiffon fffacd lightblue add8e6 lightcoral f08080
lightcyan e0ffff lightgoldenrodyellow fafad2 lightgray d3d3d3 lightgreen 90ee90 lightgrey d3d3d3
lightpink ffb6c1 lightsalmon ffa07a lightseagreen 20b2aa lightskyblue 87cefa lightslategray 778899
lightslategrey 778899 lightsteelblue b0c4de lightyellow ffffe0 lime 00ff00 limegreen 32cd32 linen faf0e6
magenta ff00ff maroon 800000 mediumaquamarine 66cdaa mediumblue 0000cd mediumorchid ba55d3 mediumpurple 9370db
mediumseagreen 3cb371 mediumslateblue 7b68ee mediumspringgreen 00fa9a mediumturquoise 48d1cc
mediumvioletred c71585 midnightblue 191970 mintcream f5fffa mistyrose ffe4e1 moccasin ffe4b5 navajowhite ffdead
navy 000080 oldlace fdf5e6 olive 808000 olivedrab 6b8e23 orange ffa500 orangered ff4500 orchid da70d6
palegoldenrod eee8aa palegreen 98fb98 paleturquoise afeeee palevioletred db7093 papayawhip ffefd5
peachpuff ffdab9 peru cd853f pink ffc0cb plum dda0dd powderblue b0e0e6 purple 800080 rebeccapurple 663399
red ff0000 rosybrown bc8f8f royalblue 4169e1 saddlebrown 8b4513 salmon fa8072 sandybrown f4a460 seagreen 2e8b57
seashell fff5ee sienna a0522d silver c0c0c0 skyblue 87ceeb slateblue 6a5acd slategray 708090 slategrey 708090
snow fffafa springgreen 00ff7f steelblue 4682b4 tan d2b48c teal 008080 thistle d8bfd8 tomato ff6347
turquoise 40e0d0 violet ee82ee wheat f5deb3 white ffffff whitesmoke f5f5f5 yellow ffff00 yellowgreen 9acd32"""
CSS_NAMES = dict(zip(_NAMED.split()[0::2], _NAMED.split()[1::2]))

# xcolor's base names (as defined by xcolor, not by CSS).
XCOLOR_BASE = {
    "red": "FF0000", "green": "00FF00", "blue": "0000FF", "cyan": "00FFFF", "magenta": "FF00FF",
    "yellow": "FFFF00", "black": "000000", "white": "FFFFFF", "gray": "808080", "darkgray": "404040",
    "lightgray": "BFBFBF", "brown": "BF8040", "lime": "BFFF00", "olive": "808000", "orange": "FF8000",
    "pink": "FFBFBF", "purple": "BF0040", "teal": "008080", "violet": "800080",
}


class ColourError(ValueError):
    pass


# ---------------------------------------------------------------- colour maths

def parse_colour(text, names=None):
    """Return 'RRGGBB' (upper case) for #RGB, #RRGGBB(AA), RRGGBB, rgb()/rgba(), hsl(), or a name."""
    s = text.strip().strip('"\'').strip()
    low = s.lower()
    if names and low in names:
        return names[low]
    if low in CSS_NAMES:
        return CSS_NAMES[low].upper()
    m = re.fullmatch(r"#?([0-9a-f]{3}|[0-9a-f]{4}|[0-9a-f]{6}|[0-9a-f]{8})", low)
    if m and (s.startswith("#") or len(m.group(1)) in (6, 8)):
        h = m.group(1)
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        return h[:6].upper()
    m = re.fullmatch(r"rgba?\(\s*([^)]*)\)", low)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m.group(1)) if p][:3]
        if len(parts) == 3:
            vals = []
            for p in parts:
                v = float(p[:-1]) * 2.55 if p.endswith("%") else float(p)
                vals.append(max(0, min(255, round(v))))
            return "%02X%02X%02X" % tuple(vals)
    m = re.fullmatch(r"hsla?\(\s*([^)]*)\)", low)
    if m:
        parts = [p for p in re.split(r"[\s,/]+", m.group(1)) if p][:3]
        if len(parts) == 3:
            hue = float(parts[0].replace("deg", "")) / 360.0
            sat, lig = float(parts[1].rstrip("%")) / 100, float(parts[2].rstrip("%")) / 100
            return to_hex(colorsys.hls_to_rgb(hue % 1.0, lig, sat))
    raise ColourError("not a colour: %r" % text)


def to_hex(rgb01):
    return "%02X%02X%02X" % tuple(max(0, min(255, round(c * 255))) for c in rgb01)


def rgb01(hexrgb):
    return tuple(int(hexrgb[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def luminance(hexrgb):
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb01(hexrgb))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(fg, bg):
    a, b = sorted((luminance(fg), luminance(bg)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def suggest(fg, bg, need):
    """Nearest shade of fg's hue (HLS lightness moved) with ratio >= need against bg, or None."""
    if ratio(fg, bg) >= need:
        return fg
    h, l, s = colorsys.rgb_to_hls(*rgb01(fg))
    darker_first = luminance(bg) >= luminance(fg)
    for darker in (darker_first, not darker_first):
        lo, hi = (0.0, l) if darker else (l, 1.0)
        end = to_hex(colorsys.hls_to_rgb(h, lo if darker else hi, s))
        if ratio(end, bg) < need:
            continue
        for _ in range(40):            # keep the lightness closest to the original that passes
            mid = (lo + hi) / 2
            ok = ratio(to_hex(colorsys.hls_to_rgb(h, mid, s)), bg) >= need
            if darker:
                lo, hi = (lo, mid) if not ok else (mid, hi)
            else:
                lo, hi = (mid, hi) if not ok else (lo, mid)
        cand = to_hex(colorsys.hls_to_rgb(h, lo if darker else hi, s))
        if ratio(cand, bg) >= need:
            return cand
        return end
    return None


def judge(fg, bg, kind, margin, large=False):
    """One result row. kind: text | graphic | unknown."""
    r = ratio(fg, bg)
    if kind == "text":
        need = LARGE if large else TEXT
        status = "PASS" if r >= need else "FAIL"
    elif kind == "graphic":
        need = GRAPHIC
        status = "PASS" if r >= need else "WARN"   # decorative shapes are exempt, so not a FAIL
    else:
        need = TEXT
        status = "PASS" if r >= TEXT else ("WARN" if r >= LARGE else "FAIL")
    row = {"fg": "#" + fg, "bg": "#" + bg, "ratio": round(r, 2), "need": need, "status": status}
    if status != "PASS":
        s = suggest(fg, bg, need + margin)
        row["suggest"] = ("#" + s) if s else None
        if s:
            row["suggest_ratio"] = round(ratio(s, bg), 2)
    return row


# ---------------------------------------------------------------- palette files

SKIP_DEFAULT = r"^(bg|background|paper|page|tint|surface|line|lines|border|grid|rule|faint|shade)$"


def load_palette(path):
    """Return a list of (name, colour, background-or-None)."""
    text = Path(path).read_text(encoding="utf-8-sig")
    entries = []
    if path.lower().endswith(".json") or text.lstrip().startswith(("{", "[")):
        data = json.loads(text)

        def walk(node, prefix, bg):
            if isinstance(node, dict):
                local_bg = bg
                for k in ("bg", "background", "background-color", "paper"):
                    if isinstance(node.get(k), str):
                        try:
                            local_bg = parse_colour(node[k])
                            break
                        except ColourError:
                            pass
                for k, v in node.items():
                    walk(v, prefix + [str(k)], local_bg)
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, prefix + [str(i)], bg)
            elif isinstance(node, str):
                try:
                    entries.append((".".join(prefix), parse_colour(node), bg))
                except ColourError:
                    pass
        walk(data, [], None)
    else:
        for line in text.splitlines():
            if not line.strip() or line.strip().startswith(("%", "//", ";")):
                continue
            tokens = [t for t in re.split(r"[\s,:=;]+", line.strip()) if t]
            colour, name = None, []
            for t in tokens:
                if colour is None:
                    try:
                        colour = parse_colour(t)
                        continue
                    except ColourError:
                        pass
                name.append(t)
            if colour:
                entries.append((" ".join(name) or "#" + colour, colour, None))
    return entries


# ---------------------------------------------------------------- scanning files

def _line_of(text, pos):
    return text.count("\n", 0, pos) + 1


def _decls(block):
    out = {}
    for part in block.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _font_large(decls):
    size = decls.get("font-size", "")
    bold = decls.get("font-weight", "") in ("bold", "bolder", "600", "700", "800", "900")
    m = re.match(r"([\d.]+)\s*(px|pt|em|rem)?", size)
    if not m:
        return False
    v, unit = float(m.group(1)), (m.group(2) or "px")
    pt = v * 0.75 if unit == "px" else v if unit == "pt" else v * 12
    return pt >= 18 or (bold and pt >= 14)


def _css_colour(value, variables):
    v = value.replace("!important", "").strip()
    m = re.match(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^)]+))?\)", v)
    if m:
        if m.group(1) in variables:
            return variables[m.group(1)]
        v = (m.group(2) or "").strip()
    if not v or v.lower() in ("inherit", "initial", "unset", "currentcolor", "transparent", "none"):
        return None
    try:
        return parse_colour(v.split()[0] if not v.lower().startswith(("rgb", "hsl")) else v)
    except ColourError:
        return None


def scan_css(text, base_line, rows, args, src, variables):
    for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;}{]+)", text):
        c = _css_colour(m.group(2), variables)
        if c:
            variables[m.group(1)] = c
    for m in re.finditer(r"([^{}]*)\{([^{}]*)\}", text):
        selector, body = m.group(1).strip(), m.group(2)
        _check_decls(_decls(body), selector[-60:], base_line + _line_of(text, m.start(2)) - 1,
                     rows, args, src, variables)


def _check_decls(d, context, line, rows, args, src, variables):
    fg = _css_colour(d.get("color", ""), variables)
    bgv = d.get("background-color") or d.get("background") or ""
    bg = _css_colour(bgv, variables) if bgv and not bgv.lower().startswith(("url", "linear", "radial")) else None
    if fg is None:
        return
    assumed = bg is None
    bg = bg or args.bg
    row = judge(fg, bg, "text", args.margin, large=_font_large(d))
    row.update(file=src, line=line, kind="text", context=context.strip()[:80],
               background="assumed" if assumed else "set")
    rows.append(row)


def scan_html(text, rows, args, src):
    variables = {}
    for m in re.finditer(r"<style[^>]*>(.*?)</style>", text, re.S | re.I):
        scan_css(m.group(1), _line_of(text, m.start(1)), rows, args, src, variables)
    for m in re.finditer(r"<([a-zA-Z][\w:-]*)([^>]*?)\sstyle\s*=\s*(\"[^\"]*\"|'[^']*')", text):
        _check_decls(_decls(m.group(3)[1:-1]), "<%s style>" % m.group(1), _line_of(text, m.start()),
                     rows, args, src, variables)
    for m in re.finditer(r"<font[^>]*\scolor\s*=\s*[\"']?([#\w]+)", text, re.I):
        try:
            fg = parse_colour(m.group(1))
        except ColourError:
            continue
        row = judge(fg, args.bg, "text", args.margin)
        row.update(file=src, line=_line_of(text, m.start()), kind="text", context="<font color>",
                   background="assumed")
        rows.append(row)
    for m in re.finditer(r"<svg\b.*?</svg>", text, re.S | re.I):
        scan_svg(m.group(0), rows, args, src, _line_of(text, m.start()) - 1)


def _attr(tag, name):
    m = re.search(r"\s%s\s*=\s*(\"[^\"]*\"|'[^']*')" % re.escape(name), tag)
    return m.group(1)[1:-1] if m else None


def _svg_paint(tag, prop):
    """An SVG element's own fill or stroke (style= wins over the attribute); None if unset or inherit."""
    val = _decls(_attr(tag, "style") or "").get(prop) or _attr(tag, prop)
    if val is None or val.strip().lower() in ("", "inherit"):
        return None
    return val.strip()


def _svg_elements(text):
    """Yield (match, tag, inherited paint) for each opening SVG element that is not a container.

    fill and stroke set on <svg>, <g>, <a>, <symbol> or <switch>, as attributes or in style=,
    apply to everything inside it unless an inner element sets its own: the paint is the
    nearest enclosing container's value for each of the two.
    """
    inherited = [{}]
    for m in re.finditer(r"<(/?)([A-Za-z][\w:-]*)\b([^>]*?)(/?)>", text):
        closing, tag, selfclosing = m.group(1), m.group(2).lower(), m.group(4)
        if tag in ("svg", "g", "a", "symbol", "switch"):
            if closing:
                if len(inherited) > 1:
                    inherited.pop()
            elif not selfclosing:
                paint = dict(inherited[-1])
                for prop in ("fill", "stroke"):
                    val = _svg_paint(m.group(0), prop)
                    if val:
                        paint[prop] = val
                inherited.append(paint)
        elif not closing:
            yield m, tag, inherited[-1]


def scan_svg(text, rows, args, src, base_line=0):
    # Blank out comments (keeping offsets and line numbers): a commented-out <g> is not a group.
    text = re.sub(r"<!--.*?-->", lambda c: re.sub(r"[^\n]", " ", c.group(0)), text, flags=re.S)
    elements = list(_svg_elements(text))
    bg = args.bg
    # The first <rect> is taken as the background when it covers the whole picture. Its fill may
    # come from an enclosing <g>.
    root = re.search(r"<svg\b[^>]*>", text)
    first = next(((m, paint) for m, tag, paint in elements if tag == "rect"), None)
    if first:
        rect, paint = first[0].group(0), first[1]
        width = _attr(rect, "width")
        full = width == "100%" or (root is not None and width is not None and width == _attr(root.group(0), "width"))
        if full and _attr(rect, "x") in (None, "0") and _attr(rect, "y") in (None, "0"):
            fill = _svg_paint(rect, "fill") or paint.get("fill")
            try:
                bg = parse_colour(fill) if fill else bg
            except ColourError:
                pass
    for m, tag, inherited in elements:
        if tag not in ("text", "tspan", "line", "path", "rect", "circle", "ellipse", "polyline", "polygon"):
            continue
        attrs = m.group(0)
        style = _decls(_attr(attrs, "style") or "")
        line = base_line + _line_of(text, m.start())
        if tag in ("text", "tspan"):
            fill = _svg_paint(attrs, "fill")
            if fill is None and tag == "tspan":
                continue          # same colour as its <text>, which is already reported
            fill = fill or inherited.get("fill") or "#000000"
            try:
                fg = parse_colour(fill)
            except ColourError:
                continue
            size = style.get("font-size") or _attr(attrs, "font-size") or ""
            weight = style.get("font-weight") or _attr(attrs, "font-weight") or ""
            large = _font_large({"font-size": size, "font-weight": weight})
            row = judge(fg, bg, "text", args.margin, large=large)
            snippet = re.sub(r"<[^>]+>", "", text[m.end():text.find("<", m.end())])[:40]
            row.update(file=src, line=line, kind="text", context="<%s> %s" % (tag, snippet.strip()),
                       background="svg")
            rows.append(row)
        else:
            for prop in ("stroke", "fill"):
                if prop == "fill" and tag == "line":
                    continue  # a line has no inside to fill
                val = _svg_paint(attrs, prop) or inherited.get(prop)
                if not val or val.lower() in ("none", "transparent") or val.startswith("url"):
                    continue
                try:
                    fg = parse_colour(val)
                except ColourError:
                    continue
                if fg == bg:
                    continue
                row = judge(fg, bg, "graphic", args.margin)
                row.update(file=src, line=line, kind="graphic", context="<%s> %s" % (tag, prop),
                           background="svg")
                rows.append(row)


def _xcolor_mix(expr, names):
    """Evaluate an xcolor expression such as 'blue!60', 'red!30!black', 'teal!50!white!80!black'."""
    expr = expr.strip()
    parts = expr.split("!")
    try:
        cur = rgb01(_xname(parts[0], names))
    except (ColourError, KeyError):
        raise ColourError(expr)
    i = 1
    while i < len(parts):
        pct = float(parts[i]) / 100.0
        other = rgb01(_xname(parts[i + 1], names)) if i + 1 < len(parts) and parts[i + 1] else (1.0, 1.0, 1.0)
        cur = tuple(pct * a + (1 - pct) * b for a, b in zip(cur, other))
        i += 2
    return to_hex(cur)


def _xname(name, names):
    n = name.strip().lstrip("-")
    if n.lower() in names:
        return names[n.lower()]
    if n.lower() in XCOLOR_BASE:
        return XCOLOR_BASE[n.lower()]
    return parse_colour(n)


def _tex_model(model, spec):
    model, vals = model.strip(), [v.strip() for v in spec.split(",")]
    if model == "HTML":
        return parse_colour(spec.strip())
    if model == "RGB":
        return "%02X%02X%02X" % tuple(int(float(v)) for v in vals)
    if model == "rgb":
        return to_hex(tuple(float(v) for v in vals))
    if model == "gray":
        return to_hex((float(vals[0]),) * 3)
    if model == "cmyk":
        c, m_, y, k = (float(v) for v in vals)
        return to_hex(((1 - c) * (1 - k), (1 - m_) * (1 - k), (1 - y) * (1 - k)))
    if model == "cmy":
        return to_hex(tuple(1 - float(v) for v in vals))
    raise ColourError("%s{%s}" % (model, spec))


def scan_tex(text, rows, args, src):
    names = {}
    defs = []
    pat = re.compile(r"\\(definecolor|providecolor|colorlet)(?:\[[^\]]*\])?\{([^}]*)\}(?:\{([^}]*)\})?(?:\{([^}]*)\})?")
    for m in pat.finditer(text):
        if text[:m.start()].rsplit("\n", 1)[-1].lstrip().startswith("%"):
            continue
        cmd, name = m.group(1), m.group(2).strip()
        try:
            c = _xcolor_mix(m.group(3), names) if cmd == "colorlet" else _tex_model(m.group(3) or "", m.group(4) or "")
        except (ColourError, ValueError, IndexError):
            continue
        names[name.lower()] = c
        defs.append((name, c, _line_of(text, m.start())))
    for name, c, line in defs:
        row = judge(c, args.bg, "unknown", args.margin)
        row.update(file=src, line=line, kind="definition", context=name, background="assumed")
        rows.append(row)
    for m in re.finditer(r"\\(textcolor|color)\{([^}]*)\}", text):
        if text[:m.start()].rsplit("\n", 1)[-1].lstrip().startswith("%"):
            continue
        expr = m.group(2)
        if expr.lower() in names and "!" not in expr:
            continue          # a named colour: already reported at its definition
        try:
            c = _xcolor_mix(expr, names)
        except (ColourError, ValueError, IndexError):
            continue
        row = judge(c, args.bg, "text", args.margin)
        row.update(file=src, line=_line_of(text, m.start()), kind="text", context="\\%s{%s}" % (m.group(1), expr),
                   background="assumed")
        rows.append(row)
    for m in re.finditer(r"\\colorbox\{([^}]*)\}", text):
        try:
            c = _xcolor_mix(m.group(1), names)
        except (ColourError, ValueError, IndexError):
            continue
        row = judge("000000", c, "text", args.margin)
        row.update(file=src, line=_line_of(text, m.start()), kind="text", context="black text on \\colorbox{%s}" % m.group(1),
                   background="set")
        rows.append(row)


def scan_file(path, rows, args):
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    ext = p.suffix.lower()
    if ext in (".css", ".scss"):
        variables = {}
        scan_css(text, 1, rows, args, str(p), variables)
        for name, c in variables.items():
            m = re.search(re.escape(name) + r"\s*:", text)
            row = judge(c, args.bg, "unknown", args.margin)
            row.update(file=str(p), line=_line_of(text, m.start()) if m else 0, kind="definition",
                       context=name, background="assumed")
            rows.append(row)
    elif ext in (".html", ".htm", ".xhtml"):
        scan_html(text, rows, args, str(p))
    elif ext == ".svg":
        scan_svg(text, rows, args, str(p))
    elif ext in (".sty", ".tex", ".cls", ".ltx"):
        scan_tex(text, rows, args, str(p))
    else:
        raise ColourError("unsupported file type: %s (use .css .html .svg .sty .tex .cls)" % p.name)


# ---------------------------------------------------------------- output

def print_rows(rows, header):
    print(header)
    if not rows:
        print("  (no colours found)")
    for r in rows:
        where = ("%s:%s " % (Path(r["file"]).name, r["line"])) if "file" in r else ""
        what = r.get("context") or r.get("name") or ""
        line = "  %-4s %s%s %s on %s = %.2f:1 (needs %.1f)" % (
            r["status"], where, ("[%s]" % what) if what else "", r["fg"], r["bg"], r["ratio"], r["need"])
        if r.get("background") == "assumed":
            line += " [background assumed]"
        if r["status"] != "PASS":
            line += "  -> try %s (%.2f:1)" % (r["suggest"], r["suggest_ratio"]) if r.get("suggest") else "  -> no shade of this hue passes"
        print(line)


def summary(rows):
    n = {k: sum(1 for r in rows if r["status"] == k) for k in ("PASS", "WARN", "FAIL")}
    return n


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = ap.add_subparsers(dest="cmd")
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    common.add_argument("--margin", type=float, default=0.2,
                        help="suggestions aim this far above the threshold (default 0.2)")
    a = sub.add_parser("ratio", parents=[common], help="contrast of two colours")
    a.add_argument("fg")
    a.add_argument("bg", nargs="?", default="#FFFFFF")
    a.add_argument("--need", type=float, default=TEXT, help="threshold for the exit code (default 4.5)")
    b = sub.add_parser("palette", parents=[common], help="check a palette file")
    b.add_argument("file")
    b.add_argument("--bg", default=None, help="background when the file names none (default #FFFFFF)")
    b.add_argument("--min", type=float, default=TEXT, help="threshold: 4.5 text (default), 3 graphics or plot series")
    b.add_argument("--skip", default=SKIP_DEFAULT, help="regex of entry names that are backgrounds, not checked")
    b.add_argument("--pairs", action="store_true", help="also report contrast between palette colours")
    c = sub.add_parser("scan", parents=[common], help="find colours in CSS/HTML/SVG/LaTeX files")
    c.add_argument("files", nargs="+")
    c.add_argument("--bg", default="#FFFFFF", help="background where none is set (default #FFFFFF)")
    args = ap.parse_args(argv)
    if not args.cmd:
        ap.print_help()
        return 2
    try:
        if args.cmd == "ratio":
            fg, bg = parse_colour(args.fg), parse_colour(args.bg)
            r = ratio(fg, bg)
            res = {"fg": "#" + fg, "bg": "#" + bg, "ratio": round(r, 2),
                   "normal_text_AA_4.5": r >= TEXT, "large_text_AA_3": r >= LARGE,
                   "graphics_3": r >= GRAPHIC, "normal_text_AAA_7": r >= AAA, "need": args.need}
            ok = r >= args.need
            if not ok:
                s = suggest(fg, bg, args.need + args.margin)
                res["suggest"] = "#" + s if s else None
                res["suggest_ratio"] = round(ratio(s, bg), 2) if s else None
            if args.json:
                print(json.dumps(res, indent=2))
            else:
                print("%s on %s: %.2f:1" % (res["fg"], res["bg"], r))
                for label, need in (("normal text, AA", TEXT), ("large text (18 pt, or 14 pt bold), AA", LARGE),
                                    ("graphics and UI parts", GRAPHIC), ("normal text, AAA", AAA)):
                    print("  %-4s %s (needs %.1f)" % ("PASS" if r >= need else "FAIL", label, need))
                if not ok:
                    print("  -> nearest passing shade for %.1f:1: %s (%.2f:1)" % (
                        args.need, res.get("suggest"), res.get("suggest_ratio") or 0))
            return 0 if ok else 1

        if args.cmd == "palette":
            entries = load_palette(args.file)
            if not entries:
                print("error: no colours found in %s" % args.file, file=sys.stderr)
                return 2
            default_bg = parse_colour(args.bg) if args.bg else "FFFFFF"
            skip = re.compile(args.skip, re.I)
            rows, skipped = [], []
            for name, col, bg in entries:
                if skip.search(name.split(".")[-1]):
                    skipped.append(name)
                    continue
                bgc = parse_colour(args.bg) if args.bg else (bg or default_bg)
                r = ratio(col, bgc)
                status = "PASS" if r >= args.min else "FAIL"
                row = {"name": name, "fg": "#" + col, "bg": "#" + bgc, "ratio": round(r, 2),
                       "need": args.min, "status": status}
                if status == "FAIL":
                    s = suggest(col, bgc, args.min + args.margin)
                    row["suggest"] = "#" + s if s else None
                    row["suggest_ratio"] = round(ratio(s, bgc), 2) if s else None
                rows.append(row)
            pairs = []
            if args.pairs:
                checked = [(r["name"], r["fg"][1:]) for r in rows]
                for i in range(len(checked)):
                    for j in range(i + 1, len(checked)):
                        (n1, c1), (n2, c2) = checked[i], checked[j]
                        pr = ratio(c1, c2)
                        pairs.append({"a": n1, "b": n2, "ratio": round(pr, 2),
                                      "status": "PASS" if pr >= GRAPHIC else "WARN"})
            n = summary(rows)
            if args.json:
                print(json.dumps({"file": args.file, "results": rows, "pairs": pairs, "skipped": skipped,
                                  "summary": n}, indent=2))
            else:
                print_rows(rows, "%s: %d colours checked against their background, threshold %.1f:1" % (
                    args.file, len(rows), args.min))
                if skipped:
                    print("  skipped as backgrounds: %s" % ", ".join(skipped))
                if pairs:
                    print("  between palette colours (3:1 lets series be told apart without hue):")
                    for p in pairs:
                        print("    %-4s %s / %s = %.2f:1" % (p["status"], p["a"], p["b"], p["ratio"]))
                print("  -> %d pass, %d warn, %d fail" % (n["PASS"], n["WARN"], n["FAIL"]))
            return 1 if n["FAIL"] else 0

        if args.cmd == "scan":
            args.bg = parse_colour(args.bg)
            rows = []
            for f in args.files:
                if not Path(f).is_file():
                    print("error: no such file: %s" % f, file=sys.stderr)
                    return 2
                scan_file(f, rows, args)
            n = summary(rows)
            if args.json:
                print(json.dumps({"results": rows, "summary": n}, indent=2))
            else:
                print_rows(rows, "%d colour uses found in %d file(s)" % (len(rows), len(args.files)))
                print("  -> %d pass, %d warn, %d fail" % (n["PASS"], n["WARN"], n["FAIL"]))
            return 1 if n["FAIL"] else 0
    except (ColourError, json.JSONDecodeError, OSError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
