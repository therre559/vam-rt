"""test_bvh_replay.py - the saved-chunk reader of plan 03-10 (D-01: the guard audit is run offline first, on what was really played).

Run:  python -m unittest discover -s pc/test -p "test_bvh_replay.py" -v
"Simulated": four saved chunks of 27 Nov (copied into pc/test/fixtures/bvh, motion numbers and joint names only) are read into the
arrays the stream's guard classes take, and one goes through the stream's own Streamer.is_inverted. Nothing here runs ARDY, VaM or
Voxta, and nothing is written outside a temp folder (the live moves folder and the live ardy-main and VaM folders are never touched).
The round trip against ardy2bvh needs scipy and ardy2bvh (the ardy env); elsewhere it is skipped with the reason.
"""
import contextlib
import io
import math
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
_argv = sys.argv
sys.argv = ["x", "--show-warnings"]      # ardy_stream imports without torch when this is set first (research Pitfall 2)
try:
    import ardy_stream  # noqa: E402
finally:
    sys.argv = _argv
import bvh_replay  # noqa: E402

FIX = os.path.join(HERE, "fixtures", "bvh")
FIXTURES = {"walk_plain": "walk_plain.bvh", "walk_casual": "walk_casual.bvh", "stop": "stop.bvh", "stand": "stand.bvh"}
T = 16        # frames in one saved chunk


def _read(key):
    return bvh_replay.read_bvh(os.path.join(FIX, FIXTURES[key]))


def _is_inverted(chunk, margin=0.15):
    """The stream's own guard, called unbound on a stand-in that holds only .idx (the guard reads nothing else)."""
    me = types.SimpleNamespace(idx=bvh_replay.ardy_idx(chunk["names"]))
    return ardy_stream.Streamer.is_inverted(me, chunk, margin)


class ReadFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chunks = {k: _read(k) for k in FIXTURES}

    def test_shapes_and_units(self):
        for key, c in self.chunks.items():
            with self.subTest(fixture=key):
                J = len(c["names"])
                self.assertEqual(J, 27)
                self.assertEqual(c["posed_joints"].shape, (1, T, J, 3))
                self.assertEqual(c["root_positions"].shape, (1, T, 3))
                self.assertEqual(c["local_rot_mats"].shape, (1, T, J, 3, 3))
                self.assertEqual(c["fps"], 20.0)

    def test_walk_hips_are_a_person_in_metres(self):
        for key in ("walk_plain", "walk_casual"):
            with self.subTest(fixture=key):
                c = self.chunks[key]
                hips_y = c["posed_joints"][0, :, 0, 1]
                self.assertTrue(((hips_y > 0.8) & (hips_y < 1.1)).all(), hips_y)
                # the hips joint IS the root: forward kinematics starts from root_positions
                self.assertTrue(np.allclose(c["posed_joints"][0, :, 0, :], c["root_positions"][0], atol=1e-9))

    def test_rotations_are_orthonormal(self):
        for key, c in self.chunks.items():
            with self.subTest(fixture=key):
                R = c["local_rot_mats"][0].reshape(-1, 3, 3)
                self.assertTrue(np.allclose(R @ np.transpose(R, (0, 2, 1)), np.eye(3), atol=1e-4))
                self.assertTrue(np.allclose(np.linalg.det(R), 1.0, atol=1e-4))

    def test_names_in_file_order(self):
        names = self.chunks["stand"]["names"]
        self.assertEqual(names[0], "hip")
        self.assertEqual(names[1], "abdomen")
        for n in ("head", "lFoot", "rFoot", "lHand", "rHand", "lThigh", "rThigh", "lShldr", "rShldr"):
            self.assertIn(n, names)

    def test_standing_body_is_head_over_feet(self):
        c = self.chunks["stand"]
        idx = bvh_replay.ardy_idx(c["names"])
        pj = c["posed_joints"][0]
        self.assertTrue((pj[:, idx["head"], 1] > pj[:, idx["lfoot"], 1] + 1.0).all())
        self.assertTrue((pj[:, idx["head"], 1] > pj[:, idx["rfoot"], 1] + 1.0).all())


class JointKeyTests(unittest.TestCase):
    def test_keys_map_to_the_right_joints(self):
        names = _read("stand")["names"]
        idx = bvh_replay.ardy_idx(names)
        want = {"head": "head", "lfoot": "lFoot", "rfoot": "rFoot", "hips": "hip", "lhip": "lThigh", "rhip": "rThigh",
                "lhand": "lHand", "rhand": "rHand", "lshoulder": "lShldr", "rshoulder": "rShldr"}
        self.assertEqual(set(idx), set(want))     # the keys of ardy_stream._joint_indices, no more and no fewer
        for key, joint in want.items():
            self.assertEqual(names[idx[key]], joint, key)

    def test_unrenamed_ardy_names_map_too(self):
        # a file straight from ardy2bvh (before ardy_to_vam renames the joints) has the ARDY names
        idx = bvh_replay.ardy_idx(["Hips", "Spine", "Head", "RightFoot", "LeftFoot", "LeftUpLeg"])
        self.assertEqual((idx["hips"], idx["head"], idx["rfoot"], idx["lfoot"], idx["lhip"]), (0, 2, 3, 4, 5))

    def test_missing_optional_joints_are_left_out(self):
        idx = bvh_replay.ardy_idx(["hip", "head", "rFoot", "lFoot"])
        self.assertEqual(set(idx), {"head", "rfoot", "lfoot", "hips"})

    def test_missing_required_joint_gives_none_like_the_stream(self):
        self.assertIsNone(bvh_replay.ardy_idx(["hip", "head", "rFoot"]))


