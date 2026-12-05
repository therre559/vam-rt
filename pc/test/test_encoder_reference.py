"""test_encoder_reference.py - plan 03-05 (D-26, D-27, D-31): the encoder reference tool, on a fake encoder.

Run:  python -m unittest discover -s pc/test -p "test_encoder_reference.py" -v
"Simulated": a fake encoder (a callable that returns a padded array and lengths, as ARDY's TextEncoderAPI does), temporary folders,
made-up vectors. Nothing here calls the laptop, loads a model, runs ARDY, VaM or Voxta, or writes outside the temp folder.

What it proves:
  - save_set writes one <sha256 of the text>.npy per wording (float32, the unpadded rows) and an index with label, date, mode and
    versions; the index holds no LAN address even when TEXT_ENCODER_URL is set (T-03-09)
  - compare_sets matches files by sha256 name (a folder without an index, like ARDY's demo cache, works on either side) and gives
    cosine, largest absolute difference and relative L2 per wording, the worst three, what is missing, and one word
  - stored_check hashes each text as written and with and without its final full stop and names the cache folder only as a placeholder
  - rate_compare and verdict give the plain word; old_machine (route 1) saves both sets, compares them and prints the last line the owner reads
  - importing the tool needs neither torch nor gradio
"""
import contextlib
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(HERE, "..", "scripts")
sys.path.insert(0, SCRIPTS)
import encoder_reference as er  # noqa: E402

DIM = 8
IPV4 = re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")
WORDINGS = ["A person waves.", "A person stands upright.", "A person walks forward.", "A person sits down."]


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def unit(seed, dim=DIM):
    v = np.random.RandomState(seed).randn(dim)
    return v / np.linalg.norm(v)


def seed_of(text):
    return int(sha(text)[:7], 16)


def rotated(a, cos):
    """A unit vector whose cosine with the unit vector a is exactly `cos`."""
    u = unit(12345 + int(abs(a[0]) * 1e6) % 1000, len(a))
    u = u - np.dot(u, a) * a
    u = u / np.linalg.norm(u)
    return cos * a + np.sqrt(max(0.0, 1.0 - cos * cos)) * u


def fake_encoder(cos=1.0):
    """What ARDY's TextEncoderAPI returns: (padded array [N, L, DIM], lengths). Each text gets 2 real rows and one junk row (99)."""
    def encode(texts):
        if isinstance(texts, str):
            texts = [texts]
        out = np.full((len(texts), 3, DIM), 99.0, dtype=np.float32)
        lengths = []
        for i, t in enumerate(texts):
            base = unit(seed_of(t))
            out[i, 0] = base
            out[i, 1] = rotated(base, cos) if cos != 1.0 else base
            lengths.append(2)
        return out, lengths
    return encode


