"""deploy.py - put repo files into the live ARDY / VaM folders, safely (ROB-07, phase 2, plan 02-02).

    python pc/tools/deploy.py                       # DRY RUN of every layer: one line per file + the diff, writes nothing live
    python pc/tools/deploy.py --layer face          # one layer (repeat --layer for more)
    python pc/tools/deploy.py --apply --layer face  # copy: asks for a typed yes for EVERY file, in this run, at a terminal
    python pc/tools/deploy.py --baseline --rev <c>  # record what is live as "last deployed" where live equals the repo at <c>
    python pc/tools/deploy.py --pull verified_prompts.json   # bring a live-written file back into the repo working tree

--apply and --pull are for the owner's typed use at her own console; no plan or agent runs them.
(Dry run and --baseline write nothing in a live folder: a Claude task may run those two.)

What it decides, per file (decide(), checked in this order; changed 27 Nov at the owner's request: copy now comes before the date rule):
  same    live equals the repo (LF-normalised sha256), whatever the dates: nothing to copy.
  new     there is no live file yet.
  copy    live equals the manifest entry of the last deploy: nobody touched it, the repo moved on. The date is not asked (an
          unchanged file is never refused as "newer", even when a commit made earlier was merged after the deploy).
  REFUSE  live differs from the repo AND its modification time is more than 2 s later than the last commit of that file
          at the deployed rev ("live is newer than the repo"; ROB-07 as written). To go back to an older version, commit it
          (git revert) and deploy that; never deploy an old rev over a newer live file.
  REFUSE  no record of what was deployed (run --baseline after checking).
  REFUSE  live equals neither the repo nor the manifest entry: it was changed outside a deploy; --pull it first.
Repo files are deployed as committed (git show <rev>:<path>, LF bytes). A file whose working copy differs from the HEAD blob
(after CRLF -> LF on both sides) is reported "uncommitted changes, not deployed" and not copied.

Safety: the tool never deletes a file, writes only files named in the targets table, refuses symlinks and any path that leaves
the layer's dest folder, backs the old live file up to logs/deploy_backup/<name>.<YYYYMMDD-HHMMSS> before overwriting, writes through
<name>.vamrt_tmp + os.replace, re-hashes, and records the file in logs/deploy/manifest.json only after the hash matches.
--apply needs a terminal and refuses when the environment variable CLAUDECODE is set (Claude Code sets it in every shell it
starts). There is no option that carries a yes from elsewhere and nothing is stored as a standing yes.

Targets file (default local/deploy_targets.json, gitignored; template pc/tools/deploy_targets.example.json):
  {"layers": {"<layer>": {"source": "git" | "dir", "root": "<repo-relative folder, source dir only>", "dest": "<live folder>",
                          "files": [{"src": "<repo-relative path>", "dst": "<path relative to dest>"}], "note": "<text>"}}}
  A "dir" layer reads staged files that are not in git (src repo-relative, under root; a src given relative to root also works).
Exit code: 0 nothing refused, 1 something refused or failed, 2 setup error. Standard library only.
"""
import argparse
import difflib
import hashlib
import json
import os
import subprocess
import sys
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXAMPLE = 'pc/tools/deploy_targets.example.json'
TMP_SUFFIX = '.vamrt_tmp'
TOLERANCE_S = 2          # file-system time granularity (FAT/exFAT round to 2 s): a live file this close to the commit is not "newer"
MAX_LISTED = 40          # live-only names printed per folder


class SetupError(Exception):
    """Something the user must fix before the tool can run (exit 2)."""


# --------------------------------------------------------------------------- hashes, git, times

def norm_hash(data):
    """sha256 of the bytes with CRLF turned into LF (core.autocrlf=true makes working copies CRLF; live copies are LF)."""
    return hashlib.sha256(data.replace(b'\r\n', b'\n')).hexdigest()


def git(repo, *args):
    """-> (returncode, stdout bytes, stderr bytes)."""
    try:
        r = subprocess.run(['git', '-C', repo] + list(args), capture_output=True)
    except OSError as e:
        raise SetupError('cannot run git: %s' % e)
    return r.returncode, r.stdout, r.stderr


