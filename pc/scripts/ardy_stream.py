"""ardy_stream.py - continuous ARDY generation -> VaM, one chunk at a time.

Unlike ardy_to_vam.py (one independent clip per prompt), this keeps the character's motion
history between chunks and uses ARDY's own streaming call (model.autoregressive_step, the same
one the interactive demo uses). Each chunk continues from where the last one ended, in world
coordinates, so position and heading carry over automatically.

Put this file next to ardy_to_vam.py (the ARDY `scripts` folder) and run it from the ARDY
folder with the `ardy` conda environment active:

    python scripts/ardy_stream.py --out-dir "<VaM>\\Saves\\Animation\\ardy"

Then type prompts. The character keeps moving; a new prompt takes effect at the next chunk.
    > A person walks forward.
    > A person waves with their right hand.
    /reset       forget history (character restarts at the origin)
    quit

Sequences: an ACTION prompt ("stands up") describes a transition, so the model keeps re-doing it
every chunk. Follow it with a STATE prompt to hold the result:
    A person stands up. >> A person stands upright.
    A person sits down in a chair. @3 >> A person sits in a chair.      (@3 = play the first part 3 s)
Add [free] anywhere in the line for activities that keep moving (dancing, jogging, waving): it turns
off the "freeze a still hold in place" feature for that prompt, so a pause in the activity isn't mistaken
for a hold:
    A person dances. [free]
The first part plays for --action-seconds (default 2) unless @N is given, then it switches to the
last part, which holds until you change the prompt.

Useful options:
    --model core8        the Horizon8 checkpoint (0.4 s per step instead of 2 s): much more
                         responsive. Combine with --chunk-seconds to batch several steps per file.
    --chunk-seconds 1.2  how much motion goes in each BVH file
    --history 20         frames of history fed back each step (more = smoother, default = 1 token)
    --steps N            denoising steps (fewer = faster, rougher)
    --postprocess        run ARDY's foot-skate cleanup on each chunk (off by default: it adds
                         latency and can cause tiny seams at chunk edges)
"""

import argparse
import math
import os
import re
import sys
import threading
import time
import warnings
from pathlib import Path

os.environ.setdefault("TQDM_DISABLE", "1")
warnings.filterwarnings("ignore")
VERSION = "ardy_stream v39 (via points on one approach; sequences, turn before a walk that starts behind her; freeze-hold; social facing; walk-then-pose chaining, styled planned walks; crouch recovery, stream status for the prompter; receding horizon, sparse-goal moves; facing checked against her walking; ground snap, approach in VaM coordinates; moves from the prompt file, world-file follow; adaptive steps; pre-encoded wordings, held-pose guard; smooth held joins, seam meter; typed moves incl. /home from anywhere; stand guard; duration guard; upside-down recovery, repeat requests, no-motion fallback)"


class _DropLines:
    """Wrap a stream and silently drop the endless 'MatMul8bitLt: ...' lines from bitsandbytes."""

    NEEDLE = "MatMul8bitLt"

    def __init__(self, stream):
        self._s = stream
        self._swallow_nl = False

    def write(self, text):
        if self._swallow_nl:
            self._swallow_nl = False
            if text == "\n":
                return 1
        if self.NEEDLE in text:
            kept = []
            for ln in text.splitlines(keepends=True):
                if self.NEEDLE in ln:
                    if not ln.endswith("\n"):
                        self._swallow_nl = True
                else:
                    kept.append(ln)
            rest = "".join(kept)
            if rest:
                self._s.write(rest)
            return len(text)
        return self._s.write(text)

    def __getattr__(self, name):
        return getattr(self._s, name)


if "--show-warnings" not in sys.argv:
    sys.stdout = _DropLines(sys.stdout)
    sys.stderr = _DropLines(sys.stderr)

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import vamrt_log  # noqa: E402  (copies everything printed to C:\VaMRT\logs\stream_<time>.log)
except ImportError:   # an incomplete install must not stop the stream; only the log file is lost
    vamrt_log = None
if vamrt_log is not None and __name__ == "__main__":
    vamrt_log.start("stream")   # here, before the model imports, so their messages are in the file too
import ardy_to_vam as a2v  # noqa: E402  (reuses ArdyGenerator, save_npz, rename_bvh_text, ...)
try:
    import move_control  # noqa: E402  (typed moves)
except ImportError:      # an incomplete install must not stop the stream; only the typed moves are lost
    move_control = None
try:
    import hold_blend    # noqa: E402  (smooth joins while a pose is held)
except ImportError:      # same: without it the held pose just keeps its small periodic snap
    hold_blend = None

try:
    import stream_extras  # noqa: E402  (pre-encoding, held-pose guard)
except ImportError:      # without it the stream just runs as before
    stream_extras = None
try:
    import supervisor    # noqa: E402  (plan 02-07: the motion supervisor and the recovery ladder)
except ImportError:      # without it the stream just runs as before: no verdicts, no SHADOW lines, no ladder
    supervisor = None
# 28 Nov, D-00f: guard switch hook (restructure only; plan 03-12 adds the modes)
try:
    import guard_switch as gsw  # noqa: E402  (every guard decision asks gsw.fire(...); in this copy it always says act)
except ImportError:      # without it every guard acts as before (the stand-in says nothing: a missing-file warning would be new log text, plan 03-12 adds it)
    class gsw:
        @staticmethod
        def fire(name, reason=None, episode=None):
            return True

PICKUP_DELAY = 0.10  # the VaM plugin polls every 0.1 s


# --------------------------------------------------------------------------- helpers
def joint_speed(output, fps):
    """Average joint speed over a chunk, in m/s (0 = frozen). None if it can't be measured."""
    import numpy as np

    try:
        pj = np.asarray(output["posed_joints"])[0]  # [T, J, 3]
        if pj.shape[0] < 2:
            return None
        step = np.linalg.norm(np.diff(pj, axis=0), axis=-1)  # metres moved per frame, per joint
        return float(step.mean() * fps)
    except Exception:
        return None


def seam_stats(prev_tail, joints):
    """How rough is the join between the last chunk and this one, compared with the chunk itself?

    prev_tail: joint positions of the previous chunk's last frames, [k >= 2, J, 3]; joints: this chunk, [T, J, 3] (metres).
    The join is judged by where the first new frame lands against a straight-line continuation of the old motion
    (the same prediction the BVH player's blend uses): in smooth motion that miss is as small as the frame-to-frame
    acceleration inside the chunk, and a pop or twitch at the seam makes it much larger.
    Returns None if it cannot be measured, else a dict: miss (mean metres over joints), typical (the chunk's own mean
    acceleration, metres), ratio (miss / typical), worst (joint index) and worst_m."""
    import numpy as np

    try:
        prev_tail = np.asarray(prev_tail, dtype=float)
        joints = np.asarray(joints, dtype=float)
        if prev_tail.ndim != 3 or joints.ndim != 3 or prev_tail.shape[0] < 2 or joints.shape[0] < 4:
            return None
        if prev_tail.shape[1:] != joints.shape[1:]:
            return None
        expected = prev_tail[-1] + (prev_tail[-1] - prev_tail[-2])
        miss = np.linalg.norm(joints[0] - expected, axis=-1)                      # per joint
        d2 = joints[2:] - 2.0 * joints[1:-1] + joints[:-2]
        typical = float(np.median(np.linalg.norm(d2, axis=-1).mean(axis=-1)))     # per frame, then the usual frame
        worst = int(miss.argmax())
        return {"miss": float(miss.mean()), "typical": typical, "ratio": float(miss.mean()) / max(typical, 1e-4),
                "worst": worst, "worst_m": float(miss[worst])}
    except Exception:
        return None


def np_posed(output):
    """The chunk's world joint positions as a numpy array [T, J, 3], or None."""
    import numpy as np

    try:
        pj = np.asarray(output["posed_joints"])[0]
        return pj if pj.ndim == 3 else None
    except Exception:
        return None


def _joint_name(streamer, index):
    try:
        names = {v: k for k, v in streamer.model.skeleton.bone_index.items()}
        return names.get(index, f"joint {index}")
    except Exception:
        return f"joint {index}"


def _joint_indices(model):
    """Indices of the joints the safety check needs (None if the skeleton doesn't expose them)."""
    try:
        bi = model.skeleton.bone_index
        idx = {"head": bi["Head"], "rfoot": bi["RightFoot"], "lfoot": bi["LeftFoot"]}
    except Exception:
        return None
    try:   # the hips give her facing direction (optional: only the moves need them)
        idx["lhip"], idx["rhip"] = bi["LeftUpLeg"], bi["RightUpLeg"]
    except Exception:
        pass
    try:   # arms and spine for the posture guard (optional)
        idx["lhand"], idx["rhand"] = bi["LeftHand"], bi["RightHand"]
        idx["lshoulder"], idx["rshoulder"] = bi["LeftArm"], bi["RightArm"]
        idx["hips"] = bi["Hips"]
    except Exception:
        pass
    return idx


def last_pose(output):
    """Joint positions of the chunk's final frame, [J, 3] (None if unavailable)."""
    import numpy as np

    try:
        return np.asarray(output["posed_joints"])[0, -1]
    except Exception:
        return None


def pose_distance(a, b):
    """Average distance (m) between two poses' joints."""
    import numpy as np

    return float(np.linalg.norm(np.asarray(a) - np.asarray(b), axis=-1).mean())


def slice_time(output, start, total):
    """Keep frames [start:] of every array whose time axis (axis 1) has length `total`.

    Returns (new_dict, set_of_time_keys). Works on a dict of torch tensors.
    """
    out, time_keys = {}, set()
    for k, v in output.items():
        if hasattr(v, "shape") and len(v.shape) >= 2 and v.shape[1] == total:
            out[k] = v[:, start:]
            time_keys.add(k)
        else:
            out[k] = v
    return out, time_keys


def concat_chunks(pieces, time_keys):
    """Join several (numpy) step outputs along the time axis."""
    import numpy as np

    if len(pieces) == 1:
        return pieces[0]
    merged = {}
    for k in pieces[0]:
        if k in time_keys:
            merged[k] = np.concatenate([p[k] for p in pieces], axis=1)
        else:
            merged[k] = pieces[0][k]
    return merged