def write_set(folder, vectors, label=None, with_index=True):
    """vectors {text: 1-D array}; writes <sha>.npy (shape (1, DIM)) and, if asked, a minimal index.json."""
    os.makedirs(folder, exist_ok=True)
    words = []
    for text, vec in vectors.items():
        arr = np.asarray(vec, dtype=np.float32).reshape(1, -1)
        np.save(os.path.join(folder, sha(text) + ".npy"), arr)
        words.append({"text": text, "sha256": sha(text), "shape": list(arr.shape)})
    if with_index:
        with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as f:
            json.dump({"label": label or os.path.basename(folder), "wordings": words}, f)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def run_main(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = er.main(argv)
    return code, out.getvalue()


class SaveSetTests(unittest.TestCase):
    def test_writes_one_float32_file_per_wording_named_by_sha256_with_the_unpadded_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            er.save_set(fake_encoder(), WORDINGS, tmp, "fake", "api")
            for t in WORDINGS:
                path = os.path.join(tmp, sha(t) + ".npy")
                self.assertTrue(os.path.exists(path), t)
                arr = np.load(path)
                self.assertEqual(arr.dtype, np.float32)
                self.assertEqual(arr.shape, (2, DIM))          # the junk third row (99) is not saved
                self.assertTrue(np.allclose(arr[0], unit(seed_of(t)), atol=1e-6))

    def test_index_holds_label_date_mode_versions_and_one_entry_per_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            er.save_set(fake_encoder(), WORDINGS, tmp, "laptop", "api")
            path = os.path.join(tmp, "index.json")
            self.assertTrue(os.path.exists(path))
            idx = read_json(path)
            self.assertEqual(idx.get("label"), "laptop")
            self.assertEqual(idx.get("mode"), "api")
            self.assertTrue(re.match(r"^\d{4}-\d{2}-\d{2}", idx.get("date", "")))
            self.assertTrue(idx.get("python"))
            self.assertEqual([w["text"] for w in idx["wordings"]], WORDINGS)
            self.assertEqual(idx["wordings"][0]["sha256"], sha(WORDINGS[0]))
            self.assertEqual(idx["wordings"][0]["shape"], [2, DIM])

    def test_index_has_no_lan_address_even_when_the_url_is_in_the_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {"TEXT_ENCODER_URL": "http://192.0.2.3:9550", "OLD_ENCODER_URL": "http://192.0.2.4:9550"}
            with mock.patch.dict(os.environ, env):
                er.save_set(fake_encoder(), WORDINGS, tmp, "laptop", "api")
            path = os.path.join(tmp, "index.json")
            self.assertTrue(os.path.exists(path))
            text = read_text(path)
            self.assertNotIn("://", text)
            self.assertIsNone(IPV4.search(text))

    def test_encoder_id_is_written_only_when_it_is_a_hugging_face_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"ARDY_TEXT_ENCODER_INT8": "voxta/Llama-3-8B-LLM2Vec-ARDY-INT8"}):
                er.save_set(fake_encoder(), WORDINGS[:1], os.path.join(tmp, "a"), "x", "local")
            with mock.patch.dict(os.environ, {"ARDY_TEXT_ENCODER_INT8": "D:\\Models\\llama int8"}):
                er.save_set(fake_encoder(), WORDINGS[:1], os.path.join(tmp, "b"), "x", "local")
            for sub in ("a", "b"):
                self.assertTrue(os.path.exists(os.path.join(tmp, sub, "index.json")), sub)
            a = read_json(os.path.join(tmp, "a", "index.json"))
            b = read_json(os.path.join(tmp, "b", "index.json"))
            self.assertEqual(a.get("encoder_model"), "voxta/Llama-3-8B-LLM2Vec-ARDY-INT8")
            self.assertEqual(b.get("encoder_model"), "local folder")

    def test_load_wordings_skips_blank_lines_and_repeats(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "w.txt")
            with open(p, "w", encoding="utf-8") as f:
                f.write("A person waves.\n\n  A person stands upright.  \nA person waves.\n")
            self.assertEqual(er.load_wordings(p), ["A person waves.", "A person stands upright."])