def _fwd(path):
    return path.replace('\\', '/')


def dir_path(repo, layer, src):
    """File of a "dir" layer: src is repo-relative (under root); a src relative to root is accepted too. None if it leaves root."""
    root = _fwd(layer.get('root', '')).strip('/')
    s = _fwd(src).lstrip('/')
    rel = s if (root and (s == root or s.startswith(root + '/'))) else ((root + '/' + s) if root else s)
    path = os.path.join(repo, *rel.split('/'))
    base = os.path.join(repo, *root.split('/')) if root else repo
    return path if inside(base, path) else None


def repo_bytes(repo, layer, src, rev):
    """The repo's bytes of src as committed at rev (LF), or None when it does not exist there. A "dir" layer reads the staged file."""
    if layer.get('source', 'git') == 'dir':
        path = dir_path(repo, layer, src)
        if path is None:
            return None
        try:
            with open(path, 'rb') as fh:
                return fh.read().replace(b'\r\n', b'\n')
        except OSError:
            return None
    code, out, _ = git(repo, 'show', '%s:%s' % (rev, _fwd(src)))
    return out if code == 0 else None


def repo_time(repo, layer, src, rev):
    """Committer time of the last commit that changed src at rev (a "dir" layer: the staged file's modification time); None if unknown."""
    if layer.get('source', 'git') == 'dir':
        path = dir_path(repo, layer, src)
        try:
            return os.path.getmtime(path) if path else None
        except OSError:
            return None
    code, out, _ = git(repo, 'log', '-1', '--format=%ct', rev, '--', _fwd(src))
    s = out.decode('ascii', 'replace').strip()
    return int(s) if code == 0 and s.isdigit() else None


def newer_than_repo(live_path, repo_t):
    """The one place a file time is compared: live modified more than TOLERANCE_S after the repo file's last commit."""
    if repo_t is None:
        return False
    try:
        return os.path.getmtime(live_path) > repo_t + TOLERANCE_S
    except OSError:
        return False


def _fmt_time(t):
    return time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t))


