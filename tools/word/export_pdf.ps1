<#
.SYNOPSIS
Export a Word document (.docx) to a tagged PDF with Microsoft Word, with a timeout.

.DESCRIPTION
Usage:
    powershell -NoProfile -ExecutionPolicy Bypass -File export_pdf.ps1 FILE.docx [OUT.pdf]
        [-TimeoutSeconds 120] [-Retries 1] [-Method SaveAs2|ExportAsFixedFormat]
        [-Force] [-AllowExternal] [-Json]

Word exports tagged PDFs (headings, lists, tables, alt text) when it saves as PDF. Driving it
from a script can hang: a hidden Word stuck in ExportAsFixedFormat, or on a dialog nobody sees.
This script avoids the known causes and contains the rest:
  - it works on a copy in a fresh temporary folder (no OneDrive, network or locked paths);
  - it refuses documents that pull in outside parts (a linked picture or template) unless
    -AllowExternal, and documents protected by a password or rights management;
  - it saves with SaveAs2(pdf, wdFormatPDF), which worked where ExportAsFixedFormat hung
    (-Method ExportAsFixedFormat is available, with document structure tags and heading bookmarks);
  - Word runs hidden in a separate PowerShell process with alerts and macros off; if it does not
    finish within -TimeoutSeconds, that process and the Word instance it started are stopped
    (only that instance: its process id is recorded, and it must be a hidden automation instance),
    and the export is tried again -Retries times;
  - it never leaves a Word process of its own running.

It does not overwrite an existing PDF unless -Force. It does not check the PDF: run
tools/pdf/check_pdf.py on the result. Word needs a signed-in Windows user; it does not work from
a service or a scheduled task that runs whether or not the user is logged on.

Exit codes: 0 exported, 1 export failed or timed out, 2 usage or input error (including Word
not installed).
#>
param(
    [Parameter(Position = 0)][string]$Docx,
    [Parameter(Position = 1)][string]$Pdf,
    [int]$TimeoutSeconds = 120,
    [int]$Retries = 1,
    [ValidateSet('SaveAs2', 'ExportAsFixedFormat')][string]$Method = 'SaveAs2',
    [switch]$Force,
    [switch]$AllowExternal,
    [switch]$Json,
    [switch]$Help,
    # Internal: the child process that talks to Word.
    [switch]$Worker,
    [string]$PidFile,
    [string]$ResultFile
)

$ErrorActionPreference = 'Stop'

function Write-Result($obj, [int]$code) {
    if ($Json) {
        $obj | ConvertTo-Json -Depth 4
    } else {
        if ($obj.status -eq 'ok') {
            Write-Output ("PASS exported {0} ({1} pages, {2} s, {3}, attempt {4})" -f $obj.pdf, $obj.pages, $obj.seconds, $obj.method, $obj.attempts)
        } else {
            Write-Output ("FAIL {0}" -f $obj.message)
        }
        foreach ($n in $obj.notes) { Write-Output ("     note: {0}" -f $n) }
    }
    exit $code
}

