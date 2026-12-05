#!/usr/bin/env bash
# mcs_check.sh FILE.cs   - compile-check a VaM plugin with Mono's mcs as C# 6 against VaM's own DLLs.
#
# What it proves: mcs -langversion:6 accepts the file when EVERY reference comes from VaM_Data/Managed: VaM's own mscorlib,
# System and System.Core (-nostdlib -noconfig, so Mono's newer class library is not used), UnityEngine*.dll and
# Assembly-CSharp.dll. That is "compile-checked". It is NOT "VaM-checked": only reloading the
# plugin in VaM is (VaM's loader has its own restrictions, e.g. no reflection; csharp6_lint.sh covers those by rule).
#
# Where the VaM folder comes from (it is a private path, so it is never written in a tracked file):
#   1. the environment variable VAMRT_VAM_DIR (the folder that holds Custom\Scripts and VaM_Data), else
#   2. the first line of local/vam_dir.txt in the repo (local/ is gitignored).
# Where mcs comes from: `mcs`, `mcs.bat`, then /c/Program Files/Mono/bin/mcs.bat (the Mono installer does not put it on Git Bash's PATH).
#
# Output: the first 20 'error CS' lines, then 'mcs errors: N'. Exit 1 when N is above the integer in vam/test/mcs_baseline.txt
# (the error count of VaMRT_Face.cs before this phase touched it), exit 0 otherwise. With no baseline file it prints
# 'no baseline yet' and exits 0 - that is only for recording the first baseline. Exit 2 means the check could not run.
# Written 22 Nov (plan 01-03).

if [ $# -ne 1 ]; then
  echo "usage: bash vam/test/mcs_check.sh FILE.cs" >&2
  exit 2
fi
FILE="$1"
if [ ! -f "$FILE" ]; then
  echo "mcs_check: file not found: $FILE" >&2
  exit 2
fi

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"

# ---- the VaM folder
VAM="${VAMRT_VAM_DIR:-}"
if [ -z "$VAM" ] && [ -f "$REPO/local/vam_dir.txt" ]; then
  VAM="$(head -n 1 "$REPO/local/vam_dir.txt" | tr -d '\r')"
fi
if [ -z "$VAM" ]; then
  echo "mcs_check: the VaM folder is not set. Set the environment variable VAMRT_VAM_DIR, or put the folder in the first line of" >&2
  echo "           $REPO/local/vam_dir.txt (gitignored). It is the folder that holds Custom\\Scripts and VaM_Data." >&2
  exit 2
fi
VAM="${VAM//\\//}"                       # a Windows path may be written with backslashes
VAM="${VAM%/}"
MANAGED="$VAM/VaM_Data/Managed"
if [ ! -f "$MANAGED/Assembly-CSharp.dll" ]; then
  echo "mcs_check: $MANAGED/Assembly-CSharp.dll not found - VAMRT_VAM_DIR / local/vam_dir.txt must name the folder that holds VaM_Data" >&2
  exit 2
fi

# ---- mcs
MCS=""
for cand in mcs mcs.bat "/c/Program Files/Mono/bin/mcs.bat"; do
  if command -v "$cand" >/dev/null 2>&1 || [ -f "$cand" ]; then MCS="$cand"; break; fi   # -f: a .bat has no exec bit in Git Bash
done
if [ -z "$MCS" ]; then
  echo "mcs not found (plan 01-03): install Mono 6.12 (choco install mono --version 6.12.0.206) and run again" >&2
  exit 2
fi

# mcs.bat -> mono.exe is a native Windows program: give it Windows-style (C:/...) paths, not /c/... or /tmp/... ones.
win() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s' "$1"; fi; }

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# -lib + bare names keeps the command line short (63 DLLs with a long folder name would not fit otherwise).
# 23 Nov: -nostdlib -noconfig plus VaM's OWN mscorlib / System / System.Core by full path. Without them mcs compiled against
# Mono 6.12's 4.5 class library, so a type VaM's .NET 3.5 library lacks passed here and then took VaM down inside its compiler
# (Face 0.11.0, crashes at 20:02 and 20:05, logs/vam_output_log_20261123_200706.txt: TypeBuilder:CreateType ->
# mono_class_from_typeref). Full paths so the three can never resolve to Mono's copies.
for core in mscorlib.dll System.dll System.Core.dll; do
  if [ ! -f "$MANAGED/$core" ]; then
    echo "mcs_check: $MANAGED/$core not found - cannot compile against VaM's own class library" >&2
    exit 2
  fi
done
REFS=("-nostdlib" "-noconfig" "-r:$(win "$MANAGED/mscorlib.dll")" "-r:$(win "$MANAGED/System.dll")" "-r:$(win "$MANAGED/System.Core.dll")" "-r:Assembly-CSharp.dll")
for dll in "$MANAGED"/UnityEngine*.dll; do
  [ -f "$dll" ] && REFS+=("-r:$(basename "$dll")")
done

# mcs.bat is `"%~dp0\mono.exe" "%~dp0\..\lib\mono\4.5\mcs.exe" %*`. Started from Git Bash, a .bat in "C:\Program Files" fails ('C:\Program'
# is not recognized: cmd splits at the space), so run the two files the .bat runs, directly.
MCSCMD=("$MCS")
case "$MCS" in
  *.bat|*.BAT)
    MCSDIR="$(dirname "$(command -v "$MCS" 2>/dev/null || echo "$MCS")")"
    if [ -f "$MCSDIR/mono.exe" ] && [ -f "$MCSDIR/../lib/mono/4.5/mcs.exe" ]; then
      MCSCMD=("$MCSDIR/mono.exe" "$(win "$MCSDIR/../lib/mono/4.5/mcs.exe")")
    fi
    ;;
esac

OUT="$TMP/out.txt"
"${MCSCMD[@]}" -langversion:6 -target:library -nologo "-out:$(win "$TMP")/VaMRT_check.dll" "-lib:$(win "$MANAGED")" "${REFS[@]}" "$(win "$FILE")" >"$OUT" 2>&1
tr -d '\r' <"$OUT" >"$OUT.lf"

N=$(grep -c 'error CS' "$OUT.lf")
grep 'error CS' "$OUT.lf" | head -n 20
if [ "$N" -eq 0 ] && grep -qiE 'unhandled exception|cannot find|not recognized|No such file' "$OUT.lf"; then
  echo "mcs_check: mcs did not run properly (no 'error CS' lines but it printed):" >&2
  head -n 10 "$OUT.lf" >&2
  exit 2
fi
echo "mcs errors: $N"

BASE="$HERE/mcs_baseline.txt"
if [ ! -f "$BASE" ]; then
  echo "no baseline yet"
  exit 0
fi
B="$(head -n 1 "$BASE" | tr -d '\r[:space:]')"
case "$B" in
  ''|*[!0-9]*) echo "mcs_check: $BASE must hold one integer, found '$B'" >&2; exit 2 ;;
esac
if [ "$N" -gt "$B" ]; then
  echo "mcs_check: FAIL - $N errors is above the baseline of $B (vam/test/mcs_baseline.txt)"
  exit 1
fi
echo "mcs_check: ok - $N errors, baseline $B"
exit 0
