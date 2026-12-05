"""test_act_unchanged.py - the proof that plan 03-01's rewiring changed nothing she does and nothing the stream prints (D-00f).

Run:  python -m unittest discover -s pc/test -p "test_act_unchanged.py" -v

Why: the second plan check of 28 Nov made this phase's guard work two copies. The first (Deploy R, plans 03-01 and 03-02) only routes every
guard decision through one hook, gsw.fire(name, reason, episode=...), that always says "act"; the switch, its command, its flag and its
lines come later (plan 03-12), so "a refactor and a behaviour change never go out in the same deploy". This test is the evidence that the
first copy is only a rewiring. It reads ardy_stream.py as committed at 0623fb0 (the phase-start commit, live since sitting A) and as it is
now (once the tag phase3-wrap exists: as committed at that tag), replaces every gsw.fire(...) call by True, folds the conditions that
leaves behind, removes the hook's import block, the docstrings and the new helper methods on the ADDED list, and requires the two syntax
trees to be equal. A function on the CHANGED_ON_PURPOSE list is left out of that comparison only when a differential test runs its 0623fb0
version and its new version on the same inputs and gets the same results and the same printed lines. Three doctored copies show that the
comparison can fail.
"Simulated": it reads source text and runs a few pure functions. Nothing here runs ARDY, VaM or Voxta, and nothing is written outside a
temp folder. It needs git and the commit 0623fb0 (a test is skipped, with the reason, when they are missing: never a silent pass).
"""
import ast
import contextlib
import copy
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
SCRIPTS = os.path.join(REPO, "pc", "scripts")
BASE_REV = "0623fb0"        # the phase-start commit
TAG = "phase3-wrap"         # set by plan 03-02: the restructure copy that Deploy R (plan 03-11) copies alone

STREAM = "pc/scripts/ardy_stream.py"
EXTRAS = "pc/scripts/stream_extras.py"      # plan 03-02: the holds and the world link's move rules
MOVE = "pc/scripts/move_control.py"         # plan 03-02: the move driver's rules
WORLD = "pc/scripts/world_moves.py"         # plan 03-02: only its "__main__" block changed (the self-check became a test, research F5)
HOOK = "pc/scripts/guard_switch.py"
LAB = "pc/scripts/ardy_lab.py"

# path -> the names this plan added (new helpers: removed from the subject only) and the functions it changed on purpose (removed from both
# trees; each needs a differential test). Plan 03-02 adds its files to this mapping.
FILES = {
    STREAM: {
        "added": ["Streamer.inverted_detail", "State.peek_fallback"],
        "changed_on_purpose": ["parse_plan"],       # the part-length cap (G15, part_cap): one line split in two, so it needs a differential test
    },
    EXTRAS: {
        "added": ["FreezeHold._sane_why"],          # says why _sane refuses a frame (the hold_sanity reason); read-only, called only inside a reason lambda
        "changed_on_purpose": [],                   # every wrapped site folds back to the base: an extra operand, an "if gsw.fire" around unchanged statements or an expression form
    },
    MOVE: {
        "added": [],
        "changed_on_purpose": [],
    },
    WORLD: {
        "added": [],
        "changed_on_purpose": [],
        "drop_main": True,                          # the "if __name__ == '__main__':" block is left out of both trees: it runs the moved self-check now
    },
}

# The files whose guard decisions go through the hook (world_moves.py, plan 03-02, is compared but has no hook call).
HOOKED = (STREAM, EXTRAS, MOVE)

# The texts the later copy (plans 03-12 and 03-03) adds: its two command words, its two launch flags as written in an add_argument call, its two
# banner prefixes and its would-fire prefix (two leading spaces). None may be in the restructure copy.
MARKERS = ["/guard", "/seed", 'add_argument("--guard"', 'add_argument("--seed"', "Guards:", "Seed:", "  GUARD "]


# --------------------------------------------------------------------------- source at the base and at the subject
def _git(*args):
    try:
        return subprocess.run(["git"] + list(args), cwd=REPO, capture_output=True)
    except OSError as e:
        raise unittest.SkipTest("git is not available (%s)" % e)


