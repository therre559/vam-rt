# C# checks for the VaM plugins

Nothing here can run VaM. These checks tell you how far a change to `VaMRT_Face.cs` (or `VaMRT_Senses.cs`, `BVHPlayer_VaMRT.cs`)
got before the owner reloads the plugin. Say which one a result is: **simulated**, **compile-checked** or **run in VaM**.

Run all commands from the repo root in Git Bash.

## 1. Lint: the C# 6 / VaM rules (no compiler, no VaM folder needed)

    bash vam/test/csharp6_lint.sh vam/Gingersnap559.VaMRT.1/Custom/Scripts/VaMRT/VaMRT_Face.cs

Prints `C#6 lint: clean` (exit 0) or one `C#6 lint: FILE:LINE: RULE: text` line per problem (exit 1). Rules: null-conditional
`?.` / `?[` (bypasses Unity's null check), `out var` and typed `out` declarations, `is Type name` pattern variables, ValueTuple and
deconstruction, throw expressions, the bare `default` literal, and reflection. It proves the file avoids those constructs;
it does not prove the file compiles.

## 2. Compile check: mcs -langversion:6 against VaM's own DLLs

    bash vam/test/mcs_check.sh vam/Gingersnap559.VaMRT.1/Custom/Scripts/VaMRT/VaMRT_Face.cs

Compiles the file as C# 6 with references to `UnityEngine*.dll` and `Assembly-CSharp.dll` from `VaM_Data/Managed`, plus System and
System.Core. Prints the first 20 `error CS` lines and `mcs errors: N`, then compares N with `vam/test/mcs_baseline.txt`:
exit 1 when N is above it, 0 otherwise. Exit 2 means the check could not run (no VaM folder, no mcs).

Since 23 Nov the check passes `-nostdlib -noconfig` and takes `mscorlib.dll`, `System.dll` and `System.Core.dll` from
`VaM_Data/Managed` by full path, so a type that only Mono 6.12's newer class library has is an error here too.

**"Compile-checked" means exactly this:** mcs accepted the file against VaM's DLLs. It is not "VaM-checked": only reloading the
plugin in VaM is, because VaM's loader compiles the file itself and adds rules mcs does not know.

**Where the VaM folder comes from** (a private path; never written in a tracked file): the environment variable `VAMRT_VAM_DIR`,
else the first line of `local/vam_dir.txt` (`local/` is gitignored). It is the folder that holds `Custom\Scripts` and `VaM_Data`.
Either slash style works.

    export VAMRT_VAM_DIR="C:/path/to/your/VaM folder"      # or write that path into local/vam_dir.txt

**Where mcs comes from:** Mono 6.12 (`choco install mono --version 6.12.0.206`, in an administrator PowerShell). The installer
does not put it on Git Bash's PATH; the script looks for `mcs`, `mcs.bat`, then `/c/Program Files/Mono/bin/mcs.bat`. Run from
Git Bash, `mcs.bat` itself fails because of the space in `Program Files`, so the script starts `mono.exe` with `mcs.exe` (the two
files the `.bat` runs) directly.

**The baseline rule:** `mcs_baseline.txt` holds the error count of the unchanged `VaMRT_Face.cs` (one integer). The count must not
rise. Record a new, lower number only in an edit that removes errors. The baseline today is 0: with VaM's DLLs the file compiles
cleanly, so any new error is a regression from your edit.

## 3. Store test (added in plan 01-13)

    bash vam/test/store_test.sh

The relationship store lives in `VaMRT_Face.cs` between two marker lines (`// ---- BEGIN MindStore ...` and `// ---- END MindStore ----`)
and uses no Unity or VaM types. The script cuts exactly those lines out, compiles them with `vam/test/StoreTest.cs` as C# 6 and runs
the result under Mono (an in-memory disk and a tiny test codec stand in for VaM's files and the JSON codec). It prints each failing
check and `store test: N passed, M failed`, and exits 1 when M is above 0, when a marker is missing (`MindStore region not found`) or
when the compile fails. It needs no VaM folder. It tests the code that ships, but outside Unity: that is "compile-checked and
unit-tested", not "run in VaM".

## 4. Root follow model (added in plan 03-16, D-37)

    python vam/test/root_follow_model.py
    python vam/test/root_follow_model.py --file vam/Gingersnap559.VaMRT.1/Custom/Scripts/VaMRT/BVHPlayer_VaMRT.cs

A float32 model (every result rounded through a struct round trip) of the arithmetic of `RebaseRoot` in the BVH Player, on one
horizontal axis: when the root control moves to where her hips are, and by how much. With no argument it prints three rules side by
side (the old half second with a 5 cm test; every physics step with no dead-band; every step with 0.1 mm) and exits 0. With `--file`
it takes the rule from the player's text (a `const float rebaseMinMove = ...;` means every step with that dead-band; without it, the
half-second rule), checks that the biggest single root move in two minutes of walking at 0.7 m/s is at most 0.02 m at 45 to 120
physics steps a second and that the worst creep of a motionless pose in two minutes is at most one micrometre, and ends with
`root follow model: ok` (exit 0), `root follow model: FAIL` (exit 1) or exit 2 when the file cannot be read. It needs no VaM folder,
no Mono and starts no other process; it runs in about a second.

**What its result means:** "simulated". It models the rounding and the timing of the rule, not the shipped code and not VaM's physics:
it is neither a compile check nor a run in VaM. What VaM's physics does with a root that moves every step is shown only by walking in
VaM.

## Line endings

`.gitattributes` forces LF for `*.sh`, so the scripts run from a fresh checkout on Windows (`core.autocrlf=true` would otherwise
write CRLF and bash would stop at the first `then\r`).
