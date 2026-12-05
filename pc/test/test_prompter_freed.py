"""test_prompter_freed.py - plan 03-14 (28 Nov, D-29): the prompter no longer refuses jump or the upside-down family.

Run:  python -m unittest discover -s pc/test -p "test_prompter_freed.py" -v
"Simulated": a fake language model (make_llm patched), a temporary prompt file and no cache. Nothing here calls a model, runs ARDY, VaM
or Voxta, and nothing is written outside the temp folder (the live prompt file and translation cache are never touched).

What it proves (D-29, D-06, D-07, D-04, D-12):
  - validate accepts a line that says jump, handstand, cartwheel or backflip; the furniture words and "she" are handled as before
  - fast_path gives no answer (None) for those requests, so the whole request goes to the model
  - _BLOCKERS matches exactly what the 0623fb0 version matched (the pattern is spelled out, no longer derived from _DECLINE)
  - run_request words a freed request, prints one "(untested: ..." line just before the line, and writes it; a model KEEP stays KEEP
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
import motion_prompter as mp  # noqa: E402

STAND = "A person stands upright."
UNTESTED = "  (untested: "


def run_one(request, model_answer, current=STAND):
    """run_request with a fake model that always answers `model_answer`; returns (printed lines, prompt file text, return value)."""
    with tempfile.TemporaryDirectory() as tmp:
        prompt = os.path.join(tmp, "prompt.txt")
        with open(prompt, "w", encoding="utf-8") as f:
            f.write(current + "\n")
        args = types.SimpleNamespace(
            prompt_file=prompt, model=None, temperature=0.3, dry_run=False, no_fast=False, no_cache=True,
            no_lifetime=False, no_mood=True, no_moves=True, world_file=None, world_right_sign=1.0)
        calls = []

        def fake_llm(msgs):
            calls.append(msgs)
            return model_answer

        buf = io.StringIO()
        with mock.patch.object(mp, "make_llm", return_value=fake_llm), contextlib.redirect_stdout(buf):
            ok = mp.run_request(request, args, "http://fake.invalid/v1", None)
        with open(prompt, "r", encoding="utf-8") as f:
            written = f.read()
    return buf.getvalue().splitlines(), written, ok, calls


class FreedRequests(unittest.TestCase):
    def test_jump_request_is_worded_marked_untested_and_written(self):
        printed, written, ok, calls = run_one("jump up and down", "A person jumps up and down.")
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1, "the request must reach the model whole, not be answered by the fast path")
        self.assertIn("jumps", written)
        marks = [i for i, ln in enumerate(printed) if ln.startswith(UNTESTED)]
        self.assertEqual(len(marks), 1, printed)
        self.assertIn("jumps", printed[marks[0] + 1], "the untested line comes just before the printed prompt line")
        self.assertTrue(printed[marks[0] + 1].startswith("  A person"))

    def test_handstand_request_is_worded_marked_untested_and_written(self):
        printed, written, ok, calls = run_one("do a handstand", "A person does a handstand.")
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1)
        self.assertIn("handstand", written)
        marks = [i for i, ln in enumerate(printed) if ln.startswith(UNTESTED)]
        self.assertEqual(len(marks), 1, printed)
        self.assertIn("handstand", printed[marks[0] + 1])

    def test_ordinary_request_has_no_untested_line(self):
        printed, written, ok, calls = run_one("dance for me", "A person dances. [free]")
        self.assertTrue(ok)
        self.assertFalse([ln for ln in printed if ln.startswith(UNTESTED)], printed)

    def test_models_own_keep_is_left_as_keep(self):
        printed, written, ok, calls = run_one("do a handstand", "KEEP")
        self.assertTrue(ok)
        self.assertEqual(len(calls), 1, "the model is asked, nothing answers for it")
        self.assertTrue([ln for ln in printed if "no change" in ln], printed)
        self.assertEqual(written.strip(), STAND, "nothing is written after a KEEP")
        self.assertFalse([ln for ln in printed if ln.startswith(UNTESTED)], printed)


class ValidateFast(unittest.TestCase):
    def test_validate_accepts_freed_words(self):
        for line in ("A person jumps up and down.", "A person does a handstand.", "A person does a cartwheel.",
                     "A person does a backflip."):
            got, err = mp.validate(line, STAND)
            self.assertIsNotNone(got, f"{line!r} -> {err}")

    def test_validate_still_rejects_furniture_and_repairs_she(self):
        for line in ("A person lies down on a bed.", "A person sits on a couch.", "A person sits on a sofa.",
                     "A person leans on a table.", "A person sits at a desk."):
            got, _ = mp.validate(line, STAND)
            self.assertIsNone(got, line)
        got, _ = mp.validate(mp.repair("She sits down."), STAND)   # repair() turns "She" into "A person", as in the selftest
        self.assertEqual(got, "A person sits down.")

    def test_fast_path_hands_freed_requests_to_the_model(self):
        for req in ("jump", "jump up and down", "jumping jacks", "hop on one foot", "do a handstand", "hand stand", "head stand",
                    "do a cartwheel", "do a backflip", "go upside down", "stand upside down", "stand up and jump",
                    "stand up and do a handstand"):
            self.assertIsNone(mp.fast_path(req, STAND), req)

    def test_fast_path_unchanged_for_ordinary_requests(self):
        self.assertEqual(mp.fast_path("sit down", STAND), "A person sits down. @3 >> A person sits in a chair.")
        self.assertEqual(mp.fast_path("dance for me", STAND), "A person dances. [free]")


def load_old_prompter():
    """The 0623fb0 version of motion_prompter.py as a throw-away module (None when git or the revision is not available)."""
    root = os.path.abspath(os.path.join(HERE, "..", ".."))
    try:
        src = subprocess.run(["git", "show", "0623fb0:pc/scripts/motion_prompter.py"], cwd=root, capture_output=True,
                             check=True).stdout.decode("utf-8")
    except (OSError, subprocess.CalledProcessError):
        return None
    mod = types.ModuleType("motion_prompter_0623fb0")
    mod.__file__ = os.path.join(root, "pc", "scripts", "motion_prompter.py")
    exec(compile(src, "motion_prompter_0623fb0.py", "exec"), mod.__dict__)
    return mod


class BlockersUnchanged(unittest.TestCase):
    """D-04: _BLOCKERS stays exactly what it was, so a mixed request holding a freed word still goes to the model whole."""

    WORDS = ("jump jumps jumping jumped hop hops hopping clap claps clapping flap nod nods nodding smile smiles frown laugh cry wink "
             "blink hug hugs kiss spank handstand headstand cartwheel flip flips flipping flipped somersault look looks glance "
             "stare tilt shake shakes shaking touch squeeze lift raise foot feet leg legs toe toes tiptoe balance lie lying lay "
             "bed couch sofa backward backwards sideways don't never not dance walk sit stand").split() + ["back up", "do not"]

    def test_blockers_match_the_same_words_as_0623fb0(self):
        old = load_old_prompter()
        if old is None:
            self.skipTest("git show 0623fb0 is not available here")
        for w in self.WORDS:
            for text in (w, f"stand and {w}", f"{w} and stand"):
                self.assertEqual(bool(mp._BLOCKERS.search(text)), bool(old._BLOCKERS.search(text)), text)
        self.assertEqual(mp._BLOCKERS.pattern, old._BLOCKERS.pattern)

    def test_strict_mode_still_declines_clap(self):
        old_freedom = mp.FREEDOM
        mp.FREEDOM = False
        try:
            self.assertEqual(mp.fast_path("clap your hands", STAND), "KEEP")
            self.assertIsNone(mp.fast_path("jump for joy", STAND))
        finally:
            mp.FREEDOM = old_freedom


if __name__ == "__main__":
    unittest.main()
