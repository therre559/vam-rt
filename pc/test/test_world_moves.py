"""test_world_moves.py - the self-check of world_moves.py (moved here from its "__main__" block by plan 03-02, research F5).

Run:  python -m unittest discover -s pc/test -p "test_world_moves.py" -v      (or:  python pc/scripts/world_moves.py)
Why: running python pc/scripts/world_moves.py failed since 22 Nov: its first assert expected "turns around" in the turn line, but turn_line() has
given the verified in-place pivot ("turn.pivot" in verified_prompts.json, "A person turns on the spot to face the other way.") since then. The
check lived in an "if __name__" block that nothing ran, so nobody saw. It is a test now, with the fixtures WS, W2, W and the cases table
verbatim and the turn wording updated to the verified one.
"Simulated": plain dictionaries for the world. Nothing here runs ARDY, VaM or Voxta, and nothing is written.
"""
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
import world_moves as wm  # noqa: E402

VERIFIED_TURN = "A person turns on the spot to face the other way."     # verified_prompts.json, "turn.pivot"

WS = {"user": {"fwd": 3, "right": 0, "x": 0, "z": 3}, "objects": [{"name": "aptchair", "fwd": 2.0, "right": 1.0, "x": 2.0, "z": 0.0, "yaw_deg": 90.0, "sit": True}]}
W2 = {"user": {"fwd": 3.2, "right": -1.5, "dist": 3.5, "x": 1.0, "z": 4.0}, "objects": [{"name": "cyberpunkbed", "fwd": -1.0, "right": 1.8, "x": -2.0, "z": 0.5}]}
W = {"user": {"fwd": 3.2, "right": -1.5, "dist": 3.5},
     "objects": [{"name": "cyberpunkbed", "fwd": -1.0, "right": 1.8, "sit": True, "lie": True},
                 {"name": "chair", "fwd": 2.0, "right": 2.0, "sit": True}]}
CASES = [
    ("step forward", None, "/walk 0.6"), ("take three steps forward", None, "/walk 1.8"), ("step back", None, "/go -0.6 0"),
    ("back up", None, "/go -1.2 0"), ("take a step to the left", None, "/go 0 -0.6"), ("come here", None, None),
    ("come here", W, "/go"), ("come closer", W, "/go"), ("step closer", W, "/go"), ("walk to the bed", W, "/go -0.7"),
    ("go over to the chair", W, "/go"), ("walk to the window", W, None), ("don't come closer", W, None),
    ("dance for me", W, None), ("sit down", W, None), ("walk forward", None, None), ("come sit next to me", W, "/go"),
    ("step very close to Alex", W2, "/approach 1.0 4.0 0.5"), ("steps closer to him", W2, "/approach 1.0 4.0"),
    ("get right up next to me", W2, "/approach 1.0 4.0 0.5"), ("move close to you", W, "/go"), ("step very close to Alex", None, "/walk 0.6"),
]


class TestSeatPlan(unittest.TestCase):
    def test_sit_down_in_that_chair_walks_to_the_chair_via_a_turn_and_sits(self):
        r = wm.move_for("sit down in that chair", WS)
        self.assertEqual("/approach 2.25 0.0 0", r[0])
        self.assertEqual("sit down", r[2])
        self.assertEqual(wm.turn_line(), r[3][0])                  # 28 Nov, research F5: the verified pivot, not "turns around"
        self.assertEqual(VERIFIED_TURN + " @4 >> A person stands upright.", r[3][0])      # the verified pivot, timed, then back to standing
        self.assertEqual([(3.1, 0.0)], r[4]["via"])
        self.assertEqual({"name": "aptchair", "kind": "seat", "hip_y": 0.54, "seat_y": 0.45}, wm.LAST_SEAT)

    def test_lie_on_the_chair_is_an_approach_to_the_seat_height(self):
        got = wm.move_for("lie on the chair", WS)
        self.assertTrue(got[0].startswith("/approach 2.0 0.0 0.55"), got)

    def test_the_coordinates_of_come_here_the_bed_and_a_step_closer_are_planned(self):
        for request in ("come here", "walk to the bed", "step closer"):
            with self.subTest(request=request):
                self.assertIsNotNone(wm.move_for(request, W2))


class TestCases(unittest.TestCase):
    def test_every_request_plans_what_it_always_did(self):
        for req, world, want in CASES:
            with self.subTest(request=req, world="none" if world is None else "world"):
                got = wm.move_for(req, world)
                line = got[0] if got else None
                if want is None:
                    self.assertIsNone(line, got)
                else:
                    self.assertIsNotNone(line, got)
                    self.assertTrue(line.startswith(want), "%r planned %r, wanted a line starting %r" % (req, got, want))


class TestTheScriptRunsItsOwnCheck(unittest.TestCase):
    def test_running_the_script_exits_0(self):
        # The script's own "__main__" block runs this test module, so this test must not start the script again from inside that run (the first
        # version of this test did, and started processes without end): the child run is marked, and skips this test.
        if os.environ.get("VAMRT_WORLD_MOVES_CHILD"):
            self.skipTest("this is the run python world_moves.py started: it does not start another")
        r = subprocess.run([sys.executable, os.path.join(SCRIPTS, "world_moves.py")], capture_output=True, text=True, timeout=60,
                           env=dict(os.environ, VAMRT_WORLD_MOVES_CHILD="1"))
        self.assertEqual(0, r.returncode, "python world_moves.py exited %s:\n%s\n%s" % (r.returncode, r.stdout[-1500:], r.stderr[-1500:]))
        self.assertIn("OK", r.stderr + r.stdout)


if __name__ == "__main__":
    unittest.main()
