#!/usr/bin/env bash
# csharp6_lint.sh FILE...   - C# 6 / VaM Mono rule check. Plain grep and sed; it needs no compiler and no VaM folder.
#
# Why these rules (CLAUDE.md "C# is VaM's Mono (C# 6): no ?. on Unity objects, no out var, no tuples, no reflection"):
#   nullcond    `a?.b` and `a?[i]` are legal C# 6, but they bypass Unity's overloaded == null (a destroyed GameObject or a
#               Transform that VaM already tore down still looks non-null to `?.`). Banned everywhere here, not only on Unity
#               objects, because a grep cannot tell which identifiers are Unity objects.
#   out-var     `out var x`, `out _` and `out Type x` declared inside a call are C# 7; VaM's Mono 5 compiler rejects them
#               (declare the variable on the line above). Method declarations with `out` parameters are fine and are not flagged.
#   is-pattern  `x is Type name` pattern variables are C# 7.
#   tuple       ValueTuple, `var (a, b)` deconstruction and `(a, b) = ...` are C# 7.
#   throw-expr  `?? throw ...` and `=> throw ...` are C# 7.
#   default     the bare `default` literal (`= default;`) is C# 7.1; write `default(T)`.
#   enum        an `enum` declaration. PROVEN on 23 Nov: probe 02 (vam/test/probes/VaMRT_Probe02.cs), a minimal MVRScript plus
#               `public enum P02_StoreState { NotRequested, Absent, Loaded, Unreadable }` and nothing else, crashed VaM inside
#               its own compiler when added to a Person (TypeBuilder:CreateType -> mono_class_from_typeref), while probe 03
#               (three plain classes) loaded; logs/vam_output_log_20261123_202846.txt. The form that crashed: top level in the
#               namespace (not nested), default underlying type int, no explicit values, declared after the plugin class.
#               Face 0.11.0 and 0.11.1 crashed the same way. mcs accepts it even against VaM's own class library, so only
#               this rule catches it. Not tested: nested enums, explicit values, another underlying type - all are flagged
#               until one is shown to load. Use int constants in a static class.
#   reflection  System.Reflection, GetMethod/GetField/GetProperty, Activator, InvokeMember: VaM's plugin sandbox refuses them.
#
# Matching is done on a copy of each line with character literals, string literals and // comments blanked out, so a regex written
# inside a string (VaMRT_Face.cs `new Regex(@"...(-?[0-9.]+|...)")`) or a remark in a comment never trips a rule. Block-comment
# lines that start with `/*` or `*` are skipped. Multi-line block comments whose inner lines start with something else are not.
#
# Output: 'C#6 lint: FILE:LINE: RULE: text' for each hit; 'C#6 lint: clean' and exit 0 when nothing matched, else exit 1.
# Written 22 Nov (plan 01-03).

if [ $# -lt 1 ]; then
  echo "usage: bash vam/test/csharp6_lint.sh FILE.cs [FILE.cs ...]" >&2
  exit 2
fi

# Blank out what must not be matched. Order matters: char literals first (so '"' does not open a string), then verbatim strings,
# then ordinary strings, then trailing // comments, then whole-line block-comment starts.
strip() {
  sed -E \
    -e "s/'(\\\\.|[^'\\\\])'/'x'/g" \
    -e 's/@"[^"]*"/""/g' \
    -e 's/"([^"\\]|\\.)*"/""/g' \
    -e 's#//.*$##' \
    -e 's#^[[:space:]]*(/\*|\*).*$##' \
    "$1"
}

# Declaration of a method with out parameters, e.g. `static bool TryFoo(string s, out float f)`: legal, not an out-var.
DECL='[[:space:]]*((public|private|protected|internal|static|override|virtual|abstract|new|extern|sealed)[[:space:]]+)*[A-Za-z_][A-Za-z0-9_.]*(<[A-Za-z0-9_.,< >]*>)?(\[\])?[[:space:]]+[A-Za-z_][A-Za-z0-9_]*[[:space:]]*\('

HITS=0
report() {  # report FILE RULE NUMBERED_MATCH_LINES (as printed by grep -n on the stripped copy)
  local file="$1" rule="$2" line n
  while IFS= read -r line; do
    [ -z "$line" ] && continue
    n="${line%%:*}"
    echo "C#6 lint: $file:$n: $rule: $(sed -n "${n}p" "$file" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//; s/\r$//')"
    HITS=$((HITS + 1))
  done <<<"$3"
}

for f in "$@"; do
  if [ ! -f "$f" ]; then
    echo "C#6 lint: $f: file not found" >&2
    exit 2
  fi
  S="$(strip "$f" | sed -E 's/\r$//')"
  g() { printf '%s\n' "$S" | grep -nE "$1"; }

  report "$f" "nullcond (a?.b / a?[i] bypasses Unity's null check)" "$(g '[]A-Za-z0-9_)]\?[.[]')"
  report "$f" "out-var (C# 7: declare the variable on its own line)" "$(g '\bout[[:space:]]+(var|_)\b')"
  report "$f" "out-var (C# 7: typed out declaration inside a call)" \
    "$(g '\bout[[:space:]]+[A-Za-z_][A-Za-z0-9_.]*(<[A-Za-z0-9_.,< >]*>)?(\[\])?[[:space:]]+[a-z_][A-Za-z0-9_]*[[:space:]]*[,)]' | grep -vE "^[0-9]+:${DECL}.*\bout\b" | grep -vE '\bout[[:space:]]+(var|_)\b')"
  report "$f" "is-pattern (C# 7 pattern variable)" \
    "$(g '\bis[[:space:]]+[A-Za-z_][A-Za-z0-9_.<>]*(\[\])?[[:space:]]+[A-Za-z_][A-Za-z0-9_]*[[:space:]]*([)&|?;:,]|$)')"
  report "$f" "tuple (C# 7 ValueTuple / deconstruction)" "$(g '\bValueTuple\b|\bvar[[:space:]]*\(|^[[:space:]]*\([A-Za-z_][A-Za-z0-9_]*(,[[:space:]]*[A-Za-z_][A-Za-z0-9_]*)+\)[[:space:]]*=[^=>]')"
  report "$f" "throw-expr (C# 7 throw expression)" "$(g '(\?\?|=>)[[:space:]]*throw\b')"
  report "$f" "default (C# 7.1 default literal; write default(T))" "$(g '\bdefault[[:space:]]*[;,)]')"
  report "$f" "enum (crashes VaM's compiler, probe 02 on 23 Nov: use int constants in a static class)" "$(g '(^|[[:space:]])enum[[:space:]]+[A-Za-z_]')"
  report "$f" "reflection (not allowed in VaM plugins)" \
    "$(g 'System\.Reflection|\.GetMethod\(|\.GetField\(|\.GetProperty\(|\bActivator\.|\.InvokeMember\(')"
done

if [ "$HITS" -eq 0 ]; then
  echo "C#6 lint: clean"
  exit 0
fi
echo "C#6 lint: $HITS problem(s)"
exit 1
