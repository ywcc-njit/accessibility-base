# build.ps1 - build tagged PDFs and check them before they can be posted.
#
#   .\build.ps1                         build every .tex here whose first line is \DocumentMetadata
#   .\build.ps1 notes-example           build one document (name with or without .tex)
#   .\build.ps1 -Engine lualatex        use LuaLaTeX instead of pdfLaTeX
#   .\build.ps1 -Checker C:\path\accessibility-base\tools\pdf\check_pdf.py -Python py
#
# For each document: compile into build\ (2 to 4 runs, until LaTeX stops asking for a rerun);
# fail on LaTeX errors, unclosed tag structures, graphics without alt text and missing
# characters; warn on tikzpictures in the body without alt=; run check_pdf.py; and only then
# copy the PDF to pdf\. A failed document's old copy in pdf\ is deleted, so a stale PDF can
# never be posted by mistake. Exit code 0 only if every document passed.
#
# The checker is found from -Checker, else $env:A11Y_CHECK_PDF, else ..\..\tools\pdf\check_pdf.py
# (this folder inside the accessibility-base repository). a11y-base.sty must sit beside the
# .tex files (or on TEXINPUTS).
param(
  [string[]]$Docs,
  [ValidateSet('pdflatex', 'lualatex')][string]$Engine = 'pdflatex',
  [string]$Checker,
  [string]$Python = 'python',
  [string]$OutDir = 'pdf'
)
$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot

if (-not $Checker) { $Checker = $env:A11Y_CHECK_PDF }
if (-not $Checker) { $Checker = Join-Path $PSScriptRoot '..\..\tools\pdf\check_pdf.py' }
if (-not (Test-Path $Checker)) {
  Write-Host "check_pdf.py not found at $Checker. Pass -Checker or set A11Y_CHECK_PDF."
  exit 2
}
if (-not (Get-Command $Engine -ErrorAction SilentlyContinue)) {
  Write-Host "$Engine is not on PATH (TeX Live 2025 or later is needed)."
  exit 2
}
if (-not $Docs) {
  $Docs = Get-ChildItem -Filter *.tex | Where-Object {
    (Get-Content $_.FullName -TotalCount 1) -match '^\s*\\DocumentMetadata'
  } | ForEach-Object { $_.BaseName }
}
if (-not $Docs) { Write-Host 'No .tex file starts with \DocumentMetadata.'; exit 2 }
New-Item -ItemType Directory -Force build, $OutDir | Out-Null

$allOk = $true
foreach ($d in $Docs) {
  $d = $d -replace '\.tex$', ''
  Write-Host "== $d"
  if (-not (Test-Path "$d.tex")) { Write-Host "   missing $d.tex"; $allOk = $false; continue }
  $log = "build\$d.log"
  $compiled = $true
  for ($run = 1; $run -le 4; $run++) {
    & $Engine -interaction=nonstopmode -halt-on-error -output-directory=build "$d.tex" | Out-Null
    if ($LASTEXITCODE -ne 0) { $compiled = $false; break }
    $text = Get-Content $log -Raw -ErrorAction SilentlyContinue
    if ($run -ge 2 -and $text -notmatch '(?i)rerun to get|please rerun|may have changed') { break }
  }
  $lines = Get-Content $log -ErrorAction SilentlyContinue
  $counts = [ordered]@{
    'LaTeX errors'                  = @($lines | Select-String -Pattern '^!|Error:').Count
    'unclosed tag structures'       = @($lines | Select-String -Pattern 'can not be closed').Count
    'graphics without alt text'     = @($lines | Select-String -Pattern 'Alternative text for graphic is missing').Count
    'missing characters'            = @($lines | Select-String -Pattern 'Missing character').Count
    'tagging off'                   = @($lines | Select-String -Pattern 'a11y-base Warning: Tagging is off').Count
  }
  Write-Host ('   ' + (($counts.GetEnumerator() | ForEach-Object { "$($_.Key): $($_.Value)" }) -join ', '))
  # tikzpictures in the body with no alt= and no \figalt just before them become untagged text
  $src = Get-Content "$d.tex"
  $start = [array]::IndexOf(($src | ForEach-Object { $_ -match '\\begin\{document\}' }), $true)
  $noAlt = 0
  if ($start -ge 0) {
    for ($i = $start; $i -lt $src.Count; $i++) {
      if ($src[$i] -match '\\begin\{tikzpicture\}' -and $src[$i] -notmatch 'alt\s*=|artifact') {
        $before = ($src[[math]::Max($start, $i - 5)..$i] -join "`n")
        if ($before -notmatch '\\figalt') { $noAlt++ }
      }
    }
  }
  if ($noAlt) { Write-Host "   warning: $noAlt tikzpicture(s) in the body without alt= or \figalt (they are not tagged as figures)" }

  $pdf = "build\$d.pdf"
  $bad = (-not $compiled) -or (-not (Test-Path $pdf)) -or (($counts.Values | Measure-Object -Sum).Sum -gt 0)
  if (-not $bad) {
    & $Python $Checker --brief $pdf
    if ($LASTEXITCODE -ne 0) { $bad = $true }
  }
  if ($bad) {
    $allOk = $false
    if (Test-Path "$OutDir\$d.pdf") { Remove-Item "$OutDir\$d.pdf"; Write-Host "   removed the stale $OutDir\$d.pdf" }
    Write-Host "   FAILED: not copied to $OutDir\ (see $log)"
    continue
  }
  Copy-Item $pdf "$OutDir\$d.pdf" -Force
  Write-Host "   ok: $OutDir\$d.pdf"
}
if (-not $allOk) { exit 1 }
exit 0