def _norm(raw):
    return raw.decode("utf-8").replace("\r\n", "\n")


def base_text(path):
    r = _git("show", "%s:%s" % (BASE_REV, path))
    if r.returncode != 0:
        raise unittest.SkipTest("git show %s:%s failed: %s" % (BASE_REV, path, r.stderr.decode("utf-8", "replace").strip()))
    return _norm(r.stdout)


def tag_exists():
    return _git("rev-parse", "--verify", "--quiet", TAG + "^{commit}").returncode == 0


def subject_text(path):
    """The file as committed at the tag phase3-wrap. Without the tag the test is skipped: these tests prove the state of that tag, and
    today's working files are a later state (30 Nov: a release tree has no history; before 28 Nov the fallback was the working file,
    for the hours before the tag was set)."""
    if tag_exists():
        r = _git("show", "%s:%s" % (TAG, path))
        if r.returncode != 0:
            raise AssertionError("the tag %s exists but %s is not in it: %s" % (TAG, path, r.stderr.decode("utf-8", "replace").strip()))
        return _norm(r.stdout)
    raise unittest.SkipTest("the tag %s is not in this checkout (a release tree has no history): nothing to prove here" % TAG)


# --------------------------------------------------------------------------- the fold
def is_fire(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "fire"
            and isinstance(node.func.value, ast.Name) and node.func.value.id == "gsw")


def _is_const(node, value):
    return isinstance(node, ast.Constant) and node.value is value


def _is_bool_const(node):
    return isinstance(node, ast.Constant) and isinstance(node.value, bool)


class _Fold(ast.NodeTransformer):
    """gsw.fire(...) -> True, then the conditions that leaves behind, bottom up. `changed` says whether this pass did anything."""

    def __init__(self):
        self.changed = False

    def visit_Call(self, node):
        if is_fire(node):
            self.changed = True
            return ast.Constant(value=True)
        return self.generic_visit(node)

    def visit_BoolOp(self, node):
        self.generic_visit(node)
        neutral = isinstance(node.op, ast.And)          # And: True operands drop, a False one decides; Or: the other way round
        decisive = not neutral
        if any(_is_const(v, decisive) for v in node.values):
            self.changed = True
            return ast.Constant(value=decisive)
        kept = [v for v in node.values if not _is_const(v, neutral)]
        if len(kept) == len(node.values):
            return node
        self.changed = True
        if not kept:
            return ast.Constant(value=neutral)
        if len(kept) == 1:
            return kept[0]
        node.values = kept
        return node

    def visit_UnaryOp(self, node):
        self.generic_visit(node)
        if isinstance(node.op, ast.Not) and _is_bool_const(node.operand):
            self.changed = True
            return ast.Constant(value=not node.operand.value)
        return node

    def visit_IfExp(self, node):
        self.generic_visit(node)
        if _is_bool_const(node.test):
            self.changed = True
            return node.body if node.test.value else node.orelse
        return node

    def visit_If(self, node):
        self.generic_visit(node)
        # An "if True:" that has an else-branch is NOT folded: the else is dead code while the hook says act, so dropping it would hide an
        # added else-branch from the proof (plan 03-02: "no else-branch"); left in place the tree differs from the base and is reported.
        if _is_bool_const(node.test) and not (node.test.value and node.orelse):
            self.changed = True
            return node.body if node.test.value else node.orelse     # a list: spliced into the enclosing body ([] drops it)
        return node

    def visit_Assign(self, node):
        self.generic_visit(node)
        if (len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Name)
                and node.targets[0].id == node.value.id):
            self.changed = True
            return None
        return node


def _is_hook_import(node):
    if isinstance(node, ast.Import):
        return any(a.name == "guard_switch" for a in node.names)
    if isinstance(node, ast.ImportFrom):
        return node.module == "guard_switch"
    return False


def drop_hook_import(tree):
    """The hook's import block: the try statement whose body imports guard_switch (with its stand-in), and any plain import of it."""
    keep = []
    for node in tree.body:
        if _is_hook_import(node):
            continue
        if isinstance(node, ast.Try) and any(_is_hook_import(s) for s in node.body):
            continue
        keep.append(node)
    tree.body = keep


