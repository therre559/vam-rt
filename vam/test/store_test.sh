#!/usr/bin/env bash
# store_test.sh   - compile and run the headless test of the relationship store (plan 01-13).
#
# What it proves: the MindStore region of VaMRT_Face.cs (the lines between the BEGIN MindStore and END MindStore markers, which hold
# no Unity or VaM types) compiles as C# 6 with mcs and passes vam/test/StoreTest.cs when run under Mono. The test runs the exact text
# that ships in the plugin, not a copy. That is "compile-checked and unit-tested outside Unity"; it is NOT "run in VaM".
#
# How: cut the lines strictly between the two markers into a temp dir, put 'using System;' and 'using System.Collections.Generic;'
# in front (the plugin file has them at its top), compile with StoreTest.cs, run. Exit status is the test's (1 when a check failed).
# Needs no VaM folder. Where mcs and mono come from: same as mcs_check.sh (the Mono installer does not put them on Git Bash's PATH).
# Prints 'MindStore region not found' and exits 1 when a marker is missing; exit 2 means mcs or mono could not be found.
# Written 23 Nov (plan 01-13).

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../.." && pwd)"
FACE="$REPO/vam/Gingersnap559.VaMRT.1/Custom/Scripts/VaMRT/VaMRT_Face.cs"
TEST="$HERE/StoreTest.cs"

if [ ! -f "$FACE" ]; then
  echo "store_test: file not found: $FACE" >&2
  exit 2
fi

NB=$(grep -c -- '---- BEGIN MindStore' "$FACE")
NE=$(grep -c -- '---- END MindStore ----' "$FACE")
if [ "$NB" -ne 1 ] || [ "$NE" -ne 1 ]; then
  echo "MindStore region not found"
  exit 1
fi

# ---- mcs and mono (mcs.bat -> mono.exe mcs.exe, run directly: a .bat in "C:\Program Files" fails from Git Bash)
win() { if command -v cygpath >/dev/null 2>&1; then cygpath -m "$1"; else printf '%s' "$1"; fi; }

MCS=""
for cand in mcs mcs.bat "/c/Program Files/Mono/bin/mcs.bat"; do
  if command -v "$cand" >/dev/null 2>&1 || [ -f "$cand" ]; then MCS="$cand"; break; fi
done
MONO=""
for cand in mono "/c/Program Files/Mono/bin/mono.exe"; do
  if command -v "$cand" >/dev/null 2>&1 || [ -f "$cand" ]; then MONO="$cand"; break; fi
done
if [ -z "$MCS" ] || [ -z "$MONO" ]; then
  echo "store_test: mcs or mono not found (plan 01-03): install Mono 6.12 (choco install mono --version 6.12.0.206)" >&2
  exit 2
fi

MCSCMD=("$MCS")
case "$MCS" in
  *.bat|*.BAT)
    MCSDIR="$(dirname "$(command -v "$MCS" 2>/dev/null || echo "$MCS")")"
    if [ -f "$MCSDIR/mono.exe" ] && [ -f "$MCSDIR/../lib/mono/4.5/mcs.exe" ]; then
      MCSCMD=("$MCSDIR/mono.exe" "$(win "$MCSDIR/../lib/mono/4.5/mcs.exe")")
    fi
    ;;
esac

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# ---- the region: strictly between the markers, CRs removed, usings in front
{
  echo "using System;"
  echo "using System.Collections.Generic;"
  tr -d '\r' <"$FACE" | awk '/---- END MindStore ----/{f=0} f{print} /---- BEGIN MindStore/{f=1}'
} >"$TMP/MindStore.cs"

if [ "$(wc -l <"$TMP/MindStore.cs")" -le 3 ]; then
  echo "MindStore region not found"
  exit 1
fi

OUT="$TMP/out.txt"
"${MCSCMD[@]}" -langversion:6 -target:exe -nologo "-out:$(win "$TMP")/store_test.exe" "$(win "$TMP/MindStore.cs")" "$(win "$TEST")" >"$OUT" 2>&1
RC=$?
tr -d '\r' <"$OUT" | head -n 40
if [ "$RC" -ne 0 ]; then
  echo "store_test: compile failed (mcs exit $RC)"
  exit 1
fi

"$MONO" "$(win "$TMP")/store_test.exe"
exit $?
