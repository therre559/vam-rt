"""mkprobes.py - builds the throwaway bisect probes for the VaM compiler crash of 23 Nov (Face 0.11.0 / 0.11.1).

Each probe is a minimal MVRScript plus a subset of the new type declarations cut from the committed VaMRT_Face.cs, with every
type renamed P<nn>_... and its own namespace and class name, so no two probes can collide. Run from the repo root:
    python vam/test/probes/mkprobes.py
Evidence: logs/vam_output_log_20261123_200706.txt and _202109.txt (TypeBuilder:CreateType -> mono_class_from_typeref).
"""
import io
import re
import subprocess

FACE = 'vam/Gingersnap559.VaMRT.1/Custom/Scripts/VaMRT/VaMRT_Face.cs'
src = subprocess.check_output(['git', 'show', 'HEAD:' + FACE]).decode('utf-8').replace('\r\n', '\n')
lines = src.split('\n')
BS = chr(92)


def strip_code(line):
    """Drop string literals, char literals and // comments, so braces inside them are not counted."""
    out = []
    i = 0
    n = len(line)
    while i < n:
        c = line[i]
        if c == '/' and i + 1 < n and line[i + 1] == '/':
            break
        if c == '"' or c == "'":
            q = c
            i += 1
            while i < n and line[i] != q:
                if line[i] == BS:
                    i += 1
                i += 1
            i += 1
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def block(pat):
    i = next(k for k, l in enumerate(lines) if re.match(r'\s*public .*' + pat, l))
    j = i
    while j > 0 and lines[j - 1].strip().startswith('//'):
        j -= 1
    depth = 0
    k = i
    seen = False
    while True:
        s = strip_code(lines[k])
        depth += s.count('{') - s.count('}')
        if '{' in s:
            seen = True
        if seen and depth == 0:
            break
        if not seen and s.rstrip().endswith(';'):
            break
        k += 1
    return '\n'.join(lines[j:k + 1])


DELS = ['MindExistsFn', 'MindReadFn', 'MindWriteFn', 'MindParseFn', 'MindFormatFn', 'MindNowFn']
T = {
    'enum': block(r'enum StoreState\b'),
    'vals': block(r'sealed class MindVals\b'),
    'event': block(r'sealed class MindEvent\b'),
    'doc': block(r'sealed class MindDoc\b'),
    'dels': '\n'.join(next(l for l in lines if re.search(r'public delegate .* %s\(' % d, l)) for d in DELS),
    'io': block(r'sealed class MindIO\b'),
    'names': block(r'static class MindNames\b'),
    'store': block(r'sealed class MindStore\b'),
    'json': block(r'static class MindJson\b'),
}
NAMES = ['StoreState', 'MindVals', 'MindEvent', 'MindDoc'] + DELS + ['MindIO', 'MindNames', 'MindStore', 'MindJson']

HEAD = '''// VaMRT bisect probe %(n)s - THROWAWAY. Finds which declaration in VaMRT_Face 0.11.x crashes VaM's built-in compiler
// (23 Nov, 20:02, 20:05 and 20:19: TypeBuilder:CreateType -> mono_class_from_typeref).
// Holds: %(what)s
// Add it to a Person in the default scene. If it loads, the message log says "VaMRT probe %(n)s loaded". Delete after the bisect.
using System;
using System.Collections.Generic;
using System.Text;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

namespace VaMRT_probe%(n)s
{
    public class VaMRT_Probe%(n)s : MVRScript
    {
%(members)s
        public override void Init()
        {
            try
            {
%(body)s
                SuperController.LogMessage("VaMRT probe %(n)s loaded");
            }
            catch (Exception e) { SuperController.LogError("VaMRT probe %(n)s: " + e); }
        }
    }
%(types)s
}
'''


def rename(text, n):
    for nm in NAMES:
        text = re.sub(r'\b%s\b' % nm, 'P%s_%s' % (n, nm), text)
    return text