class IsInvertedTests(unittest.TestCase):
    def test_no_fixture_is_inverted(self):
        for key in FIXTURES:
            with self.subTest(fixture=key):
                self.assertIs(_is_inverted(_read(key)), False)

    def test_feet_raised_above_the_head_at_one_frame_is_inverted(self):
        c = _read("walk_plain")
        idx = bvh_replay.ardy_idx(c["names"])
        pj = c["posed_joints"].copy()
        pj[0, 7, idx["lfoot"], 1] = pj[0, 7, idx["head"], 1] + 0.3
        pj[0, 7, idx["rfoot"], 1] = pj[0, 7, idx["head"], 1] + 0.3
        c2 = dict(c, posed_joints=pj)
        self.assertIs(_is_inverted(c2), True)
        self.assertIs(_is_inverted(c), False)     # the copy was changed, not the chunk


TWO_JOINTS = """HIERARCHY
ROOT hip
{
\tOFFSET 0.0 0.0 0.0
\tCHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation
\tJOINT abdomen
\t{
\t\tOFFSET 10.0 0.0 0.0
\t\tCHANNELS 3 Zrotation Xrotation Yrotation
\t\tEnd Site
\t\t{
\t\t\tOFFSET 0.0 5.0 0.0
\t\t}
\t}
}
MOTION
Frames: 2
Frame Time: 0.05000000
{row0}
{row1}
"""


def _rz(a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def _rx(a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[1.0, 0, 0], [0, c, -s], [0, s, c]])


def _ry(a):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a))
    return np.array([[c, 0, s], [0, 1.0, 0], [-s, 0, c]])


class ConventionTests(unittest.TestCase):
    """The Euler order and forward kinematics, on a two-joint file written by hand (no scipy needed)."""

    def _read_text(self, row0, row1):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "two.bvh")
            with open(p, "w", newline="") as f:
                f.write(TWO_JOINTS.replace("{row0}", row0).replace("{row1}", row1))
            return bvh_replay.read_bvh(p)

    def test_channel_order_is_intrinsic_z_then_x_then_y(self):
        # root: Zrotation 30, Xrotation 20, Yrotation 10 (the order the file lists them) -> R = Rz(30) Rx(20) Ry(10)
        c = self._read_text("1 2 3 30 20 10 0 0 0", "0 0 0 0 0 0 0 0 0")
        self.assertEqual(c["names"], ["hip", "abdomen"])
        want = _rz(30) @ _rx(20) @ _ry(10)
        self.assertTrue(np.allclose(c["local_rot_mats"][0, 0, 0], want, atol=1e-9))
        self.assertTrue(np.allclose(c["local_rot_mats"][0, 1, 0], np.eye(3), atol=1e-9))

    def test_forward_kinematics_in_metres(self):
        # frame 0: no rotation -> the child sits at its offset (10 cm along x) from the root at 100 200 300 cm = (1, 2, 3) m
        # frame 1: the root turned 90 degrees about z -> the child's offset points along +y
        c = self._read_text("100 200 300 0 0 0 0 0 0", "0 0 0 90 0 0 0 0 0")
        pj = c["posed_joints"][0]
        self.assertTrue(np.allclose(c["root_positions"][0], [[1.0, 2.0, 3.0], [0, 0, 0]], atol=1e-9))
        self.assertTrue(np.allclose(pj[0, 1], [1.1, 2.0, 3.0], atol=1e-9))
        self.assertTrue(np.allclose(pj[1, 1], [0.0, 0.1, 0.0], atol=1e-9))
        self.assertEqual(c["fps"], 20.0)


def _load_ardy2bvh():
    """(ardy2bvh module, scipy Rotation, None) where both import (the ardy env), else (None, None, the reason)."""
    try:
        from scipy.spatial.transform import Rotation
    except Exception as e:  # noqa: BLE001 - any import trouble means "not here"
        return None, None, f"scipy does not import here ({e.__class__.__name__}); the round trip runs under the ardy env"
    folders = []
    conv = os.environ.get("VAMRT_CONVERTER", "")      # the stream's variable names the converter FILE; a folder is accepted too
    if conv:
        folders.append(conv if os.path.isdir(conv) else os.path.dirname(conv))
    folders.append(r"C:\ARDY2BVH\ardy2bvh-main")
    for folder in folders:
        if folder and os.path.isfile(os.path.join(folder, "ardy2bvh.py")):
            if folder not in sys.path:
                sys.path.append(folder)
            try:
                import ardy2bvh
                return ardy2bvh, Rotation, None
            except Exception as e:  # noqa: BLE001
                return None, None, f"ardy2bvh in {folder} does not import ({e.__class__.__name__}: {e})"
    return None, None, "ardy2bvh.py not found (looked in VAMRT_CONVERTER and C:\\ARDY2BVH\\ardy2bvh-main)"