def strip_docstrings(tree):
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = node.body
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant) and isinstance(b[0].value.value, str):
                node.body = b[1:] or [ast.Pass()]


def find_def(tree, qualname):
    parts = qualname.split(".")
    body = tree.body
    for cls in parts[:-1]:
        owner = next((n for n in body if isinstance(n, ast.ClassDef) and n.name == cls), None)
        if owner is None:
            return None, None
        body = owner.body
    for n in body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == parts[-1]:
            return n, body
    return None, None


def remove_def(tree, qualname):
    node, body = find_def(tree, qualname)
    if node is None:
        return False
    body.remove(node)
    return True


def _is_main_block(node):
    return (isinstance(node, ast.If) and isinstance(node.test, ast.Compare) and isinstance(node.test.left, ast.Name) and node.test.left.id == "__name__"
            and len(node.test.comparators) == 1 and isinstance(node.test.comparators[0], ast.Constant) and node.test.comparators[0].value == "__main__")


def folded(text, remove=(), drop_main=False):
    """The syntax tree of `text` with the hook's import block gone, every gsw.fire(...) folded, docstrings stripped, the `remove` functions left
    out and (drop_main) the module's "if __name__ == '__main__':" block left out. Raises AssertionError when a name to remove is not there."""
    tree = ast.parse(text)
    drop_hook_import(tree)
    if drop_main:
        tree.body = [n for n in tree.body if not _is_main_block(n)]
    while True:
        f = _Fold()
        tree = f.visit(tree)
        if not f.changed:
            break
    for q in remove:
        if not remove_def(tree, q):
            raise AssertionError("the function %s to leave out of the comparison is not in the file" % q)
    strip_docstrings(tree)
    return tree


def units(tree):
    """[(name, dump)]: one per top-level statement, a class split into its header and one unit per member, so a difference has a name."""
    out = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            head = copy.copy(node)
            head.body = [ast.Pass()]
            out.append((node.name, ast.dump(head)))
            for sub in node.body:
                nm = getattr(sub, "name", None) or "<statement at line %s>" % getattr(sub, "lineno", "?")
                out.append(("%s.%s" % (node.name, nm), ast.dump(sub)))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, ast.dump(node)))
        else:
            out.append(("<module level, line %s>" % getattr(node, "lineno", "?"), ast.dump(node)))
    return out


def first_difference(base_tree, subject_tree):
    """None when the trees are equal, else the name of the first top-level function, class or method that differs."""
    a, b = units(base_tree), units(subject_tree)
    for (na, da), (nb, db) in zip(a, b):
        if da != db:
            return na if na == nb else "%s (against %s)" % (na, nb)
    if len(a) != len(b):
        longer = a if len(a) > len(b) else b
        return "%s (only in one of the two files)" % longer[min(len(a), len(b))][0]
    return None


def compare(base_src, subject_src, added, changed, drop_main=False):
    return first_difference(folded(base_src, remove=changed, drop_main=drop_main), folded(subject_src, remove=list(added) + list(changed), drop_main=drop_main))


# --------------------------------------------------------------------------- the old module, for the differential tests
_OLD = {}


def old_module(path):
    """The 0623fb0 version of a script, written to a temp folder as old_<module>.py and imported from there. sys.path and sys.argv are put back."""
    if path in _OLD:
        return _OLD[path]
    src = base_text(path)
    stem = os.path.splitext(os.path.basename(path))[0]
    folder = tempfile.mkdtemp(prefix="act_unchanged_")
    file = os.path.join(folder, "old_%s.py" % stem)
    with open(file, "w", encoding="utf-8", newline="\n") as f:
        f.write(src)
    saved_path, saved_argv = list(sys.path), sys.argv
    sys.argv = ["x", "--show-warnings"]          # ardy_stream imports without torch when this is set first
    sys.path.insert(0, folder)
    sys.path.insert(1, SCRIPTS)
    try:
        spec = importlib.util.spec_from_file_location("old_" + stem, file)
        mod = importlib.util.module_from_spec(spec)
        sys.modules["old_" + stem] = mod
        spec.loader.exec_module(mod)
    finally:
        sys.path[:] = saved_path
        sys.argv = saved_argv
    _OLD[path] = mod
    return mod


