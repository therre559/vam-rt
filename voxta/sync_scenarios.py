"""Keep the mood script embedded in the two Voxta scenario files equal to voxta/mood62.js.

The scenario JSON embeds the mood script at SharedScripts[3].Content (Name 'mood'), and the owner's rig differs from mood62.js in exactly
three lines (two plugin ids). Until now that copy was patched by hand (patch62.py); a hand patch drifts. This makes it a derived file:

    python voxta/sync_scenarios.py --check     # default: exit 0 if both scenarios embed exactly derive(mood62.js), else exit 1
    python voxta/sync_scenarios.py --write     # rewrite ONLY SharedScripts[3].Content in each scenario
    python voxta/sync_scenarios.py --dir DIR   # where the scenario files are (default: this folder), e.g. a temp copy for a test

Facts measured at bb662f7: both scenario files round-trip byte for byte through json.dumps(d, indent=2, ensure_ascii=False)
(UTF-8, LF, no trailing newline); the embedded text equals mood62.js except the three lines in RIGS. git here has core.autocrlf=true,
so --write writes in binary mode: a text-mode write would turn the LF into CRLF and make the next --check differ.

30 Nov (release 1.1): the public release tree holds no rig scenario. It holds one release scenario, "scenario mood vNN.json", made by
pc/tools/build_release.py with the demo scene's plugin ids, whose embedded mood script is mood62.js with nothing changed. When no rig
scenario is in the folder, every "scenario mood v<number>.json" there is checked (and written) against mood62.js as it is.
Standard library only.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCE = os.path.join(HERE, 'mood62.js')

# (text in mood62.js, text in the rig, how many times it must occur). The counts are checked: if mood62.js gains or loses an
# occurrence, derive() raises instead of half-patching (a half-patched copy would point Voxta at the wrong plugin).
# Both rigs ('owner rig' and 'owner rig, Eva') carry the same script text; they differ only in Roles, Name and Id.
_OWNER = [
    ('plugin#3_VaMRT.VaMRT_Face', 'plugin#6_VaMRT.VaMRT_Face', 2),   # facePlugin + the comment above it (mood62.js lines 46 and 48)
    ('plugin#1_ElkVR.BVHPlayer', 'plugin#2_ElkVR.BVHPlayer', 1),     # bvhPlugin (mood62.js line 68)
]
RIGS = {
    'scenario mood v62 (owner rig).json': _OWNER,
    'scenario mood v62 (owner rig, Eva).json': _OWNER,
}


RELEASE_NAME = re.compile(r'^scenario mood v\d+\.json$')      # the release scenario: mood62.js embedded unchanged


def targets(folder):
    """{file name: substitutions} for the scenario files to handle in `folder`. With a rig scenario present: the two rig files, as always
    (a missing one is an error when it is opened). With none: the release scenario(s), no substitutions."""
    if any(os.path.isfile(os.path.join(folder, name)) for name in RIGS):
        return dict(RIGS)
    found = sorted(n for n in os.listdir(folder) if RELEASE_NAME.match(n))
    if not found:
        raise ValueError('no scenario file in %s: neither a rig scenario nor a release scenario "scenario mood vNN.json"' % folder)
    return {name: [] for name in found}


def derive(src_text, rig):
    """mood62.js text -> the text that must sit in the rig's embedded script."""
    out = src_text
    for old, new, count in rig:
        found = out.count(old)
        if found != count:
            raise ValueError('expected %d x %r in mood62.js, found %d (mood62.js changed: update RIGS)' % (count, old, found))
        out = out.replace(old, new)
    return out


def read_source():
    # a checkout with autocrlf may hold CRLF; the embedded copy is LF (patch62.py normalises the same way)
    with open(SOURCE, 'rb') as f:
        return f.read().decode('utf-8').replace('\r\n', '\n')


def first_diff_line(a, b):
    """1-based line where a and b first differ, or 0 when equal."""
    if a == b:
        return 0
    la, lb = a.split('\n'), b.split('\n')
    for i in range(min(len(la), len(lb))):
        if la[i] != lb[i]:
            return i + 1
    return min(len(la), len(lb)) + 1


def load(path):
    with open(path, 'rb') as f:
        raw = f.read()
    # A checkout with core.autocrlf=true holds the scenario files with CRLF between the JSON lines (git stores them LF). The embedded
    # script text carries its newlines as the escape \n inside strings, so only the line breaks BETWEEN fields can be CRLF: normalise
    # them, otherwise --write refuses every file on such a machine ("does not round-trip") although nothing else differs.
    raw = raw.replace(b'\r\n', b'\n')
    return raw, json.loads(raw.decode('utf-8'))


def dump(d):
    return json.dumps(d, indent=2, ensure_ascii=False).encode('utf-8')


def mood_script(d):
    hits = [s for s in d['SharedScripts'] if s.get('Name') == 'mood']
    if len(hits) != 1:
        raise ValueError("expected exactly one SharedScripts entry named 'mood', found %d" % len(hits))
    return hits[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    g = ap.add_mutually_exclusive_group()
    g.add_argument('--check', action='store_true', help='report same / DIFFERS per scenario, exit 1 on any difference (default)')
    g.add_argument('--write', action='store_true', help='rewrite SharedScripts[3].Content from mood62.js')
    ap.add_argument('--dir', default=HERE, help='folder holding the scenario files (default: voxta/)')
    args = ap.parse_args(argv)
    src = read_source()
    bad = 0
    for name, rig in targets(args.dir).items():
        path = os.path.join(args.dir, name)
        raw, d = load(path)
        want = derive(src, rig)
        have = mood_script(d)['Content']
        line = first_diff_line(want, have)
        if args.write:
            if line == 0:
                print('%s: same (nothing written)' % name)
                continue
            if dump(d) != raw:
                # writing would reformat fields other than the script; refuse rather than change what the owner imports
                print('%s: REFUSED, the file does not round-trip through json.dumps(indent=2, ensure_ascii=False); not written' % name)
                bad += 1
                continue
            mood_script(d)['Content'] = want
            with open(path, 'wb') as f:
                f.write(dump(d))
            print('%s: written (first difference was at line %d)' % (name, line))
        else:
            print('%s: %s' % (name, 'same' if line == 0 else 'DIFFERS at line %d' % line))
            bad += 1 if line else 0
    return 1 if bad else 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except ValueError as e:
        print('sync_scenarios.py: %s' % e)
        sys.exit(2)
