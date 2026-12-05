# collect_logs.ps1 - gathers the logs a bug report needs into ONE zip on the Desktop. Started by pc\Collect_Logs.bat.
#
#   What goes in:  pc\install_log.txt (the installer's and the check tool's output),
#                  the 3 newest stream logs and the 3 newest prompter logs (the folder in VAMRT_LOG_DIR, the "logs" folder
#                  next to Start_VaMRT.bat, and C:\VaMRT\logs, where the scripts write when started without the launcher),
#                  VaM's own log (output_log.txt; VaM overwrites it at every start),
#                  and, ONLY if you say yes, Voxta's log of today and of the last day it ran.
#   What never goes in: config.bat, any key, anything from Voxta's database, VaM scenes, sound.
#
#   Before the zip is made every gathered file is searched for keys: the patterns of OpenRouter, ElevenLabs and Hugging Face
#   keys, "Bearer" lines, and the exact value of your own OPENROUTER_API_KEY (compared in memory, never shown). If anything is
#   found, NO zip is made and the file and line number are named (not the text).
#
#   It tells you two things before you share the zip (the owner, 3 Dec): the logs contain your Windows user name in file
#   paths, and Voxta's log contains what was said in the chat.
param(
    [string]$Out = "",             # where the zip goes (default: the Desktop)
    [string]$VoxtaDir = "",        # Voxta's folder, if it is not found by itself
    [string]$IncludeVoxta = "ask", # ask, yes, no
    [string]$ExtraDir = ""         # for tests: one more folder whose *.log and *.txt files are gathered
)
$ErrorActionPreference = "Continue"
$pc = Split-Path -Parent $PSScriptRoot
$stamp = Get-Date -Format "yyyyMMdd_HHmm"
if (-not $Out) { $Out = [Environment]::GetFolderPath("Desktop") }
$work = Join-Path $env:TEMP ("vamrt_logs_" + $stamp + "_" + [guid]::NewGuid().ToString("N").Substring(0, 6))
New-Item -ItemType Directory -Force $work | Out-Null
$got = New-Object System.Collections.ArrayList
$notes = New-Object System.Collections.ArrayList

function Take([string]$Path, [string]$As) {
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    try {
        # Copied by reading, so that a log another program still has open (VaM, the stream) can be taken too.
        $fs = [System.IO.File]::Open($Path, [System.IO.FileMode]::Open, [System.IO.FileAccess]::Read, ([System.IO.FileShare]::ReadWrite -bor [System.IO.FileShare]::Delete))
        try { $dst = [System.IO.File]::Create((Join-Path $work $As)); try { $fs.CopyTo($dst) } finally { $dst.Close() } } finally { $fs.Close() }
        [void]$got.Add($As); return $true
    } catch { [void]$notes.Add("could not read $Path ($($_.Exception.Message))"); return $false }
}

Write-Host ""
Write-Host "VaMRT - gather the logs for a bug report"
Write-Host "========================================"

# ---- the installer and check tool log
if (-not (Take (Join-Path $pc "install_log.txt") "install_log.txt")) { [void]$notes.Add("no pc\install_log.txt (the installer or Check_VaMRT.bat has not run from this folder)") }

# ---- stream and prompter logs
# 3 Dec, the laptop dry run: only C:\VaMRT\logs was looked in, a folder of the author's PC. Start_VaMRT.bat now sends the logs
# to the "logs" folder next to it; all three places are looked in and the newest three of each kind are taken.
$logDirs = New-Object System.Collections.ArrayList
foreach ($d in @($env:VAMRT_LOG_DIR, (Join-Path $pc "logs"), "C:\VaMRT\logs")) { if ($d -and -not ($logDirs -contains $d)) { [void]$logDirs.Add($d) } }
foreach ($kind in @("stream", "prompter")) {
    $files = @($logDirs | ForEach-Object { Get-ChildItem -Path $_ -Filter "${kind}_*.log" -ErrorAction SilentlyContinue } | Sort-Object LastWriteTime -Descending | Select-Object -First 3)
    if ($files.Count -eq 0) { [void]$notes.Add("no $kind logs in $($logDirs -join ' or ') (has Start_VaMRT.bat run?)") }
    foreach ($f in $files) { [void](Take $f.FullName $f.Name) }
}

# ---- VaM's log
$vamLog = Join-Path $env:USERPROFILE "AppData\LocalLow\MeshedVR\VaM\output_log.txt"
if (-not (Take $vamLog "vam_output_log.txt")) { [void]$notes.Add("no VaM log at $vamLog") }

# ---- for tests
if ($ExtraDir) { foreach ($f in @(Get-ChildItem -Path $ExtraDir -Include *.log, *.txt -File -Recurse -ErrorAction SilentlyContinue)) { [void](Take $f.FullName ("extra_" + $f.Name)) } }