def new_stream():
    saved_argv = sys.argv
    sys.argv = ["x", "--show-warnings"]
    sys.path.insert(0, SCRIPTS)
    try:
        import ardy_stream
        return ardy_stream
    finally:
        sys.argv = saved_argv


def run_captured(fn, *args):
    """(result, printed text) of one call."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        res = fn(*args)
    return res, buf.getvalue()


# --------------------------------------------------------------------------- the checks
class TestFoldedTreesAreEqual(unittest.TestCase):
    def test_each_file_equals_the_base_once_folded(self):
        for path, spec in FILES.items():
            with self.subTest(path=path):
                diff = compare(base_text(path), subject_text(path), spec["added"], spec["changed_on_purpose"], spec.get("drop_main", False))
                self.assertIsNone(diff, "%s differs from %s after folding gsw.fire to True; first difference in: %s" % (path, BASE_REV, diff))

    def test_the_added_names_are_new_and_the_changed_ones_are_old(self):
        for path, spec in FILES.items():
            base, subj = ast.parse(base_text(path)), ast.parse(subject_text(path))
            for q in spec["added"]:
                self.assertIsNotNone(find_def(subj, q)[0], "%s is on the ADDED list but is not in %s" % (q, path))
                self.assertIsNone(find_def(base, q)[0], "%s is on the ADDED list but is already in %s at %s" % (q, path, BASE_REV))
            for q in spec["changed_on_purpose"]:
                self.assertIsNotNone(find_def(subj, q)[0], q + " is on the CHANGED_ON_PURPOSE list but is not in the subject")
                self.assertIsNotNone(find_def(base, q)[0], q + " is on the CHANGED_ON_PURPOSE list but is not in the base")

    def test_every_changed_on_purpose_function_has_a_differential_test(self):
        names = [n for n in dir(TestDifferential) if n.startswith("test_")]
        for path, spec in FILES.items():
            for q in spec["changed_on_purpose"]:
                want = q.replace(".", "_")
                self.assertTrue(any("differential" in n and want in n for n in names),
                                "%s (%s) is changed on purpose but no test named *differential*%s* exists" % (q, path, want))

    def test_the_hook_is_wired_into_the_subject(self):
        for path in HOOKED:
            src = subject_text(path)
            self.assertIn("import guard_switch as gsw", src, path + " does not import the hook")
            self.assertGreaterEqual(sum(1 for n in ast.walk(ast.parse(src)) if is_fire(n)), 1, "no gsw.fire call in " + path)


class TestTheProofCanFail(unittest.TestCase):
    """A comparison that cannot fail proves nothing: the same comparison on three doctored copies of the subject must report a difference."""

    def setUp(self):
        self.base = base_text(STREAM)
        self.subject = subject_text(STREAM)
        self.spec = FILES[STREAM]

    def _diff(self, text):
        return compare(self.base, text, self.spec["added"], self.spec["changed_on_purpose"])

    def _doctor(self, old, new):
        self.assertEqual(1, self.subject.count(old), "the anchor text for the doctored copy is not found exactly once: " + old)
        return self.subject.replace(old, new, 1)

    def test_the_undoctored_subject_passes(self):
        self.assertIsNone(self._diff(self.subject))

    def test_a_changed_print_text_is_found(self):
        doctored = self._doctor("still upside down: dropping that motion and going back to standing.",
                                "still upside down: dropping the motion and going back to standing.")
        self.assertEqual("worker", self._diff(doctored))

    def test_a_changed_condition_operand_that_is_not_the_hook_is_found(self):
        doctored = self._doctor("if not args.allow_inverted and streamer.is_inverted(merged)",
                                "if args.allow_inverted and streamer.is_inverted(merged)")
        self.assertEqual("worker", self._diff(doctored))

    def test_an_else_branch_under_a_wrapped_condition_is_found(self):
        doctored = self._doctor("            time.sleep(0.2)\n            continue\n        blocked = 0\n",
                                "            time.sleep(0.2)\n            continue\n        else:\n            pass\n        blocked = 0\n")
        self.assertEqual("worker", self._diff(doctored))

    def test_a_changed_comparison_in_front_of_a_hook_operand_is_found(self):
        doctored = self._doctor("if run_n >= args.run_chunks and gsw.fire(", "if run_n > args.run_chunks and gsw.fire(")
        self.assertEqual("worker", self._diff(doctored))

    def test_a_hook_that_is_not_folded_away_is_found(self):
        # a call to a different object than gsw is not the hook: it must not fold
        doctored = self._doctor("and gsw.fire('upside_down'", "and other.fire('upside_down'")
        self.assertEqual("worker", self._diff(doctored))


class TestTheProofCanFailOnTheOtherFiles(unittest.TestCase):
    """Plan 03-02: the same comparison on doctored copies of stream_extras.py (the holds and the world link) must report a difference."""

    def setUp(self):
        self.base = base_text(EXTRAS)
        self.subject = subject_text(EXTRAS)
        self.spec = FILES[EXTRAS]

    def _diff(self, text):
        return compare(self.base, text, self.spec["added"], self.spec["changed_on_purpose"])

    def _doctor(self, old, new):
        self.assertEqual(1, self.subject.count(old), "the anchor text for the doctored copy is not found exactly once: " + old)
        return self.subject.replace(old, new, 1)

    def test_the_undoctored_subject_passes(self):
        self.assertIsNone(self._diff(self.subject))

    def test_a_changed_print_text_is_found(self):
        doctored = self._doctor("holding the pose she settled into instead", "holding the pose she settled in instead")
        self.assertEqual("FreezeHold.observe", self._diff(doctored))

    def test_a_hook_that_is_not_folded_away_is_found(self):
        doctored = self._doctor("gsw.fire('seat_hold'", "other.fire('seat_hold'")
        self.assertEqual("FreezeHold.observe", self._diff(doctored))

    def test_a_changed_comparison_in_front_of_a_hook_operand_is_found(self):
        doctored = self._doctor("if self.lie_top is not None and self.lie_top > 0.05 and gsw.fire('bed_raise'",
                                "if self.lie_top is not None and self.lie_top > 0.5 and gsw.fire('bed_raise'")
        self.assertEqual("FreezeHold.observe", self._diff(doctored))

    def test_a_filter_operand_that_is_not_the_hook_is_found(self):
        doctored = self._doctor("> 0.4 or not gsw.fire('staging_skip'", "> 0.4 or not other.fire('staging_skip'")
        self.assertEqual("WorldLink.go_to_vam", self._diff(doctored))

    def test_an_else_branch_under_a_wrapped_statement_is_found(self):
        doctored = self._doctor("            best_score, best_frame, best_k, best_n = self.best\n",
                                "                else:\n                    pass\n            best_score, best_frame, best_k, best_n = self.best\n")
        self.assertEqual("FreezeHold.observe", self._diff(doctored))


class TestTheProofCanFailOnWorldMoves(unittest.TestCase):
    """Plan 03-02: world_moves.py is compared with its "__main__" block left out: a change anywhere else is reported, one inside it is not."""

    def setUp(self):
        self.base = base_text(WORLD)
        self.subject = subject_text(WORLD)

    def _diff(self, text):
        return compare(self.base, text, [], [], True)

    def test_the_undoctored_subject_passes(self):
        self.assertIsNone(self._diff(self.subject))
        self.assertIsNotNone(ast.parse(self.subject))

    def test_a_changed_text_outside_the_main_block_is_found(self):
        anchor = "she is already within reach"
        self.assertEqual(2, self.subject.count(anchor))
        self.assertEqual("move_for", self._diff(self.subject.replace(anchor, "she is within reach", 1)))

    def test_the_main_block_is_the_only_thing_that_may_differ(self):
        self.assertIn('if __name__ == "__main__":', self.subject)
        extra = self.subject + "\nif __name__ == '__main__':\n    print('anything')\n"
        self.assertIsNone(self._diff(extra))                      # a second main block is dropped too: it is the tree outside that must be the base


class TestTheProofCanFailOnTheMoveDriver(unittest.TestCase):
    """Plan 03-02: the same on move_control.py."""

    def setUp(self):
        self.base = base_text(MOVE)
        self.subject = subject_text(MOVE)

    def _diff(self, text):
        return compare(self.base, text, FILES[MOVE]["added"], FILES[MOVE]["changed_on_purpose"])

    def _doctor(self, old, new):
        self.assertEqual(1, self.subject.count(old), "the anchor text for the doctored copy is not found exactly once: " + old)
        return self.subject.replace(old, new, 1)

    def test_the_undoctored_subject_passes(self):
        self.assertIsNone(self._diff(self.subject))

    def test_a_changed_print_text_is_found(self):
        doctored = self._doctor("she is already there", "she is already here")
        self.assertEqual("MoveDriver.goto", self._diff(doctored))

    def test_a_changed_comparison_in_front_of_the_hook_operand_is_found(self):
        doctored = self._doctor("if dist > limit and gsw.fire(", "if dist >= limit and gsw.fire(")
        self.assertEqual("MoveDriver.goto", self._diff(doctored))

    def test_the_hook_is_wired_to_the_four_move_rules(self):
        names = sorted(n.args[0].value for n in ast.walk(ast.parse(self.subject)) if is_fire(n))
        self.assertEqual(["arrival_radius", "move_deadline", "move_limit", "move_settle"], names)


class TestHookShapes(unittest.TestCase):
    """Working out a hook call's arguments must not be able to change anything or raise: constants, names, an attribute or subscript of a
    name, tuples of those, or a lambda (any call, arithmetic or formatting sits inside a lambda)."""

    @staticmethod
    def shape_problem(node):
        if isinstance(node, (ast.Constant, ast.Name)):
            return None
        if isinstance(node, ast.Lambda):
            a = node.args
            if a.args or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg:
                return "a lambda that takes arguments"
            return None
        if isinstance(node, ast.Attribute):
            return None if isinstance(node.value, ast.Name) else "an attribute of something that is not a plain name"
        if isinstance(node, ast.Subscript):
            if isinstance(node.value, ast.Name) and isinstance(node.slice, (ast.Constant, ast.Name)):
                return None
            return "a subscript that is not name[constant or name]"
        if isinstance(node, ast.Tuple):
            for e in node.elts:
                p = TestHookShapes.shape_problem(e)
                if p:
                    return p
            return None
        return "a %s outside a lambda" % type(node).__name__

    def test_every_call_passes_the_name_as_a_string_and_the_rest_in_a_safe_shape(self):
        for path in HOOKED:
            tree = ast.parse(subject_text(path))
            calls = [n for n in ast.walk(tree) if is_fire(n)]
            self.assertGreaterEqual(len(calls), 1, path)
            for c in calls:
                where = "%s: gsw.fire at line %s" % (path, c.lineno)
                self.assertTrue(c.args and isinstance(c.args[0], ast.Constant) and isinstance(c.args[0].value, str), where + ": the first argument is not a string")
                self.assertLessEqual(len(c.args), 3, where)
                for kw in c.keywords:
                    self.assertIn(kw.arg, ("reason", "episode"), where + ": keyword " + str(kw.arg))
                for a in list(c.args[1:]) + [kw.value for kw in c.keywords]:
                    self.assertIsNone(self.shape_problem(a), "%s: %s" % (where, self.shape_problem(a)))

    def test_the_checker_rejects_what_it_should(self):
        for src in ("f(x)", "a + b", "'%s' % n", "a.b.c", "a[b.c]", "(a, f(x))", "[a]", "a if b else c"):
            self.assertIsNotNone(self.shape_problem(ast.parse(src, mode="eval").body), src)
        for src in ("'a'", "None", "x", "a.b", "a['k']", "a[i]", "(a, 'b', c.d)", "lambda: f(x) + 1"):
            self.assertIsNone(self.shape_problem(ast.parse(src, mode="eval").body), src)

    def test_the_hook_module_prints_nothing_and_its_fire_is_return_true(self):
        tree = ast.parse(subject_text(HOOK))
        self.assertEqual([], [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"],
                         "guard_switch.py holds a print call")
        fire, _ = find_def(tree, "fire")
        self.assertIsNotNone(fire)
        body = [s for s in fire.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str))]
        self.assertEqual(1, len(body))
        self.assertIsInstance(body[0], ast.Return)
        self.assertIs(True, body[0].value.value)

    def test_the_added_helpers_print_nothing(self):
        for path, spec in FILES.items():
            tree = ast.parse(subject_text(path))
            for q in spec["added"]:
                node, _ = find_def(tree, q)
                prints = [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "print"]
                self.assertEqual([], prints, q + " holds a print call")


class TestTheRestructureIsPinned(unittest.TestCase):
    """Plan 03-02, Deploy R: once the local tag phase3-wrap exists, exactly the five restructure files of the stream layer differ between
    phase3-prompter (0623fb0 plus only plan 03-14's prompter change, D-29, which went out in its own copy) and it, plus the one offline file that
    plan 03-10 had already added to before this plan began (bvh_replay.py: 211 lines added, none removed, imported by nothing). The plan said
    "exactly five"; the sixth file is plan 03-10's, not part of the restructure, and is named here so that any other file still fails.
    ardy_lab.py and supervisor.py are 0623fb0's and the prompter is phase3-prompter's."""
    FIVE = ["pc/scripts/ardy_stream.py", "pc/scripts/guard_switch.py", "pc/scripts/move_control.py", "pc/scripts/stream_extras.py", "pc/scripts/world_moves.py"]
    OFFLINE = "pc/scripts/bvh_replay.py"

    def setUp(self):
        for tag in ("phase3-prompter", TAG):
            if _git("rev-parse", "--verify", "--quiet", tag + "^{commit}").returncode != 0:
                self.skipTest("the tag %s does not exist (yet): nothing to pin; this test runs once plan 03-02 has set phase3-wrap" % tag)

    def test_exactly_the_restructure_files_differ_from_the_prompter_copy(self):
        import json
        with open(os.path.join(REPO, "pc", "tools", "deploy_targets.example.json"), "r", encoding="utf-8") as f:
            files = [e["src"] for e in json.load(f)["layers"]["stream"]["files"]]
        r = _git("diff", "--name-only", "phase3-prompter", TAG, "--", *files)
        self.assertEqual(0, r.returncode, r.stderr.decode("utf-8", "replace"))
        self.assertEqual(sorted(self.FIVE + [self.OFFLINE]), sorted(r.stdout.decode("utf-8").split()))

    def test_the_sixth_file_is_plan_03_10s_offline_reader_only_added_to_and_imported_by_nothing(self):
        r = _git("diff", "--numstat", "phase3-prompter", TAG, "--", self.OFFLINE)
        self.assertEqual(0, r.returncode, r.stderr.decode("utf-8", "replace"))
        added, removed, _name = r.stdout.decode("utf-8").split()
        self.assertGreater(int(added), 0)
        self.assertEqual("0", removed, "bvh_replay.py has lines removed since phase3-prompter")
        for path in self.FIVE + ["pc/scripts/motion_prompter.py"]:
            self.assertNotIn("bvh_replay", subject_text(path), path + " uses bvh_replay.py")

    def test_the_prompter_the_lab_and_the_supervisor_are_not_touched(self):
        self.assertEqual(0, _git("diff", "--quiet", "phase3-prompter", TAG, "--", "pc/scripts/motion_prompter.py").returncode)
        self.assertEqual(0, _git("diff", "--quiet", BASE_REV, TAG, "--", LAB, "pc/scripts/supervisor.py").returncode)


class TestNothingNewIsVisible(unittest.TestCase):
    def test_the_later_copys_markers_are_absent(self):
        for path in tuple(FILES) + (HOOK,):
            src = subject_text(path)
            for m in MARKERS:
                self.assertNotIn(m, src, "%s holds %r, which belongs to the later copy (plan 03-12 / 03-03)" % (path, m))

    def test_the_lab_is_the_base_byte_for_byte(self):
        self.assertEqual(base_text(LAB), subject_text(LAB), "ardy_lab.py changed since %s (its seed is plan 03-03's, later)" % BASE_REV)


PLAN_LINES = [
    "A person walks. @30 >> A person stands upright.",
    "A person walks. @179 >> A person stands upright.",
    "A person walks. @180 >> A person stands upright.",          # at the cap
    "A person walks. @180.0 >> A person stands upright.",
    "A person walks. @180.5 >> A person stands upright.",
    "A person walks. @181 >> A person stands upright.",          # over it
    "A person walks. @200 >> A person stands upright.",
    "A person dances. @999 >> A person waves. @4.5 >> A person stands upright.",
    "A person walks. @0 >> A person stands upright.",
    "A person walks. >> A person stands upright.",               # no @N: the default applies
    "A person walks. @300 >> A person jogs. @10 >> A person stands still. @181 >> A person stands upright.",
    "A person dances ?? A person sways. @60 >> A person stands upright. [free]",       # a fallback and the free marker
    "A person dances ?? A person sways. @500 >> A person stands upright. [free]",
    "A person walks forward. @400 | 2.5 >> A person stands upright.",
    "A person sits down. @3 >> A person sits.",
    "A person walks.",
    "A person waves. @200",                                                 # a lone part: it is the last, so no cap applies
    "A person walks. @200 --max-move 4 >> A person stands upright.",         # a launch option inside the line (cut by prepare_line)
    "",
    " >> ",
]


class TestDifferential(unittest.TestCase):
    """One test per CHANGED_ON_PURPOSE function: the 0623fb0 version and the new one, same inputs, same results, same printed lines."""

    @staticmethod
    def _pipeline(mod, line, chunk_dur, default):
        """What apply_line does before it makes a plan, up to and including parse_plan."""
        text, free, removed = mod.prepare_line(line)
        text, fallbacks = mod.split_fallbacks(text)
        return (mod.parse_plan(text, chunk_dur, default), free, removed, fallbacks)

    def test_differential_parse_plan(self):
        old, new = old_module(STREAM), new_stream()
        self.assertIsNot(old, new)
        self.assertEqual(180, old.MAX_PART_SECONDS)
        self.assertEqual(180, new.MAX_PART_SECONDS)
        seen = 0
        for line in PLAN_LINES:
            for chunk_dur in (0.89, 0.5, 1.0):
                for default in (2.0, 12.0, 180, 200, 250.5):
                    with self.subTest(line=line, chunk_dur=chunk_dur, default=default):
                        want = run_captured(self._pipeline, old, line, chunk_dur, default)
                        got = run_captured(self._pipeline, new, line, chunk_dur, default)
                        self.assertEqual(want, got)
                        seen += 1
        self.assertGreater(seen, 100)

    def test_differential_parse_plan_cuts_where_it_always_did(self):
        """The inputs above must include the cap itself: parts under, at and over 180 s, and a default of 200 s, give the 0623fb0 chunk counts."""
        old, new = old_module(STREAM), new_stream()
        for mod in (old, new):
            under = mod.parse_plan("A person walks. @30 >> A person stands upright.", 0.89, 12.0)[0][1]
            at = mod.parse_plan("A person walks. @180 >> A person stands upright.", 0.89, 12.0)[0][1]
            over = mod.parse_plan("A person walks. @181 >> A person stands upright.", 0.89, 12.0)[0][1]
            way_over = mod.parse_plan("A person walks. @999 >> A person stands upright.", 0.89, 12.0)[0][1]
            default_200 = mod.parse_plan("A person walks. >> A person stands upright.", 0.89, 200)[0][1]
            self.assertEqual(34, under)
            self.assertEqual(203, at)
            self.assertEqual((at, at, at), (over, way_over, default_200))


if __name__ == "__main__":
    unittest.main()
