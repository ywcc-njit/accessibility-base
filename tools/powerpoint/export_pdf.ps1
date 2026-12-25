<#
.SYNOPSIS
Export a PowerPoint presentation (.pptx) to a tagged PDF with Microsoft PowerPoint, with a timeout.

.DESCRIPTION
Usage:
    powershell -NoProfile -ExecutionPolicy Bypass -File export_pdf.ps1 FILE.pptx [OUT.pdf]
        [-TimeoutSeconds 180] [-Retries 1] [-Force] [-AllowExternal] [-Json]

PowerPoint saves tagged PDFs, one page per slide. The script works on a copy in a temporary folder,
with alerts and macros off, in a separate process that is stopped after -TimeoutSeconds.

PowerPoint runs as a single program: a script that starts it while you are using it would share your
window. So the script refuses to run while PowerPoint is open. Close it first.

It refuses password-protected files and files that pull in outside parts (linked pictures or media)
unless -AllowExternal, and it does not overwrite a PDF unless -Force. It does not check the PDF: run
tools/pdf/check_pdf.py on the result. It needs a signed-in Windows user.

Exit codes: 0 exported, 1 export failed or timed out, 2 usage or input error (including PowerPoint
not installed, or open).
#>
param(
    [Parameter(Position = 0)][string]$Pptx,
    [Parameter(Position = 1)][string]$Pdf,
    [int]$TimeoutSeconds = 180,
    [int]$Retries = 1,
    [switch]$Force,
    [switch]$AllowExternal,
    [switch]$Json,
    [switch]$Help,
    # Internal: the child process that talks to PowerPoint.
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
            Write-Output ("PASS exported {0} ({1} slides, {2} s, attempt {3})" -f $obj.pdf, $obj.slides, $obj.seconds, $obj.attempts)
        } else {
            Write-Output ("FAIL {0}" -f $obj.message)
        }
        foreach ($n in $obj.notes) { Write-Output ("     note: {0}" -f $n) }
    }
    exit $code
}

# ------------------------------------------------------------------ worker (child process)
if ($Worker) {
    $result = @{ ok = $false; error = $null; slides = $null }
    $app = $null
    $pres = $null
    try {
        $app = New-Object -ComObject PowerPoint.Application
        $mine = @(Get-Process POWERPNT -ErrorAction SilentlyContinue | ForEach-Object { $_.Id })
        if ($mine.Count -eq 1) { [IO.File]::WriteAllText($PidFile, [string]$mine[0]) }
        $app.DisplayAlerts = 1                           # ppAlertsNone
        try { $app.AutomationSecurity = 3 } catch { }    # no macros
        # A dummy password makes a protected file fail at once instead of waiting on a prompt.
        $pres = $app.Presentations.Open("$Pptx::no-password::", -1, 0, 0)    # read-only, no window
        $pres.SaveAs($Pdf, 32)                           # ppSaveAsPDF
        $result.slides = $pres.Slides.Count
        $result.ok = $true
    } catch {
        $result.error = $_.Exception.Message
    } finally {
        if ($null -ne $pres) {
            try { $pres.Close() } catch { }
            try { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($pres) } catch { }
        }
        if ($null -ne $app) {
            # Quit only when no one opened a presentation in it meanwhile.
            try { if ($app.Presentations.Count -eq 0) { $app.Quit() } } catch { }
            try { [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app) } catch { }
        }
        $pres = $null; $app = $null
        [GC]::Collect(); [GC]::WaitForPendingFinalizers()
        ($result | ConvertTo-Json -Compress) | Set-Content -LiteralPath $ResultFile -Encoding UTF8
    }
    exit 0
}

# ------------------------------------------------------------------ main
if ($Help -or -not $Pptx) {
    Get-Help $PSCommandPath -Detailed | Out-String | Write-Output
    exit 2
}
$notes = New-Object System.Collections.ArrayList
$src = $null
try { $src = (Resolve-Path -LiteralPath $Pptx).ProviderPath } catch { }
if (-not $src -or -not (Test-Path -LiteralPath $src -PathType Leaf)) {
    Write-Result @{ status = 'error'; message = "no such file: $Pptx"; notes = @() } 2
}
if ([IO.Path]::GetExtension($src).ToLower() -ne '.pptx') {
    Write-Result @{ status = 'error'; message = "not a .pptx file: $src (open an old .ppt in PowerPoint and save it as .pptx)"; notes = @() } 2
}
if (-not $Pdf) { $Pdf = [IO.Path]::ChangeExtension($src, '.pdf') }
$Pdf = [IO.Path]::GetFullPath($Pdf)
if ((Test-Path -LiteralPath $Pdf) -and -not $Force) {
    Write-Result @{ status = 'error'; message = "$Pdf exists; use -Force to replace it"; notes = @() } 2
}
if (-not [Type]::GetTypeFromProgID('PowerPoint.Application')) {
    Write-Result @{ status = 'error'; message = 'Microsoft PowerPoint is not installed (no PowerPoint.Application COM class)'; notes = @() } 2
}

