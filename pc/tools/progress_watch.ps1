# progress_watch.ps1 - prints a status line at a steady interval while a long install step runs (3 Dec, the owner: "No window
# may ever sit blank"; on the laptop a download showed nothing for over 15 minutes).
#
# install.ps1 starts this beside a long step and stops it when the step ends. It only LOOKS: it adds up the size of the files
# the step is downloading into, and prints. It never touches the step itself, so the step runs exactly as it would without it.
# Every line goes to the window and to the install log.
#
#   -Label   what is running, for the line
#   -Watch   files or folders that grow while the step downloads, separated by | (wildcards allowed); empty = nothing to measure
#   -TotalMB the size expected, if known (0 = not known)
#   -Log     the install log to append to
#   -StopFile  the watcher ends when this file appears (or when the process -ParentId is gone)
param(
    [string]$Label = "this step",
    [string]$Watch = "",
    [double]$TotalMB = 0,
    [string]$Log = "",
    [string]$StopFile = "",
    [int]$ParentId = 0,
    [int]$Every = 20,
    [int]$StallAfter = 60
)
$ErrorActionPreference = "SilentlyContinue"

function Out-Line([string]$Text) {
    Write-Host $Text
    if ($Log) { try { Add-Content -Path $Log -Value $Text -Encoding UTF8 } catch { } }
}
function Get-TrueLength([string]$Path, [long]$Listed) {
    # A file that is still being written shows its OLD size in a folder listing (often 0) until it is closed (seen 3 Dec: the
    # watcher reported 0 MB for a growing file). Opening it for reading, without locking anyone out, gives the real size.
    try {
        $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, ([System.IO.FileShare]::ReadWrite -bor [System.IO.FileShare]::Delete))
        try { return $fs.Length } finally { $fs.Close() }
    } catch { return $Listed }
}
function Get-Bytes {
    $sum = 0
    foreach ($p in ($Watch -split "\|")) {
        if (-not $p) { continue }
        foreach ($item in @(Get-Item -Path $p -Force -ErrorAction SilentlyContinue)) {
            if ($item.PSIsContainer) {
                foreach ($f in @(Get-ChildItem -LiteralPath $item.FullName -Recurse -File -Force -ErrorAction SilentlyContinue)) { $sum += (Get-TrueLength $f.FullName $f.Length) }
            } else { $sum += (Get-TrueLength $item.FullName $item.Length) }
        }
    }
    return [double]$sum
}
function Format-Time([double]$Sec) { return ("{0}:{1:00}" -f [int][math]::Floor($Sec / 60), [int]($Sec % 60)) }

$start = Get-Date
$base = 0.0
if ($Watch) { $base = Get-Bytes }
$last = $base; $lastChange = Get-Date; $stalled = $false
while ($true) {
    for ($i = 0; $i -lt $Every; $i++) {
        Start-Sleep -Seconds 1
        if ($StopFile -and (Test-Path -LiteralPath $StopFile)) { exit 0 }
        if ($ParentId -and -not (Get-Process -Id $ParentId -ErrorAction SilentlyContinue)) { exit 0 }
    }
    $elapsed = ((Get-Date) - $start).TotalSeconds
    if (-not $Watch) {
        Out-Line ("      ... {0}: still working, {1} so far" -f $Label, (Format-Time $elapsed))
        continue
    }
    $now = Get-Bytes
    if ($now -lt $base) { $base = $now }                    # temporary files were cleared: count from here
    $doneMB = ($now - $base) / 1MB
    $speed = [math]::Max([double]0, [double]($now - $last)) / 1MB / $Every     # [double]: with a plain 0 PowerShell picks the whole-number Max and fails above 2 GB (seen 3 Dec)
    if ($now -ne $last) {
        if ($stalled) { Out-Line ("      ... {0}: data is arriving again" -f $Label); $stalled = $false }
        $lastChange = Get-Date
    }
    $of = ""
    if ($TotalMB -gt 0) { $of = (" of about {0:N0} MB" -f $TotalMB) }
    # 3 Dec, the laptop dry run: with everything already on the PC the line read "0 MB downloaded, 0.0 MB a second". When
    # nothing has been downloaded in this step there is nothing to measure, and no stall to report either.
    if ($doneMB -lt 1) { Out-Line ("      ... {0}: {1} so far, working (nothing is being downloaded at the moment)" -f $Label, (Format-Time $elapsed)) }
    else { Out-Line ("      ... {0}: {1} so far, {2:N0} MB downloaded{3}, {4:N1} MB a second" -f $Label, (Format-Time $elapsed), $doneMB, $of, $speed) }
    if (-not $stalled -and $doneMB -ge 1 -and ((Get-Date) - $lastChange).TotalSeconds -ge $StallAfter) {
        $stalled = $true
        Out-Line ("      ... {0}: no new data for a minute. Either the download has stalled, or it is finished and what was" -f $Label)
        Out-Line  "          downloaded is being unpacked and installed (normal, and it can take several minutes). Nothing has been"
        Out-Line  "          stopped; it is still trying. If this goes on for more than 15 minutes, check the internet connection."
    }
    $last = $now
}