def _file_time(path):
    """Modification time for printing only."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def decide(repo_h, live_h, manifest_h, live_newer):
    """One of 'same', 'copy', 'new', or a string starting 'REFUSE: '. Hashes are of LF-normalised bytes (None = no such file/entry)."""
    if live_h is not None and live_h == repo_h:
        return 'same'
    if live_h is None:
        return 'new'
    if manifest_h is not None and live_h == manifest_h:
        # 27 Nov, the owner's decision (v2 of the order): live is exactly what the last deploy put there, so nobody touched it and the
        # date is not asked. A commit made earlier but merged after a deploy carries an older committer time, and made an
        # untouched live file read "newer" and be refused (02-02 SUMMARY, "Possible false 'live is newer' refusal").
        return 'copy'
    if live_newer:
        # the caller appends both dates to every REFUSE line
        return 'REFUSE: live is newer than the repo; commit the version you want live, then deploy'
    if manifest_h is None:
        return 'REFUSE: no record of what was deployed; run --baseline after checking'
    return 'REFUSE: live was changed outside a deploy; --pull it first'


def apply_allowed(environ, stdin):
    """(True, '') or (False, message): --apply / --pull run only at the owner's own console, never from an agent's shell."""
    if 'CLAUDECODE' in environ:
        return False, "REFUSED: --apply runs only at the owner's own console (this shell was started by Claude Code)"
    isatty = getattr(stdin, 'isatty', None)
    try:
        tty = bool(isatty()) if isatty else False
    except (OSError, ValueError):
        tty = False
    if not tty:
        return False, "REFUSED: --apply needs the owner at the keyboard"
    return True, ''


# --------------------------------------------------------------------------- paths

def is_link(path):
    if os.path.islink(path):
        return True
    junction = getattr(os.path, 'isjunction', None)   # Windows junctions (Python 3.12+)
    return bool(junction and junction(path))


def inside(base, path):
    """True when path is base or lies under it (lexical, case-insensitive on Windows)."""
    b = os.path.abspath(base)
    p = os.path.abspath(path)
    try:
        common = os.path.commonpath([b, p])
    except ValueError:        # different drives
        return False
    return os.path.normcase(common) == os.path.normcase(b)


def resolve_target(dest, dst):
    """-> (target path or None, problem text or None, folders that would have to be created). Nothing is touched."""
    if not dest:
        return None, 'the layer has no dest folder', []
    if not os.path.isdir(dest):
        return None, 'dest folder does not exist: %s' % dest, []
    if is_link(dest):
        return None, 'dest folder is a symlink: %s' % dest, []
    if not dst or not dst.strip() or os.path.isabs(dst):
        return None, 'path leaves the dest folder: %s' % dst, []
    target = os.path.normpath(os.path.join(dest, dst))
    same_as_dest = os.path.normcase(os.path.abspath(target)) == os.path.normcase(os.path.abspath(dest))
    if same_as_dest or not inside(dest, target):
        return None, 'path leaves the dest folder: %s' % dst, []
    parts = os.path.relpath(target, dest).split(os.sep)
    cur = dest
    folders = []
    for part in parts[:-1]:
        cur = os.path.join(cur, part)
        if is_link(cur):
            return target, 'a folder on the way is a symlink: %s' % cur, []
        if os.path.exists(cur):
            if not os.path.isdir(cur):
                return target, 'a path on the way is a file, not a folder: %s' % cur, []
        else:
            folders.append(cur)
    if is_link(target):
        return target, 'target is a symlink: %s' % target, []
    if os.path.isdir(target):
        return target, 'target is a folder, not a file: %s' % target, []
    return target, None, folders


def manifest_key(target):
    return os.path.normpath(os.path.abspath(target))


def _read(path):
    try:
        with open(path, 'rb') as fh:
            return fh.read()
    except OSError:
        return None


# --------------------------------------------------------------------------- manifest, backup

def load_manifest(path):
    if not os.path.exists(path):
        return {}
    try:
        with open(path, 'rb') as fh:
            d = json.loads(fh.read().decode('utf-8-sig'))
    except (OSError, ValueError) as e:
        raise SetupError('cannot read the manifest %s: %s (fix or move it; the tool will not guess)' % (path, e))
    if not isinstance(d, dict):
        raise SetupError('the manifest %s is not a JSON object' % path)
    return d


def save_manifest(path, manifest):
    """Through its own temp file and os.replace, so a half-written manifest never exists."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'wb') as fh:
        fh.write(json.dumps(manifest, indent=2, sort_keys=True).encode('utf-8'))
    os.replace(tmp, path)


def make_backup(backup_dir, target):
    """Copy the live file to <backup_dir>/<name>.<YYYYMMDD-HHMMSS> (the Phase 1 convention); returns the path."""
    os.makedirs(backup_dir, exist_ok=True)
    base = os.path.join(backup_dir, '%s.%s' % (os.path.basename(target), time.strftime('%Y%m%d-%H%M%S')))
    path = base
    n = 2
    while os.path.exists(path):
        path = '%s-%d' % (base, n)
        n += 1
    with open(target, 'rb') as src:
        data = src.read()
    with open(path, 'wb') as out:
        out.write(data)
    return path


def _record(manifest, target, sha, rev, layer, how):
    manifest[manifest_key(target)] = {'sha256': sha, 'rev': rev, 'layer': layer, 'time': time.strftime('%Y-%m-%dT%H:%M:%S'),
                                      'how': how}


# --------------------------------------------------------------------------- targets

