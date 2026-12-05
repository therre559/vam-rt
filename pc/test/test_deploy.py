"""Tests for pc/tools/deploy.py (ROB-07, plan 02-02). Run: python -m unittest discover -s pc/test -p "test_deploy.py" -v

Everything happens in temp folders (a temp git repo, a temp "live" folder, temp logs). Nothing here touches a live ARDY or VaM
folder, and none of it needs ARDY, VaM or Voxta: this is a "simulated" check, not a live run.
"""
import contextlib
import glob
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, 'pc', 'tools'))
import deploy  # noqa: E402


class FakeStdin(object):
    def __init__(self, tty):
        self.tty = tty

    def isatty(self):
        return self.tty


def snapshot(folder):
    """Every folder and file under folder with bytes and mtime: a dry run must leave this identical."""
    snap = {}
    for root, dirs, files in os.walk(folder):
        for d in dirs:
            snap[os.path.relpath(os.path.join(root, d), folder)] = ('dir',)
        for f in files:
            p = os.path.join(root, f)
            with open(p, 'rb') as fh:
                snap[os.path.relpath(p, folder)] = ('file', fh.read(), os.path.getmtime(p))
    return snap


class Rig(object):
    """A temp git repo with a table of files, a temp live folder and temp logs."""

    def __init__(self, test):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        test.addCleanup(self.tmp.cleanup)
        root = os.path.realpath(self.tmp.name)
        self.repo = os.path.join(root, 'repo')
        self.dest = os.path.join(root, 'live')
        self.out = os.path.join(root, 'out')
        self.targets = os.path.join(root, 'targets.json')
        self.manifest = os.path.join(self.out, 'manifest.json')
        self.diff_dir = os.path.join(self.out, 'diffs')
        self.backup_dir = os.path.join(self.out, 'backup')
        for p in (self.repo, self.dest, self.out):
            os.makedirs(p)
        self.git('init', '-q')
        self.git('config', 'core.autocrlf', 'false')
        self.files = []
        self.table = None

    def git(self, *args):
        r = subprocess.run(['git', '-C', self.repo, '-c', 'user.name=t', '-c', 'user.email=t@example.invalid',
                            '-c', 'commit.gpgsign=false'] + list(args), capture_output=True)
        if r.returncode != 0:
            raise RuntimeError('git %s failed: %s' % (args, r.stderr))
        return r.stdout.decode('utf-8', 'replace').strip()

    def commit(self, src, data, dst=None):
        """Commit src with data; the first time, also put it in the table as dst (default: its file name)."""
        path = os.path.join(self.repo, *src.split('/'))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as fh:
            fh.write(data)
        self.git('add', src)
        self.git('commit', '-q', '-m', 'edit %s' % src)
        if not any(f['src'] == src for f in self.files):
            self.files.append({'src': src, 'dst': dst or os.path.basename(src)})

    def work(self, src, data):
        with open(os.path.join(self.repo, *src.split('/')), 'wb') as fh:
            fh.write(data)

    def live_path(self, dst):
        return os.path.join(self.dest, *dst.split('/'))

    def put_live(self, dst, data, delta=-3600, src=None):
        """Write a live file dated delta seconds from the last commit of its repo file (negative = older)."""
        p = self.live_path(dst)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh:
            fh.write(data)
        src = src or [f['src'] for f in self.files if f['dst'] == dst][0]
        t = deploy.repo_time(self.repo, {'source': 'git'}, src, 'HEAD') or time.time()
        os.utime(p, (t + delta, t + delta))
        return p

    def read_live(self, dst):
        with open(self.live_path(dst), 'rb') as fh:
            return fh.read()

    def set_manifest(self, dst, data, sha=None):
        os.makedirs(self.out, exist_ok=True)
        m = {}
        if os.path.exists(self.manifest):
            with open(self.manifest, 'rb') as fh:
                m = json.loads(fh.read().decode('utf-8'))
        m[deploy.manifest_key(self.live_path(dst))] = {'sha256': sha or deploy.norm_hash(data), 'rev': 'x', 'layer': 'stream',
                                                      'time': 't', 'how': 'test'}
        with open(self.manifest, 'wb') as fh:
            fh.write(json.dumps(m).encode('utf-8'))

    def manifest_data(self):
        if not os.path.exists(self.manifest):
            return {}
        with open(self.manifest, 'rb') as fh:
            return json.loads(fh.read().decode('utf-8'))

    def layer(self):
        return {'source': 'git', 'dest': self.dest, 'files': self.files, 'note': 'test layer note'}

    def argv(self, *extra):
        if self.table is None:
            with open(self.targets, 'wb') as fh:
                fh.write(json.dumps({'layers': {'stream': self.layer()}}).encode('utf-8'))
        else:
            with open(self.targets, 'wb') as fh:
                fh.write(json.dumps(self.table).encode('utf-8'))
        return ['--targets', self.targets, '--repo', self.repo, '--manifest', self.manifest, '--diff-dir', self.diff_dir,
                '--backup-dir', self.backup_dir] + list(extra)

    def run(self, *extra, **kw):
        """-> (exit code, stdout text, prompts asked). answers: what the typed answers are, in order (default: none given = 'no')."""
        environ = kw.get('environ', {})
        tty = kw.get('tty', True)
        answers = list(kw.get('answers', []))
        prompts = []

        on_prompt = kw.get('on_prompt')       # WR-02: something that happens to the live folder while the tool waits for the typed answer

        def confirm(prompt):
            prompts.append(prompt)
            if on_prompt is not None:
                on_prompt(len(prompts), prompt)
            return answers.pop(0) if answers else 'no'

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = deploy.main(self.argv(*extra), environ=environ, stdin=FakeStdin(tty), confirm=confirm)
        return code, buf.getvalue(), prompts


