# =====================================================================================================================
#  install.ps1 - the PC side of VaMRT in one script (started by Install_VaMRT.bat).
#
#  What it sets up, next to this file unless -InstallRoot says otherwise:
#     ardy\        NVIDIA's ARDY (cloned at the commit VaMRT was built against), with the VaMRT scripts in ardy\scripts
#     ardy2bvh\    the ARDY-to-BVH converter (cloned)
#     work\        the prompt file and the stream's output
#     config.bat   your settings (never your API key)
#  plus a Python environment called "ardy" in your Miniconda, and the two models in your Hugging Face cache.
#
#  It does NOT install VaM or Voxta, and it never asks for, writes or logs an API key.
#
#  The owner's requirements of 30 Nov 2026 (ROADMAP, Phase 03.05, side track B), and where they are met here:
#   - "check for machine-wide prerequisites itself ... and say clearly what is missing"            -> step 0; nothing machine-wide
#     is ever installed or changed by this script
#   - "safe to run more than once and continue where it stopped"                                   -> every step has a check that
#     tests the RESULT (the import works, the file is there, the commit is the right one); a step whose check passes is skipped
#   - her laptop install of 27 Nov: Miniconda in a different folder (step 1 looks in many places and can install it for this user),
#     gradio missing and bitsandbytes missing (step 6 imports each one and installs it again if the import fails), torch without
#     CUDA (steps 3 and 9 look at the build that is really installed and replace a processor-only one)
#   - "download models from their official sources and not redistribute them"                      -> step 12, straight from
#     Hugging Face; "tell the user plainly about any licence"                                      -> step 10
#   - "never write the OpenRouter key into a file"                                                 -> step 14 only looks whether
#     the variable exists; config.bat gets a reference to the variable, not the key
#   - "end with a self-test that says what works"                                                  -> step 16
#   - "wait until [model] access is approved ... build it so that can be added"                    -> step 11, empty today
#   - "time each step"                                                                             -> install_log.txt and the
#     table at the end
#
#  Use:   Install_VaMRT.bat                      the install (run it again any time: it continues where it stopped)
#         Install_VaMRT.bat -CheckOnly           only the checks: says what is there and what is missing, installs nothing
#         Install_VaMRT.bat -VamDir "D:\VaM"     also note your VaM folder in config.bat and check it
#         other switches: -CondaRoot FOLDER, -SkipSelfTest, -EncoderUrl http://other-pc:9550 (self-test asks that encoder service),
#         -InstallRoot FOLDER (for testing: the launchers expect the install next to themselves)
#
#  Written for Windows PowerShell 5.1 (the one every Windows 10 and 11 has) and only ever run on 5.1. By its code it needs 4.0
#  or newer (Get-FileHash in step 8 is the newest thing it uses); step 0 names the version it finds (4 Dec).
# =====================================================================================================================
param(
    [string]$InstallRoot = "",
    [switch]$CheckOnly,
    [string]$CondaRoot = "",
    [string]$VamDir = "",
    [string]$EnvName = "ardy",
    [switch]$SkipSelfTest,
    [string]$EncoderUrl = "",
    [switch]$FullCheck          # Check_VaMRT.bat: a check-only pass that also runs the self-test and the extra "is it running" checks
)
if ($FullCheck) { $CheckOnly = $true }

$ErrorActionPreference = "Continue"     # a program that writes to its error output must not stop the script; every result is checked
$ProgressPreference = "SilentlyContinue"

# --------------------------------------------------------------------------------------------------------------- settings
$ARDY_REPO     = "https://github.com/nv-tlabs/ardy"
# The pin (30 Nov, checked file by file against all 18 upstream commits): the owner's rig runs ARDY's FIRST commit (693f74d;
# all 207 tracked files identical apart from the text-encoder wrapper, which VaMRT patches anyway). That commit cannot be
# installed without a C++ compiler and CMake. b9c869c is the nearest commit that can (ARDY_SKIP_MOTION_CORRECTION): it differs
# from the rig's code in 3 files and 17 lines - the install switch in setup.py, one error message, and a loader change that
# drops never-used weights so old and new checkpoints both load. Its default model is still Core. The later commits (the old
# pin e706e27 among them) change 14 more files and make SOMA the default model, which the VaMRT scripts have never run on.
$ARDY_COMMIT   = "b9c869c8eb541a4fdbc54dd3b5738255d20d3ac4"      # the same pin as setup.bat
$BVH_REPO      = "https://github.com/iremoztrk/ardy2bvh"
$TORCH_INDEX   = "https://download.pytorch.org/whl/cu126"
$ENCODER_REPO  = "voxta/Llama-3-8B-LLM2Vec-ARDY-INT8"
$ARDY_MODEL    = "core"                                          # the Horizon40 checkpoint the stream is built on
$ARDY_MODEL_REPO_FALLBACK = "nvidia/ARDY-Core-RP-20FPS-Horizon40"
# Miniforge (30 Nov, the owner): the community installer of conda. Its default channel is conda-forge, so nothing in this
# install needs Anaconda's terms accepted. Only used when the machine has no conda at all.
$MINIFORGE_URL = "https://github.com/conda-forge/miniforge/releases/latest/download/Miniforge3-Windows-x86_64.exe"
# What an OpenRouter key starts with, in two halves: the project's key check searches every commit for the prefix written out.
$KEY_PREFIX    = "sk-" + "or-"

# NVIDIA driver. The PyTorch cu126 wheels carry their own CUDA 12.6 libraries, so only the driver matters.
#   528.33 = the lowest Windows driver NVIDIA lists for any CUDA 12.x program ("minor version compatibility" table of the CUDA
#            toolkit release notes: CUDA 12.x >= 528.33 on Windows). Below it: stop.
#   560.76 = the driver CUDA 12.6 itself was released with (same release notes, toolkit/driver table). Between the two NVIDIA says
#            it works "with a limited feature set": warn, do not stop.
# Source: https://docs.nvidia.com/cuda/archive/12.6.0/cuda-toolkit-release-notes/index.html (read 30 Nov 2026). PyTorch's own pages
# name no minimum driver for the cu126 wheels that I could find, so these two numbers are NVIDIA's, not PyTorch's.
$DRIVER_MIN  = [version]"528.33"
$DRIVER_GOOD = [version]"560.76"

# Free disk space. Where the figures come from (measured on the author's PC on 30 Nov 2026, an install in daily use, so the real
# figures on a clean PC will be a little lower; the laptop test of 4 Dec should confirm them): the 8-bit encoder 7.6 GB on disk
# (8.1 GB says its model card), the ARDY model 2.5 GB, the "ardy" environment with PyTorch 7.9 GB. Not measured, estimated:
# Miniconda itself 0.5 GB, pip's download cache 3 GB. Sum about 21.5 GB; 25 GB is asked for so the install does not end on a
# full disk. Nearly all of it lands in your user folder (the models, pip's cache, and Miniconda with its environment when it is
# installed there); the install folder itself only gets the two cloned repos. So on two drives: 23 GB and 2 GB.
$DISK_TOTAL_GB = 25
$DISK_USER_GB  = 23
$DISK_ROOT_GB  = 2
$RAM_MIN_GB    = 15      # below this the install is not attempted; 32 GB is the target (the owner, 30 Nov), 16 GB gets a warning

# --------------------------------------------------------------------------------------------------------------- folders, log
$SourceDir = $PSScriptRoot
if (-not $SourceDir) { $SourceDir = Split-Path -Parent $MyInvocation.MyCommand.Path }
if ($InstallRoot -eq "") { $InstallRoot = $SourceDir }
$InstallRoot = [System.IO.Path]::GetFullPath($InstallRoot)
if (-not (Test-Path $InstallRoot)) {
    if ($CheckOnly) { Write-Host "The install folder does not exist yet: $InstallRoot (check only: not created)" }
    else { New-Item -ItemType Directory -Force $InstallRoot | Out-Null }
}
$ArdyDir   = Join-Path $InstallRoot "ardy"
$BvhDir    = Join-Path $InstallRoot "ardy2bvh"
$WorkDir   = Join-Path $InstallRoot "work"
$ConfigBat = Join-Path $InstallRoot "config.bat"
$StateFile = Join-Path $InstallRoot "install_state.json"
$LogFile   = Join-Path $InstallRoot "install_log.txt"     # next to this script unless -InstallRoot moved the install
$Wrapper   = Join-Path $ArdyDir "ardy\model\llm2vec\llm2vec_wrapper.py"
$script:CanWrite = Test-Path $InstallRoot

function Write-Log([string]$Text) {
    if (-not $script:CanWrite) { return }
    for ($try = 0; $try -lt 4; $try++) {
        try { Add-Content -Path $LogFile -Value $Text -Encoding UTF8 -ErrorAction Stop; return } catch { Start-Sleep -Milliseconds 60 }
    }
}
function Say([string]$Text) { Write-Host $Text; Write-Log $Text }

# What this script remembers between runs: where conda is, that the licences were acknowledged, the VaM folder. No key, ever.
$script:State = @{}
if (Test-Path $StateFile) {
    try {
        $o = Get-Content -Raw $StateFile | ConvertFrom-Json
        foreach ($p in $o.PSObject.Properties) { $script:State[$p.Name] = $p.Value }
    } catch { $script:State = @{} }
}
function Save-State {
    if ($CheckOnly -or -not $script:CanWrite) { return }
    ($script:State | ConvertTo-Json) | Set-Content -Path $StateFile -Encoding UTF8
}

# --------------------------------------------------------------------------------------------------------------- helpers
function Result([bool]$Ok, [string]$Note) { return @{ Ok = $Ok; Note = $Note } }