def load_targets(path):
    if not os.path.isfile(path):
        raise SetupError('targets file not found: %s\n  Create it by copying %s to local/deploy_targets.json and replacing the '
                         '<...> placeholders with the live folders.' % (path, EXAMPLE))
    try:
        with open(path, 'rb') as fh:
            d = json.loads(fh.read().decode('utf-8-sig'))
    except (OSError, ValueError) as e:
        raise SetupError('cannot read %s: %s' % (path, e))
    layers = d.get('layers') if isinstance(d, dict) else None
    if not isinstance(layers, dict) or not layers:
        raise SetupError('%s has no "layers" table (see %s)' % (path, EXAMPLE))
    for name, layer in layers.items():
        if not isinstance(layer, dict) or layer.get('source', 'git') not in ('git', 'dir'):
            raise SetupError('layer %r: "source" must be "git" or "dir"' % name)
        files = layer.get('files', [])
        if not isinstance(files, list) or not all(isinstance(f, dict) and isinstance(f.get('src'), str) and isinstance(f.get('dst'), str)
                                                  for f in files):
            raise SetupError('layer %r: "files" must be a list of {"src": ..., "dst": ...}' % name)
        if files and not isinstance(layer.get('dest'), str):
            raise SetupError('layer %r has files but no "dest"' % name)
    return layers


def select_layers(layers, wanted):
    if not wanted:
        return list(layers)
    for name in wanted:
        if name not in layers:
            raise SetupError('unknown layer %r; the targets file has: %s' % (name, ', '.join(layers)))
    return list(dict.fromkeys(wanted))


def check_placeholders(layers, names):
    for name in names:
        dest = layers[name].get('dest') or ''
        if '<' in dest:
            raise SetupError('layer %r: dest %r still holds a placeholder; copy %s to local/deploy_targets.json and fill in the '
                             'live folders' % (name, dest, EXAMPLE))


def resolve_rev(repo, rev, layers, names):
    if not any(layers[n].get('source', 'git') == 'git' and layers[n].get('files') for n in names):
        return rev
    code, out, _ = git(repo, 'rev-parse', '--verify', '--quiet', rev + '^{commit}')
    if code != 0:
        raise SetupError('revision %r not found in %s' % (rev, repo))
    return out.decode('ascii', 'replace').strip()


# --------------------------------------------------------------------------- evaluating one file

def _text_lines(data):
    lines = data.replace(b'\r\n', b'\n').decode('utf-8', 'replace').split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    return lines


def make_diff(live, repo, dst, rev_label):
    """Unified diff live -> repo (what a copy would change), as a list of lines."""
    return list(difflib.unified_diff(_text_lines(live) if live is not None else [], _text_lines(repo),
                                     'live/' + _fwd(dst), 'repo/%s@%s' % (_fwd(dst), rev_label), lineterm=''))


def changed_lines(diff):
    return sum(1 for line in diff[2:] if line[:1] in ('+', '-'))


def is_uncommitted(repo, layer, src):
    """P3: the working copy differs from the HEAD blob (both CRLF-normalised). Never looks at --rev. A "dir" layer has no such check."""
    if layer.get('source', 'git') == 'dir':
        return False
    work = _read(os.path.join(repo, *_fwd(src).split('/')))
    code, blob, _ = git(repo, 'show', 'HEAD:%s' % _fwd(src))
    if code != 0:
        return work is not None
    if work is None:
        return True
    return norm_hash(work) != norm_hash(blob)


def evaluate_file(args, layer, f, manifest, check_uncommitted=True):
    """Everything known about one table file. Reads only; nothing is written anywhere."""
    item = {'src': f['src'], 'dst': f['dst'], 'dest': layer.get('dest'), 'skipped': False, 'uncommitted': False, 'problem': None, 'folders': [],
            'target': None, 'data': None, 'repo_h': None, 'live_h': None, 'diff': [], 'live_t': None, 'repo_t': None}
    data = repo_bytes(args.repo, layer, f['src'], args.rev)
    if data is None:
        item['skipped'] = True
        item['decision'] = ('not in the repo at %s, skipped' % args.rev) if layer.get('source', 'git') == 'git' \
            else 'staged file not found, skipped'
        return item
    item['data'] = data
    item['repo_h'] = norm_hash(data)
    target, problem, folders = resolve_target(layer.get('dest'), f['dst'])
    item['target'], item['problem'], item['folders'] = target, problem, folders
    live = _read(target) if target and os.path.isfile(target) else None
    item['live_h'] = norm_hash(live) if live is not None else None
    item['repo_t'] = repo_time(args.repo, layer, f['src'], args.rev)
    item['live_t'] = _file_time(target) if live is not None else None
    live_newer = live is not None and newer_than_repo(target, item['repo_t'])
    mrow = manifest.get(manifest_key(target)) if target else None
    manifest_h = mrow.get('sha256') if isinstance(mrow, dict) else None
    decision = decide(item['repo_h'], item['live_h'], manifest_h, live_newer)
    if problem and decision in ('copy', 'new'):
        decision = 'REFUSE: ' + problem
    item['decision'] = decision
    if decision in ('copy', 'new'):
        item['diff'] = make_diff(live, data, f['dst'], args.rev_short)
    if check_uncommitted:
        item['uncommitted'] = is_uncommitted(args.repo, layer, f['src'])
    return item