# ------------------------------------------------------------------ worker (child process)
if ($Worker) {
    $result = @{ ok = $false; error = $null; pages = $null }
    $word = $null
    $doc = $null
    try {
        $before = @(Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
        $word = New-Object -ComObject Word.Application
        $mine = @(Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object { $_.Id } | Where-Object { $before -notcontains $_ })
        if ($mine.Count -eq 1) { [IO.File]::WriteAllText($PidFile, [string]$mine[0]) }
        $word.Visible = $false
        $word.DisplayAlerts = 0                          # wdAlertsNone
        try { $word.AutomationSecurity = 3 } catch { }   # msoAutomationSecurityForceDisable: no macros
        $missing = [Type]::Missing
        # A dummy password makes a protected file fail at once instead of waiting on a hidden prompt.
        $doc = $word.Documents.Open($Docx, $false, $true, $false, 'no-password', 'no-password', $false,
                                    'no-password', 'no-password', 0, $missing, $false, $false, $missing, $true)
        if ($Method -eq 'SaveAs2') {
            $doc.SaveAs2($Pdf, 17)                       # wdFormatPDF
        } else {
            # OutputFileName, wdExportFormatPDF, OpenAfterExport, OptimizeForPrint, AllDocument, From, To,
            # DocumentContent, IncludeDocProps, KeepIRM, CreateHeadingBookmarks, DocStructureTags,
            # BitmapMissingFonts, UseISO19005_1
            $doc.ExportAsFixedFormat($Pdf, 17, $false, 0, 0, 1, 1, 0, $true, $true, 1, $true, $true, $false)
        }
        $result.pages = $doc.ComputeStatistics(2)        # wdStatisticPages
        $result.ok = $true
    } catch {
        $result.error = $_.Exception.Message
    } finally {
        if ($null -ne $doc) {
            try { $doc.Close(0) } catch { }
            try { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($doc) } catch { }
        }
        if ($null -ne $word) {
            try { $word.Quit(0) } catch { }
            try { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($word) } catch { }
        }
        $doc = $null; $word = $null
        [GC]::Collect(); [GC]::WaitForPendingFinalizers()
        ($result | ConvertTo-Json -Compress) | Set-Content -LiteralPath $ResultFile -Encoding UTF8
    }
    exit 0
}

# ------------------------------------------------------------------ main
if ($Help -or -not $Docx) {
    Get-Help $PSCommandPath -Detailed | Out-String | Write-Output
    exit 2
}
$notes = New-Object System.Collections.ArrayList
$src = $null
try { $src = (Resolve-Path -LiteralPath $Docx).ProviderPath } catch { }
if (-not $src -or -not (Test-Path -LiteralPath $src -PathType Leaf)) {
    Write-Result @{ status = 'error'; message = "no such file: $Docx"; notes = @() } 2
}
if ([IO.Path]::GetExtension($src).ToLower() -ne '.docx') {
    Write-Result @{ status = 'error'; message = "not a .docx file: $src (open an old .doc in Word and save it as .docx)"; notes = @() } 2
}
if (-not $Pdf) { $Pdf = [IO.Path]::ChangeExtension($src, '.pdf') }
$Pdf = [IO.Path]::GetFullPath($Pdf)
if ((Test-Path -LiteralPath $Pdf) -and -not $Force) {
    Write-Result @{ status = 'error'; message = "$Pdf exists; use -Force to replace it"; notes = @() } 2
}
if (-not [Type]::GetTypeFromProgID('Word.Application')) {
    Write-Result @{ status = 'error'; message = 'Microsoft Word is not installed (no Word.Application COM class)'; notes = @() } 2
}

# Package checks: protected files and outside parts.
$head = New-Object byte[] 4
$fs = [IO.File]::OpenRead($src); [void]$fs.Read($head, 0, 4); $fs.Close()
if ($head[0] -eq 0xD0 -and $head[1] -eq 0xCF) {
    Write-Result @{ status = 'error'; message = 'the file is protected by a password or rights management; remove the protection first'; notes = @() } 2
}
Add-Type -AssemblyName System.IO.Compression.FileSystem
$external = @()
try {
    $zip = [IO.Compression.ZipFile]::OpenRead($src)
    foreach ($entry in $zip.Entries) {
        if ($entry.FullName -notlike '*.rels') { continue }
        $reader = New-Object IO.StreamReader($entry.Open())
        $xml = $reader.ReadToEnd(); $reader.Close()
        foreach ($m in [regex]::Matches($xml, '<Relationship\b[^>]*>')) {
            $tag = $m.Value
            if ($tag -match 'TargetMode="External"' -and $tag -notmatch '/hyperlink"') {
                $type = ([regex]::Match($tag, 'Type="[^"]*/([^"/]+)"')).Groups[1].Value
                $external += $type
            }
        }
    }
    $zip.Dispose()
} catch {
    Write-Result @{ status = 'error'; message = "not a readable .docx package: $($_.Exception.Message)"; notes = @() } 2
}
if ($external.Count -gt 0) {
    $kinds = ($external | Sort-Object -Unique) -join ', '
    if (-not $AllowExternal) {
        Write-Result @{ status = 'error'; message = "the document pulls in outside parts ($kinds); Word may stall fetching them. Embed them (or remove the link), or pass -AllowExternal"; notes = @() } 2
    }
    [void]$notes.Add("outside parts allowed: $kinds")
}

$work = Join-Path ([IO.Path]::GetTempPath()) ('word-export-' + [guid]::NewGuid().ToString('N').Substring(0, 12))
New-Item -ItemType Directory -Path $work | Out-Null
$inCopy = Join-Path $work 'in.docx'
$outPdf = Join-Path $work 'out.pdf'
Copy-Item -LiteralPath $src -Destination $inCopy
try { Unblock-File -LiteralPath $inCopy } catch { }

$attempt = 0
$final = $null
$watch = [Diagnostics.Stopwatch]::StartNew()
try {
    while ($attempt -le $Retries) {
        $attempt++
        $pidf = Join-Path $work "word-$attempt.pid"
        $resf = Join-Path $work "result-$attempt.json"
        if (Test-Path -LiteralPath $outPdf) { Remove-Item -LiteralPath $outPdf -Force }
        $argList = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"",
                     '-Worker', '-Docx', "`"$inCopy`"", '-Pdf', "`"$outPdf`"", '-PidFile', "`"$pidf`"",
                     '-ResultFile', "`"$resf`"", '-Method', $Method)
        $child = Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -PassThru -WindowStyle Hidden
        $finished = $child.WaitForExit($TimeoutSeconds * 1000)
        $wordPid = $null
        if (Test-Path -LiteralPath $pidf) { $wordPid = [int](Get-Content -LiteralPath $pidf -Raw).Trim() }
        if (-not $finished) {
            try { Stop-Process -Id $child.Id -Force -ErrorAction Stop } catch { }
            [void]$notes.Add("attempt ${attempt}: Word did not finish within $TimeoutSeconds s")
        }
        # Make sure the Word instance this attempt started is gone; stop it only if it is ours.
        if ($wordPid) {
            for ($i = 0; $i -lt 20 -and (Get-Process -Id $wordPid -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
            $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$wordPid" -ErrorAction SilentlyContinue
            if ($proc -and $proc.Name -eq 'WINWORD.EXE' -and $proc.CommandLine -like '*/Automation*') {
                Stop-Process -Id $wordPid -Force
                [void]$notes.Add("attempt ${attempt}: the hidden Word it had started was still running; stopped it (pid $wordPid)")
            }
        } elseif (-not $finished) {
            [void]$notes.Add("attempt ${attempt}: the Word process id was not recorded; check Task Manager for a hidden WINWORD.EXE")
        }
        if ($finished -and (Test-Path -LiteralPath $resf)) {
            $r = Get-Content -LiteralPath $resf -Raw | ConvertFrom-Json
            if ($r.ok -and (Test-Path -LiteralPath $outPdf)) {
                Copy-Item -LiteralPath $outPdf -Destination $Pdf -Force
                $final = @{ status = 'ok'; pdf = $Pdf; pages = $r.pages; method = $Method; attempts = $attempt;
                            seconds = [math]::Round($watch.Elapsed.TotalSeconds, 1); notes = @($notes) }
                break
            }
            [void]$notes.Add("attempt ${attempt}: Word reported: $($r.error)")
        }
    }
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
if ($final) { Write-Result $final 0 }
Write-Result @{ status = 'failed'; message = "Word did not export $src after $attempt attempt(s)"; notes = @($notes) } 1
