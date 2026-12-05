"""encoder_reference.py - save and compare the text encoder's output for a fixed set of wordings (Phase 3, plan 03-05; D-26, D-27, D-31).

Why: the encoder that turns a wording ("A person walks forward.") into numbers moved from the old PC to the laptop on 27 Nov. ARDY
makes motion from those numbers, so if the new encoder gives different numbers she may move differently. This tool saves the numbers
for a fixed list of wordings (a "reference set": one file per wording, named by the sha256 of its text, ARDY's own demo-cache scheme
(scripts/interactive_demo/embedding_cache.py), plus an index.json) and compares two sets by numbers.

Uses numpy and the standard library only. ARDY, torch and gradio are imported inside make_encoder() and nowhere else, so the tests and
the compare commands run under any Python that has numpy.

Commands (run from C:\\VaMRT; the encoder commands need the ardy environment's python):
  save --out DIR --label LABEL [--local] [--wordings FILE]   save a set (the laptop through TEXT_ENCODER_URL; --local = this PC's GPU)
  compare A B [--json OUT] [--markdown]                      compare two saved sets by numbers; one word: same / slightly different / different
  rate-compare --fallback FILE --new g,o,b,...               The owner's six blind ratings against the old lab ratings
  stored-check --cache DIR --out FILE                        D-27's first route: do ARDY's stored encodings match any known wording?
  old-machine [--out-root DIR]                               route 1: the old PC's encoder (OLD_ENCODER_URL) against the laptop (TEXT_ENCODER_URL)

No LAN address in a tracked file - before-a-public-push todo: addresses are read only from the environment of the one process that
runs this tool (TEXT_ENCODER_URL for the laptop, OLD_ENCODER_URL for the old PC), never written to an index, a report or a log line.
"""
import argparse
import ast
import datetime
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_ROOT = os.path.normpath(os.path.join(HERE, "..", "encoder_reference"))
DEFAULT_WORDINGS = os.path.join(DEFAULT_ROOT, "wordings.txt")

# Starting values for the one plain word (D-27 leaves the tolerance to Claude; the owner may change them). The word comes from the WORST
# wording's cosine similarity. Relative L2 and the largest absolute difference are shown beside it but are not used for the word:
# the encoder runs in bf16, whose round-off alone is about 1e-2 relative per element, so exact equality is the wrong test.
COS_SAME = 0.999     # at least this: "same"
COS_SLIGHT = 0.99    # from here up to COS_SAME: "slightly different"; below: "different"
WORDS = ("same", "slightly different", "different")     # best to worst