class RoundTripTests(unittest.TestCase):
    """The reader against the writer: ardy2bvh.write_bvh, then ardy_to_vam.rename_bvh_text as the stream does, then read_bvh."""

    def test_reader_agrees_with_writer(self):
        a2b, Rotation, why = _load_ardy2bvh()
        if a2b is None:
            self.skipTest(why)
        import ardy_to_vam
        Tn, J = 16, len(a2b.NAMES)
        rot = Rotation.random(Tn * J, random_state=3).as_matrix().reshape(Tn, J, 3, 3)      # random local rotations, ARDY joint order
        root = np.random.RandomState(4).uniform(-3.0, 3.0, (Tn, 3))                         # a root path in metres
        with tempfile.TemporaryDirectory() as d:                                              # only ever written inside a temp folder
            path = os.path.join(d, "round_trip.bvh")
            a2b.write_bvh(path, rot, root, 20.0, scale=100.0)
            with open(path) as f:
                renamed, mapped, _skipped = ardy_to_vam.rename_bvh_text(f.read())
            with open(path, "w") as f:
                f.write(renamed)
            c = bvh_replay.read_bvh(path)
        self.assertGreater(len(mapped), 20)
        self.assertEqual(c["fps"], 20.0)
        ardy_of = {v: k for k, v in ardy_to_vam.VAM_NAMES.items()}
        order = [a2b.NAMES.index(ardy_of.get(n, n)) for n in c["names"]]     # file order (depth first) -> ARDY order
        self.assertEqual(sorted(order), list(range(J)))
        self.assertLess(np.abs(c["root_positions"][0] - root).max(), 1e-4)
        self.assertLess(np.abs(c["local_rot_mats"][0] - rot[:, order]).max(), 1e-4)
        # forward kinematics against a plain walk down the writer's own skeleton (parents come first in its joint order)
        off = a2b._offsets()
        wr = np.zeros_like(rot)
        pos = np.zeros((Tn, J, 3))
        for i, p in enumerate(a2b.PARENT_IDX):
            if p < 0:
                wr[:, i], pos[:, i] = rot[:, i], root
            else:
                wr[:, i] = wr[:, p] @ rot[:, i]
                pos[:, i] = pos[:, p] + wr[:, p] @ off[i]
        self.assertLess(np.abs(c["posed_joints"][0] - pos[:, order]).max(), 1e-4)


class FolderSummaryTests(unittest.TestCase):
    def test_fixture_folder_is_four_files_in_four_groups(self):
        s = bvh_replay.summarize_folder(FIX)
        self.assertEqual(s["total"], 4)
        self.assertEqual(sorted(s["groups"]), ["stand", "stop", "walk_casual", "walk_plain"])
        self.assertTrue(all(g["count"] == 1 for g in s["groups"].values()))
        self.assertIsNone(s["first"])      # fixture names carry no time

    def test_counts_per_wording_and_first_last_time(self):
        names = ["151208_a_person_walks_forward_c_0473.bvh", "151209_a_person_walks_forward_c_0474.bvh",
                 "223945_a_person_walks_forward_c_4197.bvh", "151220_a_person_walks_forward_0487.bvh",
                 "151208_a_person_stops_walking_a_0475.bvh", "notes.txt"]
        with tempfile.TemporaryDirectory() as d:
            for n in names:
                with open(os.path.join(d, n), "w") as f:
                    f.write("x")
            before = sorted(os.listdir(d))
            s = bvh_replay.summarize_folder(d)
            self.assertEqual(sorted(os.listdir(d)), before)       # nothing added or removed
        self.assertEqual(s["total"], 5)                            # the .txt is not a chunk
        self.assertEqual(s["first"], "151208")
        self.assertEqual(s["last"], "223945")
        self.assertEqual(s["groups"]["a_person_walks_forward_c"], {"count": 3, "first": "151208", "last": "223945"})
        self.assertEqual(s["groups"]["a_person_walks_forward"], {"count": 1, "first": "151220", "last": "151220"})
        self.assertEqual(s["groups"]["a_person_stops_walking_a"], {"count": 1, "first": "151208", "last": "151208"})

    def test_reads_names_only_and_opens_no_file(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "151208_a_person_stands_upright_0476.bvh"), "w") as f:
                f.write("x")
            with mock.patch("builtins.open", side_effect=AssertionError("summarize_folder opened a file")):
                s = bvh_replay.summarize_folder(d)
        self.assertEqual(s["total"], 1)

    def test_command_line_prints_the_table_and_the_total(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = bvh_replay.main(["--summary", FIX])
        self.assertEqual(code, 0)
        self.assertIn("total 4 files in 4 groups", out.getvalue())
        self.assertIn("walk_plain", out.getvalue())


if __name__ == "__main__":
    unittest.main()