def decision_line(layer_name, item):
    s = '%s %s: %s' % (layer_name, item['dst'], item['decision'])
    if item['decision'].startswith('REFUSE'):
        live = _fmt_time(item['live_t']) if item['live_t'] is not None else 'none'
        commit = _fmt_time(item['repo_t']) if item['repo_t'] is not None else 'unknown'
        s += ' [live %s, last commit of this file %s]' % (live, commit)
    if item['uncommitted']:
        s += ' (uncommitted changes, not deployed)'
    return s


def live_only_report(layer):
    """Names of live files the table does not name, per dest folder, and leftover temp files. Reads folder listings only."""
    dest = layer.get('dest')
    if not dest or not os.path.isdir(dest):
        return
    named = {}
    for f in layer.get('files', []):
        folder = os.path.dirname(os.path.normpath(os.path.join(dest, f['dst'])))
        named.setdefault(folder, set()).add(os.path.normcase(os.path.basename(f['dst'])))
    for folder in sorted(named):
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        files = [n for n in names if os.path.isfile(os.path.join(folder, n))]
        leftovers = [n for n in files if n.endswith(TMP_SUFFIX)]
        others = [n for n in files if n not in leftovers and os.path.normcase(n) not in named[folder]]
        where = '' if os.path.normcase(os.path.abspath(folder)) == os.path.normcase(os.path.abspath(dest)) \
            else ' (%s)' % _fwd(os.path.relpath(folder, dest))
        if others:
            shown = ', '.join(others[:MAX_LISTED]) + (' (and %d more)' % (len(others) - MAX_LISTED) if len(others) > MAX_LISTED else '')
            print('  live-only, left alone%s: %s' % (where, shown))
        for n in leftovers:
            print('  WARNING: leftover temp file from an interrupted copy: %s (this tool never deletes; remove it by hand)'
                  % os.path.join(folder, n))


# --------------------------------------------------------------------------- the copy

def _replace_with_retry(tmp, target, tries=3, delay=0.1):
    """os.replace; Windows refuses while VaM or the stream has the file open, so retry briefly (as ardy_stream._swap_in does)."""
    err = None
    for _ in range(tries):
        try:
            os.replace(tmp, target)
            return
        except PermissionError as e:   # VaM or the stream is reading the file right now
            err = e
            time.sleep(delay)
    raise err