DEMO_CACHE_PLACEHOLDER = "<ARDY folder>\\.cache\\text_embeddings"   # never the real folder: it holds a user name
_IPV4 = re.compile(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b")
_URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://\S+")
_HF_ID = re.compile(r"^[A-Za-z0-9][\w.-]*/[\w.-]+$")


class EncoderError(Exception):
    """The encoder could not be built or did not answer; the message is plain words, with no address in it."""


def scrub(text):
    """Take any address out of a message before it is printed (a library error can quote the URL it tried)."""
    return _IPV4.sub("<address>", _URL.sub("<address>", str(text)))


def text_key(text):
    """ARDY's demo-cache key for a wording: the sha256 of its UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_wordings(path):
    """The lines of a wordings file, stripped, without blank lines or repeats, in file order."""
    out, seen = [], set()
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            t = line.strip()
            if t and t not in seen:
                seen.add(t)
                out.append(t)
    return out


def _to_numpy(x):
    if hasattr(x, "detach"):          # a torch tensor (bf16 has no numpy form, so go through float32)
        x = x.detach().float().cpu().numpy()
    return np.asarray(x, dtype=np.float32)


def _version(name):
    try:
        return importlib.metadata.version(name)
    except importlib.metadata.PackageNotFoundError:
        return None


def _encoder_model():
    """ARDY_TEXT_ENCODER_INT8 only when it is a Hugging Face id; a local folder is written as "local folder" (it holds a user name)."""
    v = os.environ.get("ARDY_TEXT_ENCODER_INT8", "").strip()
    if not v:
        return None
    return v if _HF_ID.match(v) and not os.path.exists(v) else "local folder"


def save_set(encoder, wordings, out_dir, label, mode, log=None):
    """Encode each wording once and save <sha256>.npy (float32, the unpadded rows) plus index.json. Returns the index.

    `encoder` is called like ARDY's text encoder: encoder([text]) -> (padded array [1, L, D], lengths). Never takes or writes a URL."""
    os.makedirs(out_dir, exist_ok=True)
    entries = []
    for i, text in enumerate(wordings, 1):
        padded, lengths = encoder([text])
        arr = _to_numpy(padded)[0, :int(lengths[0])].astype(np.float32)
        key = text_key(text)
        np.save(os.path.join(out_dir, key + ".npy"), arr)
        entries.append({"text": text, "sha256": key, "shape": list(arr.shape)})
        if log is not None and (i % 20 == 0 or i == len(wordings)):
            log("  %s: %d/%d wordings" % (label, i, len(wordings)))
    index = {
        "label": label,
        "date": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "mode": mode,
        "python": platform.python_version(),
        "numpy": _version("numpy"),
        "torch": _version("torch"),
        "gradio_client": _version("gradio_client"),
        "encoder_model": _encoder_model(),
        "encoder_raw_flag": os.environ.get("ARDY_TEXT_ENCODER_INT8_RAW") or None,
        "wordings": entries,
    }
    index = {k: v for k, v in index.items() if v is not None}
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, indent=1, ensure_ascii=False)
    return index


def _read_set(folder):
    """({sha256: path}, {sha256: text}, label) of a folder of <sha256>.npy files; an index.json, if there, gives texts and the label."""
    files = {n[:-4]: os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".npy")}
    texts, label = {}, None
    idx = os.path.join(folder, "index.json")
    if os.path.exists(idx):
        with open(idx, encoding="utf-8") as f:
            data = json.load(f)
        label = data.get("label")
        texts = {w["sha256"]: w["text"] for w in data.get("wordings", [])}
    return files, texts, label or os.path.basename(os.path.normpath(folder))


def _word_for(cosine):
    if cosine >= COS_SAME:
        return WORDS[0]
    return WORDS[1] if cosine >= COS_SLIGHT else WORDS[2]


def compare_sets(a_dir, b_dir):
    """Compare two sets by the sha256 file names they share. Relative L2 is measured against the first set (a).

    Either folder may lack an index (ARDY's demo cache has none); texts come from whichever side has one."""
    a_files, a_texts, a_label = _read_set(a_dir)
    b_files, b_texts, b_label = _read_set(b_dir)
    texts = dict(b_texts)
    texts.update(a_texts)
    per = []
    for key in sorted(set(a_files) & set(b_files)):
        a = np.load(a_files[key]).astype(np.float64)
        b = np.load(b_files[key]).astype(np.float64)
        if a.shape != b.shape:
            per.append({"sha256": key, "text": texts.get(key), "cosine": 0.0, "max_abs": None, "rel_l2": None,
                        "shape_mismatch": [list(a.shape), list(b.shape)]})
            continue
        a, b = a.ravel(), b.ravel()
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        cos = float(np.dot(a, b) / (na * nb)) if na > 0 and nb > 0 else 0.0
        per.append({"sha256": key, "text": texts.get(key), "cosine": cos, "max_abs": float(np.max(np.abs(a - b))),
                    "rel_l2": float(np.linalg.norm(a - b) / na) if na > 0 else None})
    worst = sorted(per, key=lambda r: (r["cosine"], r["sha256"]))[:3]
    result = {
        "a_label": a_label, "b_label": b_label,
        "a_files": len(a_files), "b_files": len(b_files), "shared": len(per),
        "only_a": [{"sha256": k, "text": texts.get(k)} for k in sorted(set(a_files) - set(b_files))],
        "only_b": [{"sha256": k, "text": texts.get(k)} for k in sorted(set(b_files) - set(a_files))],
        "thresholds": {"same": COS_SAME, "slightly_different": COS_SLIGHT},
        "worst": worst, "per": per, "word": None,
    }
    if per:
        cosines = [r["cosine"] for r in per]
        result["mean_cosine"] = float(np.mean(cosines))
        result["min_cosine"] = float(min(cosines))
        result["max_abs_max"] = max((r["max_abs"] for r in per if r["max_abs"] is not None), default=None)
        result["rel_l2_max"] = max((r["rel_l2"] for r in per if r["rel_l2"] is not None), default=None)
        result["word"] = _word_for(result["min_cosine"])
    return result


