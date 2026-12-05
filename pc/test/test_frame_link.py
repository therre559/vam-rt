"""test_frame_link.py - the three frame-link fixes pulled into phase 02 on 27 Nov after sitting 1 (stream log stream_20261127_161959.log):
  A  a position check before a move: Senses vs where the link puts her (m5: 3.6 m apart after a hand move while she sat)
  B  reset() really resets, and a same-spot refresh keeps a one-pair offset fit (16:35:15 -> 16:35:31)
  C  her facing checks the rotation when the offset is re-learned from one pair (16:34:41: kept -6 deg, her facing said -88)

Run:  python -m unittest discover -s pc/test -p "test_frame_link.py" -v
"Simulated": pure Python on the real FrameFit and the real WorldLink with a fake streamer and move driver in a temp folder; the pairs are
the ones the live log printed. Nothing here runs ARDY, VaM or Voxta (no torch), and nothing is written outside the temp folder.
"""
import math
import os
import re
import sys
import tempfile
import threading
import time
import types
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import stream_extras as sx  # noqa: E402
import world_frame as wf  # noqa: E402

D = math.radians

# ardy (x, z, heading deg) -> vam (x, z, facing deg), as the log printed them (frame link dump lines)
LOG_1627 = [((-0.04, 0.00, -6), (0.00, 0.00, 14)), ((-0.26, 1.38, -5), (0.38, 1.34, 12))]                  # rotated -7  (mirrored)
LOG_1631 = [((10.25, -3.69, 146), (-9.06, -1.38, -140)), ((11.01, -4.77, 147), (-9.93, -2.38, -141))]      # rotated -6
LOG_163540 = [((2.46, -4.95, -107), (0.60, 2.00, -165)), ((1.25, -5.34, -110), (0.25, 0.78, -162))]        # rotated -88
LOG_1652 = [((-0.41, -5.51, 47), (0.11, 0.09, 42)), ((0.53, -4.72, 47), (0.88, 1.05, 41))]                 # rotated -89
LOG_163441 = ((0.66, -3.23, -150), (2.39, 0.26, -122))      # the single pair at 16:34:41, where the link kept -6 and her facing said -88


def add(fit, pair):
    (ax, az, ah), (vx, vz, vh) = pair
    return fit.add_pair((ax, az), D(ah), (vx, vz), D(vh))


def fitted(pairs, known_s=-1.0):
    f = wf.FrameFit(known_s=known_s)
    for p in pairs:
        add(f, p)
    return f


def deg(f):
    return math.degrees(f.theta)


class SignConvention(unittest.TestCase):
    """(a) The relation between her ARDY heading and her VaM facing, derived from the code's own mapping and checked on the logged pairs."""

    def test_heading_maps_as_s_times_h_minus_theta(self):
        # forward at heading h is the vector (sin h, cos h); push a step along it through the link's own ardy_to_vam and read the heading back
        for s in (1.0, -1.0):
            for theta in (-1.5, -0.1, 0.0, 0.7, 2.9):
                f = wf.FrameFit(known_s=s)
                f.s, f.theta, f.tx, f.tz = s, theta, 1.0, -2.0
                for h in (-2.5, -0.4, 0.0, 1.1, 3.0):
                    x0, z0 = f.ardy_to_vam(0.0, 0.0)
                    x1, z1 = f.ardy_to_vam(math.sin(h), math.cos(h))
                    face = math.atan2(x1 - x0, z1 - z0)
                    self.assertAlmostEqual(wf._wrap(face - (s * h - theta)), 0.0, places=9, msg=f"s={s} theta={theta} h={h}")
                    self.assertAlmostEqual(wf._wrap(f.rotation_from_heading(h, face) - theta), 0.0, places=9)

    def test_the_logged_pairs_follow_it(self):
        for name, pairs, theta_logged in (("16:27", LOG_1627, -7), ("16:31", LOG_1631, -6), ("16:35:40", LOG_163540, -88), ("16:52", LOG_1652, -89)):
            f = fitted(pairs)
            self.assertTrue(f.calibrated, name)
            self.assertLess(f.s, 0, name)
            self.assertLess(abs(deg(f) - theta_logged), 1.5, f"{name}: fitted {deg(f):.1f}")
            for (ardy, vam) in pairs:       # the headings are logged to the whole degree: allow 3
                implied = math.degrees(f.rotation_from_heading(D(ardy[2]), D(vam[2])))
                self.assertLess(abs(wf._wrap(D(implied - theta_logged))), D(3.0), f"{name}: facing implies {implied:.1f}")

    def test_the_16_34_41_pair_implies_minus_88(self):
        f = wf.FrameFit(known_s=-1.0)
        f.s = -1.0
        ardy, vam = LOG_163441
        self.assertLess(abs(math.degrees(f.rotation_from_heading(D(ardy[2]), D(vam[2]))) - (-88)), 1.0)

    def test_the_16_34_41_pair_fits_the_16_35_40_frame(self):
        truth = fitted(LOG_163540)
        ardy, vam = LOG_163441
        x, z = truth.ardy_to_vam(ardy[0], ardy[1])
        self.assertLess(math.hypot(x - vam[0], z - vam[1]), 0.05)