def copy_one(args, layer_name, layer, item, manifest):
    """Copy one file. Only called after a typed yes for this exact file in this run. Returns (ok, message)."""
    listed = [f for f in layer.get('files', []) if f.get('src') == item['src'] and f.get('dst') == item['dst']]
    if not listed:
        return False, 'REFUSED: %s is not in the targets table of layer %s' % (item['dst'], layer_name)
    target, problem, folders = resolve_target(layer.get('dest'), item['dst'])
    if problem:
        return False, 'REFUSED: %s' % problem
    # WR-02 (code review of 27 Nov; found by reading the code, not in a live run): copy or refuse was judged once, before the questions, and
    # the typed yes of a file can come minutes later. verified_prompts.json and lab_results.json are written live. Look at the live file
    # again, with the same hash the judging used (norm_hash of the live bytes, None = no file), and refuse this file only if it differs.
    # Checked before the backup, so a refused file leaves no backup. What is left is the few milliseconds between this read and the replace.
    live_now = _read(target) if os.path.isfile(target) else None
    if (norm_hash(live_now) if live_now is not None else None) != item['live_h']:
        return False, 'REFUSED: %s: the live file changed while this tool was waiting for your yes; nothing was copied; ' \
                      'run the tool again to see its new state' % item['dst']
    backup = None
    if os.path.isfile(target):
        backup = make_backup(args.backup_dir, target)
    if folders:
        os.makedirs(os.path.dirname(target), exist_ok=True)     # inside dest only: resolve_target checked every folder
    tmp = target + TMP_SUFFIX
    try:
        with open(tmp, 'wb') as fh:
            fh.write(item['data'])
        _replace_with_retry(tmp, target)
    except PermissionError as e:
        return False, 'FAILED: %s: VaM or the stream has the file open; close it or retry (%s); the live file is unchanged; ' \
                      'temp file left: %s' % (item['dst'], e, tmp)
    except OSError as e:
        return False, 'FAILED: %s could not be replaced (%s); the live file is unchanged; temp file left: %s' % (item['dst'], e, tmp)
    got = _read(target)
    if got is None or norm_hash(got) != item['repo_h']:
        return False, 'FAILED: %s does not match after copying; backup at %s' % (item['dst'], backup or 'none (the file was new)')
    _record(manifest, target, item['repo_h'], args.rev_full, layer_name, 'deploy')
    try:
        save_manifest(args.manifest, manifest)
    except OSError as e:
        return False, 'FAILED: %s was copied but the manifest could not be written (%s); run --baseline after checking' \
                      % (item['dst'], e)
    return True, 'copied %s%s' % (item['dst'], (' (backup %s)' % backup) if backup else ' (new file)')


def question(item):
    sha = item['repo_h'][:12]
    if item['decision'] == 'new':
        if item['folders']:
            folder = _fwd(os.path.relpath(os.path.dirname(item['target']), item['dest']))
            what = 'new file; creates the folder %s; sha256 %s' % (folder, sha)
        else:
            what = 'new file; sha256 %s' % sha
    else:
        what = '%d lines changed, sha256 %s' % (changed_lines(item['diff']), sha)
    return 'Copy %s (%s)? Type yes to copy, anything else to skip: ' % (item['dst'], what)


def _ask(prompt):
    try:
        return input(prompt)
    except EOFError:
        return ''


# --------------------------------------------------------------------------- modes

def process_layers(args, layers, names, manifest, apply_mode, confirm):
    """Dry run, or --apply. Returns the number of refused or failed files."""
    bad = 0
    copied = 0
    stamp = time.strftime('%Y%m%d-%H%M%S')
    for name in names:
        layer = layers[name]
        print('== layer %s ==' % name)
        items = [evaluate_file(args, layer, f, manifest) for f in layer.get('files', [])]
        diff_text = []
        for it in items:
            if it['skipped']:
                print('%s %s: %s' % (name, it['dst'], it['decision']))
                continue
            print(decision_line(name, it))
            if it['decision'].startswith('REFUSE'):
                bad += 1
            if it['decision'] in ('copy', 'new'):
                if it['folders']:
                    print('  would create the folder %s' % _fwd(os.path.relpath(os.path.dirname(it['target']), layer['dest'])))
                for line in it['diff']:
                    print(line)
                diff_text.extend(it['diff'])
        todo = [it for it in items if not it['skipped'] and it['decision'] in ('copy', 'new')]
        if diff_text:
            os.makedirs(args.diff_dir, exist_ok=True)
            path = os.path.join(args.diff_dir, '%s_%s.diff' % (name, stamp))
            with open(path, 'wb') as fh:
                fh.write(('\n'.join(diff_text) + '\n').encode('utf-8'))
            print('  diff saved: %s' % path)
        if layer.get('files'):
            lines = sum(changed_lines(it['diff']) for it in todo)
            refused = sum(1 for it in items if not it['skipped'] and it['decision'].startswith('REFUSE'))
            print('  summary: %d files in the table, %d to copy, %d lines changed, %d refused, rev %s'
                  % (len(layer['files']), len(todo), lines, refused, args.rev_short))
            for it in todo:
                print('    sha256 %s  %s%s' % (it['repo_h'], it['dst'], '  (uncommitted, will not be copied)' if it['uncommitted'] else ''))
            live_only_report(layer)
        else:
            print('  no files to copy in this layer')
        if layer.get('note'):
            print('  note: %s' % layer['note'])
        if apply_mode:
            for it in todo:
                if it['uncommitted']:
                    print('  skipped %s: uncommitted changes (commit it, then deploy)' % it['dst'])
                    continue
                answer = confirm(question(it))
                if answer.strip() != 'yes':
                    print('  skipped %s' % it['dst'])
                    continue
                ok, msg = copy_one(args, name, layer, it, manifest)
                print('  %s' % msg)
                if ok:
                    copied += 1
                else:
                    bad += 1
    if apply_mode:
        print('Done: %d copied, %d refused or failed.' % (copied, bad))
    else:
        print('Dry run: nothing was written in any live folder. %d refused.' % bad)
    return bad