def _variants(text):
    t = text.strip()
    return [t, t[:-1] if t.endswith(".") else t + "."]


def _stream_evidence(scripts_dir):
    """Quote where ardy_stream.py keeps its encodings (research F1) and check that the code that fills it writes nothing to disk."""
    ev = {"file": "pc/scripts/ardy_stream.py", "lines": [], "disk_writes_in_encoding_code": None}
    want = ("self._text_cache = {}", "self._text_cache[key] = hit", "hit = self.model._encode_text([key])")
    path = os.path.join(scripts_dir, "ardy_stream.py")
    try:
        with open(path, encoding="utf-8") as f:
            src = f.read()
        for n, line in enumerate(src.splitlines(), 1):
            if line.strip() in want:
                ev["lines"].append({"line": n, "text": line.strip()})
        tree = ast.parse(src)
        bad = re.compile(r"\b(np|numpy|torch)\.(save|savez|savez_compressed)\b|\bpickle\b|\.write\(|\bopen\(")
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in ("_embed", "prefetch"):
                if bad.search(ast.get_source_segment(src, node) or ""):
                    found.append(node.name)
        ev["disk_writes_in_encoding_code"] = found
        extras = os.path.join(scripts_dir, "stream_extras.py")
        with open(extras, encoding="utf-8") as f:
            esrc = f.read()
        for node in ast.walk(ast.parse(esrc)):
            if isinstance(node, ast.FunctionDef) and node.name == "prewarm":
                ev["prewarm"] = {"file": "pc/scripts/stream_extras.py",
                                 "disk_writes": bool(bad.search(ast.get_source_segment(esrc, node) or ""))}
    except (OSError, SyntaxError) as e:
        ev["could_not_read"] = scrub(type(e).__name__)
    return ev


def stored_check(cache_dir, texts):
    """D-27's first route: hash each known text as written and with/without its final full stop and match against the
    <sha256>.npy names in `cache_dir` (ARDY's demo cache stores hashes, never texts). Never writes the folder's real path."""
    files = {n[:-4] for n in os.listdir(cache_dir) if n.endswith(".npy")}
    tried = []
    for t in texts:
        t = t.strip()
        if t and t not in tried:
            tried.append(t)
    variants, matches = [], {}
    for t in tried:
        for v in _variants(t):
            if v not in variants:
                variants.append(v)
            key = text_key(v)
            if key in files:
                matches[key] = v
    return {
        "date": datetime.date.today().isoformat(),
        "texts_tried": len(tried),
        "variants_tried": len(variants),
        "cache_folder": DEMO_CACHE_PLACEHOLDER,
        "cache_files": len(files),
        "matches": matches,
        "cannot_check": [
            "ARDY's demo cache stores only the hash of each text, never the text: the %d stored file(s) with no match cannot be "
            "traced to any wording, so they cannot serve as old output." % (len(files) - len(matches)),
            "The stream keeps its encodings in memory only (Streamer._text_cache in ardy_stream.py, filled by _embed and by the "
            "start-up pre-encoding of wordings.txt; nothing is written to disk), so the 73 prompts of sitting 2 left no file to compare.",
        ],
    }