class ResetReallyResets(unittest.TestCase):
    """(c) FIX B."""

    def test_reset_then_one_pair_is_not_a_calibrated_frame(self):
        f = fitted(LOG_1631)
        self.assertTrue(f.reanchor())            # first miss: offset re-learned from one pair (16:34:41)
        add(f, LOG_163441)
        self.assertTrue(f.calibrated)
        self.assertTrue(f.reanchor())            # m6 missed again: reanchor() once more ...
        f.reset()                                # ... "second miss in a row: the frame is re-learned from scratch"
        self.assertFalse(f.need_offset)
        add(f, ((2.46, -4.95, -106), (0.60, 2.00, -165)))      # the pair of 16:35:15
        self.assertFalse(f.calibrated, "one pair after a reset must not be a calibrated frame (it was: unmirrored, 0 deg)")
        self.assertFalse(f.need_offset)

    def test_reset_clears_every_flag(self):
        f = fitted(LOG_1631)
        f.reanchor()
        f.reanchored, f.moved_on_screen, f.offset_only, f.rotation_from_facing = True, 3, True, True
        f.facing_turn = (-6.0, -88.0)
        f.reset()
        self.assertEqual((f.need_offset, f.reanchored, f.moved_on_screen, f.offset_only, f.rotation_from_facing, f.facing_turn),
                         (False, False, 0, False, False, None))
        self.assertEqual(f.known_s, -1.0)        # what is a property of the export stays

    def test_after_a_reset_two_points_learn_the_frame_again(self):
        f = fitted(LOG_1631)
        f.reanchor()
        f.reset()
        for p in LOG_163540:
            add(f, p)
        self.assertTrue(f.calibrated)
        self.assertLess(f.s, 0)
        self.assertLess(abs(deg(f) + 88), 1.5)

    def test_a_same_spot_refresh_keeps_a_one_pair_offset_fit(self):
        f = fitted(LOG_1631)
        f.reanchor()
        add(f, LOG_163441)
        self.assertTrue(f.calibrated)
        theta0 = f.theta
        ardy, vam = LOG_163441
        add(f, ((ardy[0] + 0.03, ardy[1] - 0.02, ardy[2]), (vam[0] + 0.04, vam[1] + 0.02, vam[2] + 2)))     # she stood still: another resting pair
        self.assertTrue(f.calibrated, "the refresh switched the one-pair frame off (16:35:15 -> 16:35:31)")
        self.assertAlmostEqual(f.theta, theta0, places=9)
        x, z = f.ardy_to_vam(ardy[0] + 0.03, ardy[1] - 0.02)
        self.assertLess(math.hypot(x - (vam[0] + 0.04), z - (vam[1] + 0.02)), 1e-6)       # and the offset follows the new pair

    def test_a_refresh_of_an_ordinary_two_point_fit_is_as_before(self):
        f = fitted(LOG_163540)
        (ardy, vam) = LOG_163540[0]
        add(f, ((ardy[0] + 0.02, ardy[1], ardy[2]), (vam[0] + 0.01, vam[1], vam[2])))
        self.assertTrue(f.calibrated)
        self.assertEqual(len(f.pairs), 2)