# ---- Voxta's log: only on a yes
if (-not $VoxtaDir) {
    foreach ($hive in @("HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*", "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*")) {
        foreach ($it in @(Get-ItemProperty $hive -ErrorAction SilentlyContinue)) { if ($it.DisplayName -and ($it.DisplayName -match "^Voxta") -and $it.InstallLocation -and -not $VoxtaDir) { $VoxtaDir = [string]$it.InstallLocation } }
    }
    if (-not $VoxtaDir -and (Test-Path "C:\Voxta\Data\Logs")) { $VoxtaDir = "C:\Voxta" }
}
$voxtaLogs = @()
if ($VoxtaDir) { $voxtaLogs = @(Get-ChildItem -Path (Join-Path $VoxtaDir "Data\Logs") -Filter "voxta*.log" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 2) }
if ($voxtaLogs.Count -gt 0) {
    $a = $IncludeVoxta
    if ($a -eq "ask") {
        Write-Host ""
        Write-Host "Voxta's log ($($voxtaLogs[0].Name)) helps most with 'she did not react' problems."
        Write-Host "It CONTAINS WHAT WAS SAID IN THE CHAT, by you and by her, word for word."
        try { $a = Read-Host "Include Voxta's log? Type yes to include it (anything else: leave it out)" } catch { $a = "no" }
    }
    if ($a -and $a.Trim().ToLower() -eq "yes") { foreach ($f in $voxtaLogs) { [void](Take $f.FullName $f.Name) } }
    else { [void]$notes.Add("Voxta's log was left out (your choice)") }
} else { [void]$notes.Add("no Voxta log found. Voxta writes one only when file logging is on, and without it a report lacks the log that shows what the mood script decided. How to switch it on: docs\INSTALL.md, section 4. A portable Voxta in a folder of its own is not found by itself: run  Collect_Logs.bat -VoxtaDir ""that folder""") }

# ---- the key scan. Patterns are built in two halves so that this file itself never contains a key prefix written out.
$patterns = @(
    @{ Name = "an OpenRouter key";    Rx = ("sk-" + "or-") + "[A-Za-z0-9_-]{16,}" },
    @{ Name = "a key (sk-...)";       Rx = "\bsk[-_][A-Za-z0-9_-]{24,}" },
    @{ Name = "a Hugging Face token"; Rx = "\bhf_[A-Za-z0-9]{20,}" },
    @{ Name = "a Bearer token";       Rx = "Bearer\s+[A-Za-z0-9._~+/-]{20,}" },
    @{ Name = "a key assignment";     Rx = "(?i)(api[_-]?key|apikey|secret|token)[""']?\s*[:=]\s*[""']?[A-Za-z0-9_\-]{24,}" }
)
$own = [Environment]::GetEnvironmentVariable("OPENROUTER_API_KEY", "User")
if (-not $own) { $own = $env:OPENROUTER_API_KEY }
$hits = New-Object System.Collections.ArrayList
foreach ($name in $got) {
    $n = 0
    foreach ($line in [System.IO.File]::ReadLines((Join-Path $work $name))) {
        $n++
        if ($own -and $own.Length -ge 8 -and $line.Contains($own)) { [void]$hits.Add("$name, line ${n}: your own OPENROUTER_API_KEY"); continue }
        foreach ($p in $patterns) { if ($line -match $p.Rx) { [void]$hits.Add("$name, line ${n}: $($p.Name)"); break } }
    }
}
$own = $null

Write-Host ""
if ($got.Count -eq 0) {
    Write-Host "Nothing was found to gather:"
    foreach ($x in $notes) { Write-Host "  - $x" }
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
    exit 1
}
if ($hits.Count -gt 0) {
    Write-Host "NO ZIP WAS MADE: something that looks like a key is in the logs. Where (the text itself is not shown):"
    foreach ($h in ($hits | Select-Object -First 20)) { Write-Host "  - $h" }
    if ($hits.Count -gt 20) { Write-Host "  - ... and $($hits.Count - 20) more" }
    Write-Host "What to do: if it is a real key, replace it at its provider (a key that reached a log is no longer safe), and"
    Write-Host "tell us which file and line it was: a key should never get into a log, so that is a bug of its own."
    Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
    exit 2
}
$zip = Join-Path $Out ("VaMRT_logs_" + $stamp + ".zip")
if (Test-Path $zip) { Remove-Item $zip -Force }
# 4 Dec: the .NET zip class instead of Compress-Archive, which only PowerShell 5.0 and newer have.
Add-Type -AssemblyName System.IO.Compression.FileSystem
[System.IO.Compression.ZipFile]::CreateFromDirectory($work, $zip)
Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
Write-Host "Made: $zip"
Write-Host "In it ($($got.Count) files, searched for keys: none found):"
foreach ($g in $got) { Write-Host "  - $g" }
foreach ($x in $notes) { Write-Host "  (not in it: $x)" }
Write-Host ""
Write-Host "BEFORE YOU SHARE IT, know what is in these logs:"
Write-Host "  - Your Windows user name, in file paths (C:\Users\your name\...). Every one of these logs has such paths."
Write-Host "  - The names of your VaM scene, atoms and plugins (VaM's log), and what was typed into the stream window."
if ($got -match "^voxta") { Write-Host "  - Voxta's log: what was said in the chat, by you and by her." }
Write-Host "Attach the zip to your bug report, and say what you did, what you expected, and the time it happened."
exit 0