def rate_compare(fallback, new):
    """Her blind ratings (g, o or b) against the old lab ratings. `fallback`: the list in fallback.json, in the sheet's order.
    Old good or ok agrees with new g or o; old bad agrees with new b. 6 of 6 same, 5 of 6 slightly different, fewer different."""
    entries = fallback["wordings"] if isinstance(fallback, dict) else fallback
    letters = [x.strip().lower() for x in (new.split(",") if isinstance(new, str) else new)]
    if len(letters) != len(entries) or any(x not in ("g", "o", "b") for x in letters):
        raise ValueError("give exactly %d ratings, each g, o or b (for example g,o,b,b,g,b)" % len(entries))
    rows, agree = [], 0
    for e, n in zip(entries, letters):
        ok = (n in ("g", "o")) == (e["rating"] in ("good", "ok"))
        agree += ok
        rows.append({"wording": e.get("wording"), "old": e["rating"], "new": n, "agree": ok})
    word = WORDS[0] if agree == len(rows) else WORDS[1] if agree == len(rows) - 1 else WORDS[2]
    return {"agree": agree, "total": len(rows), "word": word, "rows": rows}


def verdict(*words):
    """The worst of the words given; None is ignored (a check that did not run); None when none ran."""
    given = [w for w in words if w is not None]
    return max(given, key=WORDS.index) if given else None


def make_encoder(mode, url=None):
    """The only place ARDY is imported. mode "api": the laptop (or the old PC) at `url`, or TEXT_ENCODER_URL; "local": this PC's GPU."""
    if mode == "api":
        url = url or os.environ.get("TEXT_ENCODER_URL")
        if not url:
            raise EncoderError("TEXT_ENCODER_URL is not set in this console")
    try:
        from ardy.model.load_model import load_text_encoder
    except ImportError:
        raise EncoderError("ARDY cannot be imported here: run this with the ardy environment's python.exe")
    try:
        if mode == "api":
            enc = load_text_encoder(mode="api", url=url, device="cpu")   # cpu: the numbers come over the LAN, no GPU needed
            enc(["healthcheck"])                                          # fails now, with a plain message, if nothing answers
            return enc
        return load_text_encoder(mode="local")
    except Exception as e:  # any library error: say it in words, with any address taken out
        raise EncoderError("the encoder did not load or answer (%s: %s)" % (type(e).__name__, scrub(e)))


def _write_json(path, data):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


def old_machine(out_root, wordings_file=None):
    """Route 1: the fixed wordings through the old PC's encoder (OLD_ENCODER_URL) and through the laptop (TEXT_ENCODER_URL), compared.
    Writes out_root/old-pc, out_root/laptop and out_root/compare_oldpc_laptop.json. Returns the exit code; the last line printed is
    the one the owner reads."""
    old_url, new_url = os.environ.get("OLD_ENCODER_URL"), os.environ.get("TEXT_ENCODER_URL")
    for name, val in (("OLD_ENCODER_URL", old_url), ("TEXT_ENCODER_URL", new_url)):
        if not val:
            print("%s is not set in this console: paste the whole line from the chat again, then run it." % name)
            return 2
    wordings = load_wordings(wordings_file or DEFAULT_WORDINGS)
    for label, url, folder in (("old-pc", old_url, "old-pc"), ("laptop", new_url, "laptop")):
        try:
            encoder = make_encoder("api", url=url)
            save_set(encoder, wordings, os.path.join(out_root, folder), label, "api", log=print)
        except Exception as e:  # EncoderError or a network error mid-run: one plain line, no address
            print("the %s encoder did not answer (%s); nothing more was saved." % (label, scrub(e)))
            return 2
    result = compare_sets(os.path.join(out_root, "old-pc"), os.path.join(out_root, "laptop"))
    _write_json(os.path.join(out_root, "compare_oldpc_laptop.json"), result)
    tail = "the rating step is not needed" if result["word"] == WORDS[0] else "do the rating step now"
    print("old PC against laptop: %s (%d wordings, worst cosine %.6f); %s"
          % (result["word"], result["shared"], result["min_cosine"], tail))
    return 0