class FacingChecksTheRotation(unittest.TestCase):
    """(d), (e), (g) FIX C, on the frame itself."""

    def _reanchored(self):
        f = fitted(LOG_1631)           # rotated -6, mirrored
        self.assertTrue(f.reanchor())
        return f

    def _pair_facing_off_by(self, f, off_deg, theta0=None):
        """A resting pair at a new spot whose facing implies the kept rotation plus off_deg."""
        theta0 = f.theta if theta0 is None else theta0
        ah = D(-150)
        vh = f.s * ah - (theta0 + D(off_deg))
        return f.add_pair((0.66, -3.23), ah, (2.39, 0.26), vh)

    def test_facing_that_agrees_keeps_the_rotation_and_says_nothing(self):
        for off in (0, 8, -8, 20, -20, 24, -24):
            f = self._reanchored()
            theta0 = f.theta
            self._pair_facing_off_by(f, off)
            self.assertTrue(f.calibrated, off)
            self.assertEqual(f.theta, theta0, f"off by {off} deg changed the rotation")
            self.assertIsNone(f.take_facing_turn(), off)
            self.assertFalse(f.rotation_from_facing, off)
            self.assertIn("rotation kept", f.describe(), off)

    def test_ten_degrees_of_noise_does_not_flip_the_rotation(self):
        for off in (10, -10, 12, -12):
            f = self._reanchored()
            theta0 = f.theta
            self._pair_facing_off_by(f, off)
            self.assertEqual(f.theta, theta0)
            self.assertIsNone(f.take_facing_turn())

    def test_facing_that_disagrees_replaces_the_rotation_once(self):
        f = self._reanchored()
        add(f, LOG_163441)               # the real 16:34:41 pair: kept -6, facing -88
        t = f.take_facing_turn()
        self.assertIsNotNone(t)
        self.assertLess(abs(t[0] - (-6)), 1.5)
        self.assertLess(abs(t[1] - (-88)), 1.5)
        self.assertLess(abs(deg(f) - (-88)), 1.5)
        self.assertLess(f.s, 0)                                       # the mirror is the export's, one pair cannot change it
        self.assertIsNone(f.take_facing_turn())                       # said once
        self.assertTrue(f.rotation_from_facing)
        self.assertIn("from her facing", f.describe())
        ardy, vam = LOG_163441
        x, z = f.ardy_to_vam(ardy[0], ardy[1])
        self.assertLess(math.hypot(x - vam[0], z - vam[1]), 1e-6)      # the offset puts her exactly where she stands

    def test_just_over_the_limit_replaces_it(self):
        f = self._reanchored()
        self._pair_facing_off_by(f, 27)
        self.assertIsNotNone(f.take_facing_turn())

    def test_moved_by_hand_path_checks_the_facing_too(self):
        # the same ARDY spot, VaM clearly elsewhere (add_pair's own hand-move detection), turned as well
        f = fitted(LOG_1631)
        ardy_spot = LOG_1631[1][0]
        theta0 = f.theta
        f.add_pair((ardy_spot[0], ardy_spot[1]), D(ardy_spot[2]), (3.0, 3.0), f.s * D(ardy_spot[2]) - (theta0 + D(70)))
        self.assertTrue(f.calibrated)
        self.assertIsNotNone(f.take_facing_turn())
        self.assertAlmostEqual(math.degrees(wf._wrap(f.theta - theta0)), 70, places=3)

    def test_a_later_two_point_fit_replaces_a_facing_derived_rotation(self):
        f = self._reanchored()
        ardy, vam = LOG_163441
        f.add_pair((ardy[0], ardy[1]), D(ardy[2]), (vam[0], vam[1]), D(vam[2] + 12))      # her facing is 12 deg out: -76 or so
        self.assertIsNotNone(f.take_facing_turn())
        self.assertTrue(f.rotation_from_facing)
        self.assertGreater(abs(deg(f) - (-88)), 8)                    # the noisy one-pair rotation
        add(f, LOG_163540[1])                                         # she walked 2.2 m and stood still: the second point
        self.assertTrue(f.calibrated)
        self.assertFalse(f.rotation_from_facing)
        self.assertFalse(f.offset_only)
        self.assertLess(abs(deg(f) - (-88)), 1.5)
        self.assertNotIn("from her facing", f.describe())


class FakeMover:
    max_move = 6.0

    def __init__(self):
        self.active = False
        self.calls = []

    def goto(self, pose, short, now, label, via=None):
        self.calls.append((tuple(short), label))
        return True, "walking to the goal"


class FakeStreamer:
    def __init__(self, pose):
        self.pose = pose

    def root_pose(self):
        return self.pose