def make(n, what, keys, members='', body='', extra=''):
    types = '\n\n'.join(T[k] for k in keys)
    types = rename(types, n)
    if extra:
        types = (types + '\n\n' + extra) if types.strip() else extra
    txt = HEAD % dict(n=n, what=what, members=rename(members, n), body=rename(body, n),
                      types=('\n' + types) if types.strip() else '')
    p = 'vam/test/probes/VaMRT_Probe%s.cs' % n
    io.open(p, 'w', encoding='utf-8', newline='\n').write(txt)
    print('%s  %d lines' % (p, len(txt.split('\n'))))


ALL = ['enum', 'vals', 'event', 'doc', 'dels', 'io', 'names', 'store', 'json']
make('01', 'all nine new type groups; the plugin class does not mention them', ALL)
make('02', 'the enum StoreState only', ['enum'])
make('03', 'the three data classes MindVals, MindEvent, MindDoc', ['vals', 'event', 'doc'])
make('04', 'data classes + the six delegate types + MindIO', ['vals', 'event', 'doc', 'dels', 'io'])
make('05', 'data classes + static class MindNames', ['vals', 'event', 'doc', 'names'])
make('06', 'everything MindStore needs: enum, data classes, delegates, MindIO, MindNames, MindStore (no MindJson)',
     ['enum', 'vals', 'event', 'doc', 'dels', 'io', 'names', 'store'])
make('07', 'data classes + static class MindJson (the SimpleJSON codec)', ['vals', 'event', 'doc', 'json'])
make('08', 'SYNTHETIC lead, not code from Face: generic types instantiated over an enum and a struct declared in this file '
           '(field, static initialiser, method signature, base type, nullable)', [],
     members='        Dictionary<P08_State, float> _byState = new Dictionary<P08_State, float>();\n'
             '        List<P08_Pair> _pairs = new List<P08_Pair>();\n'
             '        static readonly Dictionary<P08_State, string> LABELS = new Dictionary<P08_State, string> { { P08_State.A, "a" }, { P08_State.B, "b" } };\n'
             '        List<P08_Pair> Echo(Dictionary<P08_State, P08_Pair> d) { return new List<P08_Pair>(d.Values); }\n',
     body='                _byState[P08_State.A] = 1f; _pairs.Add(new P08_Pair()); P08_Bag b = new P08_Bag(); b.Add(P08_State.B);\n'
          '                if (LABELS.Count != 2 || Echo(new Dictionary<P08_State, P08_Pair>()).Count != 0) SuperController.LogError("VaMRT probe 08: wrong counts");\n',
     extra='    public enum P08_State { A, B }\n\n'
           '    public struct P08_Pair { public P08_State S; public float V; }\n\n'
           '    public sealed class P08_Bag : List<P08_State> { public P08_State? Last; public KeyValuePair<P08_State, P08_Pair> Kv; }')
make('09', 'all new types AND the plugin class uses them the way Face does (store field, MindIO bound with lambdas, '
           'a lambda capturing a loop variable)', ALL,
     members='        MindStore _store;\n'
             '        MindIO _io;\n'
             '        StoreState _last = StoreState.NotRequested;\n'
             '        List<JSONStorableFloat> _sl = new List<JSONStorableFloat>();\n'
             '        void OnSlider(int k) { _last = (_store != null) ? _store.State : StoreState.NotRequested; }\n',
     body='                _io = new MindIO();\n'
          '                _io.Exists = (string p) => MVR.FileManagementSecure.FileManagerSecure.FileExists(p);\n'
          '                _io.Read = (string p) => MVR.FileManagementSecure.FileManagerSecure.ReadAllText(p);\n'
          '                _io.Write = (string p, string t) => { };\n'
          '                _io.Now = () => DateTime.Now;\n'
          '                _store = new MindStore(_io);\n'
          '                for (int i = 0; i < 2; i++) { int k = i; JSONStorableFloat f = new JSONStorableFloat("probe" + k, 0.5f, (float x) => { OnSlider(k); }, 0f, 1f, true, true); _sl.Add(f); }\n')