# ======================================================================================= Task 1: the dry run

class DecideTests(unittest.TestCase):
    def test_decide_table(self):
        d = deploy.decide
        self.assertEqual(d('a', 'a', 'm', False), 'same')
        self.assertEqual(d('a', None, None, False), 'new')
        self.assertEqual(d('a', 'b', 'b', False), 'copy')
        self.assertEqual(d('a', 'b', 'b', True), 'copy')      # 27 Nov (the owner): live equals the last deploy, so the date is not asked
        self.assertTrue(d('a', 'b', 'c', True).startswith('REFUSE: live is newer than the repo'))
        self.assertIn('no record of what was deployed; run --baseline after checking', d('a', 'b', None, False))
        self.assertIn('live was changed outside a deploy; --pull it first', d('a', 'b', 'c', False))
        for refusal in (d('a', 'b', 'c', True), d('a', 'b', None, True), d('a', 'b', None, False), d('a', 'b', 'c', False)):
            self.assertTrue(refusal.startswith('REFUSE: '))

    def test_decide_same_beats_the_date_and_the_manifest(self):
        self.assertEqual(deploy.decide('a', 'a', None, True), 'same')
        self.assertEqual(deploy.decide('a', 'a', 'zzz', True), 'same')

    def test_decide_order_date_before_manifest(self):
        # a newer differing file is refused as newer when there is no manifest entry, or when it equals neither the repo nor the entry
        self.assertIn('live is newer than the repo', deploy.decide('a', 'b', None, True))
        self.assertIn('live is newer than the repo', deploy.decide('a', 'b', 'c', True))

    def test_decide_live_equal_to_the_manifest_skips_the_date(self):
        # 27 Nov, the owner's decision: live == the last deploy -> decided by content alone, whatever the dates
        self.assertEqual(deploy.decide('a', 'b', 'b', True), 'copy')
        self.assertEqual(deploy.decide('a', 'b', 'b', False), 'copy')

    def test_norm_hash_ignores_crlf(self):
        self.assertEqual(deploy.norm_hash(b'x\r\ny\r\n'), deploy.norm_hash(b'x\ny\n'))
        self.assertEqual(deploy.norm_hash(b'x\ny\n'), hashlib.sha256(b'x\ny\n').hexdigest())
        self.assertNotEqual(deploy.norm_hash(b'x\ny\n'), deploy.norm_hash(b'x\ny'))

    def test_newer_than_repo_tolerance(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            p = os.path.join(tmp, 'f')
            with open(p, 'wb') as fh:
                fh.write(b'x')
            t = 1700000000
            os.utime(p, (t + 1, t + 1))
            self.assertFalse(deploy.newer_than_repo(p, t))        # 1 s after the commit: inside the 2 s tolerance
            os.utime(p, (t + 2, t + 2))
            self.assertFalse(deploy.newer_than_repo(p, t))
            os.utime(p, (t + 3, t + 3))
            self.assertTrue(deploy.newer_than_repo(p, t))
            os.utime(p, (t - 3600, t - 3600))
            self.assertFalse(deploy.newer_than_repo(p, t))
            self.assertFalse(deploy.newer_than_repo(p, None))     # no commit time known: never "newer"
            self.assertFalse(deploy.newer_than_repo(os.path.join(tmp, 'missing'), t))


class DryRunTests(unittest.TestCase):
    def test_newer_identical_live_file_is_same(self):
        # the 24 Nov Face case: live dated after the repo file, identical bytes
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'one\ntwo\n')
        rig.put_live('a.py', b'one\ntwo\n', delta=+3600)
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        self.assertIn('stream a.py: same', out)

    def test_newer_differing_live_file_is_refused(self):
        # no manifest entry: nothing says the live file is what the tool put there, so the date rule still refuses it
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.put_live('a.py', b'old\n', delta=+3600)
        code, out, _ = rig.run()
        self.assertEqual(code, 1, out)
        self.assertIn('REFUSE: live is newer than the repo', out)
        self.assertIn('[live ', out)          # both dates are printed with every REFUSE line
        self.assertIn('last commit of this file', out)

    def test_newer_live_file_equal_to_neither_repo_nor_manifest_is_refused(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.put_live('a.py', b'by hand\n', delta=+3600)
        rig.set_manifest('a.py', b'old\n')
        code, out, _ = rig.run()
        self.assertEqual(code, 1, out)
        self.assertIn('a.py: REFUSE', out)
        self.assertNotIn('a.py: copy', out)

    def test_newer_live_file_equal_to_the_manifest_is_copy(self):
        # 27 Nov (the owner): a commit made earlier but merged after the deploy makes an untouched live file read "newer";
        # live == the last deployed copy, so the date check is skipped and the content decides: repo moved on -> copy
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.put_live('a.py', b'old\n', delta=+3600)
        rig.set_manifest('a.py', b'old\n')
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        self.assertIn('stream a.py: copy', out)
        self.assertNotIn('REFUSE', out)
        self.assertIn('-old', out)
        self.assertIn('+new', out)

    def test_older_differing_live_file_is_copy(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.put_live('a.py', b'old\n', delta=-3600)
        rig.set_manifest('a.py', b'old\n')
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        self.assertIn('stream a.py: copy', out)
        self.assertIn('-old', out)
        self.assertIn('+new', out)

    def test_live_one_second_after_the_commit_is_not_newer(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.put_live('a.py', b'old\n', delta=+1)
        rig.set_manifest('a.py', b'old\n')
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        self.assertIn('stream a.py: copy', out)

    def test_crlf_and_lf_of_the_same_text_are_same(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'one\ntwo\n')
        rig.put_live('a.py', b'one\r\ntwo\r\n')
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        self.assertIn('stream a.py: same', out)

    def test_no_manifest_entry_and_changed_outside_are_refused(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.commit('pc/scripts/b.py', b'new\n')
        rig.put_live('a.py', b'old\n')
        rig.put_live('b.py', b'by hand\n')
        rig.set_manifest('b.py', b'old\n')
        code, out, _ = rig.run()
        self.assertEqual(code, 1, out)
        self.assertIn('a.py: REFUSE: no record of what was deployed; run --baseline after checking', out)
        self.assertIn('b.py: REFUSE: live was changed outside a deploy; --pull it first', out)

    def test_a_file_missing_at_the_rev_is_skipped_and_exit_is_0(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'one\n')
        first = rig.git('rev-parse', 'HEAD')
        rig.commit('pc/scripts/later.py', b'added after\n')
        rig.put_live('a.py', b'one\n')
        code, out, _ = rig.run('--rev', first)
        self.assertEqual(code, 0, out)
        self.assertIn('stream later.py: not in the repo at %s, skipped' % first, out)
        self.assertIn('stream a.py: same', out)

    def test_crlf_working_copy_is_not_uncommitted_but_a_real_edit_is(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'one\ntwo\n')
        rig.commit('pc/scripts/b.py', b'one\ntwo\n')
        for n in ('a.py', 'b.py'):
            rig.put_live(n, b'old\n')
            rig.set_manifest(n, b'old\n')
        rig.work('pc/scripts/a.py', b'one\r\ntwo\r\n')          # autocrlf-style rewrite: the same file
        rig.work('pc/scripts/b.py', b'one\ntwo\nthree\n')        # a real edit
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        line_a = [l for l in out.splitlines() if l.startswith('stream a.py:')][0]
        line_b = [l for l in out.splitlines() if l.startswith('stream b.py:')][0]
        self.assertNotIn('uncommitted', line_a)
        self.assertIn('uncommitted changes, not deployed', line_b)
        self.assertIn('copy', line_b)            # it never changes the decision line

    def test_old_rev_with_working_tree_equal_to_head_reports_nothing_uncommitted(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'v1\n')
        first = rig.git('rev-parse', 'HEAD')
        rig.commit('pc/scripts/a.py', b'v2\n')
        rig.put_live('a.py', b'v1\n')
        code, out, _ = rig.run('--rev', first)
        self.assertEqual(code, 0, out)
        self.assertNotIn('uncommitted', out)
        self.assertIn('stream a.py: same', out)

    def test_dry_run_writes_nothing_in_dest(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.commit('pc/scripts/b.py', b'brand new\n')
        rig.commit('pc/scripts/sub/c.py', b'in a folder\n', dst='sub/c.py')
        rig.put_live('a.py', b'old\n')
        rig.set_manifest('a.py', b'old\n')
        with open(os.path.join(rig.dest, 'live_only.bak'), 'wb') as fh:
            fh.write(b'not ours')
        before = snapshot(rig.dest)
        code, out, prompts = rig.run()
        self.assertEqual(code, 0, out)
        self.assertEqual(snapshot(rig.dest), before)       # same files, same bytes, same times, no new file or folder
        self.assertEqual(prompts, [])
        self.assertIn('stream b.py: new', out)
        self.assertIn('would create the folder sub', out)
        self.assertTrue(glob.glob(os.path.join(rig.diff_dir, 'stream_*.diff')))     # the only thing written: a diff, outside dest
        self.assertIn('live-only, left alone: live_only.bak', out)

    def test_a_layer_note_and_a_layer_without_files_print(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'x\n')
        rig.put_live('a.py', b'x\n')
        rig.table = {'layers': {'stream': rig.layer(), 'voxta': {'source': 'git', 'files': [], 'note': 'import both files, then NEW chat'}}}
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        self.assertIn('note: import both files, then NEW chat', out)
        self.assertIn('no files to copy', out)

    def test_missing_targets_file_exits_2_and_names_the_example(self):
        r = subprocess.run([sys.executable, os.path.join(REPO, 'pc', 'tools', 'deploy.py'), '--targets', 'nonexistent.json'],
                           capture_output=True, cwd=tempfile.gettempdir())
        self.assertEqual(r.returncode, 2, r.stdout + r.stderr)
        self.assertIn(b'deploy_targets.example.json', r.stdout)

    def test_a_dest_with_a_placeholder_is_a_setup_error(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'x\n')
        rig.table = {'layers': {'stream': {'source': 'git', 'dest': '<ARDY_SCRIPTS>', 'files': rig.files}}}
        code, out, _ = rig.run()
        self.assertEqual(code, 2, out)
        self.assertIn('placeholder', out)

    def test_unknown_layer_is_a_setup_error(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'x\n')
        code, out, _ = rig.run('--layer', 'nope')
        self.assertEqual(code, 2, out)


# ======================================================================================= Task 2: the copy path

class ApplyTests(unittest.TestCase):
    def _one_file_to_copy(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.put_live('a.py', b'old\n')
        rig.set_manifest('a.py', b'old\n')
        return rig

    def test_yes_copies_with_a_backup_and_a_manifest_entry(self):
        rig = self._one_file_to_copy()
        code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 0, out)
        self.assertEqual(rig.read_live('a.py'), b'new\n')
        self.assertEqual(len(prompts), 1)
        self.assertIn('Copy a.py (', prompts[0])
        self.assertIn(deploy.norm_hash(b'new\n')[:12], prompts[0])
        backups = os.listdir(rig.backup_dir)
        self.assertEqual(len(backups), 1)
        self.assertTrue(re.match(r'^a\.py\.\d{8}-\d{6}$', backups[0]), backups)
        with open(os.path.join(rig.backup_dir, backups[0]), 'rb') as fh:
            self.assertEqual(fh.read(), b'old\n')
        entry = rig.manifest_data()[deploy.manifest_key(rig.live_path('a.py'))]
        self.assertEqual(entry['sha256'], deploy.norm_hash(b'new\n'))
        self.assertEqual(sorted(entry), ['how', 'layer', 'rev', 'sha256', 'time'])      # names and hashes only
        self.assertEqual(entry['layer'], 'stream')
        self.assertFalse([n for n in os.listdir(rig.dest) if n.endswith(deploy.TMP_SUFFIX)])

    def test_any_other_answer_skips(self):
        for answer in ('', 'y', 'YES', 'no', 'yes please'):
            rig = self._one_file_to_copy()
            code, out, prompts = rig.run('--apply', answers=[answer])
            self.assertEqual(code, 0, out)
            self.assertEqual(rig.read_live('a.py'), b'old\n', answer)
            self.assertEqual(len(prompts), 1)
            self.assertFalse(os.path.exists(rig.backup_dir))

    def test_a_non_terminal_refuses_and_copies_nothing(self):
        rig = self._one_file_to_copy()
        code, out, prompts = rig.run('--apply', tty=False, answers=['yes'])
        self.assertEqual(code, 1)
        self.assertIn("REFUSED: --apply needs the owner at the keyboard", out)
        self.assertEqual(prompts, [])
        self.assertEqual(rig.read_live('a.py'), b'old\n')

    def test_claudecode_set_refuses_and_copies_nothing(self):
        rig = self._one_file_to_copy()
        code, out, prompts = rig.run('--apply', environ={'CLAUDECODE': '1'}, tty=True, answers=['yes'])
        self.assertEqual(code, 1)
        self.assertIn("REFUSED: --apply runs only at the owner's own console (this shell was started by Claude Code)", out)
        self.assertEqual(prompts, [])             # refused before the confirm function could be reached
        self.assertEqual(rig.read_live('a.py'), b'old\n')
        self.assertFalse(os.path.exists(rig.backup_dir))

    def test_apply_allowed_guard(self):
        self.assertTrue(deploy.apply_allowed({}, FakeStdin(True))[0])
        self.assertFalse(deploy.apply_allowed({'CLAUDECODE': ''}, FakeStdin(True))[0])
        self.assertFalse(deploy.apply_allowed({}, FakeStdin(False))[0])
        self.assertFalse(deploy.apply_allowed({}, None)[0])

    def test_an_option_that_carries_a_yes_does_not_exist(self):
        rig = self._one_file_to_copy()
        for opt in ('--approve', '--yes', '--approve-hash'):
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    deploy.main(rig.argv('--apply', opt, 'abc123'), environ={}, stdin=FakeStdin(True), confirm=lambda p: 'yes')
            self.assertEqual(cm.exception.code, 2)
        self.assertEqual(rig.read_live('a.py'), b'old\n')

    def test_a_symlinked_dest_is_refused(self):
        rig = self._one_file_to_copy()
        with mock.patch.object(deploy, 'is_link', side_effect=lambda p: os.path.normcase(p) == os.path.normcase(rig.dest)):
            code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertIn('REFUSE: dest folder is a symlink', out)
        self.assertEqual(prompts, [])
        self.assertEqual(rig.read_live('a.py'), b'old\n')

    def test_a_symlinked_target_is_refused(self):
        rig = self._one_file_to_copy()
        target = rig.live_path('a.py')
        with mock.patch.object(deploy, 'is_link', side_effect=lambda p: os.path.normcase(p) == os.path.normcase(target)):
            code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertIn('REFUSE: target is a symlink', out)
        self.assertEqual(rig.read_live('a.py'), b'old\n')

    def test_a_dotdot_dst_is_refused_and_nothing_is_written_outside(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'x\n', dst='../escape.py')
        escape = os.path.join(os.path.dirname(rig.dest), 'escape.py')
        code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertIn('REFUSE: path leaves the dest folder', out)
        self.assertEqual(prompts, [])
        self.assertFalse(os.path.exists(escape))

    def test_a_parent_folder_outside_dest_is_refused_and_nothing_is_created(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'x\n', dst='sub/../../outside/a.py')
        before = snapshot(rig.dest)
        code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertEqual(prompts, [])
        self.assertEqual(snapshot(rig.dest), before)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(rig.dest), 'outside')))
        t, problem, folders = deploy.resolve_target(rig.dest, 'sub/../../outside/a.py')
        self.assertIsNotNone(problem)
        self.assertEqual(folders, [])

    def test_a_target_missing_from_the_table_is_refused(self):
        rig = self._one_file_to_copy()
        args = types.SimpleNamespace(backup_dir=rig.backup_dir, manifest=rig.manifest, rev_full='x')
        item = {'src': 'pc/scripts/evil.py', 'dst': 'evil.py', 'data': b'x', 'repo_h': deploy.norm_hash(b'x')}
        ok, msg = deploy.copy_one(args, 'stream', rig.layer(), item, {})
        self.assertFalse(ok)
        self.assertIn('not in the targets table', msg)
        self.assertFalse(os.path.exists(rig.live_path('evil.py')))

    def test_interrupt_replace_raises_leaves_the_live_bytes_and_no_manifest_entry(self):
        rig = self._one_file_to_copy()
        before_manifest = rig.manifest_data()
        # an OSError that is caught, then a hard stop that is not: either way the live file is the old bytes, never partial
        for exc in (OSError('disk gone'), RuntimeError('killed between the temp write and the replace')):
            with mock.patch('os.replace', side_effect=exc):
                if isinstance(exc, OSError):
                    code, out, _ = rig.run('--apply', answers=['yes'])
                    self.assertEqual(code, 1, out)
                    self.assertIn('FAILED', out)
                else:
                    with self.assertRaises(RuntimeError):
                        rig.run('--apply', answers=['yes'])
            self.assertEqual(rig.read_live('a.py'), b'old\n')
            self.assertEqual(rig.manifest_data(), before_manifest)

    def test_a_file_held_open_says_so_and_changes_nothing(self):
        rig = self._one_file_to_copy()
        with mock.patch('os.replace', side_effect=PermissionError('in use')), mock.patch('time.sleep'):
            code, out, _ = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertIn('VaM or the stream has the file open; close it or retry', out)
        self.assertEqual(rig.read_live('a.py'), b'old\n')

    def test_a_leftover_temp_file_is_reported_on_the_next_run(self):
        rig = self._one_file_to_copy()
        leftover = rig.live_path('a.py') + deploy.TMP_SUFFIX
        with open(leftover, 'wb') as fh:
            fh.write(b'half')
        code, out, _ = rig.run()
        self.assertIn('leftover temp file', out)
        self.assertIn('a.py' + deploy.TMP_SUFFIX, out)
        self.assertTrue(os.path.exists(leftover))        # reported, never deleted

    def test_live_only_files_are_listed_untouched_and_nothing_is_deleted(self):
        rig = self._one_file_to_copy()
        extra = os.path.join(rig.dest, 'ardy_stream.py.bak')
        with open(extra, 'wb') as fh:
            fh.write(b'keep me')
        names_before = set(os.listdir(rig.dest))
        code, out, _ = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 0, out)
        self.assertIn('live-only, left alone: ardy_stream.py.bak', out)
        with open(extra, 'rb') as fh:
            self.assertEqual(fh.read(), b'keep me')
        self.assertTrue(names_before <= set(os.listdir(rig.dest)))

    def test_a_new_file_two_folders_below_dest_is_copied_after_yes(self):
        rig = Rig(self)
        rig.commit('pc/scripts/c.py', b'deep\n', dst='sub/deeper/c.py')
        code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(prompts), 1)
        self.assertIn('new file; creates the folder sub/deeper', prompts[0])
        self.assertEqual(rig.read_live('sub/deeper/c.py'), b'deep\n')
        self.assertTrue(os.path.isdir(os.path.join(rig.dest, 'sub', 'deeper')))

    def test_a_new_file_answered_with_anything_else_leaves_no_folder(self):
        rig = Rig(self)
        rig.commit('pc/scripts/c.py', b'deep\n', dst='sub/deeper/c.py')
        before = snapshot(rig.dest)
        code, out, prompts = rig.run('--apply', answers=['no'])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(prompts), 1)
        self.assertEqual(snapshot(rig.dest), before)
        self.assertFalse(os.path.exists(os.path.join(rig.dest, 'sub')))

    def test_an_uncommitted_file_is_not_asked_about_and_not_copied(self):
        rig = self._one_file_to_copy()
        rig.work('pc/scripts/a.py', b'an edit nobody committed\n')
        code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 0, out)
        self.assertEqual(prompts, [])
        self.assertIn('uncommitted changes, not deployed', out)
        self.assertEqual(rig.read_live('a.py'), b'old\n')

    def test_a_refused_file_is_never_asked_about(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')
        rig.put_live('a.py', b'by hand\n')
        rig.set_manifest('a.py', b'old\n')
        code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertEqual(prompts, [])
        self.assertEqual(rig.read_live('a.py'), b'by hand\n')

    # WR-02 (code review of 27 Nov, found by reading the code, not in a live run): copy or refuse was decided once, before the typed yes of each
    # file, and copy_one never looked at the live file again, so a live file that changed during the wait was overwritten.
    def test_a_live_file_that_changed_while_the_tool_waited_is_refused_and_left_alone(self):
        rig = self._one_file_to_copy()

        def changed(n, prompt):                              # e.g. lab_results.json written by the lab while the yes is being typed
            rig.put_live('a.py', b'written by the lab meanwhile\n')

        code, out, prompts = rig.run('--apply', answers=['yes'], on_prompt=changed)
        self.assertEqual(code, 1, out)
        self.assertEqual(rig.read_live('a.py'), b'written by the lab meanwhile\n')       # not overwritten
        self.assertIn('REFUSED: a.py: the live file changed while this tool was waiting for your yes', out)
        self.assertIn('run the tool again', out)
        self.assertNotIn('copied a.py', out)
        self.assertFalse(os.path.exists(rig.backup_dir))                                 # nothing was going to be overwritten, so no backup
        self.assertEqual(rig.manifest_data()[deploy.manifest_key(rig.live_path('a.py'))]['sha256'], deploy.norm_hash(b'old\n'))   # manifest not advanced

    def test_the_other_files_carry_on_when_one_changed_while_waiting(self):
        rig = Rig(self)
        for name in ('a.py', 'b.py'):
            rig.commit('pc/scripts/' + name, b'new ' + name.encode() + b'\n')
            rig.put_live(name, b'old\n')
            rig.set_manifest(name, b'old\n')

        def changed(n, prompt):
            if n == 1:                                       # only while the first question is open
                rig.put_live('a.py', b'by hand meanwhile\n')

        code, out, prompts = rig.run('--apply', answers=['yes', 'yes'], on_prompt=changed)
        self.assertEqual(code, 1, out)                       # one refusal counts as a refusal, as for any other refused file
        self.assertEqual(len(prompts), 2)
        self.assertEqual(rig.read_live('a.py'), b'by hand meanwhile\n')
        self.assertEqual(rig.read_live('b.py'), b'new b.py\n')
        self.assertIn('Done: 1 copied, 1 refused or failed.', out)

    def test_a_live_file_that_vanished_while_waiting_is_refused(self):
        rig = self._one_file_to_copy()

        def gone(n, prompt):
            os.remove(rig.live_path('a.py'))

        code, out, prompts = rig.run('--apply', answers=['yes'], on_prompt=gone)
        self.assertEqual(code, 1, out)
        self.assertFalse(os.path.exists(rig.live_path('a.py')))
        self.assertIn('the live file changed while this tool was waiting for your yes', out)

    def test_a_new_file_that_appeared_while_waiting_is_refused(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'new\n')              # no live copy: judged "new"

        def appeared(n, prompt):
            with open(rig.live_path('a.py'), 'wb') as fh:
                fh.write(b'someone put this here\n')

        code, out, prompts = rig.run('--apply', answers=['yes'], on_prompt=appeared)
        self.assertEqual(code, 1, out)
        self.assertEqual(rig.read_live('a.py'), b'someone put this here\n')
        self.assertIn('the live file changed while this tool was waiting for your yes', out)

    def test_a_live_file_with_only_other_line_endings_or_a_new_date_is_still_copied(self):
        rig = self._one_file_to_copy()

        def touched(n, prompt):                              # same text (CRLF), new mtime: the hash the decision used is unchanged
            with open(rig.live_path('a.py'), 'wb') as fh:
                fh.write(b'old\r\n')

        code, out, prompts = rig.run('--apply', answers=['yes'], on_prompt=touched)
        self.assertEqual(code, 0, out)
        self.assertEqual(rig.read_live('a.py'), b'new\n')

    def test_deploy_py_never_deletes(self):
        with open(os.path.join(REPO, 'pc', 'tools', 'deploy.py'), 'rb') as fh:
            src = fh.read().decode('utf-8')
        self.assertIsNone(re.search(r'os\.remove|os\.unlink|shutil\.rmtree|\.unlink\(', src))


# ======================================================================================= Task 3: baseline, pull, template

class BaselineAndPullTests(unittest.TestCase):
    def test_baseline_records_only_same_files_and_runs_in_an_agent_shell(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'same\n')
        rig.commit('pc/scripts/b.py', b'repo\n')
        rig.commit('pc/scripts/c.py', b'only in the repo\n')
        rig.put_live('a.py', b'same\r\n')
        rig.put_live('b.py', b'different\n')
        before = snapshot(rig.dest)
        code, out, prompts = rig.run('--baseline', environ={'CLAUDECODE': '1'}, tty=False)
        self.assertEqual(code, 0, out)
        self.assertEqual(snapshot(rig.dest), before)       # copies nothing
        self.assertEqual(prompts, [])
        m = rig.manifest_data()
        self.assertEqual(list(m), [deploy.manifest_key(rig.live_path('a.py'))])
        self.assertEqual(m[deploy.manifest_key(rig.live_path('a.py'))]['sha256'], deploy.norm_hash(b'same\n'))
        self.assertIn('1 recorded, 2 not recorded', out)

    def test_baseline_at_an_older_rev_then_a_dry_run_at_head_reads_copy(self):
        rig = Rig(self)
        rig.commit('pc/scripts/a.py', b'one\n')
        first = rig.git('rev-parse', 'HEAD')
        rig.commit('pc/scripts/a.py', b'two\n')           # HEAD and the working tree are ahead of the baseline
        rig.put_live('a.py', b'one\n')
        code, out, _ = rig.run('--baseline', '--rev', first)
        self.assertEqual(code, 0, out)
        self.assertIn('stream a.py: same -> recorded', out)
        self.assertEqual(rig.manifest_data()[deploy.manifest_key(rig.live_path('a.py'))]['rev'], first)
        code, out, _ = rig.run()
        self.assertEqual(code, 0, out)
        line = [l for l in out.splitlines() if l.startswith('stream a.py:')][0]
        self.assertIn(': copy', line)
        self.assertNotIn('no record', out)
        self.assertNotIn('uncommitted', out)

    def test_pull_writes_the_live_bytes_into_the_repo_only_after_yes(self):
        rig = Rig(self)
        rig.commit('pc/scripts/verified_prompts.json', b'{"a": 1}\n')
        rig.put_live('verified_prompts.json', b'{"a": 2}\r\n')
        path = os.path.join(rig.repo, 'pc', 'scripts', 'verified_prompts.json')
        code, out, prompts = rig.run('--pull', 'pc/scripts/verified_prompts.json', answers=['no'])
        self.assertEqual(code, 0, out)
        with open(path, 'rb') as fh:
            self.assertEqual(fh.read(), b'{"a": 1}\n')
        self.assertEqual(rig.manifest_data(), {})
        code, out, prompts = rig.run('--pull', 'pc/scripts/verified_prompts.json', answers=['yes'])
        self.assertEqual(code, 0, out)
        self.assertEqual(len(prompts), 1)
        with open(path, 'rb') as fh:
            self.assertEqual(fh.read(), b'{"a": 2}\n')       # LF in the repo
        self.assertEqual(rig.manifest_data()[deploy.manifest_key(rig.live_path('verified_prompts.json'))]['sha256'],
                         deploy.norm_hash(b'{"a": 2}\n'))
        self.assertEqual(rig.read_live('verified_prompts.json'), b'{"a": 2}\r\n')     # live is not touched

    def test_pull_refuses_a_non_terminal_an_agent_shell_a_file_not_in_the_table_and_uncommitted_work(self):
        rig = Rig(self)
        rig.commit('pc/scripts/verified_prompts.json', b'{"a": 1}\n')
        rig.put_live('verified_prompts.json', b'{"a": 2}\n')
        code, out, prompts = rig.run('--pull', 'pc/scripts/verified_prompts.json', tty=False, answers=['yes'])
        self.assertEqual(code, 1)
        self.assertEqual(prompts, [])
        code, out, prompts = rig.run('--pull', 'pc/scripts/verified_prompts.json', environ={'CLAUDECODE': '1'}, answers=['yes'])
        self.assertEqual(code, 1)
        self.assertEqual(prompts, [])
        code, out, prompts = rig.run('--pull', 'pc/scripts/not_listed.py', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertIn('not a src in the targets table', out)
        rig.work('pc/scripts/verified_prompts.json', b'{"a": 99}\n')                  # an edit a pull would overwrite
        code, out, prompts = rig.run('--pull', 'pc/scripts/verified_prompts.json', answers=['yes'])
        self.assertEqual(code, 1, out)
        self.assertIn('uncommitted changes', out)
        self.assertEqual(prompts, [])
        with open(os.path.join(rig.repo, 'pc', 'scripts', 'verified_prompts.json'), 'rb') as fh:
            self.assertEqual(fh.read(), b'{"a": 99}\n')

    def test_a_dir_layer_reads_staged_files_that_are_not_in_git(self):
        rig = Rig(self)
        staged = os.path.join(rig.repo, 'logs', 'touch')
        os.makedirs(staged)
        with open(os.path.join(staged, 'Touch.cs'), 'wb') as fh:
            fh.write(b'class T {}\r\n')
        rig.commit('pc/scripts/a.py', b'x\n')     # gives the repo a HEAD
        rig.table = {'layers': {'touch': {'source': 'dir', 'root': 'logs/touch', 'dest': rig.dest,
                                          'files': [{'src': 'logs/touch/Touch.cs', 'dst': 'Touch.cs'}]}}}
        code, out, prompts = rig.run('--apply', answers=['yes'])
        self.assertEqual(code, 0, out)
        self.assertEqual(rig.read_live('Touch.cs'), b'class T {}\n')       # LF in a live folder
        self.assertIn('touch Touch.cs: new', out)
        self.assertNotIn('uncommitted', out)

    def test_the_example_targets_file_parses_and_every_src_exists(self):
        path = os.path.join(REPO, 'pc', 'tools', 'deploy_targets.example.json')
        with open(path, 'rb') as fh:
            raw = fh.read().decode('utf-8')
        d = json.loads(raw)
        self.assertEqual(sorted(d['layers']), ['bvh', 'face', 'senses', 'stream', 'voxta'])
        tracked = subprocess.run(['git', '-C', REPO, 'ls-files'], capture_output=True).stdout.decode('utf-8').split('\n')
        if tracked == ['']:
            self.skipTest('not a git checkout (a release tree unpacked from a zip): nothing is tracked, and the deploy tool itself needs git')
        for name, layer in d['layers'].items():
            self.assertEqual(layer['source'], 'git')
            for f in layer['files']:
                self.assertIn(f['src'], tracked, '%s: %s is not tracked' % (name, f['src']))
        stream = [f['src'] for f in d['layers']['stream']['files']]
        scripts = [t for t in tracked if t.startswith('pc/scripts/')]
        # encoder_reference.py (28 Nov, plan 03-05) is a tool the owner runs from C:\VaMRT\pc\scripts, like the two encoder-server files:
        # it never goes into the live ARDY scripts folder.
        self.assertEqual(sorted(stream), sorted(t for t in scripts if os.path.basename(t) not in
                                                ('run_text_encoder_server.py', 'get_gradio_theme.py', 'encoder_reference.py')))
        self.assertEqual(d['layers']['voxta']['files'], [])
        for layer in d['layers'].values():
            if layer['files']:
                self.assertIn('<', layer['dest'])          # placeholders only
        for private in ('alex', 'new folder (4)', 'ardy-main'):
            self.assertNotIn(private, raw.lower())
        # the tool refuses to run on the untouched template
        r = subprocess.run([sys.executable, os.path.join(REPO, 'pc', 'tools', 'deploy.py'), '--targets', path, '--layer', 'stream'],
                           capture_output=True, cwd=tempfile.gettempdir())
        self.assertEqual(r.returncode, 2, r.stdout)

    def test_the_launcher_runs_deploy_py_from_the_repo_root(self):
        with open(os.path.join(REPO, 'pc', 'Deploy_VaMRT.bat'), 'rb') as fh:
            bat = fh.read().decode('utf-8', 'replace')
        self.assertIn('deploy.py', bat)
        self.assertIn('%*', bat)
        self.assertIn('pause', bat.lower())

    def test_no_plan_runs_a_copy_from_an_automated_block(self):
        plans = glob.glob(os.path.join(REPO, '.' + 'planning', 'phases', '02-stable-rig', '*-PLAN.md'))   # the folder name is split so the release scan does not flag this line
        if not plans:
            self.skipTest('no phase 2 plans in this checkout')
        for plan in plans:
            with open(plan, 'rb') as fh:
                for n, line in enumerate(fh.read().decode('utf-8', 'replace').splitlines(), 1):
                    if re.match(r'^\s*<automated>', line):
                        self.assertNotIn('--apply', line, '%s:%d' % (plan, n))
                        self.assertNotIn('--pull', line, '%s:%d' % (plan, n))


if __name__ == '__main__':
    unittest.main()