class CompareTests(unittest.TestCase):
    def _pair(self, tmp, cos, label_b="b"):
        a = {t: unit(seed_of(t)) for t in WORDINGS}
        b = {t: (rotated(v, cos) if cos is not None else unit(seed_of(t) + 1)) for t, v in a.items()}
        write_set(os.path.join(tmp, "a"), a, "a")
        write_set(os.path.join(tmp, "b"), b, label_b)
        return os.path.join(tmp, "a"), os.path.join(tmp, "b")

    def test_identical_sets_are_same_with_zero_difference(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = self._pair(tmp, 1.0)
            r = er.compare_sets(a, b)
            self.assertEqual(r.get("word"), "same")
            self.assertEqual(r.get("shared"), len(WORDINGS))
            self.assertAlmostEqual(r.get("min_cosine"), 1.0, places=5)
            self.assertAlmostEqual(r.get("max_abs_max"), 0.0, places=5)

    def test_noise_at_cosine_09995_is_still_same(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = self._pair(tmp, 0.9995)
            self.assertEqual(er.compare_sets(a, b).get("word"), "same")

    def test_cosine_0995_is_slightly_different(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = self._pair(tmp, 0.995)
            r = er.compare_sets(a, b)
            self.assertEqual(r.get("word"), "slightly different")
            self.assertAlmostEqual(r["min_cosine"], 0.995, places=3)

    def test_unrelated_vectors_are_different(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = self._pair(tmp, None)
            self.assertEqual(er.compare_sets(a, b).get("word"), "different")

    def test_per_wording_numbers_and_the_worst_three_by_cosine(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = {t: unit(seed_of(t)) for t in WORDINGS}
            cosines = dict(zip(WORDINGS, [0.9999, 0.98, 0.995, 0.97]))
            other = {t: rotated(base[t], cosines[t]) for t in WORDINGS}
            write_set(os.path.join(tmp, "a"), base, "a")
            write_set(os.path.join(tmp, "b"), other, "b")
            r = er.compare_sets(os.path.join(tmp, "a"), os.path.join(tmp, "b"))
            worst = r.get("worst") or []
            self.assertEqual([w["text"] for w in worst], [WORDINGS[3], WORDINGS[1], WORDINGS[2]])
            for key in ("cosine", "max_abs", "rel_l2", "sha256"):
                self.assertIn(key, worst[0])
            self.assertAlmostEqual(worst[0]["cosine"], 0.97, places=3)
            self.assertGreater(worst[0]["rel_l2"], 0.0)
            self.assertEqual(r.get("word"), "different")      # the worst one decides: 0.97 is below 0.99

    def test_a_folder_without_an_index_takes_its_texts_from_the_other_side(self):
        with tempfile.TemporaryDirectory() as tmp:
            vecs = {t: unit(seed_of(t)) for t in WORDINGS}
            write_set(os.path.join(tmp, "demo"), vecs, with_index=False)        # like ARDY's demo cache: only <sha>.npy
            write_set(os.path.join(tmp, "laptop"), {WORDINGS[0]: vecs[WORDINGS[0]]}, "laptop")
            r = er.compare_sets(os.path.join(tmp, "demo"), os.path.join(tmp, "laptop"))
            self.assertEqual(r.get("shared"), 1)
            self.assertEqual(r.get("word"), "same")
            self.assertEqual(r["worst"][0]["text"], WORDINGS[0])
            self.assertEqual(len(r.get("only_a") or []), len(WORDINGS) - 1)     # on the demo side only
            self.assertEqual(r.get("only_b"), [])

    def test_wordings_missing_from_one_side_are_named(self):
        with tempfile.TemporaryDirectory() as tmp:
            vecs = {t: unit(seed_of(t)) for t in WORDINGS}
            write_set(os.path.join(tmp, "a"), vecs, "a")
            write_set(os.path.join(tmp, "b"), {t: vecs[t] for t in WORDINGS[:2]}, "b")
            r = er.compare_sets(os.path.join(tmp, "a"), os.path.join(tmp, "b"))
            self.assertEqual(sorted(x["text"] for x in (r.get("only_a") or [])), sorted(WORDINGS[2:]))
            self.assertEqual(r.get("only_b"), [])

    def test_the_written_json_has_labels_and_no_folder_path_or_address(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = self._pair(tmp, 0.995, label_b="laptop")
            out = os.path.join(tmp, "cmp.json")
            code, printed = run_main(["compare", a, b, "--json", out])
            self.assertEqual(code, 0)
            self.assertIn("slightly different", printed)
            self.assertTrue(os.path.exists(out))
            text = read_text(out)
            self.assertIn('"laptop"', text)
            self.assertNotIn(tmp.replace("\\", "\\\\"), text)
            self.assertNotIn("://", text)
            self.assertIsNone(IPV4.search(text))


class StoredCheckTests(unittest.TestCase):
    def _cache(self, tmp):
        cache = os.path.join(tmp, "text_embeddings")
        write_set(cache, {"A person waves.": unit(1), "An unrelated sentence.": unit(2)}, with_index=False)
        return cache

    def test_finds_exactly_the_one_stored_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = er.stored_check(self._cache(tmp), ["A person waves.", "A person stands upright.", "A person sits down."])
            self.assertEqual(r.get("cache_files"), 2)
            self.assertEqual(r.get("matches"), {sha("A person waves."): "A person waves."})
            self.assertEqual(r.get("texts_tried"), 3)

    def test_finds_it_also_without_the_final_full_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = er.stored_check(self._cache(tmp), ["A person waves"])
            self.assertEqual(r.get("matches"), {sha("A person waves."): "A person waves."})
            self.assertEqual(r.get("variants_tried"), 2)         # as written and with a full stop

    def test_no_match_gives_an_empty_dict_and_two_plain_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            r = er.stored_check(self._cache(tmp), ["A person stands upright."])
            self.assertEqual(r.get("matches"), {})
            self.assertEqual(len(r.get("cannot_check") or []), 2)

    def test_the_result_names_the_cache_folder_only_as_a_placeholder(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = self._cache(tmp)
            r = er.stored_check(cache, ["A person waves."])
            self.assertEqual(r.get("cache_folder"), "<ARDY folder>\\.cache\\text_embeddings")
            self.assertNotIn(tmp, json.dumps(r))
            self.assertIsNone(re.search(r"users|herre", json.dumps(r), re.I))


class RatingAndVerdictTests(unittest.TestCase):
    FALLBACK = [{"wording": "w%d" % i, "rating": r} for i, r in enumerate(["good", "bad", "good", "bad", "bad", "good"])]

    def test_six_of_six_is_same(self):
        r = er.rate_compare(self.FALLBACK, ["g", "b", "o", "b", "b", "g"])
        self.assertEqual((r.get("agree"), r.get("total"), r.get("word")), (6, 6, "same"))

    def test_five_of_six_is_slightly_different(self):
        r = er.rate_compare(self.FALLBACK, ["b", "b", "o", "b", "b", "g"])
        self.assertEqual((r.get("agree"), r.get("word")), (5, "slightly different"))

    def test_four_or_fewer_is_different(self):
        r = er.rate_compare(self.FALLBACK, ["b", "g", "o", "b", "b", "g"])
        self.assertEqual((r.get("agree"), r.get("word")), (4, "different"))

    def test_ok_counts_as_good_not_as_bad(self):
        r = er.rate_compare(self.FALLBACK, ["o", "o", "o", "o", "o", "o"])
        self.assertEqual(r.get("agree"), 3)

    def test_verdict_is_the_worst_word_and_ignores_none(self):
        self.assertEqual(er.verdict("same", None, "slightly different"), "slightly different")
        self.assertEqual(er.verdict(None, "same", "different", "slightly different"), "different")
        self.assertEqual(er.verdict("same", None), "same")
        self.assertIsNone(er.verdict(None, None))

    def test_rate_compare_from_the_command_line_prints_the_word(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "fb.json")
            with open(p, "w", encoding="utf-8") as f:
                json.dump(self.FALLBACK, f)
            code, printed = run_main(["rate-compare", "--fallback", p, "--new", "g,b,g,b,b,g"])
            self.assertEqual(code, 0)
            self.assertIn("same", printed)


class OldMachineTests(unittest.TestCase):
    ENV = {"OLD_ENCODER_URL": "http://192.0.2.3:9550", "TEXT_ENCODER_URL": "http://192.0.2.4:9550"}

    def _run(self, tmp, old_cos, env=None):
        wf = os.path.join(tmp, "w.txt")
        with open(wf, "w", encoding="utf-8") as f:
            f.write("\n".join(WORDINGS) + "\n")

        def fake_make(mode, url=None):
            self.assertEqual(mode, "api")
            return fake_encoder(old_cos) if url == self.ENV["OLD_ENCODER_URL"] else fake_encoder(1.0)

        out = io.StringIO()
        with mock.patch.dict(os.environ, self.ENV if env is None else env, clear=True), \
                mock.patch.object(er, "make_encoder", side_effect=fake_make), contextlib.redirect_stdout(out):
            root = os.path.join(tmp, "ref")
            code = er.old_machine(root, wordings_file=wf)
        return code, out.getvalue(), os.path.join(tmp, "ref")

    def test_equal_encoders_save_both_sets_compare_and_say_the_rating_step_is_not_needed(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, printed, root = self._run(tmp, 1.0)
            self.assertEqual(code, 0)
            self.assertTrue(os.path.exists(os.path.join(root, "old-pc", "index.json")))
            self.assertTrue(os.path.exists(os.path.join(root, "laptop", "index.json")))
            self.assertTrue(os.path.exists(os.path.join(root, "compare_oldpc_laptop.json")))
            self.assertEqual(read_json(os.path.join(root, "old-pc", "index.json"))["label"], "old-pc")
            self.assertEqual(read_json(os.path.join(root, "laptop", "index.json"))["label"], "laptop")
            last = printed.strip().splitlines()[-1]
            self.assertTrue(last.endswith("the rating step is not needed"), last)
            self.assertIn("same", last)

    def test_encoders_that_differ_say_so_and_ask_for_the_rating_step(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, printed, root = self._run(tmp, 0.995)
            self.assertEqual(code, 0)
            last = printed.strip().splitlines()[-1]
            self.assertIn("slightly different", last)
            self.assertTrue(last.endswith("do the rating step now"), last)
            self.assertEqual(read_json(os.path.join(root, "compare_oldpc_laptop.json"))["word"], "slightly different")

    def test_no_address_reaches_any_file_or_the_printed_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, printed, root = self._run(tmp, 1.0)
            for rel in (("old-pc", "index.json"), ("laptop", "index.json"), ("compare_oldpc_laptop.json",)):
                path = os.path.join(root, *rel)
                self.assertTrue(os.path.exists(path), rel)
                text = read_text(path)
                self.assertNotIn("://", text, rel)
                self.assertIsNone(IPV4.search(text), rel)
            self.assertIsNone(IPV4.search(printed))
            self.assertNotIn("://", printed)

    def test_a_missing_old_address_prints_one_plain_line_naming_the_variable_and_gives_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, printed, root = self._run(tmp, 1.0, env={"TEXT_ENCODER_URL": self.ENV["TEXT_ENCODER_URL"]})
            self.assertEqual(code, 2)
            lines = [ln for ln in printed.strip().splitlines() if ln.strip()]
            self.assertEqual(len(lines), 1)
            self.assertIn("OLD_ENCODER_URL", lines[0])
            self.assertNotIn("Traceback", printed)


class SaveCommandTests(unittest.TestCase):
    def test_a_missing_laptop_address_is_one_plain_line_and_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ):
                os.environ.pop("TEXT_ENCODER_URL", None)
                code, printed = run_main(["save", "--out", os.path.join(tmp, "x"), "--label", "laptop"])
            self.assertEqual(code, 2)
            self.assertIn("TEXT_ENCODER_URL", printed)
            self.assertEqual(len([ln for ln in printed.splitlines() if ln.strip()]), 1)
            self.assertNotIn("Traceback", printed)


class ImportTests(unittest.TestCase):
    def test_importing_needs_neither_torch_nor_gradio(self):
        code = ("import sys; sys.path.insert(0, %r); import encoder_reference; "
                "bad = [m for m in ('torch', 'gradio', 'gradio_client', 'ardy') if m in sys.modules]; "
                "sys.exit(1 if bad else 0)") % os.path.abspath(SCRIPTS)
        r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
