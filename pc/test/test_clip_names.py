"""test_clip_names.py - the clip tool's --keep-names option (the owner, 29 Nov: clips for Unreal Engine).

Run:  python -m unittest discover -s pc/test -p "test_clip_names.py" -v

What is proved ("simulated": nothing here loads ARDY, a GPU, VaM or Voxta; the model and ardy2bvh are stand-ins):
  * without the option the clip tool does what it did before: the joints are renamed for VaM, the file is <name>_vam.bvh and
    latest_vam.bvh is written (the VaM rig's side must not change);
  * with --keep-names the joints keep ARDY's names (Hips, Spine, LeftArm ...), the file is <name>_ardy.bvh with latest_ardy.bvh
    beside it, and no *_vam.bvh is written;
  * the MOTION numbers are the same bytes in both, so only the names differ;
  * rename_bvh_text, which the stream calls for every chunk, is not touched by the option.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
import ardy_to_vam  # noqa: E402  (only the standard library at import time)

BVH = (
    "HIERARCHY\n"
    "ROOT Hips\n{\n  OFFSET 0 0 0\n  CHANNELS 6 Xposition Yposition Zposition Zrotation Xrotation Yrotation\n"
    "  JOINT Spine\n  {\n    OFFSET 0 10 0\n    CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "    JOINT LeftArm\n    {\n      OFFSET 5 0 0\n      CHANNELS 3 Zrotation Xrotation Yrotation\n"
    "      End Site\n      {\n        OFFSET 0 5 0\n      }\n    }\n  }\n}\n"
    "MOTION\nFrames: 1\nFrame Time: 0.05\n"
    "0 90 0 0 0 0 1 2 3 4 5 6\n"
)

# Stands in for ardy2bvh.py: writes clip.bvh next to the npz it is given, as the real one does without -o.
FAKE_CONVERTER = (
    "import sys, pathlib\n"
    "pathlib.Path(sys.argv[1]).with_suffix('.bvh').write_text(%r, newline='')\n" % BVH
)


class FakeGen:
    fps = 20

    def __init__(self, *a, **k):
        pass

    def generate(self, prompt, duration, seed=None, cfg_weight=(2.0, 2.0)):
        return {}, int(duration * self.fps)


def fake_save_npz(path, output, fps, text):
    with open(path, "wb") as f:
        f.write(b"npz")


class ClipNames(unittest.TestCase):
    def run_tool(self, *extra):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        conv = os.path.join(tmp.name, "fake_ardy2bvh.py")
        with open(conv, "w") as f:
            f.write(FAKE_CONVERTER)
        out = os.path.join(tmp.name, "out")
        argv = ["ardy_to_vam.py", "A person waves.", "--duration", "1", "--converter", conv, "--out-dir", out] + list(extra)
        said = io.StringIO()
        with mock.patch.object(sys, "argv", argv), mock.patch.object(ardy_to_vam, "ArdyGenerator", FakeGen), \
                mock.patch.object(ardy_to_vam, "save_npz", fake_save_npz), \
                mock.patch.dict(os.environ, {}), contextlib.redirect_stdout(said):
            ardy_to_vam.main()
        files = {}
        for name in sorted(os.listdir(out)):
            with open(os.path.join(out, name), newline="") as f:
                files[name] = f.read()
        return files, said.getvalue()

    def test_default_is_the_vam_rename_as_before(self):
        files, said = self.run_tool()
        names = sorted(files)
        self.assertEqual(len(names), 2, names)
        self.assertIn("latest_vam.bvh", names)
        clip = [n for n in names if n != "latest_vam.bvh"][0]
        self.assertRegex(clip, r"^a_person_waves_\d{6}_vam\.bvh$")
        self.assertEqual(files[clip], files["latest_vam.bvh"])
        self.assertIn("ROOT hip\n", files[clip])
        self.assertIn("JOINT abdomen\n", files[clip])
        self.assertIn("JOINT lShldr\n", files[clip])
        self.assertNotIn("Hips", files[clip])
        self.assertIn("renamed 3 joints, left unmapped: none", said)

    def test_keep_names_leaves_ardys_names(self):
        files, said = self.run_tool("--keep-names")
        names = sorted(files)
        self.assertEqual(len(names), 2, names)
        self.assertIn("latest_ardy.bvh", names)
        clip = [n for n in names if n != "latest_ardy.bvh"][0]
        self.assertRegex(clip, r"^a_person_waves_\d{6}_ardy\.bvh$")
        self.assertEqual(files[clip], BVH)                       # byte for byte what ardy2bvh wrote
        self.assertEqual(files["latest_ardy.bvh"], BVH)
        self.assertIn("kept ARDY's joint names", said)
        self.assertNotIn("joints, left unmapped", said)

    def test_only_the_names_differ(self):
        vam, _ = self.run_tool()
        ardy, _ = self.run_tool("--keep-names")
        self.assertEqual(vam["latest_vam.bvh"].split("MOTION")[1], ardy["latest_ardy.bvh"].split("MOTION")[1])

    def test_the_streams_rename_is_untouched(self):
        text, mapped, skipped = ardy_to_vam.rename_bvh_text(BVH)
        self.assertEqual(mapped, ["Hips", "Spine", "LeftArm"])
        self.assertEqual(skipped, [])
        self.assertIn("ROOT hip\n", text)


if __name__ == "__main__":
    unittest.main()
