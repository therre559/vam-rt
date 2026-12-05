"""install_selftest.py - the self-test at the end of the install: says what works, one line each.

Called by pc/install.ps1 with the "ardy" environment's Python (the owner, 30 Nov: the install "should end with a self-test that says
what works"). It can also be run by hand:

    python install_selftest.py --ardy-dir <...\\pc\\ardy> --converter <...\\pc\\ardy2bvh\\ardy2bvh.py> --work <...\\pc\\work>

What it checks, in this order:
  1. the graphics card is seen by PyTorch (a CUDA build, not the processor-only one)
  2. the text encoder loads on this PC and encodes one line (8-bit build, about 8 GB of graphics memory; skipped with a plain
     message when less is free; with --encoder-url the encoder service at that address is asked instead)
  3. ARDY generates 20 chunks, and how long one chunk takes against the 0.8 s a chunk lasts when played
  4. the converter writes a BVH file from what ARDY generated

The encoder is loaded alone, used once and released before ARDY is loaded, so the test needs about 8 GB of graphics memory at its
peak and not the 14 GB the two need together.

Each line starts with OK, FAIL or SKIP. The last line is "SELFTEST <n> ok, <n> failed, <n> skipped", followed by PROVEN or NOT PROVEN.
Exit code 0 only when nothing failed AND motion was really generated AND the converter really wrote a BVH file (the owner, 30 Nov:
"the installer does not ship unless its self-test generates motion and the converter writes a file"); 1 if anything failed; 2 if nothing
failed but one of those two was skipped (for example too little free graphics memory), so the install is not proven.
Nothing here reads, asks for or prints an API key.
"""
import argparse
import gc
import os
import subprocess
import sys
import tempfile
import time

LINE = "A person waves their right hand."
ENCODER_NEEDS_GB = 8.5      # the 8-bit build: 8.04 GB resident (its model card), plus a margin
ARDY_NEEDS_GB = 1.5         # ARDY alone: about 1 GB while generating (measured 2 and 3 Dec), plus a margin. Was 6.0, an old note.
CHUNK_FRAMES = 16           # the stream's --commit-frames 16 at 20 frames a second: one chunk lasts 0.8 s
RESULTS = []
PROVEN = {"motion": False, "bvh": False}     # the two things an install is judged by (30 Nov)


def say(status, text):
    RESULTS.append(status)
    print("%-4s %s" % (status, text), flush=True)