def do_baseline(args, layers, names, manifest):
    """Record the live sha256 for every table file whose live copy equals the repo at --rev. Reads live folders; copies nothing."""
    recorded = 0
    other = 0
    for name in names:
        layer = layers[name]
        print('== layer %s (baseline) ==' % name)
        for f in layer.get('files', []):
            it = evaluate_file(args, layer, f, manifest, check_uncommitted=False)
            if it['skipped']:
                print('%s %s: %s' % (name, it['dst'], it['decision']))
            elif it['decision'] == 'same' and it['target']:
                _record(manifest, it['target'], it['live_h'], args.rev_full, name, 'baseline')
                recorded += 1
                print('%s %s: same -> recorded' % (name, it['dst']))
            else:
                other += 1
                print('%s (not recorded)' % decision_line(name, it))
    if recorded:
        save_manifest(args.manifest, manifest)
    print('Baseline at %s: %d recorded, %d not recorded. Manifest: %s' % (args.rev_short, recorded, other, args.manifest))
    return 0


def do_pull(args, layers, names, manifest, confirm):
    """Bring the live copy of one table file into the repo working tree (LF), after a typed yes."""
    want = _fwd(args.pull)
    for name in names:
        layer = layers[name]
        for f in layer.get('files', []):
            if _fwd(f['src']) != want:
                continue
            target, problem, _ = resolve_target(layer.get('dest'), f['dst'])
            if problem or target is None:
                print('REFUSED: %s' % (problem or 'no live path'))
                return 1
            live = _read(target) if os.path.isfile(target) else None
            if live is None:
                print('REFUSED: there is no live file at %s' % target)
                return 1
            if layer.get('source', 'git') == 'dir':
                path = dir_path(args.repo, layer, f['src'])
            else:
                path = os.path.join(args.repo, *want.split('/'))
            if path is None or not inside(args.repo, path):
                print('REFUSED: %s resolves outside the repo' % f['src'])
                return 1
            if is_link(path):
                print('REFUSED: %s is a symlink in the repo' % f['src'])
                return 1
            if is_uncommitted(args.repo, layer, f['src']):
                print('REFUSED: %s has uncommitted changes in the repo; commit or discard them first, a pull would overwrite them'
                      % f['src'])
                return 1
            work = _read(path)
            live_lf = live.replace(b'\r\n', b'\n')
            if work is not None and norm_hash(work) == norm_hash(live):
                print('%s %s: live equals the repo working copy, nothing to pull' % (name, f['src']))
                return 0
            diff = list(difflib.unified_diff(_text_lines(work) if work is not None else [], _text_lines(live),
                                             'repo/' + want, 'live/' + _fwd(f['dst']), lineterm=''))
            for line in diff:
                print(line)
            sha = norm_hash(live)
            answer = confirm('Pull %s into the repo working tree (%d lines changed, sha256 %s)? Type yes to pull, anything else to '
                             'skip: ' % (f['src'], changed_lines(diff), sha[:12]))
            if answer.strip() != 'yes':
                print('  skipped %s' % f['src'])
                return 0
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp = path + TMP_SUFFIX
            try:
                with open(tmp, 'wb') as fh:
                    fh.write(live_lf)
                _replace_with_retry(tmp, path)
            except OSError as e:
                print('FAILED: could not write %s (%s); temp file left: %s' % (path, e, tmp))
                return 1
            _record(manifest, target, sha, 'pull', name, 'pull')
            save_manifest(args.manifest, manifest)
            print('  pulled %s (recorded in the manifest; commit it, then deploy as usual)' % f['src'])
            return 0
    print('REFUSED: %s is not a src in the targets table' % args.pull)
    return 1