# --------------------------------------------------------------------------- streaming core
class Streamer:
    """Holds the rolling motion history and produces one horizon of new frames per step()."""

    def __init__(self, gen, history_frames=None, steps=None, postprocess=False, cfg_weight=(2.0, 2.0), pp_constraints=False):
        self.gen = gen
        self.torch = gen.torch
        self.model = gen.model
        self.device = gen.device
        self.fps = gen.fps
        m = self.model
        self.patch = int(m.num_frames_per_token)
        self.horizon = int(m.gen_horizon_len)
        max_window = (int(10 * self.fps) // self.patch) * self.patch
        crop_max = ((max_window - self.horizon) // self.patch) * self.patch
        h = history_frames if history_frames else self.patch
        self.history_frames = max(self.patch, min((h // self.patch) * self.patch, crop_max))
        self.steps = int(steps) if steps else int(m.diffusion.num_base_steps)
        self.commit = 0            # receding horizon: frames of each window that are kept (0 = all)
        self.steps = max(1, min(self.steps, int(m.diffusion.num_base_steps)))
        self.postprocess = postprocess
        self.pp_constraints = pp_constraints  # also give the post-processing the root plan (only with postprocess on)
        self._pp_cset = None
        self.cfg_weight = tuple(cfg_weight)
        self.motion = None  # normalized motion tensor [1, T, D]; only the recent tail is kept
        self._text_cache = {}
        self._text_lock = threading.Lock()
        self.encoding = False  # True while a new prompt is being encoded (GPU is shared)
        self.anchor = None     # settled hold-pose history that hold chunks are generated from
        self.anchored = False  # True if the chunk being generated now is conditioned on the anchor
        self.anchor_pose = None  # joint positions of the frame the anchor ends on
        self.idx = _joint_indices(self.model)
        self._backup = None
        self._face = None        # (x, z) unit vector: where her pelvis faced at the end of the last chunk (ARDY world)
        self._face_sign = None   # which perpendicular of the hip line is "forward"; learned once, the session starts facing +Z
        self._face_backup = None

    @property
    def out_frames(self):
        """Frames each step() hands out: the whole horizon, or the committed prefix of it."""
        return self.commit if 0 < self.commit < self.horizon else self.horizon

    def reset(self):
        self.motion = None
        self._face = None
        self.anchor = None
        self.anchored = False
        self.anchor_pose = None

    def drop_anchor(self):
        self.anchor = None
        self.anchored = False
        self.anchor_pose = None

    def is_inverted(self, output, margin=0.15):
        """True if, at any point in the chunk, both feet are clearly higher than the head
        (handstand, cartwheel, flip...). VaM's physics body can't cope with that."""
        if not self.idx:
            return False
        try:
            import numpy as np

            pj = np.asarray(output["posed_joints"])[0]  # [T, J, 3]
            head = pj[:, self.idx["head"], 1]
            feet = np.minimum(pj[:, self.idx["rfoot"], 1], pj[:, self.idx["lfoot"], 1])
            return bool(((feet - head) > margin).any())
        except Exception:
            return False

    def inverted_detail(self, output, margin=0.15):
        """28 Nov, D-00f: rewiring only; every guard acts as before (the switch: plan 03-12, D-03a). The same test as is_inverted, but returns the
        numbers for the worst frame: None when the chunk is not upside down, else 'feet <d> m above the head at frame <k> (head <h> m, feet <f> m,
        hips <p> m)' (hips left out when the skeleton has no hips). Prints nothing; the hook's reason lambda is the only caller."""
        if not self.idx:
            return None
        try:
            import numpy as np

            pj = np.asarray(output["posed_joints"])[0]  # [T, J, 3]
            head = pj[:, self.idx["head"], 1]
            feet = np.minimum(pj[:, self.idx["rfoot"], 1], pj[:, self.idx["lfoot"], 1])
            above = feet - head
            k = int(above.argmax())
            if not bool((above > margin).any()):
                return None
            text = f"feet {float(above[k]):.2f} m above the head at frame {k} (head {float(head[k]):.2f} m, feet {float(feet[k]):.2f} m"
            if "hips" in self.idx:
                text += f", hips {float(pj[k, self.idx['hips'], 1]):.2f} m"
            return text + ")"
        except Exception:
            return None

    def rollback(self):
        """Undo the chunk that was just generated (history, anchor), as if it never happened."""
        if self._backup is not None:
            self.motion, self.anchor, self.anchored, self.anchor_pose = self._backup
            self._face = self._face_backup

    def begin_chunk(self, hold):
        """Call before generating a file's worth of steps. While holding a settled pose, every chunk
        restarts from the same saved anchor instead of from the previous chunk's output, so small
        errors can't accumulate. Not holding (or no anchor yet) = normal free-running generation."""
        self._backup = (self.motion, self.anchor, self.anchored, self.anchor_pose)
        self._face_backup = self._face
        if not hold:
            self.drop_anchor()
        elif self.anchor is not None:
            self.motion = self.anchor.clone()
            self.anchored = True
        else:
            self.anchored = False

    def end_chunk(self, hold, settled, pose=None):
        """Call after the steps. `settled` = the pose has been (nearly) still for long enough: save it.
        `pose` = the joints of this chunk's last frame, kept to notice if later chunks wander off."""
        # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
        if hold and settled and self.anchor is None and self.motion is not None and gsw.fire('hold_anchor', lambda: "still long enough to anchor"):
            self.anchor = self.motion.clone()
            self.anchor_pose = pose

    def _embed(self, prompt):
        key = prompt.strip()
        hit = self._text_cache.get(key)
        if hit is not None:  # cached: never wait on an encode that is running for a different prompt
            return hit
        with self._text_lock:
            hit = self._text_cache.get(key)
            if hit is None:
                self.encoding = True
                try:
                    with self.torch.no_grad():
                        hit = self.model._encode_text([key])
                finally:
                    self.encoding = False
                self._text_cache[key] = hit
            return hit

    def prefetch(self, prompt):
        """Encode a prompt now (call this when the user types it) so the next chunk doesn't pay for it.
        Returns the seconds it took (0 if it was already cached)."""
        t0 = time.time()
        already = prompt.strip() in self._text_cache
        self._embed(prompt)
        return 0.0 if already else time.time() - t0

    def root_state(self):
        """(x, z, vx, vz) of the last frame in the rolling history: ARDY world metres and m/s. None without history.
        Everything in a root plan (ardy_control.py) is in this same frame."""
        try:
            if self.motion is None or int(self.motion.shape[1]) < 2:
                return None
            mr = self.model.motion_rep
            root = mr.extract_root(mr.unnormalize(self.motion))
            p = root[0, :, mr.slice_dict["root_pos"]]
            x, z = float(p[-1, 0]), float(p[-1, 2])
            px, pz = float(p[-2, 0]), float(p[-2, 2])
            return x, z, (x - px) * self.fps, (z - pz) * self.fps
        except Exception as e:  # never let a diagnostic take the stream down
            self._warn_once("root_state", f"could not read her root position ({e})")
            return None

    def root_pose(self):
        """(x, z, heading, vx, vz) of her root at the end of the last generated chunk, in ARDY world metres and m/s. The heading is
        0 for +Z and grows towards +X. Before anything is generated she is at the origin facing +Z. NOTE: this is the END of the
        last chunk, which VaM plays 2-4 s later; it is only where she is on screen while she stands still."""
        st = self.root_state()
        x, z, vx, vz = st if st else (0.0, 0.0, 0.0, 0.0)
        f = self._face if self.motion is not None else None
        return x, z, (math.atan2(f[0], f[1]) if f else 0.0), vx, vz

    def _update_face(self, out):
        """Remember where her pelvis faces in the last frame of `out` (from the hip joints)."""
        try:
            if not self.idx or "lhip" not in self.idx:
                return
            pj = out["posed_joints"][0]

            def forward_at(t):
                l, r = pj[t][self.idx["lhip"]], pj[t][self.idx["rhip"]]
                dx, dz = float(r[0] - l[0]), float(r[2] - l[2])
                n = math.hypot(dx, dz)
                return (-dz / n, dx / n) if n > 1e-6 else None

            if self._face_sign is None:     # a session starts facing +Z: choose the sign so the first frames do
                first = [v for v in (forward_at(t) for t in range(min(5, len(pj)))) if v]
                if first:
                    self._face_sign = 1.0 if sum(v[1] for v in first) >= 0 else -1.0
            if self._face_sign is not None:
                f = forward_at(len(pj) - 1)
                if f:
                    self._face = (self._face_sign * f[0], self._face_sign * f[1])
        except Exception as e:  # a diagnostic must never take the stream down
            self._warn_once("face", f"could not read her facing direction ({e})")

    def _vote_face(self, out, plan):
        """After an unconstrained chunk: if she moved against the direction the hip line calls forward, that sign was wrong."""
        try:
            if plan is not None or self._face is None or self._face_sign is None:
                return
            rp = out["root_positions"][0]
            n = int(rp.shape[0])
            if n < 2:
                return
            dx, dz = float(rp[-1][0] - rp[0][0]), float(rp[-1][2] - rp[0][2])
            dist = math.hypot(dx, dz)
            if dist * self.fps / (n - 1) < 0.4:      # only real walking counts
                return
            along = (dx * self._face[0] + dz * self._face[1]) / dist
            self._face_votes = max(-3.0, min(3.0, getattr(self, "_face_votes", 0.0) + along * n / self.fps))
            if self._face_votes < -1.0:
                self._face_sign = -self._face_sign
                self._face = (-self._face[0], -self._face[1])
                self._face_votes = 0.0
                print("  facing: corrected - she walked the opposite way from where the hip line said she faced (planned moves use the new sign)")
        except Exception as e:
            self._warn_once("face_vote", f"could not check her facing against her walking ({e})")

    def _warn_once(self, key, text):
        seen = getattr(self, "_warned", None)
        if seen is None:
            seen = self._warned = set()
        if key not in seen:
            seen.add(key)
            print(f"  WARNING: {text}")

    def _constraint_tensors(self, plan, hist_len):
        """Turn a root plan into the model's (motion_mask, observed_motion) with the recipe NVIDIA's interactive demo uses
        (scripts/interactive_demo/gen_constraints.py): a Root2DConstraintSet -> create_conditions_from_constraints ->
        normalize -> multiply by the mask. Returns (model_frames, mask, observed). Raises if anything is not as expected."""
        import ardy_control as ctl
        from ardy.constraints import Root2DConstraintSet

        torch, m = self.torch, self.model
        max_window = (int(10 * self.fps) // self.patch) * self.patch
        model_frames, frames, xz = ctl.constraint_frames(plan, hist_len, self.horizon, self.patch, max_window)
        if not frames:
            raise ValueError("no waypoint falls inside the model window")
        frame_idx = torch.tensor(frames)                                            # CPU long, as in the demo
        root_pos_2d = torch.tensor(xz, dtype=torch.float32, device=self.device)    # [N, 2] = (x, z)
        cset = Root2DConstraintSet(m.motion_rep.skeleton, frame_idx, root_pos_2d)
        observed, mask = m.motion_rep.create_conditions_from_constraints(
            [cset], length=model_frames, to_normalize=False, device=self.device)
        observed = m.motion_rep.normalize(observed)
        observed = observed * mask       # unobserved frames are non-zero after normalization
        mask = mask.clone()
        mask[:hist_len] = 0.0            # history frames are never constrained
        observed[:hist_len] = 0.0
        # the same waypoints, shifted to the new horizon, for the optional post-processing
        self._pp_cset = None
        if self.pp_constraints:
            pf, pxz = ctl.postprocess_frames(frames, xz, hist_len, self.horizon)
            if pf:
                self._pp_cset = Root2DConstraintSet(m.motion_rep.skeleton, torch.tensor(pf),
                                                    torch.tensor(pxz, dtype=torch.float32, device=self.device))
        return model_frames, mask.unsqueeze(0), observed.unsqueeze(0)

    def step(self, prompt, plan=None):
        """Generate one horizon of new frames. Returns (numpy_output_dict, time_keys).
        `plan` (optional, ardy_control.RootPlan) asks the root to pass through waypoints; if building the constraint fails the
        step simply runs without it (one warning), so a bad plan can never stop the stream."""
        from ardy.postprocess import post_process_motion
        from ardy.tools import to_numpy

        torch, m = self.torch, self.model
        feat, mask = self._embed(prompt)
        hist = self.motion
        hist_len = 0 if hist is None else int(hist.shape[1])
        num_frames = hist_len + self.horizon      # what comes back (history + the new horizon)
        model_frames, motion_mask, observed_motion = num_frames, None, None
        self._pp_cset = None
        if plan:
            try:
                model_frames, motion_mask, observed_motion = self._constraint_tensors(plan, hist_len)
            except Exception as e:
                self._warn_once("constraints", f"root constraint not applied ({type(e).__name__}: {e}); generating without it")
                model_frames, motion_mask, observed_motion = num_frames, None, None

        with torch.no_grad():
            samples = m.autoregressive_step(
                num_frames=model_frames,
                num_denoising_steps=self.steps,
                motion_mask=motion_mask,
                observed_motion=observed_motion,
                cfg_weight=self.cfg_weight,
                texts=None,
                text_feat=feat,
                text_pad_mask=mask,
                init_history_sequence=hist,
                init_global_translation=None,  # model defaults: origin, facing +Z (first step only)
                init_first_heading_angle=None,
            )
            unnorm = m.motion_rep.unnormalize(samples)
            full = m.motion_rep.inverse(unnorm, is_normalized=False)

        new, time_keys = slice_time(full, hist_len, num_frames)
        keep_new = self.out_frames
        if keep_new < self.horizon:      # receding horizon: hand out and remember only the first frames of the window
            new = {k: (v[:, :keep_new] if k in time_keys else v) for k, v in new.items()}
            samples = samples[:, :hist_len + keep_new]
        self._update_face(new)
        self._vote_face(new, plan)

        if self.postprocess:
            corrected = post_process_motion(
                new["local_rot_mats"],
                new["root_positions"],
                new["foot_contacts"],
                m.skeleton,
                constraint_lst=[self._pp_cset] if self._pp_cset is not None else None,
            )
            new.update(corrected)

        # roll the history forward (uncorrected samples, same as the model produced them)
        tail = samples if hist is None else torch.cat([hist, samples[:, hist_len:]], dim=1)
        self.last_tail = tail            # v37: the freeze-hold pins the history at the frame it holds
        keep = (min(tail.shape[1], self.history_frames) // self.patch) * self.patch
        self.motion = tail[:, -keep:].clone()

        return to_numpy(new), time_keys


# --------------------------------------------------------------------------- BVH export
_converter_mod = None


def _load_converter(path):
    """Import ardy2bvh.py once so we can call write_bvh() directly (no subprocess per chunk)."""
    global _converter_mod
    if _converter_mod is None:
        import importlib.util

        spec = importlib.util.spec_from_file_location("ardy2bvh_inproc", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _converter_mod = mod
    return _converter_mod


def _swap_in(tmp_path, final, tries=50, delay=0.02):
    """Atomically replace `final`. Windows refuses while VaM has the file open, so retry briefly."""
    err = None
    for _ in range(tries):
        try:
            os.replace(tmp_path, final)
            return
        except PermissionError as e:  # VaM is reading the file right now
            err = e
            time.sleep(delay)
    raise err


def export_chunk(output, fps, text, args, stem, keep_move=False):
    """Arrays -> BVH (in-process) -> rename joints -> atomic write of latest_vam.bvh. Returns seconds taken."""
    import numpy as np

    t0 = time.time()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    conv = _load_converter(args.converter)
    rot = np.asarray(output["local_rot_mats"], dtype=np.float64)
    root = np.asarray(output["root_positions"], dtype=np.float64)
    if rot.ndim == 5:  # drop the batch dimension (batch of 1)
        rot, root = rot[0], root[0]

    raw = out_dir / "latest_vam.bvh.raw"
    conv.write_bvh(raw, rot, root, fps, args.scale)
    with open(raw, newline="") as f:
        body = f.read()
    body, _, _ = a2v.rename_bvh_text(body)

    tmp_final = out_dir / "latest_vam.bvh.tmp"
    final = out_dir / "latest_vam.bvh"
    with open(tmp_final, "w", newline="") as f:
        f.write(body)
    _swap_in(tmp_final, final)
    if args.keep:
        with open(out_dir / f"{stem}.bvh", "w", newline="") as f:
            f.write(body)
    if keep_move:
        # --keep-moves: the chunks of each walk, as generated, so a strange gait can be looked at afterwards (is it in ARDY's motion
        # or added in VaM?). Newest 400 files only: a walk is 10-20 chunks, 12 KB each.
        try:
            mdir = out_dir / "moves"
            mdir.mkdir(exist_ok=True)
            with open(mdir / f"{time.strftime('%H%M%S')}_{stem}.bvh", "w", newline="") as f:
                f.write(body)
            old_files = sorted(mdir.glob("*.bvh"), key=lambda q: q.stat().st_mtime)[:-400]
            for q in old_files:
                q.unlink()
        except OSError:
            pass
    return time.time() - t0


# --------------------------------------------------------------------------- the loop
class State:
    """Shared between the input threads and the generator. `plan` is a list of [prompt, chunks_left];
    chunks_left None means 'hold until changed' (always the last entry)."""

    def __init__(self, steps, raw, free=False):
        self.plan = [list(x) for x in steps]
        self._raw = raw
        self.had_timed = any(n is not None for _, n in steps)  # has timed parts that end, then a hold
        self.fallbacks = {}  # {prompt: plainer prompt to use if it produces no movement}
        self.free = free  # True = never anchor this plan (an activity, not a held pose)
        self.lock = threading.Lock()
        self.stop = False
        self.reset = False
        self.set_time = time.monotonic()
        self.fresh = False  # True until the first chunk of a newly set plan has been taken
        self.last_steps = [list(x) for x in steps]
        # 27 Nov (the owner's request): the world link's pose retry asks for ONE line to be started again although it equals the plan in effect:
        # (line text, time.time() of the ask), or None. apply_line uses it up. See REAPPLY_MAX_AGE_S.
        self.reapply = None

    def raw(self):
        """The plan text while the plan is still in effect. Once a timed plan has played out (only its final
        hold is left) this is None, so asking for the same thing again starts it again instead of being
        dropped as 'already doing that'."""
        with self.lock:
            if self.had_timed and len(self.plan) == 1:
                return None
            return self._raw

    def swap_fallback(self, prompt):
        """Replace the current part's prompt with its fallback (once). Returns the fallback, or None."""
        with self.lock:
            fb = self.fallbacks.pop(prompt, None)
            if fb and self.plan and self.plan[0][0] == prompt:
                self.plan[0][0] = fb
                return fb
            return None

    def peek_fallback(self, prompt):
        """28 Nov, D-00f: rewiring only; every guard acts as before (the switch: plan 03-12, D-03a). What swap_fallback would switch to now, or
        None, without popping the fallback or touching the plan. Only the no-motion watchdog's reason lambda calls it."""
        with self.lock:
            fb = self.fallbacks.get(prompt)
            if fb and self.plan and self.plan[0][0] == prompt:
                return fb
            return None

    def set_plan(self, steps, raw, free=False, fallbacks=None):
        with self.lock:
            self.fallbacks = dict(fallbacks or {})
            self.last_steps = [list(x) for x in steps]    # 21 Nov: kept so a pose the model ignored can be asked for again
            self.plan = [list(x) for x in steps]
            self.had_timed = any(n is not None for _, n in steps)
            self._raw = raw
            self.free = free
            self.set_time = time.monotonic()
            self.fresh = True

    def take(self):
        """(prompt, fresh, hold) for the next chunk; advances the plan when an action part has played out.
        `fresh` is True for the first chunk generated after a new plan was set; `hold` is True when this
        chunk is part of the final, open-ended state (the one that just holds)."""
        with self.lock:
            entry = self.plan[0]
            prompt = entry[0]
            hold = entry[1] is None
            fresh, self.fresh = self.fresh, False
            if entry[1] is not None:
                entry[1] -= 1
                if entry[1] <= 0 and len(self.plan) > 1:
                    self.plan.pop(0)
                    if not any(n is not None for _, n in self.plan):
                        self.plan_done = True      # the timed parts are over: a queued sequence part may start (v38)
            return prompt, fresh, hold


SAFE_PROMPT = "A person stands upright."


class StandGuard:
    """After a squat, a dance or a quick move she can settle into a "stands upright" pose that is a little crouched (hip height 0.85 against
    her normal 0.94). The hold anchor then freezes that pose and she stays knees-bent until something interrupts her (150+ chunks, about five
    minutes, in the first play test). This learns her normal standing height from plain standing holds and
      * does not anchor a pose that is clearly lower than it (ok_to_anchor), and
      * lets go of an anchored stand that is (observe returns True), so she is free to straighten up.
    Only the plain standing hold is judged: squats, sitting and other deliberate poses have their own heights."""

    def __init__(self, tolerance=0.06, chunks=2, plausible=(0.5, 1.3), max_rise=0.03):
        self.tol = tolerance
        self.enabled = tolerance > 0      # --stand-guard 0 switches it off
        self.chunks = chunks
        self.plausible = plausible
        self.max_rise = max_rise     # the reference creeps up at most this much per observation (one odd tall pose cannot inflate it)
        self.ref = None
        self.low_n = 0
        self.deep_n = 0          # consecutive plain-standing chunks far below the reference (anchored or not)
        self.deep_last = -1e9    # when the last stand-up transition was injected

    def low(self, y):
        return self.enabled and self.ref is not None and y is not None and y < self.ref * (1.0 - self.tol)

    def ok_to_anchor(self, y):
        return not self.low(y)

    def deep_crouch(self, y, prompt, hold, now, frac=0.8, chunks=4, cooldown=20.0):
        """Once per chunk. True when the plain standing hold has been below `frac` of her standing height for `chunks` chunks in a row:
        time to ask the model to stand up explicitly."""
        if not self.enabled or y is None or self.ref is None or prompt != SAFE_PROMPT or not hold:
            self.deep_n = 0
            return False
        if y < self.ref * frac:
            # a fall (hips below half her height: 0.09 m against 0.94 on 21 Nov) counts double, so she is asked up after 2 chunks, not 4
            self.deep_n += 2 if y < self.ref * 0.5 else 1
        else:
            self.deep_n = 0
        if self.deep_n >= chunks and now - self.deep_last >= cooldown:
            self.deep_n, self.deep_last = 0, now
            return True
        return False

    def observe(self, y, prompt, hold, anchored, speed):
        """Once per chunk. Returns True when an anchored standing pose has been too low for `chunks` chunks in a row: release it."""
        if not self.enabled or y is None or prompt != SAFE_PROMPT or not hold:
            self.low_n = 0
            return False
        if speed is not None and speed < 0.1 and self.plausible[0] <= y <= self.plausible[1] and not self.low(y):
            self.ref = y if self.ref is None else max(self.ref, min(y, self.ref + self.max_rise))
        if anchored and self.low(y):
            self.low_n += 1
            if self.low_n >= self.chunks:
                self.low_n = 0
                return True
        else:
            self.low_n = 0
        return False


class PostureGuard:
    """20 Nov: she stood for minutes with an arm across her face, hips at full height, the stream reporting a perfect anchored
    'stands upright'. The stand guard only watches hip height; this one watches the pose. A plain standing hold may only be anchored
    when both hands hang below the shoulders and the head is over the hips; if an anchored standing pose is not like that for
    `chunks` chunks in a row the anchor is released, and if it still is not after `ask_after` more, the model is asked outright to
    lower her arms. Nothing is watched while a real pose or an idle is playing."""

    def __init__(self, idx, hand_margin=0.0, lean_max=0.30, chunks=3, ask_after=6, cooldown=20.0):
        self.idx = idx or {}
        self.hand_margin, self.lean_max, self.chunks, self.ask_after, self.cooldown = hand_margin, lean_max, chunks, ask_after, cooldown
        self.ok = "lhand" in self.idx and "lshoulder" in self.idx and "head" in self.idx and "hips" in self.idx
        self.bad_n, self.last_ask = 0, -1e9

    def upright(self, pose):
        """True when the pose reads as plain standing: hands below the shoulders, head over the hips."""
        if not self.ok or pose is None:
            return True
        try:
            i = self.idx
            lh, rh = float(pose[i["lhand"]][1]), float(pose[i["rhand"]][1])
            ls, rs = float(pose[i["lshoulder"]][1]), float(pose[i["rshoulder"]][1])
            if lh > ls + self.hand_margin or rh > rs + self.hand_margin:
                return False
            head, hips = pose[i["head"]], pose[i["hips"]]
            lean = math.hypot(float(head[0] - hips[0]), float(head[2] - hips[2]))
            return lean <= self.lean_max
        except Exception:
            return True

    def observe(self, pose, prompt, hold, anchored, now):
        """Once per chunk. Returns 'release' when an anchored standing pose has been off for `chunks` chunks, 'ask' when it stays
        off after the release, else None."""
        if not self.ok or prompt != SAFE_PROMPT or not hold:
            self.bad_n = 0
            return None
        if self.upright(pose):
            self.bad_n = 0
            return None
        self.bad_n += 1
        if anchored and self.bad_n >= self.chunks:
            return "release"
        if self.bad_n >= self.chunks + self.ask_after and now - self.last_ask >= self.cooldown:
            self.bad_n, self.last_ask = 0, now
            return "ask"
        return None


class RunawayGuard:
    """The last part of a plan is open-ended ("hold until changed"). A pose settles by itself, but a movement (a walk, a dance, a
    wiggle) never does, so if one gets through it would run until something interrupts it. This watches the open-ended part: if it
    keeps moving (above `moving_speed` m/s) for `limit_s` seconds without ever settling, update() says so and the caller falls back
    to a safe hold. Timed parts are not watched (they end by themselves). limit_s = 0 turns it off."""

    def __init__(self, limit_s, moving_speed=0.12, calm_chunks=2):
        self.limit_s = limit_s
        self.moving_speed = moving_speed
        self.calm_chunks = calm_chunks
        self.reset()

    def reset(self):
        self.key = None
        self.moving_s = 0.0
        self.calm = 0

    def update(self, key, open_ended, speed, chunk_s):
        """key identifies the part being played (its prompt). Returns True when it has been moving for too long."""
        if not open_ended or self.limit_s <= 0:
            self.reset()
            return False
        if key != self.key:
            self.reset()
            self.key = key
        if speed is None:
            return False
        if speed >= self.moving_speed:
            self.moving_s += chunk_s
            self.calm = 0
        else:
            self.calm += 1
            if self.calm >= self.calm_chunks:   # it really settled: start counting again from zero
                self.moving_s = 0.0
        return self.moving_s >= self.limit_s


def _write_prompt(path, text):
    """Make the prompt file say `text` (atomic, so the watcher never sees half a line)."""
    if not path:
        return
    try:
        tmp = str(path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text + "\n")
        os.replace(tmp, path)
    except OSError:
        pass


def _split_cmd_opts(text):
    """'/approach 1 2 0.9 | walk=A person walks forward slowly. | then=A person lies down. >> A person lies on their back.'
    -> ('/approach 1 2 0.9', {'walk': 'A person walks forward slowly.', 'then': 'A person lies down. >> ...'})"""
    parts = [p.strip() for p in text.split(" | ")]
    opts, thens = {}, []
    for p in parts[1:]:
        k, _, v = p.partition("=")
        if v.strip() and k.strip().lower() == "then":
            thens.append(v.strip())       # several then= parts: a sequence, one after the other
        elif v.strip():
            opts[k.strip().lower()] = v.strip()
    if thens:
        opts["then"] = " | then=".join(thens)
    return parts[0], opts


def _write_idle(path):
    """Make the prompt file say what the stream is really doing again."""
    _write_prompt(path, SAFE_PROMPT)


def recover_from_block(state, streamer, blocked, prompt_file=None):
    """Called after an upside-down chunk was rolled back. The last safe pose can itself be the start of the flip
    (it was, for 'the splits'), so retrying the same prompt forever freezes her. Escalate instead:
      1st block -> 'retry'    : try again (different random noise may be fine)
      2nd block -> 'standing' : drop the plan and ask for plain standing
      3rd block -> 'reset'    : throw the motion history away and restart from a neutral standing pose"""
    if blocked <= 1:
        return "retry"
    state.set_plan([[SAFE_PROMPT, None]], SAFE_PROMPT, False)
    _write_idle(prompt_file)
    if blocked == 2:
        return "standing"
    streamer.reset()
    return "reset"


def watchdog(state, prompt, hold, speed, dead, dead_speed, dead_chunks):
    """If an activity that has a fallback prompt produces (almost) no movement for `dead_chunks` chunks in a
    row, switch it to the fallback. `dead` is a small [prompt, count] list kept between calls.
    Returns the fallback prompt when it switched, else None."""
    if hold or speed is None or dead_chunks <= 0:
        dead[:] = [None, 0]
        return None
    if speed >= dead_speed:
        dead[:] = [prompt, 0]
        return None
    dead[:] = [prompt, dead[1] + 1 if dead[0] == prompt else 1]
    # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
    if dead[1] >= dead_chunks and gsw.fire('dead_watchdog', lambda: f"'{prompt}' produced no movement for {dead[1]} chunks; fallback '{state.peek_fallback(prompt) or 'none: nothing would change'}'", episode=prompt):
        fb = state.swap_fallback(prompt)
        if fb:
            dead[:] = [None, 0]
            return fb
    return None


def advance_sequence(state, prompt_file):
    """The timed parts of a plan have played out and a sequence part is queued ("... | then=<line>"): write it to the prompt file, where the
    watcher picks it up a moment later. Called by the worker right after state.take(), so this chunk is still generated from the part that
    just ended. The supervisor is told, because its pose check counts from the moment the sit or lie wording is the one in effect (27 Nov,
    sitting 1: see Watch.sequence_next)."""
    if getattr(state, "plan_done", False):
        state.plan_done = False
        nxt = getattr(state, "after_plan", None)
        if nxt:
            state.after_plan = None
            _write_prompt(prompt_file, nxt)
            print(f"  next in the sequence: {nxt}")
            watch = getattr(state, "watch", None)
            if watch is not None:
                watch.sequence_next(nxt, in_worker=True)


def hold_chunk(watch, mover, pose, note):
    """The text, root plan and note of one /test stall chunk. 27 Nov (sitting 1, stream log 16:53:01.697-16:53:08.8, move m13): the first hold
    only swapped the chunk's text to the stand wording and dropped the root plan; her motion history carried her on at about 0.5 m per chunk
    (ARDY x 3.56 -> 7.02) until she arrived, and the supervisor never saw a stall. Now the hold stops her the way the normal settle does
    (move_control.MoveDriver._brake / _settle): the first chunk says STOP and puts a root point at the braking distance (v^2 / 2a ahead, the
    point _brake aims for), the chunks after say stand and steer her onto that same fixed point. The driver is not touched (its goal stays the
    move's goal, so the move is still in progress and not getting closer), which is what lets the supervisor's own stall verdict fire."""
    ctl = move_control.ctl
    fps = mover.fps
    if watch.hold_pin is None:
        scratch = move_control.MoveDriver(fps, max_accel=mover.max_accel)    # a throw-away driver: _brake sets ITS goal, never the real one's
        scratch._brake(pose, 0.0)
        watch.hold_pin = scratch.goal
        if math.hypot(pose[3], pose[4]) > 0.25:                              # moving: STOP and a point to stop on (as _settle does above 1 m/s)
            off = int(round(1.0 * fps))
            plan = ctl.RootPlan([(off, scratch.goal[0], scratch.goal[1]), (off + int(fps), scratch.goal[0], scratch.goal[1])])
            return move_control.STOP, plan, f"{note}  [TEST hold: braking from {math.hypot(pose[3], pose[4]):.1f} m/s to a stop on one point]"
    plan = ctl.steer_plan((pose[0], pose[1]), (pose[3], pose[4]), pose[2], watch.hold_pin, mover.speed, fps, max_accel=mover.max_accel)
    return move_control.STAND, plan, f"{note}  [TEST hold: stand wording, pinned to the point she was braked to]"


def apply_typed_move(state, streamer, prompt, fresh, hold, open_ended, now=None):
    """A running typed move (/walk, /goto ...) overrides the text for this chunk and supplies a root plan; the normal prompt flow
    carries on underneath and takes over again when the move is over. Returns (prompt, plan, fresh, hold, open_ended)."""
    mover = getattr(state, "mover", None)
    now = time.monotonic() if now is None else now
    watch = getattr(state, "watch", None)       # plan 02-07: the motion supervisor (shadow by default), None without supervisor.py
    if mover is None or not mover.active:
        if watch is not None:
            watch.idle_chunk(state, now)        # the pose check after a move's sit or lie follow-up counts chunks here
        return prompt, None, fresh, hold, open_ended
    pose = streamer.root_pose()
    if watch is not None:
        # `now > deadline` is read BEFORE next_chunk: past the deadline the driver brakes by itself inside that call (move_control.py)
        watch.before_chunk(state, pose, mover, now, now > mover.deadline)
    mv = mover.next_chunk(pose, now)
    if mv is None:
        if watch is not None:
            watch.move_over()
        print(f"  move finished: {mover.result(pose)}; back to the normal prompts")
        pf = getattr(state, "prompt_file", None)   # the file said "/go ..." while she walked: make it say what she does now
        if hasattr(mover, "walk_text"):
            mover.walk_text = move_control.WALK
        after = getattr(state, "after_move", None)
        if after and not getattr(state, "world_link", False):   # with a world link, stream_extras writes it (it may add a leg first)
            state.after_move = None
            _write_prompt(pf, after)
            print(f"  after the walk: {after}")
        elif pf and not after and first_prompt_line(pf).startswith("/"):
            _write_prompt(pf, SAFE_PROMPT)
        streamer.drop_anchor()
        return prompt, None, fresh, hold, open_ended
    text, plan, note = mv
    if watch is not None and watch.hold_active(mover):
        # /test stall (typed by the owner, any mode): the driver was asked for the chunk and stays MOVING with its own clock and its own goal, but
        # this chunk is the hold's: she is braked and kept on one point, so she makes no progress (see hold_chunk)
        text, plan, note = hold_chunk(watch, mover, pose, note)
    print(f"  move: {note}  | ARDY pose x {pose[0]:.2f} z {pose[1]:.2f}, facing {math.degrees(pose[2]):.0f} deg")
    # a move is never a held pose and never open-ended, so neither the anchor nor the duration guard apply to it
    return text, plan, False, False, False


def worker(streamer, args, state):
    fps = streamer.fps
    steps_per_file = max(1, round(args.chunk_seconds * fps / streamer.out_frames))
    chunk_dur = steps_per_file * streamer.out_frames / fps / args.playback_speed
    est_end = 0.0          # monotonic time at which everything written so far has finished playing
    hold_prompt, still_n, off_hist = None, 0, []
    dead = [None, 0]       # no-movement watchdog: [prompt, consecutive still chunks]
    blocked = 0
    recent = [0.7]         # recent chunk costs (generate + export); seeded so chunk 2 starts early enough
    last_logged = None
    n = 0
    print(
        f"Streaming: {steps_per_file} step(s) x {streamer.out_frames} frames per file "
        f"{'(of a ' + str(streamer.horizon) + '-frame window, receding horizon) ' if streamer.out_frames < streamer.horizon else ''}"
        f"= {chunk_dur:.2f}s of motion, history {streamer.history_frames} frames, {streamer.steps} denoising steps, "
        f"text guidance {streamer.cfg_weight[0]:g}"
    )

    if args.metrics_file:  # the lab records which settings its results were measured under
        try:
            with open(args.metrics_file, "a", encoding="utf-8") as mf:
                mf.write(f"# settings model={args.model or 'default'} horizon={streamer.horizon} "
                         f"history={streamer.history_frames} steps={streamer.steps} "
                         f"cfg_text={streamer.cfg_weight[0]:g}\n")
        except OSError:
            pass

    rest_frame = None       # the anchor pose's last frame, in output form: held chunks start and end on it (hold_blend.py)
    pulled_prev = None      # set when the chunk just written was eased to the anchor: the history that matches what was shown
    seam_prev = None        # last frames of the previous chunk (for the seam meter)
    seam_log = []           # (ratio, miss_m) of recent chunk joins, for the periodic summary
    guard = RunawayGuard(args.runaway_seconds)
    snap = (stream_extras.GroundSnap(lift=getattr(args, 'lift', 0.0)) if stream_extras is not None and hasattr(stream_extras, 'GroundSnap')
            and not args.no_ground_snap else None)
    pose_guard = (stream_extras.PoseHoldGuard(args.pose_hold_seconds, args.pose_hold_releases, SAFE_PROMPT)
                  if stream_extras is not None else None)
    freezer = (stream_extras.FreezeHold(fps, streamer.idx, args.freeze_search, breath=args.freeze_breath,
                                        classes=tuple(c.strip() for c in args.freeze_holds.split(',') if c.strip()))
               if stream_extras is not None and hasattr(stream_extras, 'FreezeHold') and args.freeze_holds.strip() else None)
    held = False
    run_n = 0
    step_gov = (stream_extras.StepGovernor(streamer.steps, args.steps_min)
                if stream_extras is not None and args.steps_min > 0 and args.steps_min < streamer.steps else None)
    stand = StandGuard(tolerance=args.stand_guard)
    posture = PostureGuard(streamer.idx)
    far_warn = 10.0         # warn when ARDY puts her this far from where the session started (it grows by 5 m each time)
    settled_prompt = None   # the last pose that really settled: where the duration guard sends her back to
    player = None           # the VaM player's own account of stalls (BVHPlayer_VaMRT 6.0 status file)
    if stream_extras is not None and hasattr(stream_extras, 'PlayerStatus') and getattr(args, 'player_file', None):
        player = stream_extras.PlayerStatus(args.player_file, chunk_dur, args.playback_speed)
        print(f"Player status: {args.player_file}  (stalls the player sees are logged beside each chunk)")
    while not state.stop:
        # start the next chunk early enough that it is ready when the current one ends
        remaining = est_end - time.monotonic()
        need = min(max(recent), chunk_dur) + args.margin + (0.6 if streamer.encoding else 0.0)
        if remaining > need:
            time.sleep(0.01)
            continue
        # the player holds at most 3 pending clips and drops the oldest beyond that (a lost 0.9 s of motion, a visible skip): while it
        # already has two waiting, hold the next one back unless the estimate says playback is about to run out
        if player is not None and remaining > 0.25 and player.queued() >= 2:
            time.sleep(0.02)
            continue
        with state.lock:
            if state.reset:
                streamer.reset()
                state.reset = False
                hold_prompt, still_n, off_hist = None, 0, []
                seam_prev, rest_frame, pulled_prev = None, None, None
                if freezer is not None:
                    freezer.release()
        prompt, fresh, hold = state.take()
        advance_sequence(state, args.prompt_file)
        open_ended = hold               # the last part of the plan: "until changed"
        hold = hold and not state.free  # from here on `hold` means "may be anchored"
        prompt, move_plan, fresh, hold, open_ended = apply_typed_move(state, streamer, prompt, fresh, hold, open_ended)
        if not prompt:
            time.sleep(0.05)
            continue
        if fresh:  # a new prompt was just set: forget any old anchor right away
            streamer.drop_anchor()
            still_n = 0
        if hold:
            if prompt != hold_prompt:
                still_n = 0
            hold_prompt = prompt
        else:
            hold_prompt, still_n = None, 0

        if pulled_prev is not None:
            # the last chunk shown was eased back to the anchor pose. If this one will not start from the anchor (a new
            # prompt, a released anchor), it must continue from that pose and not from where the model had wandered to.
            if not (hold and streamer.anchor is not None):
                streamer.motion = pulled_prev.clone()
            pulled_prev = None
        t0 = time.time()
        held = freezer is not None and freezer.begin(prompt, hold, fresh, state.plan[-1][0] if state.plan else None)
        if held:    # v37: she has reached this pose; play it, do not ask the model for it again
            merged, tkeys = freezer.chunk()
            t_gen = time.time() - t0
        else:
            streamer.begin_chunk(hold)
            pieces, tkeys = [], set()
            for _ in range(steps_per_file):
                piece, tkeys = streamer.step(prompt, move_plan)
                pieces.append(piece)
            t_gen = time.time() - t0
            merged = concat_chunks(pieces, tkeys)
        # 28 Nov, D-00f: rewiring only; every guard acts as before (the switch: plan 03-12, D-03a)
        if not args.allow_inverted and streamer.is_inverted(merged) and gsw.fire('upside_down', lambda: streamer.inverted_detail(merged) or '', episode=prompt):
            streamer.rollback()  # forget this chunk; the model carries on from the last safe pose
            blocked += 1
            action = recover_from_block(state, streamer, blocked, args.prompt_file)
            if action == "retry":
                print("  BLOCKED: that chunk was upside down (feet above head), which VaM's physics can't handle. "
                      "Trying again.")
            elif action == "standing":
                print("  still upside down: dropping that motion and going back to standing.")
            else:
                print("  still upside down from that pose: restarting her motion from a neutral standing pose "
                      "(launch with --allow-inverted to send such poses anyway).")
                blocked, hold_prompt, still_n, off_hist = 0, None, 0, []
            time.sleep(0.2)
            continue
        blocked = 0
        speed = joint_speed(merged, fps)
        # plan 02-07, 27 Nov 17:55:41: what this chunk's own motion accounts for, for the supervisor's jump test (supervisor.JUMP_MARGIN). The
        # supervisor reads it at the start of the NEXT worker chunk, when root_pose() is the end of this one. Chunk seconds = seconds of motion.
        state.chunk_speed, state.chunk_seconds = speed, steps_per_file * streamer.out_frames / fps
        if hold and prompt == SAFE_PROMPT and speed is not None and args.run_speed > 0 and speed > args.run_speed and not held \
                and not (getattr(state, 'mover', None) is not None and state.mover.active):
            run_n += 1
            # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
            if run_n >= args.run_chunks and gsw.fire('run_guard', lambda: f"{speed:.2f} m/s for {args.run_chunks} chunks while asked to stand still", episode=prompt):
                run_n = 0
                mv_r = getattr(state, 'mover', None)
                ok_r, msg_r = (mv_r.stop(streamer.root_pose(), time.monotonic()) if mv_r is not None else (False, 'no mover'))
                print(f"  run guard: she keeps moving ({speed:.2f} m/s) while asked to stand still: " + (f'braking ({msg_r})' if ok_r else 'asking her to stop'))
                if not ok_r:
                    apply_line(streamer, state, 'A person stops walking and stands still. @2 >> ' + SAFE_PROMPT, chunk_dur, 2.0, 'run guard')
        else:
            run_n = 0
        # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
        if guard.update(prompt, open_ended, speed, chunk_dur) and gsw.fire('duration_guard', lambda: f"'{prompt}' kept moving for {args.runaway_seconds:.0f} s without settling; would go back to '{settled_prompt or SAFE_PROMPT}'", episode=prompt):
            fb = settled_prompt or SAFE_PROMPT
            print(f"  duration guard: '{prompt}' kept moving for {args.runaway_seconds:.0f}s without settling; "
                  f"going back to '{fb}'")
            state.set_plan([[fb, None]], fb)
            _write_prompt(args.prompt_file, fb)
            guard.reset()
        fb = watchdog(state, prompt, hold, speed, dead, args.dead_speed, args.dead_chunks)
        if fb:
            print(f"  no-motion watchdog: '{prompt}' produced no movement for {args.dead_chunks} chunks "
                  f"(motion {speed:.2f} m/s); switching to '{fb}'")
        pose = last_pose(merged)
        try:
            root_y = float(merged["root_positions"][0, -1, 1])
        except Exception:
            root_y = None
        # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
        if stand.observe(root_y, prompt, hold, streamer.anchored, speed) and gsw.fire('stand_release', lambda: f"hip height {root_y:.2f} m against her usual {stand.ref:.2f} m", episode=prompt):
            print(f"  stand guard: the anchored standing pose is crouched (hip height {root_y:.2f} m against her usual {stand.ref:.2f} m); "
                  f"letting go of it so she can straighten up")
            streamer.drop_anchor()
            still_n, off_hist = 0, []
        pg = posture.observe(pose, prompt, hold, streamer.anchored, time.monotonic())
        # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
        if pg == "release" and gsw.fire('posture', lambda: "(release) a hand above the shoulder or a lean", episode=prompt):
            print("  posture guard: the anchored standing pose is not upright (a hand above the shoulder or a lean); letting go of it")
            streamer.drop_anchor()
            still_n, off_hist = 0, []
        elif pg == "ask" and gsw.fire('posture', lambda: "(ask) still not standing plainly", episode=prompt):
            print("  posture guard: she is still not standing plainly; asking the model to lower her arms and stand upright")
            fix_steps = [["A person lowers their arms and stands upright.", max(1, math.ceil(2.0 / chunk_dur - 1e-9))], [SAFE_PROMPT, None]]
            streamer.prefetch(fix_steps[0][0])
            state.set_plan(fix_steps, describe_plan(fix_steps))
            streamer.drop_anchor()
            still_n, off_hist = 0, []
        try:
            state.root_y = root_y     # the world link skips resting pairs while she is down (a prone chest gave VaM facing 170 deg)
        except Exception:
            pass
        # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
        if stand.deep_crouch(root_y, prompt, hold, time.monotonic()) and gsw.fire('deep_crouch', lambda: f"crouched for a while (hip height {root_y:.2f} m against {stand.ref:.2f} m)", episode=prompt):
            print(f"  stand guard: she has been crouched for a while (hip height {root_y:.2f} m against her usual {stand.ref:.2f} m); "
                  f"asking the model to stand up")
            up_steps = [["A person stands up.", max(1, math.ceil(2.0 / chunk_dur - 1e-9))], [SAFE_PROMPT, None]]
            streamer.prefetch(up_steps[0][0])
            state.set_plan(up_steps, describe_plan(up_steps))
            streamer.drop_anchor()
            still_n, off_hist = 0, []
        rs = streamer.root_state()
        if rs is not None:
            away = math.hypot(rs[0], rs[1])
            if away >= far_warn:
                print(f"  NOTE: ARDY puts her {away:.1f} m from where this session started. With In Place OFF in the BVH Player she really is that far "
                      f"away; with In Place ON only the animation travelled. /home walks her back; /reset restarts ARDY at its origin (with player v6.4 she stays where she stands on screen).")
                far_warn = away + 5.0
            elif away < 5.0:
                far_warn = 10.0
        dev = None
        released_now = False
        snap_off = None
        if streamer.anchored and streamer.anchor_pose is not None and pose is not None:
            # how far did this chunk end from the anchor pose? A true hold stays close to it.
            dev = pose_distance(pose, streamer.anchor_pose)
            off_hist = (off_hist + [dev > args.hold_release])[-4:]
            # one chunk that ended far from the anchor is enough: it was shown as generated (not eased back), so the next chunk
            # must carry on from where it ended and not restart from the anchor, which would snap by that distance
            if sum(off_hist) >= 1 or dev > args.hold_release:
                fmsg = None
                if freezer is not None:     # v37: a settled pose the model wants to leave is held instead of released
                    merged, fmsg = freezer.observe(merged, streamer, prompt, hold, chunk_dur, left_anchor=True)
                if fmsg:
                    print(fmsg)
                    off_hist = []
                    dev = None
            # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
            if dev is not None and (sum(off_hist) >= 1 or dev > args.hold_release) and gsw.fire('anchor_release', lambda: f"{dev:.2f} m off the anchored pose", episode=prompt):
                print(f"  anchor released: the model keeps moving away from the anchored pose "
                      f"({dev:.2f} m off); generating freely again")
                streamer.drop_anchor()
                released_now = True
                still_n, off_hist = 0, []
        else:
            off_hist = []
        # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
        if pose_guard is not None and pose_guard.update(prompt, hold, streamer.anchored, chunk_dur, released_now) and gsw.fire('pose_guard', lambda: f"'{prompt}' anchor released {args.pose_hold_releases}x", episode=prompt):
            print(f"  pose guard: '{prompt}' keeps coming apart (anchor released {args.pose_hold_releases}x); "
                  f"going back to standing before it flips")
            state.set_plan([[SAFE_PROMPT, None]], SAFE_PROMPT)
            _write_prompt(args.prompt_file, SAFE_PROMPT)
            streamer.drop_anchor()
            pose_guard.reset()
            still_n, off_hist = 0, []
        if hold and not streamer.anchored and speed is not None and speed < args.hold_still:
            still_n += 1
        elif hold and not streamer.anchored:
            still_n = 0
        settled = bool(args.hold_settle) and still_n >= args.hold_settle
        # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
        if settled and prompt == SAFE_PROMPT and (not stand.ok_to_anchor(root_y) or not posture.upright(pose)) and gsw.fire('anchor_refusal', lambda: "crouched or not upright", episode=prompt):
            settled = False     # do not freeze a crouch, or an arm across her face, as her standing pose; wait until she is plainly standing
        # 21 Nov: a sit / lie / bend the freeze-hold is still waiting for is never anchored standing in the meantime (see FreezeHold.watching_drop)
        if settled and freezer is not None and hasattr(freezer, "watching_drop") and freezer.watching_drop(prompt) and gsw.fire('anchor_refusal', lambda: f"waiting for the drop of '{prompt}'", episode=prompt):
            settled = False
            still_n = 0
        streamer.end_chunk(hold, settled, pose)
        if freezer is not None and not held:
            merged, fmsg = freezer.observe(merged, streamer, prompt, hold, chunk_dur)
            if fmsg:
                print(fmsg)
                still_n, off_hist = 0, []
            # 21 Nov: a lie-down the model ignored outright (no drop at all in 20 s) is asked for once more from a clean start
            gu = getattr(freezer, "last_giveup", None)
            if gu:
                freezer.last_giveup = None
                steps_again = getattr(state, "last_steps", None)
                # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
                if gu.get("retry") and steps_again and gsw.fire('lie_retry', lambda: f"'{gu['key']}' never started ({gu['drop'] * 100:.0f} cm)", episode=lambda: gu['key']):
                    print(f"  retry: '{gu['key']}' never started ({gu['drop'] * 100:.0f} cm); asking for it once more")
                    streamer.drop_anchor()
                    state.set_plan(steps_again, state._raw, state.free, {})
                    still_n, off_hist = 0, []
        if hold and streamer.anchored:
            settled_prompt = prompt   # she has really settled into this pose: it is a safe place to return to
        # a held pose: every chunk is generated from the anchor, so ease each one back onto the anchor pose (hold_blend.py)
        if hold_blend is not None and args.hold_return > 0:
            if streamer.anchor is None:
                rest_frame = None
            elif rest_frame is None:
                rest_frame = hold_blend.last_frame(merged)   # the chunk that just settled: the anchor ends on its last frame
            # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
            if streamer.anchored and rest_frame is not None and hold_blend.small_wander(dev, args.hold_release) and gsw.fire('hold_blend', lambda: f"easing {dev:.2f} m back onto the anchor", episode=prompt):
                merged = hold_blend.pull_to_pose(merged, rest_frame, args.hold_return)
                pulled_prev = streamer.anchor
        seam = None
        if not args.no_seam_report:   # measured on what is played
            try:
                pj = np_posed(merged)
                if pj is not None:
                    if seam_prev is not None:
                        seam = seam_stats(seam_prev, pj)
                    seam_prev = pj[-3:].copy()
            except Exception:
                seam_prev = None
        if snap is not None:
            merged, snap_off = snap.apply(merged)
        t_exp = None
        for attempt in range(5):  # the model's history already moved on, so a lost chunk means a jump
            try:
                _mvk = getattr(state, 'mover', None)
                t_exp = export_chunk(merged, fps, prompt, args, f"{slug(prompt)}_{n:04d}",
                                     keep_move=bool(getattr(args, 'keep_moves', False) and _mvk is not None and _mvk.active))
                break
            except Exception as e:
                print(f"  export error (attempt {attempt + 1}/5): {e}")
                time.sleep(0.1)
        if t_exp is None:
            print("  chunk could NOT be written; expect a jump in the motion")
            continue

        now = time.monotonic()
        pnote, pcorr = player.poll() if player is not None else ("", 0.0)
        if player is not None and isinstance(getattr(player, "last", None), dict):
            try:        # plan 02-07: the player's "jumps" counter (clips that started far from where the last one ended) for the supervisor
                state.player_jumps = int(player.last.get("jumps"))
            except (TypeError, ValueError):
                state.player_jumps = None
        if player is not None and player.speed_changed:
            player.speed_changed = False
            chunk_dur = player.chunk_dur          # the player's slider is the clock for everything timed from here on
            args.playback_speed = player.playback_speed
        if pcorr > 0 and est_end:
            # the player sat on its last frame for pcorr seconds: playback is that much further behind the file clock than the
            # estimate thought, i.e. the next clip starts the moment it lands, not at est_end
            est_end = min(est_end, now + PICKUP_DELAY)
        start_play = max(now + PICKUP_DELAY, est_end)
        gap = max(0.0, now + PICKUP_DELAY - est_end) if est_end else 0.0
        est_end = start_play + chunk_dur
        if fresh and n > 0:
            print(
                f"  latency: the first chunk with the new prompt was written {now - state.set_time:.1f}s after it "
                f"was set, and should start playing in ~{start_play - now:.1f}s more "
                f"(about {now - state.set_time + start_play - now:.1f}s in total from the moment it was set)"
            )
        if n > 0:
            recent = (recent + [t_gen + t_exp])[-4:]
        n += 1
        slow = (t_gen + t_exp) > 0.8 * chunk_dur
        if step_gov is not None:
            mv_ = getattr(state, 'mover', None)
            new_steps = step_gov.update(t_gen + t_exp, chunk_dur, allow_up=not (mv_ is not None and mv_.active))
            if new_steps != streamer.steps:
                print(f"  steps {streamer.steps} -> {new_steps} (last chunk took {(t_gen + t_exp) * 1000:.0f} ms of the "
                      f"{chunk_dur * 1000:.0f} ms chunk)")
                streamer.steps = new_steps
        try:  # model-space heights of the last frame: if these creep down over minutes, the model is drifting
            heights = (f", root y {float(merged['root_positions'][0, -1, 1]):.2f}"
                       f", lowest joint {float(merged['posed_joints'][0, -1, :, 1].min()):.2f}")
        except Exception:
            heights = ""
        if args.metrics_file:  # one line per chunk, read by ardy_lab.py: time, motion, root y, hold, prompt
            try:
                ry = float(merged["root_positions"][0, -1, 1])
            except Exception:
                ry = float("nan")
            try:
                with open(args.metrics_file, "a", encoding="utf-8") as mf:
                    mf.write(f"{time.time():.2f}\t{(speed if speed is not None else float('nan')):.3f}\t{ry:.3f}\t"
                             f"{int(bool(hold))}\t{prompt}\n")
            except OSError:
                pass
        if speed is not None:
            heights += f", motion {speed:.2f} m/s"
        if dev is not None:
            heights += f", {dev:.2f} m off anchor"
        if snap_off:
            heights += f", floor {snap_off:+.2f} m"
        # quiet by default so the screen isn't scrolling while you type: only log on news
        if args.verbose or gap > 0.05 or slow or pnote or prompt != last_logged or n % 10 == 1:
            last_logged = prompt
            print(
                f"  chunk {n}: gen {t_gen*1000:.0f} ms, export {t_exp*1000:.0f} ms"
                f"{f', GAP {gap:.2f}s (playback ran dry)' if gap > 0.05 else ''}"
                f"{', SLOW (close to the chunk length)' if slow else ''}{pnote}"
                f"{heights}{', anchored hold' if streamer.anchored else ''}{', held' if held else ''}  | '{prompt}'"
            )
        if seam is not None:
            seam_log.append((seam["ratio"], seam["miss"]))
            if seam["ratio"] >= args.seam_ratio and seam["miss"] >= 0.005:
                tags = [t for t, on in (("new prompt", fresh), ("anchored hold", streamer.anchored),
                                        ("playback had run dry", gap > 0.05)) if on]
                print(f"  SEAM chunk {n}: the join is {seam['ratio']:.0f}x rougher than the chunk itself "
                      f"({seam['miss'] * 100:.1f} cm average, {_joint_name(streamer, seam['worst'])} "
                      f"{seam['worst_m'] * 100:.1f} cm off)" + (f"  [{', '.join(tags)}]" if tags else ""))
            if len(seam_log) >= 40:
                ratios = sorted(r for r, _ in seam_log)
                misses = sorted(m for _, m in seam_log)
                bad_n = sum(1 for r, m in seam_log if r >= args.seam_ratio and m >= 0.005)
                print(f"  seams over the last {len(seam_log)} chunks: median {misses[len(misses) // 2] * 100:.2f} cm, "
                      f"worst {misses[-1] * 100:.1f} cm, {bad_n} flagged (join {args.seam_ratio:g}x rougher than the chunk)")
                if player is not None:
                    print("  " + player.summary())
                seam_log = []


def clean_prompt(line):
    """Drop a trailing '| 2.5' (that syntax belongs to ardy_to_vam.py) and tidy whitespace."""
    if "|" in line:
        head, _, tail = line.rpartition("|")
        try:
            float(tail.strip())
            line = head
        except ValueError:
            pass
    return " ".join(line.split())


_AT = re.compile(r"\s*@\s*(\d+(?:\.\d+)?)\s*s?\s*$", re.I)


MAX_PART_SECONDS = 180   # no single timed part may last longer than this, whatever the prompt file says


def parse_plan(text, chunk_dur, default_seconds):
    """'A >> B' -> [[A, n_chunks], [B, None]]. '@3' after a non-final part sets its length in seconds."""
    parts = [x.strip() for x in text.split(">>")]
    parts = [x for x in parts if x]
    steps = []
    for i, part in enumerate(parts):
        last = i == len(parts) - 1
        seconds = None
        m = _AT.search(part)
        if m:
            seconds = float(m.group(1))
            part = part[: m.start()]
        prompt = clean_prompt(part)
        if not prompt:
            continue
        if last:
            steps.append([prompt, None])
        else:
            # 28 Nov, D-00f: rewiring only (the switch: plan 03-12). The one line that was min(asked, MAX_PART_SECONDS) is now the asked seconds and,
            # when they are over the cap and the hook says act, the cap: the same seconds as before for every input (parse_plan's differential test).
            sec = seconds if seconds is not None else default_seconds
            if sec > MAX_PART_SECONDS and gsw.fire('part_cap', lambda: f"{sec:.0f} s part cut to {MAX_PART_SECONDS} s", episode=text):
                sec = MAX_PART_SECONDS
            steps.append([prompt, max(1, math.ceil(sec / chunk_dur - 1e-9))])
    if steps and steps[-1][1] is not None:  # a trailing action with no hold state: just keep it
        steps[-1][1] = None
    return steps


_FREE = re.compile(r"\[\s*free\s*\]", re.I)
_CLI = re.compile(r"\s--[A-Za-z]")


def split_fallbacks(text):
    """'STYLED ?? PLAIN @60 >> HOLD' -> ('STYLED @60 >> HOLD', {'STYLED': 'PLAIN'}).
    PLAIN is used only if STYLED turns out to produce no movement."""
    fallbacks, parts = {}, []
    for part in text.split(">>"):
        if "??" in part:
            head, _, tail = part.partition("??")
            at = ""
            m = _AT.search(tail)
            if m:
                at = f" @{m.group(1)}"
                tail = tail[: m.start()]
            primary, fb = clean_prompt(head), clean_prompt(tail)
            if primary and fb:
                fallbacks[primary] = fb
            part = head + at
        parts.append(part)
    return ">>".join(parts), fallbacks


def prepare_line(line):
    """Split a prompt line into (text, free, removed_flags).
    - '[free]' marks an activity that must never be anchored.
    - anything from the first '--option' on is dropped: those belong on the launch command, not here."""
    removed = None
    m = _CLI.search(line)
    if m:
        removed = line[m.start():].strip()
        line = line[: m.start()]
    free = _FREE.search(line) is not None
    line = _FREE.sub("", line)
    return " ".join(line.split()), free, removed


def describe_plan(steps):
    out = []
    for prompt, n in steps:
        out.append(prompt if n is None else f"{prompt} [{n} chunk{'s' if n != 1 else ''}]")
    return "  >>  ".join(out)


REAPPLY_MAX_AGE_S = 10.0   # an ask to start a line again is good for this long; the prompt file is read every 0.2 s, so it is used up within a second


def take_reapply(state, line):
    """True when the world link asked (state.reapply, set by its pose retry) for exactly this line to be started again. The ask is used up
    here whatever the line is, and an ask older than REAPPLY_MAX_AGE_S is ignored, so one ask can never hold the duplicate-line rule open."""
    lock = getattr(state, "lock", None)
    if lock is not None:
        with lock:
            ask, state.reapply = getattr(state, "reapply", None), None
    else:
        ask, state.reapply = getattr(state, "reapply", None), None
    if not ask:
        return False
    want, asked_at = ask
    return want == line.strip() and 0.0 <= time.time() - asked_at <= REAPPLY_MAX_AGE_S


def apply_line(streamer, state, line, chunk_dur, default_seconds, source):
    """Parse a typed/file line into a plan, encode its prompts, and make it current.
    A line equal to the plan in effect is dropped ("already doing that"), except once when the pose retry asked for it again (take_reapply)."""
    again = take_reapply(state, line)
    nxt = None
    if " | then=" in line and not line.lstrip().startswith("/"):   # v38: a sequence; the rest waits for this part to play out
        line, _, rest = line.partition(" | then=")
        nxt = rest.strip() or None
    text, free, removed = prepare_line(line)
    text, fallbacks = split_fallbacks(text)
    steps = parse_plan(text, chunk_dur, default_seconds)
    if not steps:
        return False
    raw = describe_plan(steps) + ("  [free]" if free else "")
    same = raw == state.raw()
    again = again and same         # only an equal line needs the ask; for any other line it is just used up
    # 28 Nov, D-00f: rewiring only (the switch: plan 03-12)
    if same and not again and gsw.fire('repeat_drop', lambda: f"'{raw}' is the plan in effect already", episode=raw):
        if nxt:          # already doing this part: go straight on with the rest
            state.after_plan = None
            _write_prompt(getattr(state, "prompt_file", None), nxt)
            print(f"  next in the sequence: {nxt}")
            watch = getattr(state, "watch", None)
            if watch is not None:
                watch.sequence_next(nxt)       # 27 Nov: the sit or lie wording is going to be the one in effect (see advance_sequence)
        return False
    if removed:
        print(f"  note: ignored '{removed}' in the prompt. Options like that go on the launch command, not in the prompt.")
    dt = streamer.prefetch(steps[0][0])  # encode before switching so the generator never waits
    state.set_plan(steps, raw, free, fallbacks)
    state.after_plan = nxt
    state.plan_done = bool(nxt) and not any(n is not None for _, n in steps)   # a plain hold with a sequence: the rest follows at once
    print(f"  prompt set ({source}{', started again by the pose retry' if again else ''}): {raw}  (encoded in {dt*1000:.0f} ms)")
    for prompt, _ in steps[1:]:
        streamer.prefetch(prompt)  # the hold state is needed a chunk or two from now
    for fb in fallbacks.values():
        streamer.prefetch(fb)      # so a switch to the fallback never waits on the text encoder
    if fallbacks:
        print("  (if that produces no movement it falls back to: " + "; ".join(fallbacks.values()) + ")")
    return True


def prompt_file_watcher(streamer, state, path, chunk_dur, default_seconds):
    """Change the prompt by editing + saving a text file (first non-empty line). No typing in the
    terminal while the log scrolls, and it is the hook a Voxta/LLM bridge can write to later."""
    last_sig = None
    while not state.stop:
        try:
            st = os.stat(path)
            sig = (st.st_mtime_ns, st.st_size)
            if sig != last_sig:
                last_sig = sig
                text = ""
                with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
                    for ln in f:
                        if ln.strip():
                            text = ln
                            break
                cmd = text.strip()
                if cmd.startswith("/"):
                    cmd, opts = _split_cmd_opts(cmd)
                    state.after_move = opts.get("then") or None
                    mv0 = getattr(state, "mover", None)
                    if mv0 is not None and hasattr(mv0, "walk_text"):
                        # 21 Nov: a plain walk uses the lab-verified "walk.plain" wording when there is one (director_candidates.txt
                        # has casual / relaxed / natural variants to rate against the stiff-armed, high-kneed default)
                        plain = move_control.WALK
                        try:
                            import world_moves as _wm
                            plain = _wm.verified_wording("walk.plain") or plain
                        except Exception:
                            pass
                        mv0.walk_text = opts.get("walk") or plain
                        if opts.get("walk"):
                            streamer.prefetch(opts["walk"])
                    if cmd == "/reset":
                        with state.lock:
                            state.reset = True
                        print("  history cleared (prompt file)")
                    elif cmd.startswith("/approach"):   # a goal in VaM world coordinates (from the prompter): the world link walks her there
                        parts = cmd.split()
                        try:
                            state.approach_req = (float(parts[1]), float(parts[2]), float(parts[3]) if len(parts) > 3 else 0.0, "approach")
                            via = []
                            for pt in (opts.get("via") or "").split(";"):
                                try:
                                    a, b = pt.split(",")
                                    via.append((float(a), float(b)))
                                except ValueError:
                                    pass
                            state.approach_via = via
                        except (IndexError, ValueError):
                            print(f"  prompt file: bad command {cmd!r} (usage: /approach x z [stop])")
                    elif not handle_move_command(cmd, streamer, state):
                        print(f"  prompt file: unknown command {cmd!r}")
                    mv = getattr(state, "mover", None)
                    if not (mv is not None and mv.active):   # refused, instant or /reset: the file must not keep saying "/go"
                        _write_prompt(path, SAFE_PROMPT)
                else:
                    apply_line(streamer, state, text, chunk_dur, default_seconds, "file")
        except FileNotFoundError:
            pass
        except Exception as e:
            print("  prompt file error:", e)
        time.sleep(0.2)


def first_prompt_line(path):
    """First non-empty line of the prompt file, cleaned ('' if the file is missing or empty)."""
    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
            for ln in f:
                if ln.strip():
                    return clean_prompt(ln)
    except FileNotFoundError:
        pass
    return ""


def initial_prompt(args):
    """The prompt file (if there is one and it has text) wins over --prompt, so a stale launch
    argument can never produce a stray first chunk. Returns (prompt, where_it_came_from)."""
    if args.prompt_file:
        from_file = first_prompt_line(args.prompt_file)
        if from_file and not from_file.startswith("/"):   # a leftover move command is not a pose to start from
            return from_file, "prompt file"
        Path(args.prompt_file).write_text(clean_prompt(args.prompt) + "\n", encoding="utf-8")
    return clean_prompt(args.prompt), "launch argument"


def slug(text):
    return a2v.slugify(text, 24)


MOVE_HELP = """Typed moves (ARDY world: metres, she starts at the origin facing +Z; give them while she STANDS STILL):
  /walk <m>         walk this far straight ahead
  /goto <x> <z>     walk to a point
  /go <fwd> <right> walk to a point this far ahead and to her right (negative = behind / left)
  /home             walk back to the origin (where she started) from anywhere, arriving facing forward (+Z)
  /stop             brake and stand
  /speed <m/s>      walking speed (0.5 - 1.6)
  /accel <m/s2>     how hard she speeds up and brakes (0.5 - 2.0; lower = gentler; short moves are the most abrupt)
  /where            print where ARDY thinks she is (compare with the Senses plugin's position report in VaM)
A move ends by itself on arrival, or after a timeout; the farthest one move may go is --max-move."""


SUPERVISOR_HELP = """Motion supervisor (plan 02-07): it watches every move the world link starts (a request such as 'come here').
  /recovery off|shadow|on   off: silent; shadow (default): prints '  SHADOW would: ...' and acts on nothing; on: the recovery ladder acts
  /test stall [N]           brake her and hold her still for N chunks (default 8, at most 40) to force a stall; type it while a world-link move walks (any mode)
  /test pose [off]          arm it before the request (or during the walk): the next sit or lie follow-up is replaced, once, by the stand wording
                            to force a wrong pose (any mode); 'off' clears it"""


def handle_supervisor_command(line, state):
    """/recovery, /test stall N, /test pose [off]: the motion supervisor's switch and its two forced faults. Console only. Returns True if the line
    was one of them (handled, even if refused)."""
    parts = line.split()
    cmd = parts[0].lower() if parts else ""
    if cmd not in ("/recovery", "/test"):
        return False
    watch = getattr(state, "watch", None)
    if watch is None:
        print("  the motion supervisor is not installed (supervisor.py is missing next to this script)")
        return True
    if cmd == "/recovery":
        if len(parts) != 2 or parts[1].lower() not in supervisor.MODES:
            print(f"  recovery is {watch.mode}. usage: /recovery off|shadow|on")
        else:
            watch.set_mode(parts[1].lower())
        return True
    sub = parts[1].lower() if len(parts) > 1 else ""
    mover = getattr(state, "mover", None)
    if sub == "stall":
        try:
            n = int(parts[2]) if len(parts) > 2 else None
        except ValueError:
            print("  usage: /test stall 8   (a whole number of chunks)")
            return True
        watch.test_stall(mover, n)
    elif sub == "pose":
        if len(parts) > 2 and parts[2].lower() != "off":
            print("  usage: /test pose   or   /test pose off")
        else:
            watch.test_pose(mover, state, off=len(parts) > 2)
    else:
        print("  usage: /test stall [N]   /test pose [off]   (/supervisor for help)")
    return True


def handle_move_command(line, streamer, state):
    """Typed moves. Returns True if the line was one of them (handled, even if refused)."""
    parts = line.split()
    cmd = parts[0].lower() if parts else ""
    if cmd not in ("/walk", "/goto", "/go", "/home", "/stop", "/speed", "/accel", "/where", "/moves"):
        return False
    mover = getattr(state, "mover", None)
    if cmd == "/moves":
        print(MOVE_HELP)
        return True
    pose = streamer.root_pose()
    if cmd == "/where":
        print(f"  ARDY pose: x {pose[0]:.2f} z {pose[1]:.2f}, facing {math.degrees(pose[2]):.0f} deg (0 = +Z, positive towards +X), "
              f"speed {math.hypot(pose[3], pose[4]):.2f} m/s; move: {mover.state if mover else 'off'}")
        return True
    if mover is None:
        print("  moves are switched off (start the stream without --max-move 0)")
        return True
    now = time.monotonic()
    try:
        nums = [float(x) for x in parts[1:]]
    except ValueError:
        print("  numbers only, for example /walk 3")
        return True
    if cmd == "/stop":
        ok, msg = mover.stop(pose, now)
        watch = getattr(state, "watch", None)
        if ok and watch is not None:
            watch.user_stop()        # plan 02-07: her own /stop is not a fault of the stream: no verdict, no rung for that move
    elif cmd == "/home":
        ok, msg = mover.home(pose, now)
    elif cmd == "/speed":
        if len(nums) != 1:
            print("  usage: /speed 1.0")
            return True
        print(f"  walking speed {mover.set_speed(nums[0]):g} m/s")
        return True
    elif cmd == "/accel":
        if len(nums) != 1:
            print("  usage: /accel 1.0")
            return True
        print(f"  acceleration {mover.set_accel(nums[0]):g} m/s^2")
        return True
    elif cmd == "/walk" and len(nums) == 1 and nums[0] > 0:
        ok, msg = mover.walk(pose, nums[0], now)
    elif cmd == "/goto" and len(nums) == 2:
        ok, msg = mover.goto(pose, (nums[0], nums[1]), now)
    elif cmd == "/go" and len(nums) == 2:
        ok, msg = mover.go_relative(pose, nums[0], nums[1], now)
    else:
        print("  usage: /walk 3   /goto 2 4   /go 2 1   /home   /stop   (/moves for help)")
        return True
    if not ok and cmd == "/home" and "limit" in msg:
        msg += ". Type /reset to restart ARDY at its origin (with player v6.4 she stays where she stands on screen)"
    if ok and cmd != "/stop" and math.hypot(pose[3], pose[4]) > 0.3:
        msg += "  (she is moving now: ARDY's pose is ahead of what is on screen, so this goal may be off; give moves while she stands)"
    print(f"  {'OK' if ok else 'refused'}: {msg}")
    return True


def main():
    p = argparse.ArgumentParser(description="ARDY continuous streaming -> VaM BVH")
    p.add_argument("--prompt", default="A person stands still.", help="Initial prompt")
    p.add_argument("--out-dir", default=a2v.DEFAULT_OUT_DIR)
    p.add_argument("--converter", default=a2v.DEFAULT_CONVERTER, help="Path to ardy2bvh.py")
    p.add_argument("--scale", type=float, default=100)
    p.add_argument("--model", default=None, help="e.g. core8 for the Horizon8 checkpoint")
    p.add_argument("--checkpoints_dir", default=None)
    p.add_argument("--full-encoder", action="store_true")
    p.add_argument("--chunk-seconds", type=float, default=2.0, help="Motion per BVH file")
    p.add_argument("--history", type=int, default=None, help="History frames fed back each step")
    p.add_argument("--steps", type=int, default=None, help="Denoising steps")
    p.add_argument("--action-seconds", type=float, default=2.0,
                   help="How long the first part of 'action >> state' plays (default 2; override with @N)")
    p.add_argument("--hold-settle", type=int, default=2,
                   help="How many consecutive nearly-still chunks a hold needs before its pose is saved as an "
                        "anchor that later chunks restart from (stops slow drift). 0 = off")
    p.add_argument("--hold-still", type=float, default=0.05,
                   help="'Nearly still' = average joint speed below this many m/s (see 'motion' in the log)")
    p.add_argument("--hold-return", type=int, default=20,
                   help="While a pose is held, ease the last N frames of every chunk back onto the anchor pose (and the first 6 in "
                        "from it) so the joins do not snap (default 20 = the last second; 0 = off)")
    p.add_argument("--seam-ratio", type=float, default=3.0,
                   help="Report a 'SEAM' when the join between two chunks is this many times rougher than the chunk itself (default 3)")
    p.add_argument("--no-seam-report", action="store_true", help="Turn off the seam meter")
    p.add_argument("--metrics-file", default=None,
                   help="Append one line per chunk (time, motion m/s, root y, hold, prompt) here; used by ardy_lab.py")
    p.add_argument("--dead-speed", type=float, default=0.05,
                   help="Below this joint speed (m/s) a chunk counts as 'no movement' for the fallback watchdog")
    p.add_argument("--max-move", type=float, default=8.0,
                   help="typed moves (/walk /goto /home): the farthest one move may ask for, metres (default 8, 0 = moves off)")
    p.add_argument("--max-home", type=float, default=60.0,
                   help="/home may come from this far away, metres (default 60); other moves are limited by --max-move")
    p.add_argument("--recovery", choices=["off", "shadow", "on"], default="shadow",
                   help="motion supervisor (plan 02-07): off = silent; shadow = prints '  SHADOW would: ...' for a stalled, looping, jumping or "
                        "mis-ended move and acts on nothing (default); on = the recovery ladder acts (re-plan, stop and re-anchor, give up "
                        "with 'MOVE FAILED'). /recovery off|shadow|on changes it while running")
    p.add_argument("--stand-guard", type=float, default=0.06,
                   help="the plain 'stands upright' hold is not frozen (anchored) when her hips are this fraction lower than her usual standing "
                        "height, and an anchored one that is gets released (default 0.06 = 6%%; 0 = off). Squats, sitting and other deliberate "
                        "poses are never touched")
    p.add_argument("--move-speed", type=float, default=1.0, help="walking speed of typed moves, m/s (default 1.0; /speed changes it)")
    p.add_argument("--move-accel", type=float, default=1.0,
                   help="how hard typed moves speed up and brake, m/s^2 (default 1.0; lower = gentler starts and stops; /accel changes it)")
    p.add_argument("--runaway-seconds", type=float, default=60,
                   help="duration guard: an open-ended movement that keeps moving this long without settling is cut off and she "
                        "goes back to her last settled pose (0 = off)")
    p.add_argument("--freeze-holds", default="bend,low,seat,still",
                   help="which held poses are frozen once reached instead of generated again: bend (bent over, toes, hands on the floor), "
                        "low (squat, kneel, crouch, lie, splits), seat (sitting), still (arms crossed, hands on hips, legs apart ...). "
                        "Plain standing is never frozen. Empty = off (the v36 behaviour)")
    p.add_argument("--freeze-search", type=float, default=4.0,
                   help="seconds after a bend/low/seat hold starts to wait for her to reach the pose (head or hips turning back up); "
                        "after that the lowest point so far is held (default 4)")
    p.add_argument("--freeze-breath", type=float, default=0.004,
                   help="while a pose is held, a slow breath on the hips of this amplitude in metres (default 0.004; 0 = dead still)")
    p.add_argument("--run-speed", type=float, default=0.35,
                   help="run guard: while asked to plainly stand, moving faster than this (m/s) for --run-chunks chunks in a row is a "
                        "walk that should not be happening: she is braked (default 0.35; 0 = off)")
    p.add_argument("--run-chunks", type=int, default=3)
    p.add_argument("--lift", type=float, default=0.0,
                   help="raise every chunk by this many metres (e.g. 0.03 when the scene floor collider sits above the BVH floor and she "
                        "walks crouched with her feet pushed up); applied with the ground snap")
    p.add_argument("--no-facing", action="store_true",
                   help="do not turn her toward you when you have stood off her front for a while (world link only)")
    p.add_argument("--no-ground-snap", action="store_true",
                   help="do not slide chunks down/up to keep her lowest joint on the floor (on by default: long walks make the root drift up)")
    p.add_argument("--player-file", default=None,
                   help="BVHPlayer_VaMRT 6.0's status file (Saves/PluginData/ardy_player.json); defaults to the file beside "
                        "--world-file. The player's stalls are logged beside each chunk and correct the pacing clock.")
    p.add_argument("--world-file", default=None,
                   help="the scene file VaM-RT Senses writes (Saves/PluginData/vamrt_world.json): with Follow on in Senses she walks "
                        "to stay within reach of you; the prompter uses the same file for \"come here\" and \"walk to the bed\"")
    p.add_argument("--world-right-sign", type=float, default=1.0,
                   help="-1 if she walks to the wrong side on follow / approach moves (frame handedness)")
    p.add_argument("--commit-frames", type=int, default=0,
                   help="receding horizon: keep only the first K frames of every generated window (a multiple of 4; 16 = 0.8 s), "
                        "so the default 40-frame model reacts like the 8-frame one (default 0 = play the whole window)")
    p.add_argument("--move-mode", default="sparse", choices=["sparse", "dense"],
                   help="planned walks: sparse = one goal waypoint in the future and the model plans the walk itself (the paper's "
                        "way); dense = a waypoint every 4 frames along a planned path (the old way)")
    p.add_argument("--steps-min", type=int, default=4,
                   help="adaptive steps: when a chunk takes more than 3/4 of the chunk length (the GPU is busy with VaM, speech or "
                        "hearing) drop one denoising step per chunk down to this many, and add them back when it is fast again "
                        "(default 4; 0 = always use --steps)")
    p.add_argument("--pose-hold-releases", type=int, default=3,
                   help="a held pose (not plain standing) whose anchor is released this many times in a row is dropped for standing, "
                        "instead of ending in an upside-down flip (0 = off)")
    p.add_argument("--pose-hold-seconds", type=float, default=0.0,
                   help="also drop any held pose after this many seconds (default 0 = no limit)")
    p.add_argument("--prewarm-file", default=None,
                   help="text file of wordings to encode before streaming starts (default: wordings.txt next to the prompt file)")
    p.add_argument("--prewarm-seconds", type=float, default=60.0, help="longest the pre-encoding may take (default 60)")
    p.add_argument("--no-prewarm", action="store_true", help="skip the pre-encoding")
    p.add_argument("--dead-chunks", type=int, default=3,
                   help="Consecutive no-movement chunks before an activity switches to its fallback prompt (0 = off)")
    p.add_argument("--allow-inverted", action="store_true",
                   help="Send upside-down poses (handstands, flips) to VaM instead of blocking them")
    p.add_argument("--hold-release", type=float, default=0.06,
                   help="Release the anchor if 2 of the last 4 hold chunks end this many metres (average per joint) "
                        "away from it: the model is trying to leave that pose")
    p.add_argument("--cfg-text", type=float, default=2.0,
                   help="Text guidance strength (default 2.0). Higher = follows the prompt harder, can look stiffer")
    p.add_argument("--margin", type=float, default=0.35, help="Extra seconds of safety before a chunk is due")
    p.add_argument("--playback-speed", type=float, default=1.0, help="Match the player's Speed (%%)/100")
    p.add_argument("--postprocess", action="store_true")
    p.add_argument("--keep", action="store_true", help="Also keep every chunk as its own .bvh")
    p.add_argument("--keep-moves", action="store_true",
                   help="keep the chunks of every walk (out-dir\\moves, newest 400) so a strange gait can be examined afterwards")
    p.add_argument("--free-walk", action="store_true",
                   help="hand a lined-up far walk to the text alone (no root target). Off by default since 22 Nov: in three logs the "
                        "text walk ran 1.2, 1.3 and 2.0 m/s on a 0.7 m/s walk, then stopped dead or had to brake hard")
    p.add_argument("--no-free-walk", action="store_true",
                   help="walk the whole way on the sliding waypoint at the set speed; never hand a lined-up walk to the text alone "
                        "(22 Nov 14:59 log: the text walk ran 1.2 m/s for one chunk, then stood for two)")
    p.add_argument("--prompt-file", default=None,
                   help="Text file to watch: edit + save it to change the prompt (created if missing)")
    p.add_argument("--verbose", action="store_true", help="Log every chunk (default: only on news)")
    p.add_argument("--show-warnings", action="store_true", help="Don't filter the MatMul8bitLt warning spam")
    args = p.parse_args()

    if not Path(args.converter).exists():
        raise SystemExit(f"Can't find ardy2bvh.py at {args.converter} (use --converter).")
    if not args.full_encoder:
        os.environ.setdefault("ARDY_TEXT_ENCODER_INT8", a2v.INT8_REPO)

    gen = a2v.ArdyGenerator(args.model, args.checkpoints_dir)
    streamer = Streamer(
        gen, history_frames=args.history, steps=args.steps, postprocess=args.postprocess,
        cfg_weight=(args.cfg_text, 2.0),
    )

    if args.commit_frames > 0:
        streamer.commit = max(streamer.patch, (args.commit_frames // streamer.patch) * streamer.patch)
    steps_per_file = max(1, round(args.chunk_seconds * gen.fps / streamer.out_frames))
    chunk_dur = steps_per_file * streamer.out_frames / gen.fps / args.playback_speed

    start_text, source = initial_prompt(args)
    text, free, removed = prepare_line(start_text)
    steps = parse_plan(text, chunk_dur, args.action_seconds)
    if not steps:
        raise SystemExit("The starting prompt is empty.")
    if removed:
        print(f"note: ignored '{removed}' in the prompt. Options like that go on the launch command, not in the prompt.")
    t0 = time.time()
    for prompt, _ in steps:
        streamer.prefetch(prompt)  # encode BEFORE streaming starts, so chunk 1 isn't slowed
    state = State(steps, describe_plan(steps) + ("  [free]" if free else ""), free)
    state.prompt_file = args.prompt_file
    state.facing = not args.no_facing
    state.watch = supervisor.Watch(getattr(args, "recovery", "shadow")) if supervisor is not None else None    # plan 02-07: before the world link starts
    if state.watch is not None:
        print(f"Motion supervisor: {state.watch.mode} (it watches every move the world link starts and prints what it would do; "
              f"it acts on nothing unless it is switched on)")
    state.mover = (move_control.MoveDriver(streamer.fps, speed=args.move_speed, max_move=args.max_move, max_accel=args.move_accel, max_home=args.max_home,
                                           **({'mode': args.move_mode} if 'mode' in move_control.MoveDriver.__init__.__code__.co_varnames else {}))
                   if (move_control is not None and args.max_move > 0) else None)
    if state.mover is not None:    # encode the move texts now: the first move used to pay for it with a playback gap
        try:
            for text in (move_control.WALK, move_control.STAND):
                streamer._embed(text)
        except Exception as e:
            print(f"  (could not pre-encode the move texts: {e})")
    if move_control is None and args.max_move > 0:
        print("NOTE: typed moves are unavailable: move_control.py was not found next to this script (run tools\\deploy.bat).")
    print(f"Starting prompt ({source}): {state.raw()}  (encoded in {(time.time()-t0)*1000:.0f} ms)")

    try:
        if move_control is not None:
            streamer.prefetch(move_control.STOP)  # the mover's arrival wording: encoded once here, not 0.8 s into the first arrival
    except Exception:
        pass
    if stream_extras is not None and not args.no_prewarm:
        pw = args.prewarm_file or (str(Path(args.prompt_file).resolve().parent / 'wordings.txt') if args.prompt_file else None)
        if pw:
            stream_extras.prewarm(streamer, pw, args.prewarm_seconds)
    t = threading.Thread(target=worker, args=(streamer, args, state), daemon=True)
    t.start()

    if not getattr(args, 'player_file', None) and args.world_file:
        args.player_file = os.path.join(os.path.dirname(args.world_file), "ardy_player.json")
    if args.world_file and stream_extras is not None and hasattr(stream_extras, 'follow_loop'):
        threading.Thread(target=stream_extras.follow_loop, args=(streamer, state, args.world_file, args.world_right_sign),
                         daemon=True).start()
        print(f"World file: {args.world_file}  (Senses' Follow walks her to you; the prompter uses it for approach moves)")
    if args.prompt_file:
        pf = Path(args.prompt_file)
        threading.Thread(target=prompt_file_watcher, args=(streamer, state, str(pf), chunk_dur, args.action_seconds),
                         daemon=True).start()
        print(f"Watching prompt file: {pf}  (edit the first line and save)")
    print(VERSION)
    if state.mover is not None and hasattr(state.mover, "free_walk"):
        state.mover.free_walk = bool(getattr(args, "free_walk", False)) and not getattr(args, "no_free_walk", False)
        print("Free text walk: " + ("ON (--free-walk)" if state.mover.free_walk else "off; far goals are walked on the sliding waypoint at the set speed (--free-walk turns it back on)"))
    if getattr(args, "keep_moves", False):
        print(f"Keeping the chunks of every walk in {Path(args.out_dir) / 'moves'}")
    print("Type a prompt to change what the character does. /reset to restart, quit to exit.")
    if state.mover is not None:
        print("Moves (she must be standing still; needs In Place OFF in the BVH Player to travel): /walk 3  /goto 2 4  /go 2 1  /home  "
              "/stop  /speed 1.0  /accel 1.0  /where   (/moves for help)")
    if state.watch is not None:
        print("Motion supervisor: /recovery off|shadow|on  /test stall 8  /test pose [off]   (/supervisor for help)")
    while True:
        try:
            line = input("> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if vamrt_log is not None:
            vamrt_log.note("> " + line)   # the console echoes typed text itself; this puts it in the log file
        if line.lower() in ("quit", "exit", "q"):
            break
        if line == "/reset":
            with state.lock:
                state.reset = True
            print("  history cleared")
            continue
        if line.lower() == "/supervisor":
            print(SUPERVISOR_HELP)
            continue
        if handle_supervisor_command(line, state):
            continue
        if handle_move_command(line, streamer, state):
            continue
        apply_line(streamer, state, line, chunk_dur, args.action_seconds, "typed")
    state.stop = True
    t.join(timeout=5)


if __name__ == "__main__":
    main()