def free_gb(torch):
    free, total = torch.cuda.mem_get_info()
    return free / 2 ** 30, total / 2 ** 30


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ardy-dir", required=True, help="the ARDY folder (the one that holds 'ardy' and 'scripts')")
    ap.add_argument("--converter", required=True, help="path of ardy2bvh.py")
    ap.add_argument("--work", required=True, help="a folder the test may write its BVH into")
    ap.add_argument("--encoder-url", default="", help="ask an encoder service instead of loading the encoder on this PC")
    ap.add_argument("--encoder-repo", default="voxta/Llama-3-8B-LLM2Vec-ARDY-INT8")
    ap.add_argument("--model", default="core", help="the ARDY model (default: core, the Horizon40 checkpoint the stream is built on)")
    ap.add_argument("--chunks", type=int, default=20)
    args = ap.parse_args()

    os.chdir(args.ardy_dir)
    sys.path.insert(0, args.ardy_dir)
    sys.path.insert(0, os.path.join(args.ardy_dir, "scripts"))

    # ------------------------------------------------------------------ 1. the card
    try:
        import torch
    except Exception as e:
        say("FAIL", "PyTorch does not import (%s: %s). Nothing else can be tested." % (type(e).__name__, e))
        return finish()
    if not torch.cuda.is_available():
        say("FAIL", "PyTorch %s does not see a graphics card. '+cpu' in that version means the processor-only build was "
                    "installed; run the install again, it replaces it." % torch.__version__)
        return finish()
    free, total = free_gb(torch)
    say("OK", "graphics card seen by PyTorch %s: %s, %.1f GB, %.1f GB free" % (torch.__version__, torch.cuda.get_device_name(0), total, free))

    # ------------------------------------------------------------------ 2. the text encoder
    feat = mask = None
    try:
        from ardy.model.load_model import load_text_encoder
        if args.encoder_url:
            t0 = time.time()
            enc = load_text_encoder(mode="api", url=args.encoder_url)
            where = "the encoder service at " + args.encoder_url
        elif free < ENCODER_NEEDS_GB:
            enc = None
            say("SKIP", "text encoder: it needs about %.1f GB of graphics memory and %.1f GB is free. Close VaM and other programs "
                        "that use the card and run the self-test again, or use an encoder service on a second PC." % (ENCODER_NEEDS_GB, free))
        else:
            os.environ.setdefault("ARDY_TEXT_ENCODER_INT8", args.encoder_repo)
            t0 = time.time()
            enc = load_text_encoder(mode="local")
            where = "loaded on this PC in %.0f s (%s)" % (time.time() - t0, os.environ["ARDY_TEXT_ENCODER_INT8"])
        if enc is not None:
            t1 = time.time()
            with torch.no_grad():
                text_feat, lengths = enc([LINE])
            took = time.time() - t1
            text_feat = text_feat.to("cuda:0")
            n, maxlen = text_feat.shape[:2]
            mask = torch.arange(maxlen, device="cuda:0").expand(n, maxlen) < torch.tensor(lengths, device="cuda:0")[:, None]
            feat = text_feat.clone()
            if not bool(torch.isfinite(feat).all()) or float(feat.abs().sum()) == 0.0:
                say("FAIL", "text encoder: it answered, but the result is empty or not a number (shape %s)" % (tuple(feat.shape),))
                feat = None
            else:
                say("OK", "text encoder: %s; one line encoded in %.2f s, result shape %s" % (where, took, tuple(feat.shape)))
            del enc, text_feat
            gc.collect()
            torch.cuda.empty_cache()
    except Exception as e:
        say("FAIL", "text encoder: %s: %s" % (type(e).__name__, str(e)[:400]))
        feat = None
        gc.collect()
        torch.cuda.empty_cache()

    # ------------------------------------------------------------------ 3. ARDY, 20 chunks
    full = None
    fps = None
    if feat is None:
        say("SKIP", "ARDY generation: it needs the text encoder's result, which is missing (see the line above)")
    else:
        try:
            free, _total = free_gb(torch)
            if free < ARDY_NEEDS_GB:
                raise RuntimeError("ARDY needs about %.1f GB of graphics memory and %.1f GB is free" % (ARDY_NEEDS_GB, free))
            from ardy.model import load_model
            from ardy.model.loading import get_env_var
            from ardy.model.registry import resolve_model_name
            ckpt = get_env_var("CHECKPOINTS_DIR")
            resolved = resolve_model_name(args.model, checkpoints_dir=ckpt)
            t0 = time.time()
            m = load_model(resolved, device="cuda:0", checkpoints_dir=ckpt, text_encoder=False)   # the encoder is not loaded again
            load_s = time.time() - t0
            fps = float(m.motion_rep.fps)
            patch = int(m.num_frames_per_token)
            horizon = int(m.gen_horizon_len)
            keep = (CHUNK_FRAMES // patch) * patch or patch
            hist_max = (40 // patch) * patch                      # the stream's --history 40
            steps = max(1, min(6, int(m.diffusion.num_base_steps)))   # the stream's --steps 6
            hist, times = None, []
            for _ in range(max(2, args.chunks)):
                hist_len = 0 if hist is None else int(hist.shape[1])
                num_frames = hist_len + horizon
                t1 = time.time()
                with torch.no_grad():
                    samples = m.autoregressive_step(
                        num_frames=num_frames, num_denoising_steps=steps, motion_mask=None, observed_motion=None,
                        cfg_weight=(3.0, 2.0), texts=None, text_feat=feat, text_pad_mask=mask,
                        init_history_sequence=hist, init_global_translation=None, init_first_heading_angle=None)
                    full = m.motion_rep.inverse(m.motion_rep.unnormalize(samples), is_normalized=False)
                torch.cuda.synchronize()
                times.append((time.time() - t1) * 1000.0)
                tail = samples[:, :hist_len + keep]
                n = (min(int(tail.shape[1]), hist_max) // patch) * patch
                hist = tail[:, -n:].clone()
            steady = sorted(times[1:])                               # the first chunk pays for warming up
            median, worst = steady[len(steady) // 2], steady[-1]
            chunk_ms = keep / fps * 1000.0
            verdict = "keeps up with real time" if worst < chunk_ms * 0.75 else (
                "only just keeps up: little room left for VaM on the same card" if median < chunk_ms else "does NOT keep up with real time")
            PROVEN["motion"] = True
            say("OK" if median < chunk_ms else "FAIL",
                "ARDY (%s, loaded in %.0f s): %d chunks, %.0f ms a chunk (worst %.0f ms, first %.0f ms) against the %.0f ms a chunk "
                "lasts: %s. (VaM was not running in this test; it shares the card.)"
                % (resolved, load_s, len(times), median, worst, times[0], chunk_ms, verdict))
        except Exception as e:
            say("FAIL", "ARDY generation: %s: %s" % (type(e).__name__, str(e)[:400]))
            full = None

    # ------------------------------------------------------------------ 4. the converter
    if full is None:
        say("SKIP", "converter: nothing was generated to convert (see the line above)")
    elif not os.path.isfile(args.converter):
        say("FAIL", "converter: ardy2bvh.py is not at %s" % args.converter)
    else:
        try:
            from ardy.tools import to_numpy
            import ardy_to_vam as a2v
            os.makedirs(args.work, exist_ok=True)
            with tempfile.TemporaryDirectory() as tmp:
                npz = os.path.join(tmp, "selftest.npz")
                a2v.save_npz(npz, to_numpy(full), fps, LINE)
                r = subprocess.run([sys.executable, args.converter, npz, "--scale", "100"], capture_output=True, text=True)
                bvh = os.path.join(tmp, "selftest.bvh")
                if r.returncode != 0 or not os.path.isfile(bvh):
                    raise RuntimeError("ardy2bvh.py ended with code %s: %s" % (r.returncode, (r.stdout + r.stderr)[-300:]))
                with open(bvh, newline="") as f:
                    text = f.read()
            if "MOTION" not in text or "HIERARCHY" not in text:
                raise RuntimeError("the file it wrote is not a BVH file")
            renamed, mapped, _skipped = a2v.rename_bvh_text(text)
            out = os.path.join(args.work, "selftest_vam.bvh")
            with open(out, "w", newline="") as f:
                f.write(renamed)
            PROVEN["bvh"] = os.path.getsize(out) > 0
            say("OK", "converter: wrote %s (%d bytes, %d joints renamed for VaM)" % (out, len(renamed), len(mapped)))
        except Exception as e:
            say("FAIL", "converter: %s: %s" % (type(e).__name__, str(e)[:400]))
    return finish()


def finish():
    ok, bad, skip = RESULTS.count("OK"), RESULTS.count("FAIL"), RESULTS.count("SKIP")
    missing = [what for key, what in (("motion", "no motion was generated"), ("bvh", "the converter wrote no file")) if not PROVEN[key]]
    proven = not bad and not missing
    print("SELFTEST %d ok, %d failed, %d skipped - %s" % (ok, bad, skip, "PROVEN: motion generated and a BVH written" if proven
          else "NOT PROVEN" + ((": " + " and ".join(missing)) if missing else ": see the FAIL lines")), flush=True)
    return 0 if proven else (1 if bad else 2)


if __name__ == "__main__":
    sys.exit(main())