# ---------------------------------------------------------------------------------------------- command line

def _fmt(x, spec):
    return "-" if x is None else format(x, spec)


def _print_compare(r, markdown):
    print("compare %s against %s: %s" % (r["a_label"], r["b_label"], r["word"] or "nothing shared"))
    print("  shared wordings: %d (%s: %d files, %s: %d files); only in %s: %d; only in %s: %d"
          % (r["shared"], r["a_label"], r["a_files"], r["b_label"], r["b_files"],
             r["a_label"], len(r["only_a"]), r["b_label"], len(r["only_b"])))
    if not r["shared"]:
        return
    print("  cosine: mean %.6f, worst %.6f; largest max-abs difference %s; largest relative L2 %s"
          % (r["mean_cosine"], r["min_cosine"], _fmt(r["max_abs_max"], ".4g"), _fmt(r["rel_l2_max"], ".4g")))
    if markdown:
        print("")
        print("| Wording (worst three) | Cosine | Max abs | Rel L2 |")
        print("|---|---|---|---|")
        for w in r["worst"]:
            print("| %s | %.6f | %s | %s |" % (w["text"] or w["sha256"][:12], w["cosine"], _fmt(w["max_abs"], ".4g"), _fmt(w["rel_l2"], ".4g")))
    else:
        for w in r["worst"]:
            print("  worst: %.6f  %s" % (w["cosine"], w["text"] or w["sha256"][:12]))


def _texts_from_sources(args, cache_dir):
    """Every known wording, with where it came from: the fixed list, the lab, verified_prompts, the translation cache, ARDY's demo."""
    sources = {}

    def add(name, items):
        sources[name] = [i.strip() for i in items if isinstance(i, str) and i.strip()]

    add("wordings.txt (the fixed set)", load_wordings(args.wordings) if os.path.exists(args.wordings) else [])
    try:
        with open(args.lab, encoding="utf-8") as f:
            add("lab_results.json (rated wordings)", list(json.load(f)))
    except OSError:
        add("lab_results.json (rated wordings)", [])
    try:
        with open(args.verified, encoding="utf-8") as f:
            add("verified_prompts.json", [v for k, v in json.load(f).items() if not k.startswith("_")])
    except OSError:
        add("verified_prompts.json", [])
    answers = []
    try:
        with open(args.translation_cache, encoding="utf-8") as f:
            for entry in json.load(f).get("entries", {}).values():
                line = entry.get("line", "")
                if line == "KEEP":
                    continue
                for part in re.sub(r"\[free\]", "", line).split(">>"):
                    answers.append(re.sub(r"\s*@\d+\s*$", "", part.strip()))
    except OSError:
        pass
    add("translation cache answers", answers)
    demo = []
    demo_dir = args.demo_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.normpath(cache_dir))), "scripts", "interactive_demo")
    for root, _dirs, names in os.walk(demo_dir):
        for n in names:
            if n.endswith((".py", ".json", ".txt", ".md")):
                try:
                    with open(os.path.join(root, n), encoding="utf-8") as f:
                        demo += re.findall(r"[\"'](A person[^\"'\n]{3,200})[\"']", f.read())
                except OSError:
                    pass
    add("ARDY demo example prompts", demo)
    return sources