class PreMoveCheck(unittest.TestCase):
    """(b), (f) FIX A on the real WorldLink: the sitting-1 replay."""

    SITTING = (LOG_163441[1][0], LOG_163441[1][1], LOG_163441[1][2])      # where Senses sees her after the hand move: (2.39, 0.26, -122)
    ARDY_POSE = (0.66, -3.23, D(-150), 0.0, 0.0)                            # where the stream has her (it never knew she was moved)

    def make(self, tmp, ardy_pose=None, root_y=0.9, world="ok"):
        self.lines = []
        self.mover = FakeMover()
        state = types.SimpleNamespace(lock=threading.Lock(), facing=True, after_move=None, approach_req=None, mover=self.mover,
                                      prompt_file=None, plan=[], stop=False, root_y=root_y)
        link = sx.WorldLink(FakeStreamer(ardy_pose or self.ARDY_POSE), state, os.path.join(tmp, "vamrt_world.json"), log=self.lines.append)
        link.fit = fitted(LOG_1631)                  # learned at 16:31 (rotated -6); she was moved and turned by hand after that
        now = time.monotonic()
        link.last_move_done = now - 100.0
        link.last_fast = now - 100.0
        link.track = [(now - 2.0, self.SITTING[0], self.SITTING[1]), (now, self.SITTING[0], self.SITTING[1])]
        me = {"x": self.SITTING[0], "z": self.SITTING[1], "facing_deg": self.SITTING[2]}
        if world == "ok":
            link._world_now = (me, now, "sitting or crouching")
        elif world == "nofacing":
            link._world_now = ({"x": me["x"], "z": me["z"]}, now, "standing")
        elif world == "nopos":
            link._world_now = ({"facing_deg": me["facing_deg"]}, now, "standing")
        elif world == "old":
            link._world_now = (me, now - 10.0, "standing")
        elif world == "lying":
            link._world_now = (me, now, "lying down")
        elif world is None:
            link._world_now = None
        return link

    def planned_end_in_vam(self):
        short, _label = self.mover.calls[-1]
        truth = fitted(LOG_163540)                   # the frame that is true after the hand move (the two-point fit of 16:35:40)
        return truth.ardy_to_vam(short[0], short[1])

    def start(self, link, goal=(-0.5, 3.0), stop=0.8):
        return link.go_to_vam(goal[0], goal[1], stop, "approach", turn_first=False)

    def expected_end(self, goal, stop):
        sx_, sz_ = self.SITTING[0], self.SITTING[1]
        d = math.hypot(goal[0] - sx_, goal[1] - sz_)
        k = (d - stop) / d
        return sx_ + (goal[0] - sx_) * k, sz_ + (goal[1] - sz_) * k

    def frame_lines(self):
        return [ln for ln in self.lines if "frame link" in ln]

    def test_b_the_walk_is_planned_in_the_frame_that_matches_the_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            goal, stop = (-0.5, 3.0), 0.8
            self.assertTrue(self.start(link, goal, stop))
            ex, ez = self.expected_end(goal, stop)
            ex_, ez_ = self.planned_end_in_vam()
            miss = math.hypot(ex_ - ex, ez_ - ez)
            self.assertLess(miss, 0.35, f"the walk was planned {miss:.2f} m from where it should end on screen (m5: 3.63 m)")

    def test_b_the_replay_says_what_it_saw_and_did(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            self.start(link)
            stale = [ln for ln in self.lines if "from where the link puts her" in ln]
            self.assertEqual(len(stale), 1, self.lines)
            m = re.search(r"she is (\d+\.\d) m from where the link puts her \(moved by hand\?\): re-learning before this move", stale[0])
            self.assertIsNotNone(m, stale[0])
            self.assertGreater(float(m.group(1)), 2.0)      # (2.9 here: the frame learned at 16:31 stands in for the one m5 really had)
            turned = [ln for ln in self.lines if "her facing says the frame turned" in ln]
            self.assertEqual(len(turned), 1, self.lines)
            self.assertRegex(turned[0], r"\(-[56] -> -8[789] deg\): using that until two points confirm it")
            self.assertLess(self.lines.index(stale[0]), self.lines.index(turned[0]))
            self.assertLess(self.lines.index(turned[0]), self.lines.index("  approach: walking to the goal"))      # all before the walk

    def test_b_the_stale_frame_really_was_metres_wrong(self):
        # the same replay with the check switched off: this is m5 (3.63 m there; 6.3 m with this stand-in frame and goal)
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            link._world_now = None
            goal, stop = (-0.5, 3.0), 0.8
            self.assertTrue(self.start(link, goal, stop))
            ex, ez = self.expected_end(goal, stop)
            ex_, ez_ = self.planned_end_in_vam()
            self.assertGreater(math.hypot(ex_ - ex, ez_ - ez), 3.0)

    def test_the_link_agrees_with_the_screen_nothing_changes_and_nothing_is_said(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            truth = fitted(LOG_163540)
            link.fit = truth
            theta0, tx0 = link.fit.theta, link.fit.tx
            self.assertTrue(self.start(link))
            self.assertEqual(self.frame_lines(), [])
            self.assertEqual((link.fit.theta, link.fit.tx), (theta0, tx0))
            self.assertEqual(len(link.fit.pairs), 2)

    def test_a_link_off_by_a_little_is_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            link.fit = fitted(LOG_163540)
            link.fit.tx += 0.35          # 35 cm: lag and sway, the correction step's business
            tx0 = link.fit.tx
            self.assertTrue(self.start(link))
            self.assertEqual(self.frame_lines(), [])
            self.assertEqual(link.fit.tx, tx0)

    def test_f_when_the_pair_would_not_be_trustworthy_the_move_goes_ahead_on_the_link_as_it_is(self):
        cases = [
            ("not upright", dict(root_y=0.4)),
            ("no world data", dict(world=None)),
            ("world data too old", dict(world="old")),
            ("no facing", dict(world="nofacing")),
            ("no position", dict(world="nopos")),
            ("lying on screen", dict(world="lying")),
            ("ARDY still moving", dict(ardy_pose=(0.66, -3.23, D(-150), 0.6, 0.0))),
        ]
        for name, kw in cases:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                link = self.make(tmp, **kw)
                theta0, tx0, n0 = link.fit.theta, link.fit.tx, len(link.fit.pairs)
                self.assertTrue(self.start(link), "the move was refused")
                self.assertEqual(len(self.mover.calls), 1)
                self.assertEqual(self.frame_lines(), [])
                self.assertEqual((link.fit.theta, link.fit.tx, len(link.fit.pairs)), (theta0, tx0, n0))
                self.assertTrue(link.fit.calibrated)

    def test_f_a_moving_or_just_moved_or_unsettled_body_is_not_compared(self):
        for name in ("mover active", "move just ended", "text walk just played", "VaM not still"):
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                link = self.make(tmp)
                now = time.monotonic()
                if name == "mover active":
                    self.mover.active = True
                elif name == "move just ended":
                    link.last_move_done = now - 1.0
                elif name == "text walk just played":
                    link.last_fast = now - 2.0
                else:
                    link.track = [(now - 2.0, 1.0, 1.0), (now, 2.0, 1.0)]
                theta0 = link.fit.theta
                self.assertTrue(self.start(link))
                self.assertEqual(self.frame_lines(), [])
                self.assertEqual(link.fit.theta, theta0)

    def test_a_correction_step_or_further_leg_is_not_checked(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            link._cont = {"id": "m1", "retries": 0, "last": None, "goal0": None, "then0": None}
            theta0 = link.fit.theta
            self.assertTrue(self.start(link))
            self.assertEqual(self.frame_lines(), [])
            self.assertEqual(link.fit.theta, theta0)

    def test_an_uncalibrated_link_is_still_refused_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            link.fit.reset()
            self.assertFalse(self.start(link))
            self.assertEqual(self.mover.calls, [])

    def test_a_check_that_fails_does_not_stop_the_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)

            real, calls = link.fit.ardy_to_vam, []

            def once(*a, **k):
                calls.append(a)
                if len(calls) == 1:
                    raise ValueError("no")      # the check's own call fails; the planning after it works as it always did
                return real(*a, **k)
            link.fit.ardy_to_vam = once
            self.assertTrue(self.start(link))
            self.assertTrue(any("position check skipped" in ln for ln in self.lines))
            self.assertEqual(len(self.mover.calls), 1)

    def test_a_resting_pair_in_the_tick_says_when_her_facing_turned_the_frame(self):
        # the other place a one-pair offset is learned: _tick's resting pair after reanchor()
        with tempfile.TemporaryDirectory() as tmp:
            link = self.make(tmp)
            link.fit.reanchor()
            ardy, vam = LOG_163441
            link.fit.add_pair((ardy[0], ardy[1]), D(ardy[2]), (vam[0], vam[1]), D(vam[2]))
            self.assertTrue(link._say_facing_turn())
            self.assertTrue(any("her facing says the frame turned" in ln for ln in self.lines))
            self.assertFalse(link._say_facing_turn())


if __name__ == "__main__":
    unittest.main()