# --------------------------------------------------------------------------- command line

def build_parser():
    ap = argparse.ArgumentParser(
        description='Put repo files into the live ARDY / VaM folders. Dry run unless --apply. '
                    '--apply and --pull are for the owner\'s typed use at her own console; no plan or agent runs them.',
        allow_abbrev=False)
    ap.add_argument('--targets', default=None, help='targets table (default: local/deploy_targets.json under the repo)')
    ap.add_argument('--layer', action='append', default=None, help='only this layer (repeatable; default: all)')
    ap.add_argument('--rev', default='HEAD', help='deploy the files as committed at this revision (default HEAD)')
    ap.add_argument('--manifest', default=None, help='last-deployed hashes (default logs/deploy/manifest.json)')
    ap.add_argument('--diff-dir', default=None, help='where dry-run diffs are saved (default logs/deploy)')
    ap.add_argument('--backup-dir', default=None, help='where old live files are kept (default logs/deploy_backup)')
    ap.add_argument('--repo', default=REPO, help=argparse.SUPPRESS)   # the repo folder; the tests point it at a temp repo
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='copy, asking for a typed yes per file (terminal only)')
    mode.add_argument('--baseline', action='store_true', help='record live files that equal the repo at --rev as "last deployed"')
    mode.add_argument('--pull', metavar='FILE', default=None, help='bring the live copy of FILE (its repo-relative src) into the repo')
    return ap


def run(args, environ, stdin, confirm):
    if args.apply or args.pull:
        ok, msg = apply_allowed(environ, stdin)
        if not ok:
            print(msg)
            return 1
    args.repo = os.path.abspath(args.repo)
    args.targets = args.targets or os.path.join(args.repo, 'local', 'deploy_targets.json')
    args.manifest = args.manifest or os.path.join(args.repo, 'logs', 'deploy', 'manifest.json')
    args.diff_dir = args.diff_dir or os.path.join(args.repo, 'logs', 'deploy')
    args.backup_dir = args.backup_dir or os.path.join(args.repo, 'logs', 'deploy_backup')
    layers = load_targets(args.targets)
    names = select_layers(layers, args.layer)
    check_placeholders(layers, names)
    args.rev_full = resolve_rev(args.repo, args.rev, layers, names)
    args.rev_short = args.rev_full[:10] if args.rev_full != args.rev else args.rev
    manifest = load_manifest(args.manifest)
    if args.baseline:
        return do_baseline(args, layers, names, manifest)
    if args.pull:
        return do_pull(args, layers, names, manifest, confirm)
    bad = process_layers(args, layers, names, manifest, args.apply, confirm)
    return 1 if bad else 0


def main(argv=None, environ=None, stdin=None, confirm=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args, os.environ if environ is None else environ, sys.stdin if stdin is None else stdin, confirm or _ask)
    except SetupError as e:
        print('deploy.py: %s' % e)
        return 2


if __name__ == '__main__':
    try:
        sys.stdout.reconfigure(errors='replace')   # a diff may hold characters the console code page cannot show
    except (AttributeError, ValueError):
        pass
    sys.exit(main())