def _cmd_stored_check(args):
    if not os.path.isdir(args.cache):
        print("the demo cache folder was not found: %s" % args.cache)
        return 2
    sources = _texts_from_sources(args, args.cache)
    texts = [t for items in sources.values() for t in items]
    result = stored_check(args.cache, texts)
    result["sources"] = {name: len(set(items)) for name, items in sources.items()}
    result["stream_keeps_encodings_in_memory_only"] = _stream_evidence(HERE)
    _write_json(args.out, result)
    print("stored-check: %d wordings (%d variants) against %d stored files: %d match(es)"
          % (result["texts_tried"], result["variants_tried"], result["cache_files"], len(result["matches"])))
    for key, text in result["matches"].items():
        print("  match: %s  %s" % (key[:12], text))
    return 0


def _cmd_save(args):
    mode = "local" if args.local else "api"
    if mode == "api" and not os.environ.get("TEXT_ENCODER_URL"):
        print("TEXT_ENCODER_URL is not set in this console: set it to the laptop's address for this one run, then run the command again.")
        return 2
    try:
        encoder = make_encoder(mode)
        index = save_set(encoder, load_wordings(args.wordings), args.out, args.label, mode, log=print)
    except Exception as e:  # EncoderError, a missing wordings file or a network error mid-run: one plain line, no address
        print("nothing was saved: %s" % scrub(e))
        return 2
    print("saved %d wordings as '%s' (%s)" % (len(index["wordings"]), args.label, mode))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="Save and compare the text encoder's output for a fixed set of wordings.")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("save", help="save a reference set")
    s.add_argument("--out", required=True)
    s.add_argument("--label", required=True)
    s.add_argument("--local", action="store_true", help="load the encoder on this PC instead of using TEXT_ENCODER_URL")
    s.add_argument("--wordings", default=DEFAULT_WORDINGS)
    c = sub.add_parser("compare", help="compare two saved sets")
    c.add_argument("a")
    c.add_argument("b")
    c.add_argument("--json", metavar="OUT")
    c.add_argument("--markdown", action="store_true")
    r = sub.add_parser("rate-compare", help="her six ratings against the old lab ratings")
    r.add_argument("--fallback", default=os.path.join(DEFAULT_ROOT, "fallback.json"))
    r.add_argument("--new", required=True, help="g,o,b,... in the sheet's order")
    k = sub.add_parser("stored-check", help="match known wordings against ARDY's stored encodings")
    k.add_argument("--cache", required=True)
    k.add_argument("--out", required=True)
    k.add_argument("--wordings", default=DEFAULT_WORDINGS)
    k.add_argument("--lab", default=os.path.join(HERE, "lab_results.json"))
    k.add_argument("--verified", default=os.path.join(HERE, "verified_prompts.json"))
    k.add_argument("--translation-cache", default=os.path.join(
        os.path.dirname(os.environ.get("VAMRT_PROMPT_FILE", "C:\\ARDY2BVH\\prompt.txt")), "translation_cache.json"))
    k.add_argument("--demo-dir", default=None)
    o = sub.add_parser("old-machine", help="route 1: the old PC's encoder against the laptop")
    o.add_argument("--out-root", default=DEFAULT_ROOT)
    o.add_argument("--wordings", default=DEFAULT_WORDINGS)
    args = p.parse_args(argv)

    if args.cmd == "save":
        return _cmd_save(args)
    if args.cmd == "compare":
        result = compare_sets(args.a, args.b)
        _print_compare(result, args.markdown)
        if args.json:
            _write_json(args.json, result)
        return 0
    if args.cmd == "rate-compare":
        try:
            with open(args.fallback, encoding="utf-8") as f:
                result = rate_compare(json.load(f), args.new)
        except (OSError, ValueError) as e:
            print(str(e))
            return 2
        for row in result["rows"]:
            print("  %s: old %s, yours %s -> %s" % (row["wording"], row["old"], row["new"], "agree" if row["agree"] else "differ"))
        print("ratings: %d of %d agree: %s" % (result["agree"], result["total"], result["word"]))
        return 0
    if args.cmd == "stored-check":
        return _cmd_stored_check(args)
    return old_machine(args.out_root, wordings_file=args.wordings)


if __name__ == "__main__":
    sys.exit(main())
