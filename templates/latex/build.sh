#!/bin/sh
# build.sh - build tagged PDFs and check them before they can be posted.
#
#   sh build.sh                       build every .tex here whose first line is \DocumentMetadata
#   sh build.sh notes-example         build one document (name with or without .tex)
#   ENGINE=lualatex sh build.sh       use LuaLaTeX instead of pdfLaTeX
#   CHECKER=/path/to/accessibility-base/tools/pdf/check_pdf.py PYTHON=python3 sh build.sh
#
# For each document: compile into build/ (2 to 4 runs, until LaTeX stops asking for a rerun);
# fail on LaTeX errors, unclosed tag structures, graphics without alt text and missing
# characters; warn on tikzpictures in the body without alt=; run check_pdf.py; and only then
# copy the PDF to pdf/. A failed document's old copy in pdf/ is deleted, so a stale PDF can
# never be posted by mistake. Exit code 0 only if every document passed.
#
# The checker is found from CHECKER, else A11Y_CHECK_PDF, else ../../tools/pdf/check_pdf.py
# (this folder inside the accessibility-base repository). a11y-base.sty must sit beside the
# .tex files (or on TEXINPUTS).
cd "$(dirname "$0")" || exit 2
here=$(pwd)
engine=${ENGINE:-pdflatex}
python=${PYTHON:-python3}
# Run it, not just find it: on Windows, python3 is often the Microsoft Store placeholder.
"$python" -c "import sys" >/dev/null 2>&1 || python=python
outdir=${OUTDIR:-pdf}
checker=${CHECKER:-${A11Y_CHECK_PDF:-$here/../../tools/pdf/check_pdf.py}}
[ -f "$checker" ] || { echo "check_pdf.py not found at $checker. Set CHECKER or A11Y_CHECK_PDF."; exit 2; }
command -v "$engine" >/dev/null 2>&1 || { echo "$engine is not on PATH (TeX Live 2025 or later is needed)."; exit 2; }

if [ $# -gt 0 ]; then docs="$*"; else
  docs=""
  for f in *.tex; do
    [ -f "$f" ] || continue
    head -n 1 "$f" | grep -q '^[[:space:]]*\\DocumentMetadata' && docs="$docs ${f%.tex}"
  done
fi
[ -n "$docs" ] || { echo 'No .tex file starts with \DocumentMetadata.'; exit 2; }
mkdir -p build "$outdir"

status=0
for d in $docs; do
  d=${d%.tex}
  echo "== $d"
  if [ ! -f "$d.tex" ]; then echo "   missing $d.tex"; status=1; continue; fi
  log="build/$d.log"
  compiled=1
  run=1
  while [ $run -le 4 ]; do
    if ! "$engine" -interaction=nonstopmode -halt-on-error -output-directory=build "$d.tex" >/dev/null 2>&1; then
      compiled=0; break
    fi
    if [ $run -ge 2 ] && ! grep -qiE 'rerun to get|please rerun|may have changed' "$log"; then break; fi
    run=$((run + 1))
  done
  errs=$(grep -cE '^!|Error:' "$log" 2>/dev/null); errs=${errs:-0}
  open=$(grep -c 'can not be closed' "$log" 2>/dev/null); open=${open:-0}
  noalt=$(grep -c 'Alternative text for graphic is missing' "$log" 2>/dev/null); noalt=${noalt:-0}
  miss=$(grep -c 'Missing character' "$log" 2>/dev/null); miss=${miss:-0}
  off=$(grep -c 'a11y-base Warning: Tagging is off' "$log" 2>/dev/null); off=${off:-0}
  echo "   LaTeX errors: $errs, unclosed tag structures: $open, graphics without alt text: $noalt, missing characters: $miss, tagging off: $off"
  # tikzpictures in the body with no alt= and no \figalt in the 5 lines before them
  pics=$(sed -n '/\\begin{document}/,$p' "$d.tex" | awk '
    /\\figalt/ { last = NR }
    /\\begin\{tikzpicture\}/ && !/alt[[:space:]]*=/ && !/artifact/ { if (!last || NR - last > 5) n++ }
    END { print n + 0 }')
  [ "$pics" -gt 0 ] && echo "   warning: $pics tikzpicture(s) in the body without alt= or \\figalt (they are not tagged as figures)"

  pdf="build/$d.pdf"
  bad=0
  if [ $compiled -eq 0 ] || [ ! -f "$pdf" ] || [ $((errs + open + noalt + miss + off)) -gt 0 ]; then bad=1; fi
  if [ $bad -eq 0 ]; then "$python" "$checker" --brief "$pdf" || bad=1; fi
  if [ $bad -eq 1 ]; then
    status=1
    if [ -f "$outdir/$d.pdf" ]; then rm -f "$outdir/$d.pdf"; echo "   removed the stale $outdir/$d.pdf"; fi
    echo "   FAILED: not copied to $outdir/ (see $log)"
    continue
  fi
  cp "$pdf" "$outdir/$d.pdf"
  echo "   ok: $outdir/$d.pdf"
done
exit $status