function Find-Exe([string]$Name) {
    $c = Get-Command $Name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($c) { return $c.Source }
    return $null
}

function Test-CondaRoot([string]$Root) {
    if (-not $Root) { return $false }
    return (Test-Path (Join-Path $Root "Scripts\conda.exe"))
}

function Find-CondaRoot {
    # 27 Nov, the laptop: Miniconda was in a different folder than setup.bat looks in. So: every place it can reasonably be.
    $cands = New-Object System.Collections.ArrayList
    if ($CondaRoot) { [void]$cands.Add($CondaRoot) }
    if ($script:State["CondaRoot"]) { [void]$cands.Add([string]$script:State["CondaRoot"]) }
    if ($env:CONDA_EXE) { [void]$cands.Add((Split-Path -Parent (Split-Path -Parent $env:CONDA_EXE))) }
    $onPath = Find-Exe "conda"
    if ($onPath) { [void]$cands.Add((Split-Path -Parent (Split-Path -Parent $onPath))) }
    foreach ($hive in @("HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
                        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
                        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*")) {
        $items = Get-ItemProperty $hive -ErrorAction SilentlyContinue
        foreach ($it in $items) {
            if ($it.DisplayName -and ($it.DisplayName -match "Miniconda|Anaconda|Miniforge|Mambaforge")) {
                if ($it.InstallLocation) { [void]$cands.Add([string]$it.InstallLocation) }
                elseif ($it.UninstallString -and ($it.UninstallString -match '^"?(.+)\\Uninstall[^\\]*\.exe')) { [void]$cands.Add($Matches[1]) }
            }
        }
    }
    foreach ($name in @("Miniconda3", "miniconda3", "Anaconda3", "anaconda3", "miniforge3", "mambaforge")) {
        [void]$cands.Add((Join-Path $env:USERPROFILE $name))
        if ($env:LOCALAPPDATA) { [void]$cands.Add((Join-Path $env:LOCALAPPDATA $name)) }
        if ($env:ProgramData) { [void]$cands.Add((Join-Path $env:ProgramData $name)) }
        [void]$cands.Add((Join-Path "C:\" $name))
    }
    [void]$cands.Add("C:\Miniconda")
    foreach ($c in $cands) {
        $c = ([string]$c).Trim().Trim('"').TrimEnd("\")
        if (Test-CondaRoot $c) { return $c }
    }
    return $null
}

function Get-EnvDir {
    # Where the "ardy" environment really is. With a Miniconda the user may not write to, conda puts it in the user's own folder.
    if (-not $script:Conda) { return $null }
    $conda = Join-Path $script:Conda "Scripts\conda.exe"
    $json = (& $conda env list --json 2>$null) -join "`n"
    try { $envs = ($json | ConvertFrom-Json).envs } catch { $envs = @() }
    foreach ($e in $envs) {
        if ((Split-Path -Leaf $e) -ieq $EnvName -and (Test-Path (Join-Path $e "python.exe"))) { return $e }
    }
    return $null
}

function Use-Env {
    # Point this script at the environment's Python without "activating" anything in the user's own settings.
    $script:EnvDir = Get-EnvDir
    if (-not $script:EnvDir) { $script:EnvPy = $null; return $false }
    $script:EnvPy = Join-Path $script:EnvDir "python.exe"
    $add = "$($script:EnvDir);$($script:EnvDir)\Library\bin;$($script:EnvDir)\Scripts;"
    if (-not $env:PATH.StartsWith($add)) { $env:PATH = $add + $env:PATH }      # this window only
    return $true
}

function Invoke-Py([string]$Code) {
    # Runs a few lines of Python in the environment. The code goes through a temp file, so quotes survive PowerShell 5.1.
    if (-not $script:EnvPy) { return @{ Exit = 99; Out = "the Python environment is not there yet" } }
    $tmp = Join-Path $env:TEMP ("vamrt_install_" + [guid]::NewGuid().ToString("N") + ".py")
    [System.IO.File]::WriteAllText($tmp, $Code, (New-Object System.Text.UTF8Encoding($false)))
    $lines = & $script:EnvPy $tmp 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    Remove-Item $tmp -ErrorAction SilentlyContinue
    return @{ Exit = $code; Out = (($lines | Where-Object { $_ -ne $null }) -join "`n") }
}

$script:PipQuiet = $false
function Invoke-Pip {
    # pip in the environment; every line it prints goes to the window and to the log (3 Dec). Returns its exit code.
    # With $script:PipQuiet on, the lines go to the log only (3 Dec, the laptop dry run: step 4 printed about 400 lines of
    # packaging notices with "!!" from ARDY's own setup files, which read like a failure). If pip then fails, its last 15
    # lines are shown in the window and the log is named.
    $tail = New-Object System.Collections.ArrayList
    & $script:EnvPy -m pip @args 2>&1 | ForEach-Object {
        $l = "      $_"
        if ($script:PipQuiet) { Write-Log $l; [void]$tail.Add($l); if ($tail.Count -gt 15) { $tail.RemoveAt(0) } }
        else { Say $l }
    }
    $code = $LASTEXITCODE
    if ($script:PipQuiet -and $code -ne 0) {
        Write-Host "    pip stopped with an error (code $code). Its last lines:"
        foreach ($l in $tail) { Write-Host $l }
        Say "    pip stopped with an error (code $code). Everything it printed is in the log: $LogFile"
    }
    return $code
}

# ---- questions (3 Dec, the laptop dry run: the licence question waited 845 s for its yes and that was counted as install
#      time). Every question goes through Ask; the time it waits is kept apart and left out of the step times and the totals.
$script:Waited = 0.0
function Ask([string]$Prompt) {
    $t = [System.Diagnostics.Stopwatch]::StartNew()
    $a = ""
    try { $a = Read-Host $Prompt } catch { $a = "" }
    $t.Stop()
    $script:Waited += $t.Elapsed.TotalSeconds
    return $a
}

# ---- progress (3 Dec, the owner: "No window may ever sit blank"). For a long step: one line saying what starts, how big it
#      is and how long it usually takes (the times are the laptop run of 3 Dec, about 12 MB a second), then a status line every
#      20 seconds from tools\progress_watch.ps1, a separate process that only measures and prints. It cannot change what the
#      step does; if it cannot be started the step runs as before, just without the lines.
$PipTemp = (Join-Path $env:TEMP "pip-*")
$script:Progress = @{
    "1"  = @{ About = "If Miniforge has to be installed: about 150 MB to download, then a minute or two to install. Usually under 2 minutes in all." }
    "1dl" = @{ Label = "Miniforge"; Watch = (Join-Path $env:TEMP "Miniforge3-Windows-x86_64.exe"); TotalMB = 0 }   # started after the question in step 1
    "2"  = @{ About = "Creating the Python environment: a small download, usually under a minute."
              Label = "the Python environment"; Watch = ""; TotalMB = 0 }
    "3"  = @{ About = "PyTorch: about 2.6 GB to download, then several minutes of unpacking with no download at all. Usually 5 to 10 minutes."
              Label = "PyTorch"; Watch = $PipTemp; TotalMB = 2600 }
    "4"  = @{ About = "ARDY and the packages it needs: a few hundred MB. Usually 2 to 3 minutes."
              Label = "ARDY"; Watch = $PipTemp; TotalMB = 0 }
    "6"  = @{ About = "gradio and bitsandbytes: about 100 MB. Usually 1 to 2 minutes."
              Label = "the extra packages"; Watch = $PipTemp; TotalMB = 0 }
    "9"  = @{ About = "Only if PyTorch has to be put back: about 2.6 GB again, 5 to 10 minutes."
              Label = "PyTorch"; Watch = $PipTemp; TotalMB = 2600 }
    "12" = @{ About = "The two models: 10.6 GB in all. Usually about 15 minutes; an hour on a slow line. Each prints its own status line every 20 seconds." }
    "16" = @{ About = "The self-test loads both models onto the graphics card and generates 20 chunks of motion: about half a minute. Its lines appear as each part finishes." }
}
function Start-Watcher([string]$Id) {
    $p = $script:Progress[$Id]
    if (-not $p) { return $null }
    if ($p.About) { Say "    $($p.About)" }
    if (-not $p.Label) { return $null }
    $watcher = Join-Path $SourceDir "tools\progress_watch.ps1"
    if (-not (Test-Path $watcher)) { return $null }
    $stop = Join-Path $env:TEMP ("vamrt_watch_" + [guid]::NewGuid().ToString("N") + ".stop")
    $a = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Label "{1}" -Watch "{2}" -TotalMB {3} -Log "{4}" -StopFile "{5}" -ParentId {6}' -f `
        $watcher, $p.Label, $p.Watch, [int]$p.TotalMB, $LogFile, $stop, $PID
    try { $proc = Start-Process -FilePath "powershell" -ArgumentList $a -NoNewWindow -PassThru } catch { return $null }
    return @{ Proc = $proc; Stop = $stop }
}
function Stop-Watcher($w) {
    if (-not $w) { return }
    try { Set-Content -Path $w.Stop -Value "stop" } catch { }
    try { if (-not $w.Proc.WaitForExit(4000)) { $w.Proc.Kill() } } catch { }
    Remove-Item $w.Stop -ErrorAction SilentlyContinue
}

# ---- what to say when a step has stopped (3 Dec): plain words and what to do next. The step's own note says what was found.
$script:FailHelp = @{
    "0"  = "These are things the whole PC needs; this script does not install them. Install what is named above, then run Install_VaMRT.bat again."
    "1"  = "conda could not be found or installed. Check the internet connection (the Miniforge download comes from github.com), then run Install_VaMRT.bat again."
    "2"  = "The Python environment could not be made. Check the internet connection (conda-forge) and the free disk space, then run Install_VaMRT.bat again."
    "3"  = "PyTorch did not install. Most often the 2.6 GB download was cut off: check the internet connection and run Install_VaMRT.bat again. pip keeps what it already has."
    "4"  = "ARDY did not install. Check the internet connection (github.com and the Python package index), then run Install_VaMRT.bat again."
    "5"  = "The converter could not be fetched from github.com. Check the internet connection, then run Install_VaMRT.bat again."
    "6"  = "A Python package did not install or does not load. Check the internet connection, then run Install_VaMRT.bat again."
    "9"  = "PyTorch is no longer the graphics-card build and could not be put back. Check the internet connection, then run Install_VaMRT.bat again."
    "10" = "Nothing is wrong: the models are only downloaded after you have typed yes to their licences. Run Install_VaMRT.bat again when you are ready."
    "12" = "A model did not download completely; the reason is in the FAIL line above. Run Install_VaMRT.bat again: the download continues where it stopped."
}

function Get-FreeGB([string]$Path) {
    try {
        $root = [System.IO.Path]::GetPathRoot([System.IO.Path]::GetFullPath($Path))
        $d = New-Object System.IO.DriveInfo($root)
        return @{ Drive = $root; Free = [math]::Round($d.AvailableFreeSpace / 1GB, 1) }
    } catch { return @{ Drive = "?"; Free = -1 } }
}

$TorchCheck = @"
import sys
try:
    import torch
except Exception as e:
    print('PyTorch is not installed (%s)' % type(e).__name__); sys.exit(4)
v = torch.__version__
ok = torch.cuda.is_available()
if '+cu' in v and ok:
    print('PyTorch %s, sees %s' % (v, torch.cuda.get_device_name(0))); sys.exit(0)
if '+cu' not in v:
    print('PyTorch %s is the processor-only build (no +cu in the version)' % v); sys.exit(3)
print('PyTorch %s is a CUDA build but does not see a graphics card (driver?)' % v); sys.exit(5)
"@

function Check-Torch {
    if (-not (Use-Env)) { return (Result $false "the environment is not there yet") }
    $r = Invoke-Py $TorchCheck
    return (Result ($r.Exit -eq 0) $r.Out)
}
function Do-Torch {
    $r = Invoke-Py $TorchCheck
    if ($r.Exit -eq 3) {
        # 27 Nov, the laptop: torch was installed without CUDA. A processor-only build is taken out first, or pip keeps it.
        Say "    taking out the processor-only PyTorch first"
        [void](Invoke-Pip uninstall -y torch torchvision)
    }
    [void](Invoke-Pip install torch torchvision --index-url $TORCH_INDEX)
}

function Get-ConfigValue([string]$Name) {
    # One setting out of config.bat, by name. Only the line  set "NAME=value"  is looked at; nothing else of the file is read out.
    if (-not (Test-Path $ConfigBat)) { return "" }
    foreach ($line in (Get-Content $ConfigBat)) {
        if ($line -match ('^\s*set\s+"' + [regex]::Escape($Name) + '=(.*)"\s*$')) { return $Matches[1].Trim() }
    }
    return ""
}
function Find-Voxta {
    # Only looks: the Windows list of installed programs, the usual folders, and whether something answers on Voxta's port.
    $dir = ""; $ver = ""
    foreach ($hive in @("HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
                        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
                        "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*")) {
        foreach ($it in @(Get-ItemProperty $hive -ErrorAction SilentlyContinue)) {
            if ($it.DisplayName -and ($it.DisplayName -match "^Voxta") -and $it.InstallLocation -and -not $dir) { $dir = [string]$it.InstallLocation; $ver = [string]$it.DisplayVersion }
        }
    }
    if (-not $dir) {
        foreach ($cand in @("C:\Voxta", (Join-Path $env:USERPROFILE "Voxta"), (Join-Path $env:LOCALAPPDATA "Voxta"), (Join-Path $env:LOCALAPPDATA "Programs\Voxta"))) {
            if ($cand -and (Test-Path (Join-Path $cand "Voxta.Server.exe"))) { $dir = $cand; break }
        }
    }
    $running = $false
    try {
        $tcp = New-Object System.Net.Sockets.TcpClient
        $ar = $tcp.BeginConnect("127.0.0.1", 5384, $null, $null)
        if ($ar.AsyncWaitHandle.WaitOne(1500) -and $tcp.Connected) { $running = $true }
        $tcp.Close()
    } catch { }
    return @{ Dir = $dir.TrimEnd("\"); Version = $ver; Running = $running }
}

function Get-HubCache {
    if ($env:HF_HUB_CACHE) { return $env:HF_HUB_CACHE }
    if ($env:HF_HOME) { return (Join-Path $env:HF_HOME "hub") }
    return (Join-Path $env:USERPROFILE ".cache\huggingface\hub")
}
function Test-ModelAccess([string]$Repo) {
    # Can this PC, as this user, download the model? State: here (already downloaded), ok, gated, unreachable.
    # An HF_TOKEN variable, if the user has set one, is sent to huggingface.co only and never shown or logged.
    $short = $Repo.Split("/")[-1]
    if (Test-Path (Join-Path (Join-Path (Get-HubCache) ("models--" + $Repo.Replace("/", "--"))) "snapshots")) {
        return @{ State = "here"; Note = "model $short is already on this PC" }
    }
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
    $headers = @{}
    if ($env:HF_TOKEN) { $headers["Authorization"] = "Bearer " + $env:HF_TOKEN }
    try {
        $info = Invoke-RestMethod -Uri "https://huggingface.co/api/models/$Repo" -Headers $headers -TimeoutSec 30
    } catch {
        $code = 0
        try { $code = [int]$_.Exception.Response.StatusCode } catch { }
        if ($code -eq 401 -or $code -eq 403) { return @{ State = "gated"; Note = "no access to the model $Repo yet (steps above)" } }
        if ($code -eq 404) { return @{ State = "unreachable"; Note = "Hugging Face says the model $Repo does not exist (moved or withdrawn?). Please report this" } }
        return @{ State = "unreachable"; Note = "this PC could not reach huggingface.co, where the models come from ($($_.Exception.Message)). Check the internet connection, a VPN or a firewall, then run this again" }
    }
    $file = "config.json"
    try { if ($info.siblings -and $info.siblings.Count -gt 0) { $file = [string]$info.siblings[0].rfilename } } catch { }
    try {
        [void](Invoke-WebRequest -Uri "https://huggingface.co/$Repo/resolve/main/$file" -Method Head -Headers $headers -UseBasicParsing -TimeoutSec 30)
        return @{ State = "ok"; Note = "model $short can be downloaded" }
    } catch {
        $code = 0
        try { $code = [int]$_.Exception.Response.StatusCode } catch { }
        if ($code -eq 401 -or $code -eq 403) { return @{ State = "gated"; Note = "no access to the model $Repo yet (steps above)" } }
        return @{ State = "unreachable"; Note = "huggingface.co answered for $Repo but its files could not be reached ($($_.Exception.Message)). Try again in a few minutes" }
    }
}

# --------------------------------------------------------------------------------------------------------------- the steps
$script:Steps = New-Object System.Collections.ArrayList
# -Download: the step is mostly waiting for a download (kept apart in the times). -ReportOnly: the step only looks and reports;
# it has nothing to install and never stops the run. -Gate: the step only looks, and the run stops when it fails.
function Add-Step([string]$Id, [string]$Name, [scriptblock]$Check, [scriptblock]$Do, [bool]$Download = $false, [bool]$ReportOnly = $false, [bool]$Gate = $false) {
    [void]$script:Steps.Add(@{ Id = $Id; Name = $Name; Check = $Check; Do = $Do; Download = $Download; ReportOnly = $ReportOnly; Gate = $Gate })
}

# ---- 0: what the whole machine must have. Checked, said plainly, never installed here: these need an administrator, and a new
#         Windows account on a PC that already has them would otherwise never notice one is missing (the owner, 30 Nov).
Add-Step "0" "Machine-wide prerequisites (graphics driver, Visual C++ runtime, Git, disk space, memory) and access to the two models" {
    $bad = New-Object System.Collections.ArrayList
    $warn = New-Object System.Collections.ArrayList
    $good = New-Object System.Collections.ArrayList

    # 4 Dec: a Hub user's 1.0 setup failed on an older PowerShell ("A parameter cannot be found that matches parameter name
    # 'NoNewline'"). The version found is named here, so that it is in every log.
    $psv = $PSVersionTable.PSVersion
    Say "    PowerShell $psv"
    if ($psv.Major -lt 5 -or ($psv.Major -eq 5 -and $psv.Minor -lt 1)) {
        [void]$warn.Add("this is PowerShell $psv. This installer has only been run on 5.1, the one every Windows 10 and 11 has; by its code it needs 4.0 or newer. If a step stops with 'A parameter cannot be found' or 'is not recognized as the name of a cmdlet', install Windows Management Framework 5.1 from Microsoft and run this again")
    }

    $smi = Find-Exe "nvidia-smi"
    if (-not $smi -and (Test-Path "$env:SystemRoot\System32\nvidia-smi.exe")) { $smi = "$env:SystemRoot\System32\nvidia-smi.exe" }
    if (-not $smi) {
        [void]$bad.Add("NVIDIA graphics driver: nvidia-smi was not found, so no NVIDIA driver seems to be installed. ARDY needs an NVIDIA card. Driver download: https://www.nvidia.com/Download/index.aspx")
    } else {
        $line = (& $smi --query-gpu=name,driver_version,memory.total --format=csv,noheader 2>$null | Select-Object -First 1)
        if ($line -and ($line -match '^(.*?),\s*([\d.]+),\s*(\d+)\s*MiB')) {
            $gpu = $Matches[1].Trim(); $drv = $Matches[2]; $vramGB = [math]::Round([int]$Matches[3] / 1024, 0)
            $dv = $null
            try { $dv = [version]$drv } catch { }
            if (-not $dv) { [void]$warn.Add("NVIDIA driver version '$drv' could not be read as a number; ARDY needs $DRIVER_MIN or newer") }
            elseif ($dv -lt $DRIVER_MIN) { [void]$bad.Add("NVIDIA driver $drv is too old for PyTorch's CUDA 12 build: $DRIVER_MIN is the lowest that works, $DRIVER_GOOD or newer is what to install. Update it (needs an administrator): https://www.nvidia.com/Download/index.aspx") }
            elseif ($dv -lt $DRIVER_GOOD) { [void]$warn.Add("NVIDIA driver $drv is older than $DRIVER_GOOD (the driver CUDA 12.6 came out with). It should work; if PyTorch does not see the card in step 3, update the driver") }
            else { [void]$good.Add("$gpu, driver $drv") }
            if ($vramGB -lt 11) { [void]$warn.Add("the card has $vramGB GB: the 8-bit text encoder needs about 8.5 GB and ARDY about 1 GB, which leaves no room for VaM. Run the text encoder on a second PC (docs\INSTALL.md, section 1, step 3)") }
            # 4 Dec (the owner's laptop, 3 and 4 Dec): one 16 GB card runs everything. Measured with the demo scene, one text
            # encoder and WhisperLive on the processor: about 9.6 GB in use in all, VaM at 65 to 70 FPS. 12 GB has not been run.
            elseif ($vramGB -lt 15) { [void]$warn.Add("the card has $vramGB GB. A card of this size is untested. On a 16 GB card, with the demo scene, one text encoder and Voxta's WhisperLive set to the processor, about 9.6 GB was in use in all, so it may fit with little to spare. Set WhisperLive to CPU (docs\INSTALL.md, section 3). If her motion stutters with VaM open, the card is full: run the text encoder on a second PC (docs\INSTALL.md, section 1, step 3)") }
            elseif ($vramGB -lt 23) { [void]$warn.Add("the card has $vramGB GB. This is a tested setup: on one 16 GB card, with the demo scene, one text encoder and Voxta's WhisperLive set to the processor, about 9.6 GB was in use in all and VaM held 65 to 70 FPS. Nearly all of that is the stream window, which holds the text encoder. Set WhisperLive to CPU (docs\INSTALL.md, section 3), and never run Start_Encoder.bat on the same PC: a second encoder fills the card. A 12 GB card is untested") }
        } else {
            [void]$bad.Add("NVIDIA graphics driver: nvidia-smi is there but did not answer; the driver may be broken or the card switched off")
        }
    }

    $vc = $false
    foreach ($k in @("HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64", "HKLM:\SOFTWARE\WOW6432Node\Microsoft\VisualStudio\14.0\VC\Runtimes\x64")) {
        $p = Get-ItemProperty $k -ErrorAction SilentlyContinue
        if ($p -and $p.Installed -eq 1) { $vc = $true; $vcv = $p.Version }
    }
    if ($vc) { [void]$good.Add("Visual C++ runtime $vcv") }
    else { [void]$bad.Add("Microsoft Visual C++ runtime (2015-2022, x64) is missing; PyTorch will not load without it. Install it (needs an administrator): https://aka.ms/vs/17/release/vc_redist.x64.exe") }

    # 3 Dec (the owner): access to the models is tested in the FIRST step, not after everything else has been downloaded.
    foreach ($repo in @($ARDY_MODEL_REPO_FALLBACK, $ENCODER_REPO)) {
        $a = Test-ModelAccess $repo
        if ($a.State -eq "ok" -or $a.State -eq "here") { [void]$good.Add($a.Note) }
        elseif ($a.State -eq "gated") {
            Say "    The model $repo now needs an account and an approval on Hugging Face. What to do:"
            Say "      1. Open https://huggingface.co/$repo in a browser and sign in (the account is free)."
            Say "      2. Press 'Agree and access repository' on that page. Some models are approved at once, some after a day or two (a mail comes)."
            Say "      3. Make a token: https://huggingface.co/settings/tokens , New token, type Read. Copy it."
            Say "      4. Store it as a Windows variable, like the OpenRouter key: Windows key, type  environment variables , open 'Edit environment"
            Say "         variables for your account', New, name  HF_TOKEN , value = the token. Never put it in a file."
            Say "      5. Close this window, and run Install_VaMRT.bat again once you have access. It continues from here."
            [void]$bad.Add($a.Note)
        }
        else { [void]$bad.Add($a.Note) }
    }

    $git = Find-Exe "git"
    if ($git) { [void]$good.Add("Git") }
    else { [void]$bad.Add("Git for Windows is missing (or not on the PATH of this account). Install it: https://git-scm.com/download/win , then open a NEW window and run this again") }

    $u = Get-FreeGB $env:USERPROFILE
    $r = Get-FreeGB $InstallRoot
    if ($u.Drive -eq $r.Drive) {
        if ($r.Free -lt $DISK_TOTAL_GB) { [void]$bad.Add("free disk space on $($r.Drive) is $($r.Free) GB; about $DISK_TOTAL_GB GB is needed (models 10 GB, PyTorch and the Python environment 8 GB, download caches 3 GB, and room to spare)") }
        else { [void]$good.Add("$($r.Free) GB free on $($r.Drive)") }
    } else {
        if ($u.Free -lt $DISK_USER_GB) { [void]$bad.Add("free disk space on $($u.Drive) (your user folder, where the models and the Python environment go) is $($u.Free) GB; about $DISK_USER_GB GB is needed") }
        else { [void]$good.Add("$($u.Free) GB free on $($u.Drive)") }
        if ($r.Free -lt $DISK_ROOT_GB) { [void]$bad.Add("free disk space on $($r.Drive) (the install folder) is $($r.Free) GB; about $DISK_ROOT_GB GB is needed") }
        else { [void]$good.Add("$($r.Free) GB free on $($r.Drive)") }
    }

    $ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 0)
    if ($ram -lt $RAM_MIN_GB) { [void]$bad.Add("this PC has $ram GB of memory; 16 GB is the least that can work and 32 GB is what VaMRT is aimed at") }
    elseif ($ram -lt 30) { [void]$warn.Add("this PC has $ram GB of memory; 32 GB is what VaMRT is aimed at (VaM, Voxta and ARDY together)") }
    else { [void]$good.Add("$ram GB of memory") }

    foreach ($w in $warn) { Say "    NOTE: $w" }
    foreach ($b in $bad) { Say "    MISSING: $b" }
    if ($bad.Count -gt 0) { return (Result $false ("$($bad.Count) thing(s) missing, listed above. This script does not install them: they are machine-wide.")) }
    return (Result $true ($good -join "; "))
} {
    # Nothing to do here on purpose: see the comment above the step.
} $false $false $true

# ---- 1: conda
Add-Step "1" "conda (an existing one is used; if there is none, Miniforge is installed for this Windows account only)" {
    $script:Conda = Find-CondaRoot
    if ($script:Conda) {
        if ($script:State["CondaRoot"] -ne $script:Conda) { $script:State["CondaRoot"] = $script:Conda; Save-State }
        return (Result $true $script:Conda)
    }
    return (Result $false "no conda (Miniconda, Anaconda or Miniforge) was found in the usual places")
} {
    Write-Host ""
    # Reached only when no conda of any kind was found: an existing one is always used and no second one is installed (30 Nov).
    Write-Host "    No conda was found. If you have one (Miniconda, Anaconda, Miniforge), type its folder (the one that holds a 'Scripts' folder)."
    Write-Host "    Or press Enter and Miniforge is downloaded from its own releases page on GitHub ($MINIFORGE_URL)"
    Write-Host "    and installed for this Windows account only, in $env:USERPROFILE\miniforge3. It is not added to the PATH and is not"
    Write-Host "    made the default Python. Miniforge is free (BSD licence) and uses the conda-forge channel."
    $typed = Ask "    Folder, or Enter to install Miniforge"
    if ($typed) {
        $typed = $typed.Trim().Trim('"').TrimEnd("\")
        if (Test-CondaRoot $typed) { $script:State["CondaRoot"] = $typed; Save-State }
        else { Say "    There is no Scripts\conda.exe in '$typed'." }
        return
    }
    $target = Join-Path $env:USERPROFILE "miniforge3"
    $exe = Join-Path $env:TEMP "Miniforge3-Windows-x86_64.exe"
    Say "    downloading Miniforge ..."
    $w = Start-Watcher "1dl"
    try {
        try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
        try { Invoke-WebRequest -Uri $MINIFORGE_URL -OutFile $exe -UseBasicParsing } catch { Say "    download failed: $($_.Exception.Message)"; return }
        Say "    installing into $target (a minute or two, no window) ..."
        # /D must be the last argument and must not be quoted, even when the path has a space (the installer's own rule).
        $p = Start-Process -FilePath $exe -ArgumentList "/InstallationType=JustMe /AddToPath=0 /RegisterPython=0 /S /D=$target" -Wait -PassThru
        if ($p.ExitCode -ne 0) { Say "    the Miniforge installer ended with code $($p.ExitCode)" }
    } finally { Stop-Watcher $w }
    Remove-Item $exe -ErrorAction SilentlyContinue
} $true

# ---- 2: the environment
Add-Step "2" "Python environment '$EnvName' (Python 3.11)" {
    if (-not $script:Conda) { return (Result $false "needs step 1") }
    if (-not (Use-Env)) { return (Result $false "there is no environment called '$EnvName' yet") }
    $r = Invoke-Py "import sys; print('%d.%d' % sys.version_info[:2]); sys.exit(0 if sys.version_info[:2] == (3, 11) else 3)"
    if ($r.Exit -eq 0) { return (Result $true "$($script:EnvDir) (Python $($r.Out))") }
    return (Result $false "the environment '$EnvName' at $($script:EnvDir) has Python $($r.Out), not 3.11. This script will not change an environment it did not make: rename or remove that one (conda env remove -n $EnvName), or run this with -EnvName another-name")
} {
    if (Get-EnvDir) { return }      # it exists with the wrong Python: said in the check, not touched
    $conda = Join-Path $script:Conda "Scripts\conda.exe"
    # From conda-forge, so that Anaconda's own channels (and the terms they now ask every user to accept first) are not needed.
    & $conda create -y -n $EnvName --override-channels -c conda-forge python=3.11 pip 2>&1 | ForEach-Object { Say "      $_" }
} $true

# ---- 3: PyTorch with CUDA, BEFORE ARDY: installed after it, pip would already have pulled the processor-only build for ARDY.
Add-Step "3" "PyTorch with CUDA 12.6 (the slow one: about 2.5 GB to download)" { Check-Torch } { Do-Torch } $true

# ---- 4: ARDY
Add-Step "4" "ARDY from NVIDIA, at the version VaMRT runs on (first commit + compiler-free install)" {
    if (-not (Test-Path (Join-Path $ArdyDir ".git"))) { return (Result $false "not cloned yet") }
    $head = (& git -C $ArdyDir rev-parse HEAD 2>$null | Select-Object -First 1)
    if ($head -ne $ARDY_COMMIT) { return (Result $false "the ARDY folder is at commit $head, not the pinned $ARDY_COMMIT") }
    if (-not (Use-Env)) { return (Result $false "needs step 2") }
    $r = Invoke-Py "import ardy, os; print(os.path.dirname(os.path.dirname(os.path.abspath(ardy.__file__))))"
    if ($r.Exit -ne 0) { return (Result $false "cloned, but 'import ardy' fails in the environment: $(($r.Out -split "`n")[-1])") }
    $where = ($r.Out -split "`n")[-1].Trim()
    $note = "commit $($ARDY_COMMIT.Substring(0, 7)), importable"
    if ([System.IO.Path]::GetFullPath($where).TrimEnd("\") -ine $ArdyDir.TrimEnd("\")) { $note += " (NOTE: the environment imports ARDY from $where, not from $ArdyDir - an older install?)" }
    return (Result $true $note)
} {
    if (-not (Test-Path (Join-Path $ArdyDir ".git"))) {
        & git clone $ARDY_REPO $ArdyDir 2>&1 | ForEach-Object { Say "      $_" }
        if ($LASTEXITCODE -ne 0) { Say "    git clone failed (no internet, or GitHub unreachable)"; return }
    }
    $head = (& git -C $ArdyDir rev-parse HEAD 2>$null | Select-Object -First 1)
    if ($head -ne $ARDY_COMMIT) {
        & git -C $ArdyDir fetch -q origin 2>&1 | ForEach-Object { Say "      $_" }
        & git -C $ArdyDir checkout -q $ARDY_COMMIT 2>&1 | ForEach-Object { Say "      $_" }
        if ($LASTEXITCODE -ne 0) { Say "    could not check out the pinned commit (changed files in $ArdyDir?)"; return }
    }
    # NVIDIA's own switch to skip the C++ extension (it needs CMake and Visual Studio); only their foot-skate
    # post-processing uses it, which the stream leaves off. Same as setup.bat.
    $env:ARDY_SKIP_MOTION_CORRECTION = "1"
    Say "    pip's own lines for this step go to the log only: they are several hundred packaging notices that mean nothing here."
    Push-Location $ArdyDir
    $script:PipQuiet = $true
    try { [void](Invoke-Pip install -e .) } finally { $script:PipQuiet = $false; Pop-Location }
} $true

# ---- 5: the converter
Add-Step "5" "ardy2bvh, the converter (Apache-2.0)" {
    if (Test-Path (Join-Path $BvhDir "ardy2bvh.py")) { return (Result $true (Join-Path $BvhDir "ardy2bvh.py")) }
    return (Result $false "not cloned yet")
} {
    & git clone $BVH_REPO $BvhDir 2>&1 | ForEach-Object { Say "      $_" }
} $true

# ---- 6: what the VaMRT scripts add. 27 Nov, the laptop: gradio and bitsandbytes were missing after an install that "ran".
#         So each one is IMPORTED, and installed again when the import fails.
$PackageCheck = @"
import importlib, sys
missing = []
for name in ('gradio', 'bitsandbytes', 'numpy', 'scipy', 'huggingface_hub'):
    try:
        m = importlib.import_module(name)
        if name == 'gradio':
            v = tuple(int(x) for x in m.__version__.split('.')[:2])
            if v < (6, 8):
                missing.append(name)
        if name == 'numpy':
            # 3 Dec, the laptop: installing gradio replaced numpy 1.26.4 by 2.4.6, and ARDY asks for numpy below 2
            # (pip: "ardy 0.2.0 requires numpy<2"). The self-test passed on 2.4.6, but the rig runs 1.26.4 and that is
            # the combination everything was tested with.
            if int(m.__version__.split('.')[0]) >= 2:
                missing.append(name)
            numpy_version = m.__version__
    except Exception as e:
        missing.append(name)
if not missing:
    print('numpy ' + numpy_version)
else:
    print(' '.join(missing))
sys.exit(3 if missing else 0)
"@
Add-Step "6" "gradio, bitsandbytes, numpy, scipy (each one imported, not just installed)" {
    if (-not (Use-Env)) { return (Result $false "needs step 2") }
    $r = Invoke-Py $PackageCheck
    if ($r.Exit -eq 0) { return (Result $true ("all five import; " + (($r.Out -split "`n")[-1]) + " (ARDY needs numpy below 2)")) }
    return (Result $false ("does not import, or is numpy 2: " + (($r.Out -split "`n")[-1])))
} {
    $spec = @{ "gradio" = "gradio>=6.8"; "bitsandbytes" = "bitsandbytes"; "numpy" = "numpy<2"; "scipy" = "scipy"; "huggingface_hub" = "huggingface_hub" }
    $r = Invoke-Py $PackageCheck
    foreach ($name in ((($r.Out -split "`n")[-1]) -split " " | Where-Object { $_ })) {
        if (-not $spec.ContainsKey($name)) { continue }
        Say "    installing $name"
        # "numpy<2" goes along with every install here, so that pip cannot move numpy to 2 on the way (3 Dec).
        if ($name -eq "numpy") { [void](Invoke-Pip install $spec[$name]) } else { [void](Invoke-Pip install $spec[$name] "numpy<2") }
        $again = Invoke-Py "import $name"
        if ($again.Exit -ne 0) {
            # pip says it is there and Python cannot import it: put the files down again. --no-deps, so that this cannot
            # swap PyTorch for the processor-only build on the way.
            Say "    $name still does not import; installing its files again"
            [void](Invoke-Pip install --force-reinstall --no-deps $spec[$name])
        }
    }
} $true

# ---- 7: the 8-bit text encoder patch
Add-Step "7" "ARDY patched for the 8-bit text encoder" {
    if (-not (Test-Path $Wrapper)) { return (Result $false "needs step 4") }
    if ((Get-Content -Raw $Wrapper) -match "ARDY_TEXT_ENCODER_INT8") { return (Result $true "llm2vec_wrapper.py handles ARDY_TEXT_ENCODER_INT8") }
    return (Result $false "not patched yet")
} {
    & $script:EnvPy (Join-Path $SourceDir "tools\patch_ardy_int8.py") $Wrapper 2>&1 | ForEach-Object { Say "      $_" }
}

# ---- 8: the VaMRT scripts
Add-Step "8" "VaMRT scripts copied into ardy\scripts" {
    $src = Join-Path $SourceDir "scripts"
    $dst = Join-Path $ArdyDir "scripts"
    if (-not (Test-Path $dst)) { return (Result $false "needs step 4") }
    $n = 0; $off = New-Object System.Collections.ArrayList
    foreach ($f in (Get-ChildItem -File $src)) {
        $n++
        $t = Join-Path $dst $f.Name
        if (-not (Test-Path $t)) { [void]$off.Add($f.Name); continue }
        if ((Get-FileHash $f.FullName).Hash -ne (Get-FileHash $t).Hash) { [void]$off.Add($f.Name) }
    }
    if ($off.Count -eq 0) { return (Result $true "$n files, all the same as in $src") }
    return (Result $false "$($off.Count) of $n files missing or different (first: $($off[0]))")
} {
    Copy-Item -Path (Join-Path $SourceDir "scripts\*") -Destination (Join-Path $ArdyDir "scripts") -Force
    if (-not (Test-Path $WorkDir)) { New-Item -ItemType Directory -Force $WorkDir | Out-Null }
}

# ---- 9: PyTorch again. Everything pip installed since step 3 had the chance to replace it; this is the check that the
#         27 Nov install did not have.
Add-Step "9" "PyTorch is still the CUDA build after everything else was installed" { Check-Torch } { Do-Torch } $true

# ---- 10: licences. Said plainly; the user answers for themselves (the owner, 30 Nov). Nothing is downloaded before the yes.
Add-Step "10" "Licences read and acknowledged" {
    if ($script:State["LicencesAcknowledged"]) { return (Result $true "acknowledged on $($script:State["LicencesAcknowledged"])") }
    return (Result $false "not yet acknowledged")
} {
    Write-Host ""
    Write-Host "    The next step downloads two models from Hugging Face to this PC. They are not part of VaMRT and are not"
    Write-Host "    redistributed by it; each comes from its publisher under its own licence, which YOU accept by using it:"
    Write-Host ""
    Write-Host "    1. The ARDY motion model, from NVIDIA (2.5 GB)."
    Write-Host "         model and its licence:  https://huggingface.co/$ARDY_MODEL_REPO_FALLBACK"
    Write-Host "         The ARDY code is Apache-2.0; the model itself is under NVIDIA's Open Model licence, linked on that page."
    Write-Host "    2. The text encoder, an 8-bit build of Meta Llama 3 with the LLM2Vec adapters, published by the Voxta team (8.1 GB)."
    Write-Host "         model:                  https://huggingface.co/$ENCODER_REPO"
    Write-Host "         Built with Meta Llama 3. Meta Llama 3 Community License:  https://llama.meta.com/llama3/license/"
    Write-Host "         Acceptable Use Policy:                                    https://llama.meta.com/llama3/use-policy/"
    Write-Host "         (the LLM2Vec adapters are MIT licensed)"
    Write-Host ""
    Write-Host "    Already installed above: ARDY's code and ardy2bvh (both Apache-2.0), PyTorch and other Python packages under"
    Write-Host "    their own open-source licences."
    Write-Host ""
    $a = Ask "    Type yes if you have read the licences above and accept them for your own use"
    if ($a -and ($a.Trim().ToLower() -eq "yes")) {
        $script:State["LicencesAcknowledged"] = (Get-Date -Format "yyyy-MM-dd")
        Save-State
    } else {
        Say "    Not acknowledged. Nothing was downloaded. Run this again when you have read them."
    }
}

# ---- 11: MODEL ACCESS - A HOOK, EMPTY ON PURPOSE -------------------------------------------------------------------------
#  Today neither download needs an account or an approval (both repos are open on Hugging Face; checked 30 Nov 2026).
#  The owner, 30 Nov: "Later I want it to explain how to request model access and wait until access is approved before finishing;
#  build it so that can be added." This is the place. When a download becomes gated:
#     Check: ask Hugging Face whether this user may read the repo (huggingface_hub: auth_check(repo_id), or model_info with the
#            user's token) and pass only when it may.
#     Do:    say how to request access (the repo's page, "Agree and access"), how to log in (huggingface-cli login; the token
#            is kept by Hugging Face's own tool, never by this script), then end. Running the script again continues here,
#            so "wait until approved" is: run it again once the approval mail has come.
# -------------------------------------------------------------------------------------------------------------------------
Add-Step "11" "Model access (tested in step 0, before anything was downloaded)" {
    return (Result $true "both models could be read in step 0, or are on this PC already")
} {
}

# ---- 12: the models, straight from their publishers' Hugging Face repos into the user's own Hugging Face cache
function Invoke-Models([string]$Mode) {
    # tools\fetch_models.py says what it is doing every 20 seconds; each of its lines goes to the window and the log.
    $tool = Join-Path $SourceDir "tools\fetch_models.py"
    $ardyRepo = $ARDY_MODEL_REPO_FALLBACK
    $r = Invoke-Py "from ardy.model.registry import resolve_model_name, hf_repo_id; print(hf_repo_id(resolve_model_name('$ARDY_MODEL', checkpoints_dir=None)))"
    if ($r.Exit -eq 0 -and (($r.Out -split "`n")[-1].Trim() -match "^[\w.-]+/[\w.-]+$")) { $ardyRepo = ($r.Out -split "`n")[-1].Trim() }
    $last = ""
    if ($Mode -eq "check") { $last = (& $script:EnvPy $tool check $ardyRepo $ENCODER_REPO 2>$null | ForEach-Object { "$_" } | Select-Object -Last 1) }
    else { & $script:EnvPy $tool download $ardyRepo $ENCODER_REPO 2>&1 | ForEach-Object { $last = "$_"; Say "      $_" } }
    return @{ Exit = $LASTEXITCODE; Out = $last }
}
Add-Step "12" "The two models (ARDY 2.5 GB, the 8-bit text encoder 8.1 GB)" {
    if (-not (Use-Env)) { return (Result $false "needs step 2") }
    $r = Invoke-Models "check"
    if ($r.Exit -eq 0) { return (Result $true $r.Out) }
    return (Result $false "not downloaded yet: $($r.Out)")
} {
    if (-not $script:State["LicencesAcknowledged"]) { Say "    The licences (step 10) were not acknowledged, so nothing is downloaded."; return }
    [void](Invoke-Models "download")      # an interrupted download continues where it stopped
} $true

# ---- 13: config.bat. It never holds the key: the launcher is pointed at the OPENROUTER_API_KEY variable instead.
Add-Step "13" "config.bat written (paths only; the API key is NOT in it)" {
    if (Test-Path $ConfigBat) {
        if ((Get-Content -Raw $ConfigBat) -match $KEY_PREFIX) { return (Result $true "config.bat is in place (this script never overwrites an existing one). WARNING: it seems to hold an OpenRouter key; the key belongs in the OPENROUTER_API_KEY variable, not in a file") }
        return (Result $true "config.bat is in place (this script never overwrites an existing one)")
    }
    return (Result $false "not written yet")
} {
    $example = Join-Path $SourceDir "config.example.bat"
    if (-not (Test-Path $example)) { Say "    config.example.bat is not next to this script"; return }
    $c = Get-Content -Raw $example
    $c = $c.Replace('set "CONDA_ROOT=%USERPROFILE%\Miniconda3"', ('set "CONDA_ROOT=' + $script:Conda + '"'))
    $vam = $VamDir
    if (-not $vam -and $script:State["VamDir"]) { $vam = [string]$script:State["VamDir"] }
    if (-not $vam) {
        # 3 Dec (the owner, after the laptop dry run): a user whose VaM is not in C:\VaM got no motion and no hint. So: ask.
        # A folder is only taken when VaM.exe is in it; quotation marks round a pasted path are dropped; one more try after a
        # wrong folder; Enter skips. The closing lines name the folder again whenever config.bat ends without a good one.
        Write-Host ""
        Write-Host "    Where is your VaM folder (the one that holds VaM.exe)? Type or paste it and press Enter."
        Write-Host "    Just press Enter if VaM is in C:\VaM, or is not installed yet: it can be set later in config.bat."
        for ($try = 0; $try -lt 2 -and -not $vam; $try++) {
            $typed = Ask "    VaM folder, or Enter to skip"
            if ($typed) { $typed = $typed.Trim().Trim('"').Trim("'").Trim().TrimEnd("\") }
            if (-not $typed) { break }
            $there = $false
            try { $there = [System.IO.File]::Exists([System.IO.Path]::Combine($typed, "VaM.exe")) } catch { $there = $false }   # quiet for a drive that does not exist
            if ($there) { $vam = $typed; $script:State["VamDir"] = $vam; Save-State; Say "    VaM folder: $vam" }
            elseif ($try -eq 0) { Say "    There is no VaM.exe in '$typed'. Look at the folder in Explorer and type it once more (Enter skips)." }
            else { Say "    There is no VaM.exe in '$typed' either. config.bat keeps C:\VaM for now; the closing lines say how to change it." }
        }
    }
    if ($vam) { $c = $c.Replace('set "VAM_DIR=C:\VaM"', ('set "VAM_DIR=' + $vam.TrimEnd("\") + '"')) }
    # The launcher takes the key from the variable; the file only names the variable.
    if ($c -notmatch [regex]::Escape('set "MOTION_LLM_KEY=%OPENROUTER_API_KEY%"')) { Say "    config.example.bat does not point MOTION_LLM_KEY at the OPENROUTER_API_KEY variable; not writing config.bat"; return }
    # The VaMRT scripts are written for ARDY's Core model; the template says --model core outright (a later ARDY defaults to SOMA).
    if ($c -notmatch "--model core") { Say "    config.example.bat does not force --model core in STREAM_OPTS; not writing config.bat"; return }
    if ($InstallRoot -ine $SourceDir) { $c = $c.Replace('set "VAMRT_ROOT=%~dp0"', ('set "VAMRT_ROOT=' + $InstallRoot.TrimEnd("\") + '\"')) }
    [System.IO.File]::WriteAllText($ConfigBat, $c, (New-Object System.Text.ASCIIEncoding))
    if (-not (Test-Path $WorkDir)) { New-Item -ItemType Directory -Force $WorkDir | Out-Null }
    if ($script:EnvDir -and ($script:EnvDir -ine (Join-Path $script:Conda "envs\$EnvName"))) {
        Say "    NOTE: the environment is at $($script:EnvDir), not inside $($script:Conda)\envs. The launcher looks in CONDA_ROOT\envs: tell us if it does not start."
    }
    if (-not $vam) { Say "    NOTE: VAM_DIR in config.bat is still C:\VaM. If your VaM is somewhere else, change it in config.bat (the closing lines say how)." }
}

# ---- 14: the API key. Only whether the variable EXISTS is looked at. Its value is never read into a file, a log or the screen.
Add-Step "14" "OPENROUTER_API_KEY is set for this Windows account" {
    $u = [Environment]::GetEnvironmentVariable("OPENROUTER_API_KEY", "User")
    $m = [Environment]::GetEnvironmentVariable("OPENROUTER_API_KEY", "Machine")
    $has = [bool]$u -or [bool]$m -or [bool]$env:OPENROUTER_API_KEY
    $u = $null; $m = $null
    if ($has) { return (Result $true "the variable exists (its value was not read)") }
    Say "    The motion prompter needs your OpenRouter key in a Windows variable. This script does not ask for it."
    Say "    The easy way: double-click Set_OpenRouter_Key.bat (next to Install_VaMRT.bat) and paste your key."
    Say "    By hand instead:"
    Say "      1. Press the Windows key, type:  environment variables  and open 'Edit environment variables for your account'."
    Say "      2. Under 'User variables' click New. Variable name:  OPENROUTER_API_KEY   Variable value: your key (it starts with $KEY_PREFIX)."
    Say "      3. OK, OK. Then close this window: programs only see the variable in windows opened afterwards."
    Say "    Keep the key out of every file, config.bat included."
    return (Result $false "not set (steps above); everything else can be installed without it")
} {
} $false $true

# ---- 15: VaM, if the user said where it is. Not installed here, only looked at.
Add-Step "15" "VaM folder (only checked; VaM and Voxta are not installed by this script)" {
    # 3 Dec: the folder in config.bat is the one the launcher uses, so that is the one checked (the installer used to look
    # only at -VamDir and said "not given" while config.bat pointed at a C:\VaM that did not exist). -VamDir and the folder
    # remembered from an earlier run only count while there is no config.bat yet.
    $vam = Get-ConfigValue "VAM_DIR"
    if (-not $vam) { $vam = $VamDir }
    if (-not $vam -and $script:State["VamDir"]) { $vam = [string]$script:State["VamDir"] }
    if (-not $vam) { return (Result $true "not given, and there is no config.bat yet") }
    $there = $false
    try { $there = [System.IO.File]::Exists([System.IO.Path]::Combine($vam, "VaM.exe")) } catch { $there = $false }   # quiet for a drive that does not exist
    if (-not $there) { return (Result $false "there is no VaM.exe in $vam, the VaM folder config.bat names. Open config.bat (next to Install_VaMRT.bat) in Notepad and put your VaM folder, the one that holds VaM.exe, into the line that starts with  set ""VAM_DIR=") }
    if ($VamDir -and ($VamDir.TrimEnd("\") -ieq $vam.TrimEnd("\"))) { $script:State["VamDir"] = $VamDir; Save-State }
    $var = Get-ChildItem -Path (Join-Path $vam "AddonPackages") -Filter "Gingersnap559.VaMRT.*.var" -Recurse -ErrorAction SilentlyContinue | Sort-Object Name | Select-Object -Last 1
    if ($var) { return (Result $true "VaM.exe found in $vam; $($var.Name) is in AddonPackages") }
    if (Test-Path (Join-Path $vam "Custom\Scripts\VaMRT\VaMRT_Face.cs")) { return (Result $true "VaM.exe found in $vam; the VaMRT plugins are in Custom\Scripts\VaMRT (loose files, no var)") }
    # The check tool calls a missing var a fault; the installer only mentions it (the var comes after the install).
    return (Result (-not $FullCheck) "VaM.exe found in $vam; the VaMRT var is not in AddonPackages yet. Get Gingersnap559.VaMRT.2.var from the Hub or the release page and put it into $vam\AddonPackages")
} {
} $false $true

# ---- V: Voxta. Only looked for (3 Dec, the owner): nothing in Voxta is read or changed by this script.
Add-Step "V" "Voxta (only looked for; this script changes nothing in Voxta)" {
    $v = Find-Voxta
    $script:VoxtaDir = $v.Dir
    $script:VoxtaSeen = ([bool]$v.Dir -or $v.Running)
    if (-not $script:VoxtaSeen) {
        # 4 Dec (the owner): a portable Voxta sits in a folder of its own (hers: C:\Voxta\Voxta.DesktopApp.v1.13.2) and is not
        # found here unless it is running. So this does not say Voxta is missing; looking in more places is on the list.
        return (Result (-not $FullCheck) "Voxta was not found in the usual places and nothing answers on port 5384. That is no fault if you use the portable version in a folder of its own: this check only sees it while it is running, so start Voxta and it is found. If you do not have Voxta yet: get 1.13.2 or later at https://voxta.ai (the portable version is recommended), then follow docs\INSTALL.md, section 3")
    }
    $where = "installed"
    if ($v.Dir) { $where = "installed in $($v.Dir)" }
    if ($v.Version) { $where += " (version $($v.Version))" }
    # 4 Dec: with nothing but the open port to go by (a portable Voxta), "installed" would be a guess.
    if (-not $v.Dir) { $where = "its folder was not looked for further" }
    if ($v.Running) { return (Result $true "Voxta is running and answers on port 5384 ($where). VaMRT is tested with Voxta 1.13.2 or later") }
    return (Result (-not $FullCheck) "$where; it is not running right now (nothing answers on port 5384). Start Voxta before you start VaM. VaMRT is tested with Voxta 1.13.2 or later")
} {
} $false $true

if ($FullCheck) {
    # ---- M: is there room on the graphics card right now? (the check tool only). Measured on the author's PC (2 and 3 Dec):
    #      ARDY generating takes about 1 GB of card memory, the 8-bit text encoder about 8.5 GB.
    Add-Step "M" "Graphics card memory free right now" {
        $smi = Find-Exe "nvidia-smi"
        if (-not $smi -and (Test-Path "$env:SystemRoot\System32\nvidia-smi.exe")) { $smi = "$env:SystemRoot\System32\nvidia-smi.exe" }
        if (-not $smi) { return (Result $false "nvidia-smi was not found (see step 0)") }
        $line = (& $smi --query-gpu=memory.free,memory.total --format=csv,noheader,nounits 2>$null | Select-Object -First 1)
        if (-not ($line -match '^\s*(\d+)\s*,\s*(\d+)')) { return (Result $false "nvidia-smi did not answer") }
        $free = [math]::Round([int]$Matches[1] / 1024, 1); $total = [math]::Round([int]$Matches[2] / 1024, 1)
        $remote = Get-ConfigValue "TEXT_ENCODER_URL"
        if ($EncoderUrl) { $remote = $EncoderUrl }
        $need = 10.0; $what = "ARDY (about 1 GB) and the text encoder (about 8.5 GB) on this card"
        if ($remote) { $need = 1.5; $what = "ARDY (about 1 GB); the text encoder runs on another PC" }
        if ($free -ge $need) { return (Result $true "$free of $total GB free; needed with what is running now: about $need GB for $what") }
        return (Result $false "$free of $total GB free, but about $need GB is needed for $what. Close VaM or other programs that use the card for this check; for daily use on a 16 GB card set Voxta's WhisperLive to the processor and run one text encoder only (never Start_Encoder.bat on the same PC); on a smaller card run the text encoder on a second PC (docs\INSTALL.md)")
    } {
    } $false $true
    if (-not $EncoderUrl) { $EncoderUrl = Get-ConfigValue "TEXT_ENCODER_URL" }      # the self-test then asks the encoder the stream will use
}

# ---- 16: the self-test
Add-Step "16" "Self-test (card, text encoder, 20 chunks from ARDY, converter)" {
    if ($SkipSelfTest) { return (Result $true "skipped (-SkipSelfTest)") }
    if ($CheckOnly -and -not $FullCheck) { return (Result $true "not run in a check-only pass (it loads the models onto the graphics card)") }
    if ($script:SelfTestRan) { return (Result ($script:SelfTestExit -eq 0) $script:SelfTestLine) }
    return (Result $false "not run in this pass")
} {
    $script:SelfTestRan = $true
    $test = Join-Path $SourceDir "tools\install_selftest.py"
    $a = @($test, "--ardy-dir", $ArdyDir, "--converter", (Join-Path $BvhDir "ardy2bvh.py"), "--work", $WorkDir, "--model", $ARDY_MODEL)
    if ($EncoderUrl) { $a += @("--encoder-url", $EncoderUrl) }
    $env:ARDY_TEXT_ENCODER_INT8 = $ENCODER_REPO
    $lines = New-Object System.Collections.ArrayList
    & $script:EnvPy @a 2>$null | ForEach-Object { $l = "$_"; [void]$lines.Add($l); if ($l -match "^(OK|FAIL|SKIP|SELFTEST)\b") { Say "    $l" } }
    $script:SelfTestExit = $LASTEXITCODE
    $script:SelfTestLine = (@($lines) | Where-Object { $_ -match "^SELFTEST" } | Select-Object -Last 1)
    if (-not $script:SelfTestLine) { $script:SelfTestLine = "the self-test ended without a result line (exit code $($script:SelfTestExit))" }
} $false $true

# --------------------------------------------------------------------------------------------------------------- run
$mode = "install"
if ($CheckOnly) { $mode = "check only (nothing is installed or changed)" }
if ($FullCheck) { $mode = "check of a finished install (nothing is installed or changed; the self-test runs, so close VaM if the card is small)" }
Write-Log ""
Say "=============================================================="
Say "  VaMRT install - $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - $mode"
Say "  install folder: $InstallRoot"
Say "=============================================================="

$rows = New-Object System.Collections.ArrayList
$stopped = $false
$all = [System.Diagnostics.Stopwatch]::StartNew()
$waitAll = 0.0
foreach ($s in $script:Steps) {
    if ($stopped) { [void]$rows.Add(@{ Id = $s.Id; Name = $s.Name; Status = "not reached"; Sec = 0; Download = $s.Download }); continue }
    Say ""
    Say "[$($s.Id)] $($s.Name)"
    $script:Waited = 0.0
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $c = @(& $s.Check) | Where-Object { $_ -is [hashtable] } | Select-Object -Last 1
    $status = ""
    if ($c.Ok -and $s.ReportOnly) { $status = "ok" }
    elseif ($c.Ok) { $status = "already there" }
    elseif ($CheckOnly -and -not ($FullCheck -and $s.Id -eq "16")) { $status = "MISSING" }
    elseif ($s.Gate) { $status = "FAILED" }
    elseif ($s.ReportOnly -and $s.Id -ne "16") { $status = "MISSING" }
    else {
        $w = Start-Watcher $s.Id
        try { & $s.Do | Out-Host } finally { Stop-Watcher $w }
        $c = @(& $s.Check) | Where-Object { $_ -is [hashtable] } | Select-Object -Last 1
        if ($c.Ok) { $status = "done" } else { $status = "FAILED" }
    }
    $sw.Stop()
    # the time a question waited for its answer is not install time (3 Dec)
    $sec = [math]::Round([math]::Max([double]0, [double]($sw.Elapsed.TotalSeconds - $script:Waited)), 1)
    $waitAll += $script:Waited
    Say "    -> ${status}: $($c.Note)   ($sec s)"
    if ($status -eq "FAILED" -and -not $CheckOnly) {
        Say "    THIS STEP HAS STOPPED. What was found is in the line above."
        if ($script:FailHelp[$s.Id]) { Say "    What to do: $($script:FailHelp[$s.Id])" }
        if (-not $s.ReportOnly) { Say "    Nothing done so far is lost: running Install_VaMRT.bat again continues from this step." }
    }
    [void]$rows.Add(@{ Id = $s.Id; Name = $s.Name; Status = $status; Sec = $sec; Download = $s.Download })
    # A step that failed stops the run: the steps after it build on it. The report-only steps (key, VaM, self-test) never stop it,
    # and in a check-only pass everything is looked at.
    if ($status -eq "FAILED" -and -not $s.ReportOnly) { $stopped = $true }
}
$all.Stop()

Say ""
Say "=============================================================="
Say "  Summary"
Say "=============================================================="
$work = 0.0; $dl = 0.0
foreach ($r in $rows) {
    $mark = " "
    if ($r.Download -and ($r.Status -eq "done" -or $r.Status -eq "FAILED")) { $mark = "*"; $dl += $r.Sec } else { $work += $r.Sec }
    Say ("  {0,2}{1} {2,-13} {3,8:N1} s   {4}" -f $r.Id, $mark, $r.Status, $r.Sec, $r.Name)
}
$allSec = [math]::Max([double]0, [double]($all.Elapsed.TotalSeconds - $waitAll))
Say ("  total {0:N0} s ({1:N1} min); steps marked * are mostly download: {2:N0} s; everything else: {3:N0} s ({4:N1} min)" -f `
    $allSec, ($allSec / 60), $dl, $work, ($work / 60))
if ($waitAll -ge 1) { Say ("  not counted in these times: {0:N0} s waiting for your answers" -f $waitAll) }
$failed = @($rows | Where-Object { $_.Status -eq "FAILED" -or $_.Status -eq "MISSING" -or $_.Status -eq "not reached" })
# 30 Nov (the owner): the install counts as done only when the self-test of THIS run generated motion and the converter wrote a
# file. A skipped self-test, or one that could not run its two main parts, gives no "in place" verdict.
$proven = ($script:SelfTestRan -and $script:SelfTestExit -eq 0)
if ($FullCheck) {
    if ($failed.Count -eq 0 -and $proven) { Say "  ALL IN PLACE AND WORKING: every check passed and the self-test generated motion." }
    else {
        Say "  $($failed.Count) thing(s) need attention. Each is marked MISSING or FAILED above, with what to do about it:"
        foreach ($f in $failed) { Say "    - [$($f.Id)] $($f.Name)" }
        if (-not $proven -and -not ($failed | Where-Object { $_.Id -eq "16" })) { Say "    - the self-test did not pass (its FAIL lines are under step 16)" }
        if ($failed | Where-Object { $_.Id -match "^\d+$" -and [int]$_.Id -le 13 }) { Say "  For steps 1 to 13 the fix is the installer itself: run Install_VaMRT.bat, it installs what is missing and leaves the rest alone." }
    }
} elseif ($failed.Count -eq 0 -and $proven) {
    Say "  INSTALLED AND PROVEN: the self-test generated motion and the converter wrote a BVH file."
    Say "  Next: Voxta and VaM, step by step in docs\INSTALL.md, section 3 (Voxta and VaM setup instructions)."
    Say "  Good to know before you start there:"
    Say "   - Voxta: 1.13.2 or later, the portable version is recommended."
    Say "   - On one PC run only Start_VaMRT.bat. Never Start_Encoder.bat as well: that puts a second text encoder on the card."
    Say "   - In VaM the Voxta plugin's address is 127.0.0.1:5384 (the word localhost is rejected); its API key is made in Voxta under API Keys."
} elseif ($failed.Count -eq 0 -and -not $CheckOnly) {
    Say "  Every step is in place, but the install is NOT PROVEN: the self-test did not run in this pass (or was skipped)."
    Say "  Run Install_VaMRT.bat again without -SkipSelfTest, with VaM closed, before relying on it."
} elseif ($CheckOnly) {
    Say "  $($failed.Count) step(s) not in place (check only: nothing was installed). Run Install_VaMRT.bat without -CheckOnly to install."
} elseif ($proven -and -not ($failed | Where-Object { $_.Id -ne "14" -and $_.Id -ne "15" })) {
    # 3 Dec (the owner): with only the key missing, "1 step(s) not finished" read like a failed install. And after the laptop
    # dry run: a VaM folder in config.bat that holds no VaM.exe is named here too, with the exact way to set it.
    Say "  INSTALLED AND PROVEN: the self-test generated motion and the converter wrote a BVH file."
    if ($failed.Count -eq 1) { Say "  One thing is left, and it is yours to do:" } else { Say "  Two things are left, and they are yours to do:" }
    $n = 0
    if ($failed | Where-Object { $_.Id -eq "14" }) {
        $n++
        Say "   $n. The OpenRouter key: double-click Set_OpenRouter_Key.bat (next to Install_VaMRT.bat) and paste your key."
        Say "      (By hand: the three steps under [14] above.)"
    }
    if ($failed | Where-Object { $_.Id -eq "15" }) {
        $n++
        $cfgVam = Get-ConfigValue "VAM_DIR"
        Say "   $n. Your VaM folder: config.bat says $cfgVam and there is no VaM.exe there. Until this is right she will not move."
        Say "      Open config.bat (next to Install_VaMRT.bat) in Notepad: right-click it and choose Edit (on Windows 11 that can be"
        Say "      under 'Show more options'). Find the line  set ""VAM_DIR=$cfgVam""  and put your VaM folder, the one that holds"
        Say "      VaM.exe, in place of $cfgVam. Save. If VaM is not installed yet, do this once it is."
    }
    Say "  Nothing needs installing again. Check_VaMRT.bat says at any time whether this is done."
    Say "  After that: Voxta and VaM, step by step in docs\INSTALL.md, section 3 (Voxta and VaM setup instructions)."
    Say "  Good to know before you start there:"
    Say "   - Voxta: 1.13.2 or later, the portable version is recommended."
    Say "   - On one PC run only Start_VaMRT.bat. Never Start_Encoder.bat as well: that puts a second text encoder on the card."
    Say "   - In VaM the Voxta plugin's address is 127.0.0.1:5384 (the word localhost is rejected); its API key is made in Voxta under API Keys."
} else {
    Say "  $($failed.Count) step(s) not finished. Fix what is named above and run Install_VaMRT.bat again: it continues from there."
}
Say "  The log: $LogFile"

# ---- Voxta, at the very end (3 Dec, the owner): detected, never changed. The user is asked; on yes two windows open.
if (-not $CheckOnly -and $proven) {
    $repoRoot = Split-Path -Parent $SourceDir
    $settings = Join-Path $repoRoot "voxta\settings"
    $guide = Join-Path $repoRoot "docs\INSTALL.md"
    Say ""
    if ($script:VoxtaSeen) {
        Say "  Voxta is on this PC. Its settings for VaMRT are imported by hand, in Voxta itself (four files, each through its own module's gear icon): this script changes nothing in Voxta."
        $a = ""
        try { $a = Read-Host "  Set up Voxta now? Type y to open the settings folder and the guide (anything else: not now)" } catch { }
        if ($a -and $a.Trim().ToLower().StartsWith("y")) {
            if (Test-Path $settings) { Start-Process explorer.exe $settings } else { Say "  The settings folder was not found: $settings" }
            if (Test-Path $guide) { Start-Process notepad.exe $guide } else { Say "  The guide was not found: $guide" }
            Say "  Opened: the folder with the settings files, and the guide. In the guide, go to the heading '3. Voxta and VaM setup instructions'."
        } else {
            Say "  Not now. When you are ready: the files are in $settings and the steps are in $guide, heading '3. Voxta and VaM setup instructions'."
        }
    } else {
        Say "  Voxta was not found in the usual places, and it is not running. (A portable Voxta in a folder of its own is only seen while it runs.)"
        Say "  VaMRT needs Voxta for her voice and her mind: 1.13.2 or later from https://voxta.ai , the portable version is recommended."
        Say "  Then follow $guide, heading '3. Voxta and VaM setup instructions' (the settings to import are in $settings)."
    }
}
if ($failed.Count -eq 0 -and ($proven -or $CheckOnly)) { exit 0 } elseif ($failed.Count -eq 0) { exit 2 } else { exit 1 }