if (Get-Process POWERPNT -ErrorAction SilentlyContinue) {
    Write-Result @{ status = 'error'; message = 'PowerPoint is open; close it (save your work first) and run this again'; notes = @() } 2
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
    Write-Result @{ status = 'error'; message = "not a readable .pptx package: $($_.Exception.Message)"; notes = @() } 2
}
if ($external.Count -gt 0) {
    $kinds = ($external | Sort-Object -Unique) -join ', '
    if (-not $AllowExternal) {
        Write-Result @{ status = 'error'; message = "the presentation pulls in outside parts ($kinds); PowerPoint may stall fetching them. Embed them (or remove the link), or pass -AllowExternal"; notes = @() } 2
    }
    [void]$notes.Add("outside parts allowed: $kinds")
}

$work = Join-Path ([IO.Path]::GetTempPath()) ('ppt-export-' + [guid]::NewGuid().ToString('N').Substring(0, 12))
New-Item -ItemType Directory -Path $work | Out-Null
$inCopy = Join-Path $work 'in.pptx'
$outPdf = Join-Path $work 'out.pdf'
Copy-Item -LiteralPath $src -Destination $inCopy
try { Unblock-File -LiteralPath $inCopy } catch { }

$attempt = 0
$final = $null
$watch = [Diagnostics.Stopwatch]::StartNew()
try {
    while ($attempt -le $Retries) {
        $attempt++
        $pidf = Join-Path $work "ppt-$attempt.pid"
        $resf = Join-Path $work "result-$attempt.json"
        if (Test-Path -LiteralPath $outPdf) { Remove-Item -LiteralPath $outPdf -Force }
        $argList = @('-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File', "`"$PSCommandPath`"",
                     '-Worker', '-Pptx', "`"$inCopy`"", '-Pdf', "`"$outPdf`"", '-PidFile', "`"$pidf`"",
                     '-ResultFile', "`"$resf`"")
        $child = Start-Process -FilePath 'powershell.exe' -ArgumentList $argList -PassThru -WindowStyle Hidden
        $finished = $child.WaitForExit($TimeoutSeconds * 1000)
        $pptPid = $null
        if (Test-Path -LiteralPath $pidf) { $pptPid = [int](Get-Content -LiteralPath $pidf -Raw).Trim() }
        if (-not $finished) {
            try { Stop-Process -Id $child.Id -Force -ErrorAction Stop } catch { }
            [void]$notes.Add("attempt ${attempt}: PowerPoint did not finish within $TimeoutSeconds s")
        }
        # Make sure the PowerPoint instance this attempt started is gone; stop it only if it is ours.
        if ($pptPid) {
            for ($i = 0; $i -lt 20 -and (Get-Process -Id $pptPid -ErrorAction SilentlyContinue); $i++) { Start-Sleep -Milliseconds 500 }
            $proc = Get-CimInstance Win32_Process -Filter "ProcessId=$pptPid" -ErrorAction SilentlyContinue
            if ($proc -and $proc.Name -eq 'POWERPNT.EXE' -and $proc.CommandLine -like '*/AUTOMATION*') {
                Stop-Process -Id $pptPid -Force
                [void]$notes.Add("attempt ${attempt}: the PowerPoint it had started was still running; stopped it (pid $pptPid)")
            }
        } elseif (-not $finished) {
            [void]$notes.Add("attempt ${attempt}: the PowerPoint process id was not recorded; check Task Manager for a leftover POWERPNT.EXE")
        }
        if ($finished -and (Test-Path -LiteralPath $resf)) {
            $r = Get-Content -LiteralPath $resf -Raw | ConvertFrom-Json
            if ($r.ok -and (Test-Path -LiteralPath $outPdf)) {
                Copy-Item -LiteralPath $outPdf -Destination $Pdf -Force
                $final = @{ status = 'ok'; pdf = $Pdf; slides = $r.slides; attempts = $attempt;
                            seconds = [math]::Round($watch.Elapsed.TotalSeconds, 1); notes = @($notes) }
                break
            }
            [void]$notes.Add("attempt ${attempt}: PowerPoint reported: $($r.error)")
        }
    }
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}
if ($final) { Write-Result $final 0 }
Write-Result @{ status = 'failed'; message = "PowerPoint did not export $src after $attempt attempt(s)"; notes = @($notes) } 1
