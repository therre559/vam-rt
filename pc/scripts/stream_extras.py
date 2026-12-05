"""stream_extras.py - small helpers for ardy_stream.py (kept separate so the stream file only needs a few added lines).

  PoseHoldGuard  a held pose (not plain standing) whose anchor keeps being released is the model fighting the pose;
                 left alone it ends in a flip (the splits did). After `releases` releases of the same pose in a row
                 (or `seconds` of holding it, if you set that) the guard says so and the stream goes back to standing
                 in a controlled way instead of waiting for the upside-down block and its teleporting recovery.
  prewarm        encode a list of wordings (wordings.txt, written by motion_prompter.py) before streaming starts, so the
                 first request for each costs no text-encoding time (the LLM2Vec fallback takes ~0.5 s per wording).
"""
import json
import math
import os
import secrets
import threading
import time

# 28 Nov, D-00f: guard switch hook (restructure only; plan 03-12 adds the modes)
try:
    import guard_switch as gsw  # noqa: E402  (every guard decision asks gsw.fire(...); in this copy it always says act)
except ImportError:      # without it every guard acts as before (the stand-in says nothing: a missing-file warning would be new log text, plan 03-12 adds it)
    class gsw:
        @staticmethod
        def fire(name, reason=None, episode=None):
            return True

STAND ="A person stands upright."


class PoseHoldGuard:
    def __init__(self, seconds=0.0, releases=3, safe=STAND):
        self.seconds = seconds          # 0 = no time limit (sitting in a chair for minutes is fine)
        self.releases = releases        # 0 = off
        self.safe = safe
        self.reset()

    def reset(self):
        self.key = None
        self.held_s = 0.0
        self.released = 0
        self.calm = 0

    def update(self, prompt, hold, anchored, chunk_s, released_now):
        """Once per chunk. True = give up on this pose and stand."""
        if not hold or prompt == self.safe or (self.releases <= 0 and self.seconds <= 0):
            self.reset()
            return False
        if prompt != self.key:
            self.reset()
            self.key = prompt
        self.held_s += chunk_s
        if released_now:
            self.released += 1
            self.calm = 0
        elif anchored:
            self.calm += 1
            if self.calm >= 15:      # about 15 stable chunks: the pose is fine, forget earlier releases
                self.released = 0
        if self.releases > 0 and self.released >= self.releases:
            return True
        return self.seconds > 0 and self.held_s >= self.seconds


def load_wordings(path):
    out, seen = [], set()
    try:
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
            for ln in f:
                ln = " ".join(ln.split())
                if ln and ln not in seen:
                    seen.add(ln)
                    out.append(ln)
    except OSError:
        pass
    return out


def prewarm(streamer, path, budget_s=60.0, log=print):
    """Encode the wordings in `path` (one per line) until done or `budget_s` seconds have passed."""
    lines = load_wordings(path)
    if not lines:
        return 0
    t0 = time.time()
    done = 0
    for text in lines:
        if time.time() - t0 > budget_s:
            break
        try:
            streamer.prefetch(text)
            done += 1
        except Exception as e:     # never let this stop the stream
            log(f"  (pre-encoding stopped: {e})")
            break
    log(f"  pre-encoded {done}/{len(lines)} wordings in {time.time() - t0:.1f}s")
    return done


class StepGovernor:
    """The 3090 is shared with VaM's VR rendering, Chatterbox and Whisper, so generation time comes in bursts: 0.4 s per chunk
    most of the time, then 1.0-1.3 s for 5-15 chunks (more than the 0.89 s chunk), and playback runs dry. Denoising cost is
    roughly proportional to the step count, so this drops a step whenever a chunk came close to the chunk length, and adds
    one back once things have been comfortably fast for a few chunks. Quality dips a little during a burst instead of the
    motion stuttering."""

    def __init__(self, base_steps, min_steps=4, slow_frac=0.78, fast_frac=0.45, fast_chunks=20):
        self.base = int(base_steps)
        self.min = max(1, min(int(min_steps), self.base))
        self.steps = self.base
        self.slow_frac, self.fast_frac, self.fast_chunks = slow_frac, fast_frac, fast_chunks
        self.fast_n = 0

    def update(self, cost_s, chunk_s, allow_up=True):
        """cost_s = generate + export time of the chunk just made. Returns the step count for the next chunk.
        allow_up=False (while she walks a planned move) only lets the count fall: every change alters the look of the motion a
        little, and a change in the middle of a walk showed up as a twitch."""
        if chunk_s <= 0:
            return self.steps
        if not allow_up and cost_s <= self.slow_frac * chunk_s:
            self.fast_n = 0
            return self.steps
        if cost_s > self.slow_frac * chunk_s:
            self.fast_n = 0
            if self.steps > self.min:
                self.steps -= 1
        elif cost_s < self.fast_frac * chunk_s * (self.steps / float(self.steps + 1)):
            # fast enough that one more step would still fit well inside the chunk
            self.fast_n += 1
            if self.fast_n >= self.fast_chunks and self.steps < self.base:
                self.steps += 1
                self.fast_n = 0
        else:
            self.fast_n = 0
        return self.steps


# --------------------------------------------------------------------------- the world file (written by VaM-RT Senses)
def read_world(path, max_age=4.0):
    """The scene as Senses last saw it ({"user": {...}, "objects": [...], "follow": {...}}), or None if the file is missing,
    unreadable or older than `max_age` seconds. Everything in it is in HER frame: metres ahead (forward) and to her right."""
    import json
    try:
        st = os.stat(path)
        if time.time() - st.st_mtime > max_age:
            return None
        with open(path, "r", encoding="utf-8-sig", errors="ignore") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


class PlayerStatus:
    """What the VaM player (BVHPlayer_VaMRT 6.0+) reports once a second in Saves/PluginData/ardy_player.json: queue depth, stalls
    (clip over, nothing queued, she holds the last frame), late swaps, the measured clip interval and the Speed (%) slider. The stream
    reads it once per chunk, logs any new stall beside its own timing, pulls its playback clock back by the stalled time (the player is
    further along than the estimate thought) and warns once when the slider disagrees with --playback-speed."""

    def __init__(self, path, chunk_dur, playback_speed, log=print):
        self.path, self.chunk_dur, self.playback_speed, self.log = path, chunk_dur, playback_speed, log
        self.last = None
        self.seen_stalls, self.seen_stall_s = 0, 0.0
        self.warned_speed = False
        self.missing_logged = False
        self.ok = False
        self.first = True
        self.speed_changed = False
        self.base = chunk_dur * playback_speed     # seconds one chunk lasts at Speed 100
        self.samples = []                          # (player clock, swaps, stalls): the clip interval is measured over the last half minute

    def read(self):
        import json
        try:
            st = os.stat(self.path)
            if time.time() - st.st_mtime > 4.0:
                return None
            with open(self.path, "r", encoding="utf-8-sig", errors="ignore") as f:
                d = json.load(f)
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    def queued(self):
        """The player's pending-clip count from a status no older than 2 s (0 when unknown); re-read at most 4x a second."""
        now = time.monotonic()
        if now - getattr(self, "_q_at", 0.0) < 0.25:
            return getattr(self, "_q", 0)
        self._q_at = now
        d = self.read()
        self._q = int(d.get("queued", 0)) if d and time.time() - os.stat(self.path).st_mtime < 2.0 else 0
        return self._q

    def poll(self):
        """Returns (note, correction_s): a short string for the chunk log line (or '') and how many seconds the stream's
        playback-end estimate should move earlier (0 when nothing stalled)."""
        d = self.read()
        if d is None:
            if self.ok and not self.missing_logged:
                self.log("  player: status file went quiet (player stopped, or Auto Reload off)")
                self.missing_logged = True
            return "", 0.0
        self.ok, self.missing_logged = True, False
        self.last = d
        note, corr = "", 0.0
        stalls, stall_s = int(d.get("stalls", 0)), float(d.get("stall_s", 0.0))
        if stalls < self.seen_stalls:        # player reloaded
            self.seen_stalls, self.seen_stall_s = 0, 0.0
        if self.first:
            self.first = False
            if stalls:
                self.log(f"  player: already counted {stalls} stalls ({stall_s:.1f}s) and {d.get('clips', 0)} clips before this "
                         f"stream's first chunk - another stream or prompter was feeding it, or the plugin was not reloaded")
            self.seen_stalls, self.seen_stall_s = stalls, stall_s
        if stalls > self.seen_stalls:
            ds = max(0.0, stall_s - self.seen_stall_s)
            note = (f", PLAYER STALLED {stalls - self.seen_stalls}x (+{ds:.2f}s, {stall_s:.1f}s total; player has loaded "
                    f"{d.get('clips', 0)} clips, swapped {d.get('swaps', 0)}, VaM {float(d.get('fps', 0)):.0f} fps)")
            corr = ds
            self.seen_stalls, self.seen_stall_s = stalls, stall_s
        q = int(d.get("queued", 0))
        if q >= 2:
            note += f", player queue {q} (running ahead)"
        # The clip interval, measured here over the last ~30 s of the player's own swap counter. (The player's swap_interval_s is an
        # average since the plugin loaded: 22 Nov 16:28, after the Speed slider went 100 -> 90 it still said 0.80 s from the hour at
        # 100, the stream paced for 0.80 while clips played 0.83, and the queue overflowed - 14 clips dropped, queue 3.)
        # A 16-frame clip plays ~15 intervals (the swap is on the last frame), so the real figure sits a little under the nominal one.
        try:
            pt, sw = float(d.get("t", 0.0)), int(d.get("swaps", 0))
            if self.samples and (pt < self.samples[-1][0] or sw < self.samples[-1][1]):
                self.samples = []                      # player reloaded
            if not self.samples or pt - self.samples[-1][0] >= 0.9:
                self.samples.append((pt, sw, stalls))
            while len(self.samples) > 2 and pt - self.samples[0][0] > 40.0:
                self.samples.pop(0)
            p0 = self.samples[0]
            nominal = self.base / max(0.1, self.playback_speed)
            if sw - p0[1] >= 25 and stalls == p0[2] and pt - p0[0] > 15.0:
                iv = (pt - p0[0]) / (sw - p0[1])
                if 0.92 * nominal < iv < 1.02 * nominal and abs(iv - self.chunk_dur) > 0.012:
                    self.chunk_dur = iv
                    self.speed_changed = True
                    if abs(iv - getattr(self, "iv_logged", 0.0)) > 0.03:
                        self.iv_logged = iv
                        self.log(f"  player: a clip plays for {iv:.2f} s on screen (measured over the last {pt - p0[0]:.0f} s); the stream paces for that")
            elif stalls != p0[2]:
                # she is stalling (the stream is the slow side, so its own count says nothing): fall back on the player's long-run
                # figure, but only when it is plausible for the CURRENT slider
                piv = float(d.get("swap_interval_s", 0.0))
                if 0.92 * nominal < piv < self.chunk_dur * 0.97:
                    self.chunk_dur = piv
                    self.speed_changed = True
        except (TypeError, ValueError):
            pass
        spd = float(d.get("speed_pct", 0.0))
        if spd > 0 and abs(spd / 100.0 - self.playback_speed) > 0.02:
            # 21 Nov evening: the slider went back to 100 three times (it is what the scene saves), each time a stall per chunk.
            # The player is the clock: the stream follows whatever the slider says.
            old = self.playback_speed
            self.playback_speed = spd / 100.0
            self.chunk_dur = (self.base / self.playback_speed) * 0.95   # nominal, less the last-frame swap; the measurement above refines it
            self.samples = []
            self.speed_changed = True
            self.log(f"  player: Speed (%) slider is {spd:.0f}; the stream now paces for it (chunk {self.chunk_dur:.2f} s on screen)"
                     + ("" if self.warned_speed else ". The motion was made for 90: at 100 she moves a little quick; set the slider to 90 and the stream follows that too."))
            self.warned_speed = True
        return note, corr

    def summary(self):
        d = self.last
        if not d:
            return "player: no status (needs BVHPlayer_VaMRT 6.0 with Auto Reload on)"
        dropped = max(0, int(d.get('clips', 0)) - int(d.get('swaps', 0)) - int(d.get('queued', 0)))
        return (f"player: {d.get('stalls', 0)} stalls ({float(d.get('stall_s', 0)):.1f}s), {d.get('swaps_late', 0)} of "
                f"{d.get('swaps', 0)} swaps late, {dropped} clips dropped (queue overflow), pacing for {self.chunk_dur:.2f}s a clip"
                f", VaM {float(d.get('fps', 0)):.0f} fps, speed {float(d.get('speed_pct', 0)):.0f} %")


class GroundSnap:
    """Long walks under root constraints make ARDY's root creep upward (root y 0.94 -> 1.09 in one session) and with In Place OFF the
    BVH player plays that height as it is: she floats. This keeps her lowest joint on the floor by sliding every exported chunk DOWN
    by a slowly adjusted offset: at most `max_step` metres of change per chunk, so it never pops, and nothing happens while the lowest
    joint is within `band` of the floor. It never lifts her: a foot a few centimetres under the floor while walking is normal foot
    skate, not drift (lifting the whole body for it looked like floating)."""

    def __init__(self, floor=0.01, max_step=0.015, band=0.03, limit=0.3, lift=0.0):
        self.floor, self.max_step, self.band, self.limit = floor, max_step, band, limit
        self.offset = 0.0
        self.lift = float(lift or 0.0)     # a constant raise (--lift) for a scene floor that sits above the BVH floor
        self.hold = 0.0                    # v39b: the freeze-hold's raise (lying on a bed: the floor pose lifted to the mattress), eased
        self.slide = [0.0, 0.0]            # 21 Nov: the freeze-hold's xz scoot (lying on a bed: the held pose slid back onto the mattress), eased

    def apply(self, merged):
        import numpy as np
        try:
            pj = merged.get("posed_joints")
            rp = merged.get("root_positions")
            if pj is None or rp is None:
                return merged, None
            lowest = float(np.asarray(pj)[0, :, :, 1].min())
            err = lowest + self.offset - self.floor        # where the lowest joint would land with the current offset
            if err > self.band:                             # floating: pull down a little
                self.offset -= min(self.max_step, err)
            elif err < -self.band and self.offset < 0:      # pulled down earlier, now sinking: ease the offset back towards zero
                self.offset = min(0.0, self.offset + min(self.max_step, -err))
            self.offset = max(-self.limit, min(0.0, self.offset))
            want = float(HOLD_LIFT)
            if want > self.hold:
                self.hold = min(want, self.hold + 0.12)      # up with the lie-down (it is ramped by the hold itself)
            elif want < self.hold:
                self.hold = max(want, self.hold - 0.08)      # down over ~5 s when she leaves the bed
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13): the floor offset's share of the total asks the hook once there is an offset to apply;
            # the freeze-hold's raise (self.hold, the bed_raise guard) and the scoot, and --lift (self.lift), stay outside it
            total = (self.offset if self.offset == 0.0 or gsw.fire('ground_snap', lambda: f"slide her down {abs(self.offset):.3f} m (lowest joint {lowest:.2f} m)") else 0.0) + self.lift + self.hold
            # the scoot: eased at SLIDE_STEP per chunk towards HOLD_SLIDE, and back to zero the same way when the hold ends
            global SLIDE_NOW
            for i in (0, 1):
                want = float(HOLD_SLIDE[i])
                if want > self.slide[i]:
                    self.slide[i] = min(want, self.slide[i] + SLIDE_STEP)
                elif want < self.slide[i]:
                    self.slide[i] = max(want, self.slide[i] - SLIDE_STEP)
            SLIDE_NOW = (self.slide[0], self.slide[1])
            sliding = abs(self.slide[0]) > 1e-4 or abs(self.slide[1]) > 1e-4
            if abs(total) < 1e-4 and not sliding:
                return merged, None
            out = dict(merged)
            out["posed_joints"] = np.array(pj, copy=True)
            out["posed_joints"][..., 1] += total
            out["root_positions"] = np.array(rp, copy=True)
            out["root_positions"][..., 1] += total
            if sliding:
                out["posed_joints"][..., 0] += self.slide[0]
                out["posed_joints"][..., 2] += self.slide[1]
                out["root_positions"][..., 0] += self.slide[0]
                out["root_positions"][..., 2] += self.slide[1]
            return out, total
        except Exception:
            return merged, None


HOLD_LIFT = 0.0   # metres the freeze-hold wants the whole pose raised (lying on a bed); GroundSnap eases towards it and never undoes it
# 21 Nov: the scoot. She lies back from a stand just outside the foot of the bed, so her hips land about where her feet were, legs
# off the edge. Once the lying pose is held, the whole held pose is slid LIE_SCOOT metres backwards (ARDY xz, the way her back faces)
# so she is up on the mattress; it slides back to zero when the hold ends (she gets up where she lay down from). The frame fit takes
# no resting pairs while a slide is in effect (her ARDY root and her VaM position differ by it).
HOLD_SLIDE = (0.0, 0.0)
SLIDE_NOW = (0.0, 0.0)
SLIDE_STEP = 0.035        # metres per chunk (about 0.1 m/s)
LIE_SCOOT = 0.45

# --------------------------------------------------------------------------- freeze-hold (v37)
import re as _re

_FREEZE_CLASS = [
    # the final state of a plan is one of these; the words come from the prompter's hold wordings (POSE_DEFAULTS) and the LLM's own
    ("bend", _re.compile(r"\b(?:bent|bends?|bending)\b|\btoes\b|\bhands? (?:on|to|touch\w*) the (?:floor|ground)\b|"
                         r"\btouch\w* the (?:floor|ground)\b", _re.I)),
    ("low", _re.compile(r"\b(?:squat\w*|kneel\w*|crouch\w*|lies|lying|lie|lays?|on all fours|sits? (?:down )?on the (?:floor|ground)|"
                        r"splits)\b", _re.I)),
    ("seat", _re.compile(r"\b(?:sits?|sitting|seated)\b", _re.I)),
]


def freeze_class(prompt, safe=STAND):
    """Which kind of hold a final-state prompt is: 'bend' (judged by the head going down and coming back up), 'low' / 'seat' (the hips),
    'still' (anything else that is not plain standing: frozen once it has settled), or None for plain standing / nothing to hold."""
    t = " ".join((prompt or "").split())
    if not t or t == safe:
        return None
    for name, rx in _FREEZE_CLASS:
        if rx.search(t):
            return name
    return "still"


SEAT_HINT_FILE = "vamrt_seat.json"   # written by motion_prompter beside the world file when she is sent to sit on a known seat
SEAT_HINT_PATH = None                # set by WorldLink from the world file's folder
SEAT_HINT_MAX_AGE = 120.0


def seat_hint():
    """{'hip_y': metres, 'name': ...} for a seat the prompter planned a sit on within the last two minutes, else None."""
    import json
    path = SEAT_HINT_PATH
    if not path:
        return None
    try:
        if time.time() - os.stat(path).st_mtime > SEAT_HINT_MAX_AGE:
            return None
        with open(path, "r", encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and ("hip_y" in d or "top_y" in d) else None
    except (OSError, ValueError):
        return None


class FreezeHold:
    """Hold a pose by HOLDING it: once she has reached the final state of a plan, the stream stops asking the model for more of that
    pose and plays the reached frame (with a breath) until the prompt changes. The model's history is pinned at that frame, so the
    next prompt continues from the held pose.

    Why: a state wording such as 'A person is bent over at the waist, touching their toes' is, to the model, a clip of bending over
    (down and up again) - the 2 Nov log shows the hold chunks at 0.26-0.45 m/s with the anchor released three times and the pose guard
    sending her back to standing: 'bend over and hold that position' played as bend-stand-bend-stand. Generating from an anchor
    cannot fix that; the only way to hold a pose the model will not hold is to stop generating it.

    How the moment is chosen (observe(), once per chunk, on what is about to be played):
      bend  the head's lowest point: when the head has come back up `rise` metres from its lowest, the lowest frame was the pose
      low / seat  the same with the hips (root y)
      still  (arms crossed, hands on hips, legs apart ...) the pose the stream's anchor settled into; when the model then tries to
             leave it (would have been 'anchor released'), the chunk is eased back onto that pose and it is held from there
    If no turning point shows within `search_s` seconds of the hold starting, the best frame so far is taken (bend/low/seat).
    A frame is only ever held if it is the right way up and her lowest joint is near the floor.
    """

    MIN_DROP = {"bend": 0.25, "low": 0.28, "seat": 0.25}    # metres the head (bend) or hips must come down for it to count as the pose
    # 20 Nov: "lies down on the ground" was held at hip height 0.34 m (a crouch on the way down): the turning-point rule fired on a
    # bounce. A lying pose needs the hips really down; until then the hold keeps waiting (up to giveup_s), whatever the turning point says.
    LIE_MAX_HIP = 0.25
    LIE_RE = _re.compile(r"\b(?:lies|lying|lie|lays?|lay)\b", _re.I)
    STILL_MPS = 0.12                                         # a time-out may only hold a frame she has come to rest in (joint speed)

    def __init__(self, fps, idx=None, search_s=4.0, rise=0.05, breath=0.004, classes=("bend", "low", "seat", "still"),
                 safe=STAND, log=print, giveup_s=20.0):
        self.fps = float(fps)
        self.giveup_s = float(giveup_s)
        self.idx = idx or {}
        self.search_s, self.rise, self.breath = float(search_s), float(rise), float(breath)
        self.classes = set(classes)
        self.safe, self.log = safe, log
        self.phase = 0.0
        self.retried = set()        # 21 Nov: lie-down keys that were already re-issued once after the model ignored them
        self.last_giveup = None     # set when a hold is given up: {"key", "drop", "retry"}; the stream reads and clears it
        self.reset()

    def watching_drop(self, prompt):
        """True while this hold prompt is a bend/low/seat the freeze-hold is still waiting to see reached. 21 Nov: the stream must not
        anchor her in the meantime - "lies on the ground" after a walk was anchored standing after 2 still chunks, and once anchored
        the model could not lie down at all (0 cm in 20 s)."""
        return (self.frozen is None and self.key == prompt and self.cls in ("bend", "low", "seat")
                and prompt != getattr(self, "gave_up", None))

    def _give_up(self, key, drop, hold):
        """Common exit when a pose never came: a lying pose the model did not even start (drop < 8 cm) is re-issued once."""
        retry = bool(self.cls == "low" and self.LIE_RE.search(key or "") and drop < 0.08 and key not in self.retried)
        if retry:
            self.retried.add(key)
        self.reset()
        self.gave_up = None if retry else (key if hold else None)
        self.last_giveup = {"key": key, "drop": drop, "retry": retry}

    # ------------------------------------------------------------------ state
    def reset(self):
        self.key = None             # the hold prompt being watched
        self.cls = None
        self.frozen = None          # the frame being held, in output form ({key: array[1, 1, ...]})
        self.tkeys = set()
        self.T = 0
        self.held_s = 0.0
        self.hold_s = 0.0           # seconds since the final state started
        self.best = None            # (score, frame dict) for bend/low/seat
        self.prev_score = None      # score of the previous chunk's last frame
        self.rest = None            # 'still': the frame the anchor settled on
        self.n = 0                  # chunks of this hold seen so far
        self.start = None           # the score (head or hip height) when the plan began: the pose must get well below it
        self.seat_y = None          # 'seat' with a known seat (vamrt_seat.json): hold the first frame whose hips are down at this height
        self.seat_name = "the seat"
        self.lie_top = None         # 'low' lying on a known bed: the floor pose is raised to the mattress as she goes down
        self.lie_dir = "forward"    # which way the held pose is scooted onto the mattress (the prompter says: prone = forward, supine = back)
        self.lie_scoot = LIE_SCOOT
        global HOLD_LIFT, HOLD_SLIDE
        HOLD_LIFT = 0.0
        HOLD_SLIDE = (0.0, 0.0)

    def release(self):
        was = self.key if self.frozen is not None else None
        self.reset()
        return was

    def begin(self, prompt, hold, fresh, final=None):
        """Call once per chunk before generating. `final` is the plan's last (hold) prompt. Returns True when this chunk should be
        the held frame (no generation). The action before a bend/low/seat hold ('bends over ... @2') is watched too: she often
        reaches the bottom before the hold wording even starts, and that is the moment to hold."""
        if fresh:
            self.reset()
            self.gave_up = None
        if hold and prompt == getattr(self, "gave_up", None):
            return False            # this hold was given up on (she never got into the pose): the model keeps it
        if hold:
            if prompt != self.key:
                self.reset()
                self.key = prompt
                self.cls = freeze_class(prompt, self.safe)
                self._load_seat()
        else:
            fcls = freeze_class(final, self.safe) if final else None
            if fcls in ("bend", "low", "seat") and freeze_class(prompt, self.safe) == fcls:
                if self.key != final:
                    self.reset()
                    self.key, self.cls = final, fcls
                    self._load_seat()
            else:
                self.reset()
        return self.frozen is not None

    def _load_seat(self):
        """A seat the prompter sent her to (chair / bed / couch with a known height): the sit is stopped when her hips reach it.
        The model does not know a chair from the floor - on 7 Nov she walked to the chair, turned, and sat on the floor in front
        of it - but Senses knows where the seat is, and a sit-down passes through the seat height on its way to the floor."""
        self.seat_y = None
        self.lie_top = None
        h = seat_hint()
        if not h:
            return
        kind = str(h.get("kind") or "seat")
        try:
            if self.cls == "seat" and kind == "seat":
                self.seat_y = float(h["hip_y"])
                self.seat_name = str(h.get("name") or "the seat")
            elif self.cls == "low" and kind == "lie":
                self.lie_top = float(h["top_y"])
                self.seat_name = str(h.get("name") or "the bed")
                self.lie_dir = "back" if str(h.get("lie_dir") or "forward") == "back" else "forward"
                try:
                    self.lie_scoot = float(h.get("scoot", LIE_SCOOT))
                except (TypeError, ValueError):
                    self.lie_scoot = LIE_SCOOT
        except (TypeError, ValueError, KeyError):
            self.seat_y = None
            self.lie_top = None

    # ------------------------------------------------------------------ scoring
    def _scores(self, merged):
        import numpy as np
        pj = np.asarray(merged["posed_joints"])[0]            # [T, J, 3]
        if self.cls == "bend" and "head" in self.idx:
            return pj[:, self.idx["head"], 1]
        return np.asarray(merged["root_positions"])[0, :, 1]  # hips

    def _tail_speed(self, merged, frames=6):
        """Average joint speed (m/s) over the chunk's last few frames: is she still moving at its end?"""
        try:
            import numpy as np
            pj = np.asarray(merged["posed_joints"])[0]
            if pj.shape[0] < frames + 1:
                return None
            step = np.linalg.norm(np.diff(pj[-(frames + 1):], axis=0), axis=-1)
            return float(step.mean() * self.fps)
        except Exception:
            return None

    def _sane(self, merged, k):
        import numpy as np
        try:
            pj = np.asarray(merged["posed_joints"])[0, k]
            if float(pj[:, 1].min()) < -0.25:
                return False
            if "head" in self.idx and "lfoot" in self.idx:
                feet = min(float(pj[self.idx["lfoot"], 1]), float(pj[self.idx["rfoot"], 1]))
                if feet - float(pj[self.idx["head"], 1]) > 0.15:
                    return False
            return True
        except Exception:
            return False

    def _sane_why(self, merged, k):
        """28 Nov, D-00f: rewiring only. Why _sane refuses frame k (the hold_sanity reason): 'lowest joint <y> m', 'feet above the head', or None when
        _sane would accept it. The same two tests as _sane. Read-only and prints nothing; only a reason lambda of the hook calls it."""
        import numpy as np
        try:
            pj = np.asarray(merged["posed_joints"])[0, k]
            low = float(pj[:, 1].min())
            if low < -0.25:
                return f"lowest joint {low:.2f} m"
            if "head" in self.idx and "lfoot" in self.idx:
                feet = min(float(pj[self.idx["lfoot"], 1]), float(pj[self.idx["rfoot"], 1]))
                if feet - float(pj[self.idx["head"], 1]) > 0.15:
                    return "feet above the head"
            return None
        except Exception:
            return "the frame could not be read"

    @staticmethod
    def _frame(merged, k, tkeys):
        import numpy as np
        return {key: np.array(np.asarray(v)[:, k:k + 1]) for key, v in merged.items() if key in tkeys}

    @staticmethod
    def _time_keys(merged):
        import numpy as np
        T = int(np.asarray(merged["root_positions"]).shape[1])
        keys = {k for k, v in merged.items() if hasattr(v, "shape") and len(v.shape) >= 2 and v.shape[1] == T}
        return T, keys

    # ------------------------------------------------------------------ the decision
    def observe(self, merged, streamer, prompt, hold, chunk_s, left_anchor=False):
        """Once per chunk, after the chunk is generated (and before it is exported). Returns (merged, message):
        `merged` may have its tail replaced by the held frame; message is a log line when the hold starts, else None."""
        if self.frozen is not None or self.key is None or self.cls is None or self.cls not in self.classes:
            return merged, None
        if hold and prompt != self.key:
            return merged, None
        if not hold and (self.cls == "still" or freeze_class(prompt, self.safe) != self.cls):
            return merged, None
        try:
            import numpy as np
            T, tkeys = self._time_keys(merged)
            self.hold_s += chunk_s
            self.n += 1
            if self.cls == "still":
                if self.rest is None and getattr(streamer, "anchor", None) is not None:
                    self.rest = self._frame(merged, T - 1, tkeys)   # the anchor ends on this chunk's last frame
                    return merged, None
                # 28 Nov, D-00f: rewiring only (watch: plan 03-13)
                if left_anchor and self.rest is not None and gsw.fire('freeze_hold', lambda: f"the model tried to leave it, hips {float(np.asarray(merged['root_positions'])[0, -1, 1]):.2f} m", episode=self.key):
                    # the model is leaving the settled pose: ease this chunk back onto it and hold it from here
                    try:
                        import hold_blend
                        merged = hold_blend.pull_to_pose(merged, self.rest, end_frames=T // 2, start_frames=0)
                    except Exception:
                        pass
                    pinned = getattr(streamer, "anchor", None)
                    self._freeze(self.rest, T, tkeys, streamer, pinned)
                    return merged, f"  hold: the model tried to leave '{self.key}'; holding the pose she settled into instead"
                return merged, None
            scores = self._scores(merged)
            if self.start is None:
                self.start = float(scores[0])
            k = int(scores.argmin())
            cand = (float(scores[k]), k)
            # the previous chunk's last frame counts too: if the turn came right at the chunk edge, frame 0 of this chunk is the pose
            if self.prev_score is not None and self.prev_score <= cand[0]:
                cand = (self.prev_score, 0)
            if self.best is None or cand[0] < self.best[0] - 1e-4:
                self.best = (cand[0], self._frame(merged, cand[1], tkeys), cand[1], self.n)
            self.prev_score = float(scores[-1])
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13); the reason works the raise out again (prog below) because it is only worked out when asked
            if self.lie_top is not None and self.lie_top > 0.05 and gsw.fire('bed_raise', lambda: (f"raise {self.lie_top * max(0.0, min(1.0, (self.start - float(scores[-1])) / max(0.2, self.start - 0.3))):.2f} m "
                                          f"toward the mattress at {self.seat_name}"), episode=self.key):
                # lying on a bed: the model lies on its floor; the whole pose is raised to the mattress as her hips come down, so
                # she lowers herself onto the bed instead of through it. GroundSnap carries the raise and eases it off afterwards.
                global HOLD_LIFT
                prog = max(0.0, min(1.0, (self.start - float(scores[-1])) / max(0.2, self.start - 0.3)))
                HOLD_LIFT = max(HOLD_LIFT, self.lie_top * prog)
            if self.seat_y is not None and self.start - self.seat_y >= 0.12:
                # a known seat: the first frame whose hips are down at the seat is the pose, whatever the model meant to do next
                down = np.nonzero(scores <= self.seat_y + 0.02)[0]
                if len(down) == 0:
                    if self.hold_s >= self.giveup_s:
                        key = self.key
                        self.reset()
                        self.gave_up = key if hold else None
                        return merged, f"  (freeze-hold: she never came down to the {self.seat_name} ({(self.seat_y if self.seat_y is not None else float('nan')):.2f} m); leaving that pose to the model)"
                    return merged, None
                kk = int(down[0])
                # 28 Nov, D-00f: rewiring only (watch: plan 03-13): _sane_why says why the frame is refused
                if not self._sane(merged, kk) and gsw.fire('hold_sanity', lambda: self._sane_why(merged, kk), episode=self.key):
                    self.reset()
                    return merged, None
                # 28 Nov, D-00f: rewiring only (watch: plan 03-13; 27 Nov: this hold froze her mid-descent at 16:33, 16:34, 16:36 and 22:25).
                # The reason's "chunk motion" is the mean joint speed over the chunk's last frames, the helper the time-out below uses.
                if gsw.fire('seat_hold', lambda: (f"hips {float(scores[kk]):.2f} m at frame {kk}, at the {self.seat_name} (hint {self.seat_y:.2f} m), "
                                                  f"chunk motion {(self._tail_speed(merged) or 0.0):.2f} m/s"), episode=self.key):
                    frame = self._frame(merged, kk, tkeys)
                    out = dict(merged)
                    for key in tkeys:
                        arr = np.array(np.asarray(merged[key]), copy=True)
                        arr[:, kk + 1:] = frame[key]
                        out[key] = arr
                    pinned = self._pin(streamer, T, kk)
                    self._freeze(frame, T, tkeys, streamer, pinned)
                    return out, (f"  hold: '{self.key}' - her hips are down at the {self.seat_name} ({float(scores[kk]):.2f} m); "
                                 f"holding that pose until the prompt changes")
            best_score, best_frame, best_k, best_n = self.best
            # the pose has to be a real one: the hips (or head) well below where they started. On 7 Nov "sits down >> sits in a
            # chair" was held at hip height 0.84 (standing is 0.93): a dip and a wobble read as "reached it". Until she is really
            # down nothing is held; if she never gets there the model keeps the pose (the old anchor behaviour).
            if self.start - best_score < self.MIN_DROP.get(self.cls, 0.25):
                # 21 Nov: a lie-down that has not even begun after 8 s is not going to (the 15:45 log: 0 cm in 20 s): give up early,
                # which for a lying pose means one clean retry (see _give_up)
                early = (self.cls == "low" and self.LIE_RE.search(self.key or "") and self.hold_s >= 8.0
                         and self.start - best_score < 0.05 and self.key not in self.retried)
                if self.hold_s >= self.giveup_s or early:
                    msg = (f"  (freeze-hold: she never got down into '{self.key}' ({((self.start - best_score) * 100 if (self.start is not None and best_score is not None) else float('nan')):.0f} cm below where she "
                           f"started); leaving that pose to the model)")
                    key = self.key
                    self._give_up(key, self.start - best_score, hold)
                    return merged, msg
                return merged, None
            after = scores[best_k:] if best_n == self.n else scores
            turned = float(after.max()) > best_score + self.rise
            if self.cls == "low" and self.LIE_RE.search(self.key or "") and best_score > self.LIE_MAX_HIP:
                # lying: not down yet (a kneel or a crouch on the way). Keep waiting; give up only at giveup_s
                if self.hold_s >= self.giveup_s:
                    key = self.key
                    self._give_up(key, self.start - best_score, hold)
                    return merged, f"  (freeze-hold: she never got down to lie ({(best_score if best_score is not None else float('nan')):.2f} m hips); leaving that pose to the model)"
                return merged, None
            # the time-out may only take a frame she has come to rest in: on 7 Nov it fired the moment her hips reached the seat,
            # mid-sit, leaning forward, and held that (the hunched-over chair). Still moving = keep waiting (up to giveup_s)
            tail_speed = self._tail_speed(merged)
            timed_out = self.hold_s >= self.search_s and (tail_speed is None or tail_speed < self.STILL_MPS)
            if self.hold_s >= self.search_s and not timed_out and self.hold_s >= self.giveup_s:
                key = self.key
                self.reset()
                self.gave_up = key if hold else None
                return merged, f"  (freeze-hold: '{key}' never came to rest ({(tail_speed if tail_speed is not None else 0.0):.2f} m/s); leaving that pose to the model)"
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13): asked once she would be held, so a hold that is off leaves the chunk as it is and waits on
            if not (turned or timed_out) or not gsw.fire('freeze_hold', lambda: (("she has reached it" if turned else f"no turning point in {self.search_s:g} s")
                                            + f", {'head' if self.cls == 'bend' and 'head' in self.idx else 'hips'} {best_score:.2f} m"), episode=self.key):
                return merged, None
            if best_n != self.n:
                # the lowest point was in an earlier chunk (already played). Continuity first: hold this chunk's first frame if it is
                # still (nearly) that pose, else this chunk's own lowest frame
                best_k = 0 if float(scores[0]) <= best_score + self.rise else k
                best_frame = self._frame(merged, best_k, tkeys)
            if not self._sane(merged, best_k) and gsw.fire('hold_sanity', lambda: self._sane_why(merged, best_k), episode=self.key):
                self.reset()      # not a pose to hold (upside down / through the floor): leave it to the old guards
                return merged, None
            # everything after the chosen frame in this chunk becomes the held frame
            out = dict(merged)
            for key in tkeys:
                arr = np.array(np.asarray(merged[key]), copy=True)
                arr[:, best_k + 1:] = best_frame[key]
                out[key] = arr
            pinned = self._pin(streamer, T, best_k)
            self._freeze(best_frame, T, tkeys, streamer, pinned)
            why = "she has reached it" if turned else f"no turning point in {self.search_s:g}s; holding the lowest point so far"
            return out, f"  hold: '{self.key}' - {why}; holding that pose until the prompt changes"
        except Exception as e:
            self.reset()
            return merged, f"  (freeze-hold off for this pose: {e})"

    def _pin(self, streamer, T, k):
        """The model history that ends on frame k of the chunk just generated (so the next prompt continues from the held pose)."""
        try:
            tail = getattr(streamer, "last_tail", None)
            if tail is None:
                return None
            cut = int(tail.shape[1]) - (T - 1 - k)
            if cut < streamer.patch:
                return None
            keep = (min(cut, streamer.history_frames) // streamer.patch) * streamer.patch
            return tail[:, cut - keep:cut].clone()
        except Exception:
            return None

    def _freeze(self, frame, T, tkeys, streamer, pinned):
        self.frozen, self.T, self.tkeys = frame, T, tkeys
        self.held_s = 0.0
        # lying on a known bed: scoot the held pose back onto the mattress (see HOLD_SLIDE)
        # 28 Nov, D-00f: rewiring only (watch: plan 03-13)
        if (self.lie_top is not None and self.lie_top > 0.05 and self.cls == "low" and self.LIE_RE.search(self.key or "") and gsw.fire('bed_raise', lambda: f"slide {self.lie_scoot:.2f} m {'back' if self.lie_dir == 'back' else 'forward'} onto {self.seat_name}", episode=self.key)):
            try:
                global HOLD_SLIDE
                h = float(streamer.root_pose()[2])
                sgn = -1.0 if self.lie_dir == "back" else 1.0     # prone: she lay forward, the bed is ahead; supine: behind her
                HOLD_SLIDE = (sgn * math.sin(h) * self.lie_scoot, sgn * math.cos(h) * self.lie_scoot)
                self.log(f"  hold: lying on {self.seat_name}: sliding her {self.lie_scoot:.2f} m {'back' if sgn < 0 else 'forward'} onto it")
            except Exception:
                HOLD_SLIDE = (0.0, 0.0)
        if pinned is not None:
            streamer.motion = pinned
        try:
            streamer.drop_anchor()
        except Exception:
            pass

    # ------------------------------------------------------------------ what plays while held
    def chunk(self, T=None):
        """A chunk of the held frame (with a slow breath on the hips so she is not a statue)."""
        import numpy as np
        T = int(T or self.T)
        out = {}
        for key, v in self.frozen.items():
            out[key] = np.repeat(np.asarray(v), T, axis=1)
        if self.breath > 0 and "root_positions" in out:
            t = (np.arange(T) + self.phase) / self.fps
            bob = self.breath * np.sin(2.0 * math.pi * 0.22 * t)
            out["root_positions"] = np.array(out["root_positions"], copy=True)
            out["root_positions"][0, :, 1] += bob
            if "posed_joints" in out:
                out["posed_joints"] = np.array(out["posed_joints"], copy=True)
                out["posed_joints"][0, :, :, 1] += bob[:, None]
            self.phase += T
        self.held_s += T / self.fps
        return out, set(self.tkeys)


STATUS_FILE = "ardy_status.json"    # written beside the prompt file; read by motion_prompter.py (idle life waits while busy)

# ---------------------------------------------------------------------------  move result record (v62 phase 2, plan 02-06, MOV-06)
# Design: the project working notes (02-06-PLAN.md). After every move the world link judged, the stream says in its log and in one small
# file whether she ended where she meant to, and with how many retries. It only reports: no correction, wait, prompt or driver call here.
BODY_FILE = "vamrt_body.json"   # one writer (the stream), in the world file's folder beside vamrt_world.json, so a VaM plugin can read it
                                # in Phase 3 (decision D5, 25 Nov: "player status" is this file; ardy_player.json is the BVH Player's own)
MISS_DONE_M = 0.30              # metres: the distance above which _after_move's correction step starts (21 Nov: 0.3 < miss <= 1.2), so a
                                # miss at or under it is "done". The seven move endings in the 22-24 Nov logs were all within 0.16 m: a start value
FACE_STEP_LABEL = "face"        # the social-facing step (_social_facing -> go_to_vam(..., "face")): one pace toward you so she faces you. 27 Nov, sitting 1
                                # (stream log 16:41:13-16:41:20, m9 1.11 m and m10 0.86 m "wrong_place", SHADOW L2): a step about FACING is not
                                # judged for place: its miss is printed as information, with no place verdict and no rung
FACE_STEP_NOTE = "a step to face you: place not judged"
SESSION = secrets.token_hex(4)  # new at each start of the stream; with seq it orders writes (a reader never orders by time: two writes can
                                # fall in the same second)
_STATUS_LOCK = threading.Lock() # the world link's thread and (from plan 02-07 on) the stream's worker both write: one lock covers taking
                                # the seq, the temp file, the replace and storing the seq, or two writers share one temp name and repeat a seq
_STATUS_SEQ = {}                # path -> the last seq written to it by this process
_STATUS_WARNED = set()          # (path, error text) already reported: one WARNING per distinct error, not one per retry; a success clears the
                                # path's entries, so a failure on a later day warns again (WR-01, code review of 27 Nov; found by reading, not in a log)
_STATUS_PENDING = {}            # path -> the record of the latest write that failed and has not landed since (WR-01): retry_status writes it again


def _write_locked(path, record, log):
    """The write itself; the caller holds _STATUS_LOCK."""
    seq = _STATUS_SEQ.get(path, 0) + 1              # a failed write does not use its number up
    out = {"v": 1, "writer": "stream", "session": SESSION, "seq": seq, "time": round(time.time(), 1)}
    out.update(record)
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(out) + "\n")
        os.replace(tmp, path)
    except OSError as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        _STATUS_PENDING[path] = dict(record)        # WR-01: the newest failed record waits for retry_status; an older one is not worth writing
        err = f"{type(e).__name__}: {e}"
        if (path, err) not in _STATUS_WARNED:
            _STATUS_WARNED.add((path, err))
            log(f"  WARNING: status file {os.path.basename(path)}: could not write ({err}); the stream carries on and tries again")
        return False
    _STATUS_SEQ[path] = seq
    _STATUS_PENDING.pop(path, None)                 # WR-01: anything that lands is newer than the failed record, so that record is dropped
    for w in [w for w in _STATUS_WARNED if w[0] == path]:
        _STATUS_WARNED.discard(w)
    return seq


def write_status(path, record, log=print):
    """Write `record` plus v, writer, session, seq and time to `path` (JSON, temp file then os.replace, so a reader never sees half a file).
    Returns the seq written, or False when the write failed: VaM holding the file (PermissionError) or a missing folder must never take the
    stream down, so only OSError is caught, one WARNING line is printed per distinct error, and the previous file stays whole. A failed
    record is kept and retry_status writes it again (WR-01)."""
    path = str(path)
    with _STATUS_LOCK:
        return _write_locked(path, record, log)


def retry_status(path, log=print):
    """One more try at the latest record that failed to land (WR-01, code review of 27 Nov: found by reading the code, not in a log; before
    this a "move finished" write lost to VaM holding the file left busy true until the next move). One attempt, no waiting: the world link
    calls it on every tick, so the stream thread is never held. Returns None when nothing was pending, else what write_status returns."""
    path = str(path)
    with _STATUS_LOCK:
        record = _STATUS_PENDING.get(path)
        if record is None:
            return None
        seq = _write_locked(path, record, log)
    if seq:
        log(f"  status file {os.path.basename(path)}: written after an earlier failure")
    return seq


def _xz2(pair):
    return [round(float(pair[0]), 2), round(float(pair[1]), 2)]


def record_goal(goal):
    """The goal the record (the MOVE lines and vamrt_body.json) judges a move against. 27 Nov (sitting 1, move m15, stream log 1239-1295): a
    move with a follow-up (a seat, a bed: a fixed point) keeps the goal of its FIRST leg across correction steps and further legs
    (`goal0_vam`, set by go_to_vam); every leg's own goal_vam still drives _after_move. Any other move is judged against its current goal."""
    return goal.get("goal0_vam") or goal["goal_vam"]


def move_moving(goal, retries=None, verdict=None):
    """The move object while a move runs: no end point and no miss yet. `verdict` is the motion supervisor's latest word for the move
    (plan 02-07; None = none yet, or the supervisor is off)."""
    return {"id": goal.get("id"), "label": goal["label"], "goal_vam": _xz2(record_goal(goal)), "end_vam": None, "miss_m": None,
            "retries": goal.get("retries", 0) if retries is None else retries, "state": "moving", "reason": "",
            "verdict": verdict if verdict is not None else goal.get("verdict")}


def move_result(goal, me, retries):
    """The move object of vamrt_body.json for a move that is over. `goal` is the active-goal dict (label, goal_vam, id), `me` the "self"
    dict of the world data (or None). unknown (never done or missed) when Senses gave no position for her at the end. The miss is rounded to
    hundredths first and that rounded number decides, the number the log line prints: 0.30 m is done, 0.31 m is missed (probe E15)."""
    res = move_moving(goal, retries)
    try:
        ex, ez = float(me["x"]), float(me["z"])
        if not (math.isfinite(ex) and math.isfinite(ez)):
            raise ValueError("not a position")
    except (TypeError, ValueError, KeyError):
        res["state"], res["reason"] = "unknown", "no position from Senses"       # probe E16: never done or missed without a position
        return res
    gx, gz = record_goal(goal)
    miss = round(math.hypot(ex - float(gx), ez - float(gz)), 2)
    res["end_vam"], res["miss_m"] = _xz2((ex, ez)), miss
    if goal.get("label") == FACE_STEP_LABEL:
        res["state"], res["reason"] = "done", FACE_STEP_NOTE        # 27 Nov: the miss stays visible (miss_m, and the line), the place is not judged
    elif miss <= MISS_DONE_M:
        res["state"] = "done"
    else:
        res["state"], res["reason"] = "missed", f"{miss:.2f} m from the goal"
    return res


def result_line(res):
    """The stream log line for a finished move: MOVE result: <label> (move m<N>): <state>, <miss> m from the goal, <retries>."""
    n = res["retries"]
    retries = "1 retry" if n == 1 else f"{n} retries"
    head = f"  MOVE result: {res['label']} (move {res['id']}): "
    if res["state"] == "unknown":
        return head + f"unknown ({res['reason']}), {retries}"
    if res["miss_m"] is None:      # plan 02-07: a move the ladder gave up on with no position from Senses
        return head + f"{res['state']} ({res['reason']}), {retries}"
    note = f" ({res['reason']})" if res["state"] == "done" and res["reason"] else ""     # 27 Nov: only a face step is "done" with a reason
    return head + f"{res['state']}, {res['miss_m']:.2f} m from the goal{note}, {retries}"


class WorldLink:
    """The bridge to VaM-RT Senses' world file, run as a daemon thread.
      * learns the ARDY <-> VaM frame (world_frame.FrameFit) from her resting positions, so a goal measured in VaM can be walked to
        in ARDY coordinates without assuming how the BVH export rotates or mirrors the floor plane
      * the first time a goal is asked for, it calibrates with short planned steps (1.2 m ahead, 0.8 m ahead-right; a third ahead-left if needed): three
        resting points, not on a line, fix rotation, mirror and offset. No goal is ever walked to on a guess.
      * carries out approach requests from the prompter ("/approach x z stop" in the prompt file -> state.approach_req)
      * carries out Senses' follow decision (follow.goal in VaM world), once calibrated"""

    # all three are planned steps (0.8 m ahead, 0.4 m ahead-right, and ahead-left only if the first two leave the mirror undecided).
    # A text walk ("walks forward" for 1.6 s, then "stands upright") took 3-6 m to come to a stop in the 31 Oct tests and carried
    # her away from the person who had just said "come here"; a planned step stops where it is told.
    CAL_WALK = "A person walks forward. @1.6 >> A person stands upright."
    CAL_STEPS = [("go", 1.2, 0.0), ("go", 0.8, 0.8), ("go", 0.8, -0.8)]   # a wide enough triangle: 0.4 m steps were inside the lag error
    STAGE_TIMEOUT = 25.0

    # ---- social facing: a person talking to someone faces them most of the time. When she has stood with you well off her front
    # for a while (nothing else going on), she turns to you: a 180 turn when you are behind her, a short step toward you when you
    # are off to the side (she faces the way she walks). Not while she is withdrawn or furious (ardy_mood.json from the prompter),
    # not for a while after she deliberately walked away, never in the middle of a move, a request or a calibration.
    FACE_OFF_DEG = 75.0        # you this far off her front counts as "she is not facing you"
    FACE_TURN_DEG = 125.0      # from here on a 180 turn is the move; between, a short step toward you
    FACE_AFTER_S = 6.0         # ... for this long before she does something about it (twice that while guarded)
    FACE_COOLDOWN_S = 25.0     # at most one turn/step this often: glances away and looking at things stay possible
    FACE_RETRY_S = 10.0        # ... except after a turn that fell short: one earlier retry
    FACE_SETTLE_S = 3.0        # she must have been plainly standing (no idle motion playing) this long first: the 2 Nov log showed
                               # turns issued right after a nod or a look-around turning her 6-32 deg instead of 180
    FACE_MIN_DIST, FACE_MAX_DIST = 0.8, 6.0
    FACE_STEP = 0.5            # the side step: about one pace toward you
    AWAY_HOLD_S = 90.0         # after "walk away" / storming off she does not turn back to you for this long
    # @4: with the default 2 s the turn was cut short (the 2 Nov log: six turns, you still 120-170 deg off after each)
    TURN_LINE = "A person turns around 180 degrees. @4 >> A person stands upright."
    TURN_BUSY_S = 8.0          # idle life holds off while the turn plays

    def _turn_line(self):
        """A verified in-place pivot (turn.pivot) when ardy_lab has one, else the walking 180."""
        try:
            import world_moves
            return world_moves.turn_line()
        except Exception:
            return self.TURN_LINE

    def _turn_busy_s(self, line):
        """How long a turn line plays: its '@N' plus a second to come to rest (21 Nov: the fixed 8 s wait after a 4 s turn was half of
        the 'why does a sit take 15 s' - request -> turn -> 8 s -> walk -> turn -> 8 s -> sit)."""
        try:
            m = _re.search(r"@(\d+(?:\.\d+)?)", line or "")
            n = float(m.group(1)) if m else 2.0
        except Exception:
            n = 2.0
        return max(3.0, min(self.TURN_BUSY_S, n + 1.0))

    def __init__(self, streamer, state, path, right_sign=1.0, poll=0.3, log=print):
        self.streamer, self.state, self.path, self.right_sign, self.poll, self.log = streamer, state, path, right_sign, poll, log
        global SEAT_HINT_PATH
        try:
            SEAT_HINT_PATH = os.path.join(os.path.dirname(os.path.abspath(path)), SEAT_HINT_FILE)
        except Exception:
            SEAT_HINT_PATH = None
        self.frame_file = os.path.join(os.path.dirname(os.path.abspath(path)), "vamrt_frame.json")
        self.body_file = os.path.join(os.path.dirname(os.path.abspath(path)), BODY_FILE)    # the move result record (plan 02-06)
        self._move_n = 0           # moves numbered m1, m2 ... in this session; a correction step or a further leg keeps the number
        self._cont = None          # the move _judge is continuing (id, retries, label): go_to_vam gives its id to the next leg it starts
        self._last_pose = None     # the pose word of the latest world data, for the status file
        self._world_now = None     # (her "self" record, monotonic time, pose word) of the latest world data: the pre-move position check reads it
        self.watch = getattr(state, "watch", None)    # the motion supervisor's Watch (plan 02-07), or None when supervisor.py is not installed
        if self.watch is not None:
            self.watch.attach(self)
        try:
            import world_frame
            self.wf = world_frame
            self.fit = world_frame.FrameFit()
            try:
                import json
                with open(self.frame_file, "r", encoding="utf-8-sig") as f:
                    saved = json.load(f)
                self.fit = world_frame.FrameFit.from_dict(saved)
                if self.fit.known_s is not None:
                    self.log(f"  frame link: handedness remembered from an earlier session ({'mirrored' if self.fit.known_s < 0 else 'not mirrored'}); "
                             f"one short step calibrates instead of three")
            except (OSError, ValueError):
                pass
        except ImportError:
            self.fit, self.wf = None, None
        self.track = []            # (time, x, z) of her hips in VaM, to know when she is still
        self.last_sig = None
        self.last_move_done = 0.0
        self.last_pair_at = 0.0
        self.pair_count = 0
        self.announced = False
        self.moving = False
        self.follow_start_dist = 0.0
        self.follow_paused_until = 0.0
        self.calib = None          # {"stage": n, "since": t, "pairs": count_at_stage_start, "pending": approach_req}
        self._last_ardy = None
        self.started = time.monotonic()   # no resting pairs in the first seconds: the player may still be moving her to the new stream's origin
        self.active_goal = None
        self.face_since = None     # when you were first seen off her front (None = you are in front, or nothing to do)
        self.face_last = -1e9
        self.away_until = 0.0
        self.turn_until = 0.0
        self.turn_from = None      # (ARDY heading, VaM facing, user angle) when a turn started: the result is logged when it is over
        self.turn_pending = None   # (vx, vz, stop, label, legs, user[, via]): a walk that starts once the turn-around has played (v38)
        self.calib_via = None      # staging points of an approach that waits for the calibration (v39)
        self.turn_short = False    # the last turn left you still off her front: the next try is a planned step (if calibrated)
        self._last_plan_text = ""
        self.plain_since = None
        self._mood_sig = None
        self._mood = {}
        self.facing_on = bool(getattr(self.state, "facing", True))
        try:
            self.state.world_link = True     # tells the stream's move-done hook that the after-move line is written from here
        except Exception:
            pass

    # ------------------------------------------------------------------ helpers
    def _vam_still(self, now):
        self.track = [t for t in self.track if now - t[0] <= 3.0]
        if len(self.track) < 2:
            return False
        a, b = self.track[0], self.track[-1]
        return math.hypot(b[1] - a[1], b[2] - a[2]) < 0.06 and (b[0] - a[0]) >= 1.5

    def _mover(self):
        return getattr(self.state, "mover", None)

    def _plain_standing(self):
        with self.state.lock:
            plan = [list(p) for p in self.state.plan]
        return len(plan) == 1 and plan[0][0] == STAND

    TURN_FIRST_DEG = 110.0     # a goal this far round from where she faces: turn around first, then walk (v38)
    TURN_FIRST_MIN_M = 0.8     # ... unless it is only a step away
    # 27 Nov (sitting 1, stream log 16:33:54, move m5): the owner moved her by hand while she sat; m5 started 1.3 s after the stand-up on the
    # old frame and missed by 3.63 m (the link put her 3.6 m from where Senses saw her). More than this between where Senses sees her
    # and where the link puts her is a stale link, not noise: 0.5 m is the distance FrameFit already calls "clearly elsewhere" for a
    # hand move (world_frame.add_pair) and well above the 0.1-0.3 m of lag and sway between a resting ARDY root and the hips on screen.
    LINK_STALE_M = 0.5

    def _link_check_before_move(self, mover):
        """27 Nov (sitting 1, m5): before a NEW move is planned, compare where Senses sees her with where the frame link puts her ARDY pose.
        No resting pair is taken while she sits (hips under 0.6 m), so a hand move made then left the link stale until a miss. If they
        are more than LINK_STALE_M apart, re-learn the offset (and, from her facing, the rotation) from this one pair first, so the walk
        is planned in a frame that matches the screen. It never refuses, delays or drops the move: any doubt (no recent world data, no
        facing, not upright, not still, lying on screen) leaves everything exactly as it was."""
        fit, w = self.fit, self._world_now
        if w is None or not hasattr(fit, "add_pair") or not hasattr(fit, "ardy_to_vam"):
            return
        me, at, vam_pose = w
        now = time.monotonic()
        if now - at > 2.0 or vam_pose == "lying down":
            return
        try:
            vx, vz, fdeg = float(me["x"]), float(me["z"]), float(me["facing_deg"])
        except (KeyError, TypeError, ValueError):
            return
        pose = self.streamer.root_pose()
        ry = getattr(self.state, "root_y", None)
        # the guards of a resting pair (see _tick), minus the ones that only space pairs out: she is upright, ARDY still, VaM still, no
        # move in flight or just over, no slide - otherwise the two sides are not looking at the same moment (VaM plays 2-4 s behind)
        if not (ry is None or ry > 0.6) or math.hypot(pose[3], pose[4]) >= 0.1 or mover.active:
            return
        if now - getattr(self, "last_fast", 0.0) <= 5.0 or now - self.last_move_done <= 3.0 or not self._vam_still(now):
            return
        if math.hypot(SLIDE_NOW[0], SLIDE_NOW[1]) >= 0.02 or abs(HOLD_SLIDE[0]) + abs(HOLD_SLIDE[1]) >= 1e-6:
            return
        px, pz = fit.ardy_to_vam(pose[0], pose[1])
        d = math.hypot(vx - px, vz - pz)
        if d <= self.LINK_STALE_M:
            return
        if not fit.reanchor():
            return          # not learned: the calibration path of today handles it
        self.log(f"  frame link: she is {d:.1f} m from where the link puts her (moved by hand?): re-learning before this move")
        fit.add_pair((pose[0], pose[1]), pose[2], (vx, vz), math.radians(fdeg))
        self.last_pair_at = now
        self._say_facing_turn()
        if fit.calibrated:
            self._say_fit()

    def _say_facing_turn(self):
        """One line when her facing replaced the kept rotation (world_frame.FrameFit._facing_check). True if it was said."""
        t = self.fit.take_facing_turn() if hasattr(self.fit, "take_facing_turn") else None
        if t is None:
            return False
        self.log(f"  frame link: her facing says the frame turned ({t[0]:.0f} -> {t[1]:.0f} deg): using that until two points confirm it")
        return True

    def go_to_vam(self, vx, vz, stop, label, legs=1, user=None, turn_first=True, via=None):
        """Walk to a VaM world point, stopping `stop` metres short. Only with a calibrated frame. `legs` > 1 lets an approach that is
        farther than one move (--max-move) continue with another leg when this one ends, re-aimed at where the person is then.
        A goal well behind her is reached by turning around first (the 7 Nov chair: she walked 2 s the wrong way before the model
        turned her) - the walk is queued in turn_pending and starts when the turn has played."""
        mover = self._mover()
        if mover is None or self.fit is None or not self.fit.calibrated:
            return False
        if self._cont is None:      # a new move; a correction step or a further leg of a move keeps its frame (the 0.3-1.2 m step absorbs the rest)
            try:
                self._link_check_before_move(mover)
            except Exception as e:       # a check must never stop a move: carry on with the link as it is
                self.log(f"  frame link: position check skipped ({e})")
            if not self.fit.calibrated:
                return False
        goal = self.fit.vam_to_ardy(vx, vz)
        pose = self.streamer.root_pose()
        # v39: staging points (VaM coords) she passes on the way - round the furniture, or the front of a seat - in ONE move
        via_a = [self.fit.vam_to_ardy(px, pz) for px, pz in (via or [])]
        # 28 Nov, D-00f: rewiring only (watch: plan 03-13; 27 Nov: the staging point skipped at 0.23 m, she walked backwards)
        via_a = [v for v in via_a if math.hypot(v[0] - pose[0], v[1] - pose[1]) > 0.4 or not gsw.fire('staging_skip', lambda: f"staging point {math.hypot(v[0] - pose[0], v[1] - pose[1]):.2f} m from her", episode=label)]     # a staging point she is already at is skipped
        short = self.wf.goal_short_of((pose[0], pose[1]), goal, stop) if stop > 0 else goal
        if short is None:
            if via_a:
                short = goal          # she is near the goal but has to go round through the staging point first
            else:
                self.log(f"  {label}: she is already there")
                return False
        first = via_a[0] if via_a else short
        d = math.hypot(first[0] - pose[0], first[1] - pose[1])
        if turn_first and d >= self.TURN_FIRST_MIN_M:
            rel = (math.degrees(math.atan2(first[0] - pose[0], first[1] - pose[1]) - pose[2]) + 180.0) % 360.0 - 180.0
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13)
            if abs(rel) >= self.TURN_FIRST_DEG and gsw.fire('turn_first', lambda: f"goal {abs(rel):.0f} deg round from where she faces, {d:.1f} m", episode=label):
                # the turn is issued from the tick once she has come to rest: a turn written straight after a walk (7 Nov, right
                # after a calibration step) came out as an 8 m run with "stands upright" showing 0.8 m/s
                self.turn_pending = (vx, vz, stop, label, legs, user, via)
                self.turn_issued = False
                self.turn_wait_since = time.monotonic()
                self.log(f"  {label}: the goal is {abs(rel):.0f} deg round from where she faces: she turns around first, then walks")
                return True
        d = math.hypot(short[0] - pose[0], short[1] - pose[1])
        # 28 Nov, D-00f: rewiring only (watch: plan 03-13)
        if d > mover.max_move and not via_a and gsw.fire('leg_cut', lambda: f"goal {d:.1f} m away cut to {mover.max_move - 0.2:.1f} m", episode=label):   # too far for one move: go as far as allowed, the next decision continues
            k = (mover.max_move - 0.2) / d
            short = (pose[0] + (short[0] - pose[0]) * k, pose[1] + (short[1] - pose[1]) * k)
        ok, msg = mover.goto(pose, short, time.monotonic(), label, via=via_a)
        if ok and via_a:
            msg += f" through {len(via_a)} staging point(s)"
        self.log(f"  {label}: {msg}" if ok else f"  {label} refused: {msg}")
        if ok:
            # another leg later re-aims at the person only if the person WAS the target (not the bed she was sent to)
            to_user = bool(user) and math.hypot(vx - user[0], vz - user[1]) < 1.0
            # plan 02-06: the move's number for the MOVE lines and the status file. A correction step or a further leg started from
            # _judge (self._cont) continues the move it came from: same id, no second MOVE start line.
            cont, self._cont = self._cont, None
            if cont is None:
                if self.watch is not None:
                    self.watch.flush_kept("a new move started")      # plan 02-07: a result kept back for the pose check is printed first
                self._supersede_pending_judge()
                self._move_n += 1
                mid, retries = f"m{self._move_n}", 0
                then0 = getattr(self.state, "after_move", None)      # the request's follow-up (the sit or lie), which the move keeps
                goal0 = self.fit.ardy_to_vam(short[0], short[1]) if then0 else None      # a fixed point only when something follows (a seat, a bed)
            else:
                mid, retries = cont["id"], cont["retries"]
                # 27 Nov (sitting 1, move m15, stream log 1239-1295): a further leg or a correction step is the SAME move: its first goal and
                # its follow-up stay, although the follow-up wording may already have been written (state.after_move is None by then)
                then0, goal0 = cont.get("then0"), cont.get("goal0")
            self.active_goal = {"label": label, "target": (vx, vz), "stop": stop, "legs": legs - 1 if to_user else 0,
                                "goal_vam": self.fit.ardy_to_vam(short[0], short[1]), "id": mid, "retries": retries,
                                "goal0_vam": goal0, "then0": then0}
            if self.watch is not None:        # plan 02-07: the worker watches this move: its id, goal in ARDY metres and follow-up wording
                self.watch.move_started(self.active_goal, short, then0, new=cont is None)
            if cont is None:
                self.log(f"  MOVE start: {label} (move {mid})")
                write_status(self.body_file, {"busy": True, "pose": self._last_pose if isinstance(self._last_pose, str) else None,
                                              "move": move_moving(self.active_goal)}, self.log)
        return ok

    def _after_move(self, g, data, now):
        """A move ended and VaM has caught up (she is still on screen). Judge it by whether she reached the point she was sent to
        (her VaM position against the goal), never by the distance to the person, who may have walked off meanwhile.
        Returns True if another leg was started."""
        me = data.get("self") or {}
        if not g or "x" not in me:
            return False
        miss = math.hypot(float(me["x"]) - g["goal_vam"][0], float(me["z"]) - g["goal_vam"][1])
        self.log(f"  {g['label']}: on screen she is at VaM ({float(me['x']):.2f}, {float(me['z']):.2f}), {miss:.2f} m from where that move "
                 f"was meant to end ({g['goal_vam'][0]:.2f}, {g['goal_vam'][1]:.2f})")
        # 21 Nov: a placed goal (a seat, a bed - something follows the walk) is worth one correction step when the frame link put
        # her 0.3-1.2 m off; the follow-up (turn, sit, lie) waits for it. The 20 Nov bed: 0.9 m to the side, lay down on the floor.
        placed = bool(getattr(self.state, "after_move", None)) or (g.get("stop", 0.0) <= 0.01 and g["label"] != "approach")
        # 28 Nov, D-00f: rewiring only (watch: plan 03-13)
        if 0.3 < miss <= 1.2 and placed and g.get("fixes", 0) < 1 and gsw.fire('correction_step', lambda: f"{miss:.2f} m off a placed goal", episode=lambda: g.get("id")):
            tx, tz = g["goal_vam"]
            self.log(f"  {g['label']}: one correction step to the exact spot before what follows")
            if self.go_to_vam(tx, tz, 0.0, g["label"], legs=1, turn_first=False):
                if self.active_goal is not None:
                    self.active_goal["fixes"] = g.get("fixes", 0) + 1
                return True
        # 28 Nov, D-00f: rewiring only (watch: plan 03-13); covers the re-anchor, its "second miss in a row" reset and the full re-learn below it
        if miss > 1.2 and gsw.fire('reanchor', lambda: f"{miss:.1f} m off; she was moved on screen?", episode=lambda: g.get("id")):
            if self.fit is not None and self.fit.reanchor():
                # the rotation is trusted for one try: the next landing check catches it if she was turned as well as moved
                self.log(f"  {g['label']}: she ended {miss:.1f} m from where that move was meant to end - she was moved on screen; "
                         f"keeping the frame's rotation, the offset is re-learned from her next still moment (no calibration steps)")
                self.follow_paused_until = now + 8.0
                self.calib = None
                self.reanchor_tries = getattr(self, "reanchor_tries", 0) + 1
                if self.reanchor_tries > 1:
                    self.log(f"  {g['label']}: second miss in a row: the frame is re-learned from scratch")
                    self.fit.reset()
                    self.follow_paused_until = now + 30.0
                    self.reanchor_tries = 0
                return False
            self.log(f"  {g['label']}: she ended {miss:.1f} m from where that move was meant to end; the frame link is off and is "
                     f"being re-learned (following pauses for 30 s)")
            self.follow_paused_until = now + 30.0
            if self.fit is not None:
                self.fit.reset()
                self.calib = None
            return False
        self.reanchor_tries = 0
        if g["label"] == "approach" and g["legs"] > 0:
            user = data.get("user") or {}
            if "x" in user:
                ux, uz = float(user["x"]), float(user["z"])
                dist = math.hypot(ux - float(me["x"]), uz - float(me["z"]))
                if dist > g["stop"] + 1.0:
                    self.log(f"  approach: still {dist:.1f} m from you (you moved, or it was farther than one move): another leg")
                    return self.go_to_vam(ux, uz, g["stop"], "approach", legs=g["legs"], user=(ux, uz))
        return False

    def _judge(self, g, data, now):
        """The judge point (plan 02-06): _after_move decides what happens, unchanged and with its return value unchanged; when it says the
        move is over (False) the one MOVE result line is printed and vamrt_body.json is written. Reports only, never acts."""
        pose = data.get("pose") if isinstance(data.get("pose"), str) else None
        retries = g.get("retries", 0)
        last = move_result(g, data.get("self"), retries)      # what this judge point saw; also what an orphaned move is closed with
        w = self._sup()
        if w is not None:
            info = w.take_give_up(g.get("id"))
            if info is not None:
                # plan 02-07: the ladder ended this move (L4) while she was walking and has stopped her: she has stopped now. Reported without
                # _after_move, which would start a correction step or a further leg for a move that was given up.
                self._cont = None
                self._give_up_now(g.get("id"), last, pose, info["verdict"], info["detail"], standing=False)
                return False
        # the move _after_move may continue: go_to_vam gives the next leg this id (and a further leg behind a turn-around keeps it
        # in self._cont until the walk starts)
        self._cont = {"id": g.get("id"), "retries": retries, "last": last, "goal0": g.get("goal0_vam"), "then0": g.get("then0")}
        try:
            again = self._after_move(g, data, now)
        except Exception:
            # e.g. a world file with her x but no z: _after_move raises as before and the tick logs "world link: ignored"; the move is
            # still reported (unknown, by the move_result rule) unless a new leg already started under the same id
            self._cont = None
            if self.active_goal is None:
                self._report_result(last, pose)
            raise
        if not again:
            self._cont = None
            if w is None:
                self._report_result(last, pose)
            else:
                again = self._end_of_move(g, data, now, last, pose)       # plan 02-07: the supervisor's verdict on the end of the walk
        if again:
            ag = self.active_goal
            if ag is not None:
                if ag.get("fixes", 0) > g.get("fixes", 0):         # the leg just started is the one correction step: a retry
                    ag["retries"] = retries + 1
                    if w is not None:
                        w.note_l1(g.get("id"))                      # rung L1 of the ladder is this existing correction step
                still = move_moving(ag)
            else:
                still = move_moving(g, retries)                    # a further leg waits for a turn-around: still the same move
            write_status(self.body_file, {"busy": True, "pose": pose, "move": still}, self.log)
        return again

    def _sup(self):
        """The motion supervisor's Watch while it is switched on (shadow or on); None when it is off or not installed, and then every
        path below is exactly plan 02-06's."""
        w = self.watch
        return w if (w is not None and w.mode != "off") else None

    def _end_of_move(self, g, data, now, last, pose):
        """Plan 02-07, the end of a move with the supervisor on: the verdict on place and (for a move meant to end standing) pose. Shadow
        prints what the ladder would do and changes nothing. A move with a sit or lie follow-up keeps its MOVE result back until the pose
        check has answered. Returns True when a rung started another walk."""
        w = self.watch
        mid = g.get("id")
        res = last
        if g.get("label") == FACE_STEP_LABEL:
            # 27 Nov (sitting 1, 16:41:20 m9, 16:41:4x m10): no place verdict, no SHADOW line, no rung for a step that is about facing; the
            # move still ends with its one MOVE result (the miss shown, see move_result)
            res["verdict"] = "not_judged_for_place"
            self._report_result(res, pose)
            return False
        if not w.was_stopped(mid):                                   # a /stop typed by the owner is not a fault of the stream
            me = data.get("self") or {}
            verdict, detail = w.judge(g, (me.get("x"), me.get("z")), pose, last.get("miss_m"))
            if verdict != "unknown":
                res["verdict"] = verdict
            if verdict in w.FAULTS:
                if w.mode == "shadow":
                    w.shadow_would(mid, verdict, detail)
                elif w.mode == "on":
                    return self._climb("judge", g, res, verdict, detail, now)      # a rung may start another walk, keep the result, or end the move
        self._report_or_keep(g, res, pose)
        return False

    def _report_or_keep(self, g, res, pose):
        """The result at once, or (a sit or lie follow-up that has not been written yet) after the pose check."""
        w = self.watch
        if w.has_followup(g.get("id")) and getattr(self.state, "after_move", None):
            w.keep_result(res, self._report_result)
        else:
            self._report_result(res, pose)

    def write_moving(self, verdict=None):
        """The worker thread records the supervisor's latest verdict in the running move's record (the same locked writer as the judge point)."""
        g = self.active_goal
        if g is None:
            return
        pose = self._last_pose if isinstance(self._last_pose, str) else None
        write_status(self.body_file, {"busy": True, "pose": pose, "move": move_moving(g, verdict=verdict)}, self.log)

    def _report_result(self, res, pose):
        """The one MOVE result line of a move and the final write of its status file (busy false)."""
        if self.watch is not None:
            self.watch.stamp(res)                    # plan 02-07: the retries count is the ladder's (one counting rule)
        self.log(result_line(res))
        write_status(self.body_file, {"busy": False, "pose": pose if isinstance(pose, str) else None, "move": res}, self.log)

    # ------------------------------------------------------------------ the recovery ladder (plan 02-07; only with the supervisor "on")
    # Every rung acts on the move in progress only: same move id, same goal, a wording that is the move's own follow-up or the stand wording.
    # The worker thread decides nothing that moves her: it queues a fault in the Watch, and this thread (which owns the frame link, the
    # move numbering and the prompt writes) carries the rung out on its next tick.
    def _supervise(self, now):
        """Start of every tick: carry out the faults the worker thread queued."""
        w = self.watch
        if w is None:
            return
        reqs = w.take_requests()
        if w.mode != "on":
            return
        for req in reqs:
            mid, kind = req["id"], req["kind"]
            if kind == "fault":
                g, mover = self.active_goal, self._mover()
                if g is None or g.get("id") != mid or mover is None or not mover.active:
                    # the move is over (or another one runs): a rung never acts on a move that was not requested or has ended
                    self.log(f"  RECOVERY: nothing to do for move {mid} ({req['verdict']}): it is not running any more")
                    continue
                self._climb("walk", g, None, req["verdict"], req["detail"], now)
            elif kind == "pose_fault":
                k = w.kept
                if k is None or k["res"].get("id") != mid:
                    continue
                self._climb("pose", None, k["res"], req["verdict"], req["detail"], now)

    def _climb(self, where, g, res, verdict, detail, now):
        """One fault, one or more rungs: ask the ladder for the next rung, carry it out, and if it could not act take the next one (every
        rung has a cap, so this ends, and the last rung is L4). where: "walk" (she is walking: g is the running move), "judge" (the walk
        has ended: g is the ended move, res its result) or "pose" (the pose check failed: res is the kept result). Returns True when a re-plan
        started another walk."""
        w = self.watch
        mid = (g if g is not None else res).get("id")
        if where == "walk":
            w.note_walk_fault(mid, verdict)
        while True:
            rung = w.next_rung(mid, verdict)
            w.say_rung(rung, verdict, detail)
            w.ladder_use(mid, rung)
            if rung == "L4":
                if where == "walk":
                    mover = self._mover()
                    if mover is not None:
                        mover.stop(self.streamer.root_pose(), now)        # a clean stop; the judge point after it ends the move as given up
                    w.ask_give_up(mid, w.failed_name(mid, verdict), detail)
                    w.end_hold()
                else:
                    self._give_up_now(mid, res, self._last_pose, w.failed_name(mid, verdict), detail, standing=(verdict == "wrong_pose"))
                return False
            if rung == "L2":
                ok, why = self._rung_replan(g, now)
            elif rung == "L3":
                ok, why = self._rung_stop(g, now) if where == "walk" else self._rung_stand(now)
            else:                                                          # "pose retry"
                ok, why = self._rung_pose_retry(mid)
            if ok:
                w.ladder_act(mid, rung)
                if where != "walk" and rung in ("L3", "pose retry"):
                    if w.kept is None:
                        w.keep_result(res, self._report_result)            # the result waits for the pose check after this rung
                    w.pose_rung_done(w.then_for(mid) if rung == "pose retry" else None)
                return rung == "L2" and where == "judge"
            self.log(f"  RECOVERY {rung}: not possible ({why}); the next rung")

    def _rung_replan(self, g, now):
        """L2: a new move for the SAME goal (as the existing correction step does it), from where she is, carrying the move's id; the
        driver gets a fresh deadline even while it runs or brakes. Returns (acted, why not)."""
        if g is None:
            return False, "no move to re-plan"
        if self.fit is None or not self.fit.calibrated:
            return False, "the frame link is not learned yet"
        retries, fixes = g.get("retries", 0), g.get("fixes", 0)
        tx, tz = g["goal_vam"]
        self._cont = {"id": g.get("id"), "retries": retries + 1, "last": move_moving(g, retries), "goal0": g.get("goal0_vam"), "then0": g.get("then0")}
        if not self.go_to_vam(tx, tz, 0.0, g["label"], legs=1, turn_first=False):
            self._cont = None
            return False, "the move driver would not start it (she is already there, or it is too far)"
        if self.active_goal is not None:
            self.active_goal["fixes"] = fixes                              # the one correction step stays used up
        return True, ""

    def _reanchor(self, now):
        """Have the frame link re-learn its offset (the existing re-anchor path of _after_move): the rotation is kept."""
        if self.fit is not None and self.fit.reanchor():
            self.follow_paused_until = now + 8.0
            self.calib = None

    def _rung_stop(self, g, now):
        """L3 while she walks: the driver's own stop (it brakes and settles), then the frame is re-anchored. The move then ends at its
        judge point."""
        mover = self._mover()
        if mover is None or g is None:
            return False, "no move to stop"
        ok, msg = mover.stop(self.streamer.root_pose(), now)
        if not ok:
            return False, msg
        self._reanchor(now)
        g["retries"] = g.get("retries", 0) + 1                             # this rung acted: it is counted in the record too
        self.watch.end_hold()                                              # the stop ends a /test stall hold
        return True, ""

    def _rung_stand(self, now):
        """L3 after a wrong pose: the stand wording through the existing prompt-file path (the stream drops any held pose for it), and the
        frame is re-anchored."""
        if not self._write_prompt(STAND):
            return False, "could not write the prompt file"
        self._reanchor(now)
        return True, ""

    def _rung_pose_retry(self, mid):
        """The pose retry: the move's own follow-up wording, written once more."""
        line = self.watch.then_for(mid)
        if not line:
            return False, "the move has no follow-up wording"
        # 27 Nov (the owner's request): the stream drops a prompt line equal to the plan in effect ("already doing that": a wording with no timed
        # part is equal for ever, one with a timed part until it has played out), so the same wording written again did nothing. The ask below
        # travels beside the file write, names this exact line, and apply_line uses it up once: only this retry starts a plan again.
        self.state.reapply = (line.strip(), time.time())
        if not self._write_prompt(line):
            self.state.reapply = None
            return False, "could not write the prompt file"
        self.log(f"  after the walk (retry): {line}")
        return True, ""

    def _give_up_now(self, mid, base, pose, verdict, detail, standing):
        """L4: the move ends. Nothing follows it (its follow-up wording is dropped), and its one MOVE result says gave_up."""
        from supervisor import failed_line
        w = self.watch
        self.state.after_move = None
        w.drop_kept()
        retries = w.retries_for(mid)
        self.log(failed_line(base["label"], mid, verdict, retries, standing))
        res = dict(base)
        res["state"], res["reason"], res["verdict"] = "gave_up", f"{verdict}: {detail}", verdict
        self._report_result(res, pose)

    def _close_orphan(self):
        """A further leg that waited for a turn-around and then never started (the turn could not be written, the mover refused) leaves
        its move without a result: close it here, once, with what the last judge point saw. Called at the start of every tick."""
        c = self._cont
        if c is None or self.turn_pending is not None or self.active_goal is not None:
            return
        mover = self._mover()
        if mover is not None and mover.active:
            return
        self._cont = None
        self._report_result(c["last"], self._last_pose)

    def _supersede_pending_judge(self):
        """A new move starts while the last one has not been judged yet (two requests close together): the old judge would be overwritten
        when the new move ends, and the old move would keep its MOVE start with no MOVE result. Close it now as unknown instead."""
        old = getattr(self, "judge", None)
        if old is None or old[0] is None:
            return
        g = old[0]
        self.judge = None
        res = move_moving(g)
        res["state"], res["reason"] = "unknown", "a newer move started"
        self._report_result(res, self._last_pose)

    @staticmethod
    def _user_xy(data):
        u = (data or {}).get("user") or {}
        return (float(u["x"]), float(u["z"])) if "x" in u and "z" in u else None

    def _save_fit(self):
        if not (self.fit and self.fit.calibrated):
            return
        try:
            import json
            with open(self.frame_file, "w", encoding="utf-8") as f:
                json.dump(self.fit.to_dict(), f)
        except (OSError, ValueError, AttributeError):
            pass

    def _say_fit(self):
        """Log the learned frame once per change (the pair loop and the stage loop can both notice it)."""
        d = self.fit.describe()
        if d != getattr(self, "_last_fit_desc", None):
            self._last_fit_desc = d
            self.log("  " + d)
            self._save_fit()
            for line in self.fit.dump():
                self.log("    " + line)

    def _finish_after_move(self, move_id=None):
        """What the prompter asked to happen once the walk is over ("lie on the bed" = walk there, then lie down): the stream's move-done
        hook writes it when a move really ran; this covers the cases where no move ran at all. `move_id` is the id of the move this follow-up
        belongs to (given by the judge point, which only ends a move that started); None for a request that started no move (an approach
        the driver refused, a turn that could not be written ...): its follow-up is written the same, but /test pose does not fire on it."""
        line = getattr(self.state, "after_move", None)
        mover = self._mover()
        if line and not (mover is not None and mover.active):
            self.state.after_move = None
            w = self.watch
            out = w.followup_line(line, move_id) if w is not None else line     # plan 02-07: /test pose may swap in the stand wording, once (every mode), for a move that started
            if self._write_prompt(out):
                self.log(f"  after the walk: {out}")
                if w is not None:
                    w.followup_written(out)                             # the pose check counts from this write (27 Nov: from the sit part's, for a turn first)

    def _write_prompt(self, text):
        path = getattr(self.state, "prompt_file", None)
        if not path:
            return False
        try:
            tmp = str(path) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text + "\n")
            os.replace(tmp, path)
            return True
        except OSError:
            return False

    # ------------------------------------------------------------------ social facing
    def _mood_stance(self):
        """The stance the scenario last reported, via the prompter's ardy_mood.json beside the prompt file ('' if unknown)."""
        pf = getattr(self.state, "prompt_file", None)
        if not pf:
            return ""
        path = os.path.join(os.path.dirname(os.path.abspath(pf)), "ardy_mood.json")
        try:
            st = os.stat(path)
            sig = (st.st_mtime_ns, st.st_size)
            if sig != self._mood_sig:
                import json
                with open(path, "r", encoding="utf-8") as f:
                    self._mood = json.load(f) or {}
                self._mood_sig = sig
        except (OSError, ValueError):
            return ""
        return str(self._mood.get("stance", ""))

    def _note_plan(self, now):
        """Watch what she is doing for a deliberate walk-away (turn, then walk): she keeps her back to you for a while after that."""
        try:
            with self.state.lock:
                text = " ".join(str(p[0]) for p in self.state.plan)
        except Exception:
            return
        if text != self._last_plan_text:
            self._last_plan_text = text
            self.plain_since = now if text == STAND else None
            if "turns around" in text and "walks" in text:
                self.away_until = now + self.AWAY_HOLD_S
                self.face_since = None
        elif text == STAND and self.plain_since is None:
            self.plain_since = now

    def _turn_result(self, data, now, me):
        """How much a text turn really turned her, in both frames (the next log tells whether the wording is right)."""
        if self.turn_from is None or now < self.turn_until + 2.0:
            return
        h0, f0, a0 = self.turn_from
        self.turn_from = None
        pose = self.streamer.root_pose()
        dh = (math.degrees(pose[2] - h0) + 180.0) % 360.0 - 180.0
        user = data.get("user") or {}
        a1 = abs(math.degrees(math.atan2(float(user.get("right", 0.0)), float(user.get("fwd", 1.0))))) if "fwd" in user else None
        try:
            df = (float(me.get("facing_deg")) - f0 + 180.0) % 360.0 - 180.0 if f0 is not None and "facing_deg" in me else None
        except (TypeError, ValueError):
            df = None
        self.turn_short = a1 is not None and a1 >= self.FACE_OFF_DEG
        self.log(f"  facing: the turn moved her {abs(dh):.0f} deg in ARDY" + (f", {abs(df):.0f} deg on screen" if df is not None else "")
                 + (f"; you are now {a1:.0f} deg off her front" if a1 is not None else "")
                 + (" (short: the next try is a step toward you)" if self.turn_short else ""))

    def _social_facing(self, data, now, mover, me, ardy_still):
        """Once per tick, after the move/request/calibration logic has found nothing to do."""
        if not self.facing_on or now < self.away_until or now < self.turn_until:
            return
        self._turn_result(data, now, me)
        user = data.get("user") or {}
        if "fwd" not in user or "right" not in user or "x" not in user:
            return
        stance = self._mood_stance()
        if stance in ("withdrawn", "disengage"):
            self.face_since = None
            return
        fwd, right = float(user["fwd"]), float(user["right"])
        dist = float(user.get("dist", math.hypot(fwd, right)) or math.hypot(fwd, right))
        ang = abs(math.degrees(math.atan2(right, fwd)))
        if ang < self.FACE_OFF_DEG or dist < self.FACE_MIN_DIST or dist > self.FACE_MAX_DIST:
            self.face_since = None
            return
        if self.face_since is None:
            self.face_since = now
            return
        after = self.FACE_AFTER_S * (2.0 if stance == "guarded" else 1.0)
        cooldown = self.FACE_RETRY_S if self.turn_short else self.FACE_COOLDOWN_S
        if now - self.face_since < after or now - self.face_last < cooldown:
            return
        if self.plain_since is None or now - self.plain_since < self.FACE_SETTLE_S:
            return
        # only while she simply stands there, on both sides of the link, with nothing in flight
        if (mover is not None and mover.active) or self.calib is not None or getattr(self, "judge", None) is not None:
            return
        if getattr(self.state, "approach_req", None) or getattr(self.state, "after_move", None):
            return
        if not self._plain_standing() or not ardy_still or not self._vam_still(now) or now - self.last_move_done < 6.0:
            return
        if str(data.get("pose", "standing")) != "standing":
            return
        follow = data.get("follow") or {}
        if follow.get("enabled") and follow.get("cmd") == "goto":
            return
        calibrated = self.fit is not None and self.fit.calibrated
        self.face_last = now
        self.face_since = None
        # behind you: a text turn, unless the last turn fell short (then a planned step, which the model turns into a turn-and-step)
        if (ang >= self.FACE_TURN_DEG and not (calibrated and self.turn_short)) or not calibrated:
            if not calibrated and ang < 100.0:
                return      # a side step needs the frame link (otherwise it could go the mirrored way); a 180 would overshoot
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13); the cooldown bookkeeping above is not part of the decision and stays as it was
            if gsw.fire('social_facing', lambda: f"you are {ang:.0f} deg off her front, {dist:.1f} m away",
                        episode=lambda: int(round(ang / 10.0)) * 10) and self._write_prompt(self._turn_line()):
                self.turn_until = now + self._turn_busy_s(self._turn_line())
                self.last_move_done = now
                try:
                    f0 = float(me.get("facing_deg")) if "facing_deg" in me else None
                except (TypeError, ValueError):
                    f0 = None
                self.turn_from = (self.streamer.root_pose()[2], f0, ang)
                self.log(f"  facing: you have been {ang:.0f} deg off her front for a while: she turns around")
            return
        step = min(self.FACE_STEP, dist - 0.5)
        if step < 0.3:
            return
        if gsw.fire('social_facing', lambda: f"you are {ang:.0f} deg off her front, {dist:.1f} m away",
                    episode=lambda: int(round(ang / 10.0)) * 10) and self.go_to_vam(float(user["x"]), float(user["z"]), dist - step, "face", turn_first=False):
            self.turn_short = False
            self.log(f"  facing: you have been {ang:.0f} deg off her front for a while: a step toward you so she faces you")

    def _start_stage(self, n, now):
        mover = self._mover()
        pose = self.streamer.root_pose()
        step = self.CAL_STEPS[n]
        if step[0] == "text":
            ok = self._write_prompt(step[1])
            msg = "a short plain walk (by text)" if ok else "could not write the prompt file"
            self.text_stage_until = now + 5.0      # the walk takes ~1 s to start and ~2 s to play; pairs wait until after that
        elif step[0] == "walk":
            ok, msg = mover.walk(pose, step[1], now)
        else:
            ok, msg = mover.go_relative(pose, step[1], step[2], now)
        self.calib.update(stage=n, since=now, pairs=self.pair_count)
        self.log(f"  frame link: calibration step {n + 1}/{len(self.CAL_STEPS)}: {msg}" if ok else f"  frame link: calibration step refused: {msg}")
        return ok

    # ------------------------------------------------------------------ the loop
    def run(self):
        while not self.state.stop:
            time.sleep(self.poll)
            try:
                self._tick()
            except Exception as e:     # a bad file must never take the stream down
                self.log(f"  world link: ignored ({e})")

    def _status(self, now):
        """Tell the prompter what the stream is busy with (ardy_status.json beside the prompt file), so idle life does not
        write a stretch or a hair-flick into the middle of a calibration or a planned walk. Rewritten on change and every 5 s."""
        pf = getattr(self.state, "prompt_file", None)
        if not pf:
            return
        mover = self._mover()
        busy = "moving" if (mover is not None and mover.active) else ("calibrating" if self.calib is not None else ("turning" if now < self.turn_until else ""))
        if busy == getattr(self, "_status_last", None) and now - getattr(self, "_status_at", 0.0) < 5.0:
            return
        self._status_last, self._status_at = busy, now
        path = os.path.join(os.path.dirname(os.path.abspath(pf)), STATUS_FILE)
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write('{"busy": "%s", "time": %.1f}\n' % (busy, time.time()))
            os.replace(tmp, path)
        except OSError:
            pass

    def _tick(self):
        mover = self._mover()
        self._status(time.monotonic())
        retry_status(self.body_file, self.log)   # WR-01: a status write that VaM blocked is tried again here (one attempt, no waiting)
        self._close_orphan()               # plan 02-06: a queued further leg that never started still gets its one MOVE result
        self._supervise(time.monotonic())  # plan 02-07: the rungs the worker thread asked for (only with the supervisor on)
        try:
            st = os.stat(self.path)
        except OSError:
            return
        sig = (st.st_mtime_ns, st.st_size)
        fresh = sig != self.last_sig
        self.last_sig = sig
        data = read_world(self.path, max_age=10.0)
        if not data:
            return
        now = time.monotonic()
        me = data.get("self") or {}
        self._last_pose = data.get("pose")      # plan 02-06: the pose word Senses wrote, for the status file's "pose"
        self._world_now = (me, now, data.get("pose"))
        # after /reset she is back at ARDY's origin: what was learned about the frame no longer holds
        pose = self.streamer.root_pose()
        if self.fit is not None and self.fit.pairs and self._last_ardy is not None:
            if math.hypot(pose[0] - self._last_ardy[0], pose[1] - self._last_ardy[1]) > 2.5 and (mover is None or not mover.active):
                self.fit.reset()
                self.track = []
                self.calib = None
                self.log("  frame link: forgotten (her ARDY position jumped: /reset or a recovery)")
        self._last_ardy = (pose[0], pose[1])
        self._note_plan(now)
        if fresh and "x" in me and "z" in me:
            self.track.append((now, float(me["x"]), float(me["z"])))
        # a resting pair for the frame fit: both sides still, nothing in flight
        ardy_still = math.hypot(pose[3], pose[4]) < 0.1
        if math.hypot(pose[3], pose[4]) > 0.3:
            self.last_fast = now          # a text walk (not a move): VaM shows it 1-3 s later and the world file later still
        settled_fast = now - getattr(self, "last_fast", 0.0) > 5.0
        ry = getattr(self.state, "root_y", None)
        upright = ry is None or ry > 0.6      # no resting pair from a fallen or crouched pose: her VaM facing is meaningless then
        if (self.fit is not None and "facing_deg" in me and "x" in me and ardy_still and upright and settled_fast and self._vam_still(now)
                and (mover is None or not mover.active) and now - self.last_move_done > 3.0 and now - self.last_pair_at > 2.0
                and now > getattr(self, "text_stage_until", 0.0) and now - self.started > 8.0
                and math.hypot(SLIDE_NOW[0], SLIDE_NOW[1]) < 0.02 and abs(HOLD_SLIDE[0]) + abs(HOLD_SLIDE[1]) < 1e-6):
            was = self.fit.calibrated
            self.fit.add_pair((pose[0], pose[1]), pose[2], (float(me["x"]), float(me["z"])), math.radians(float(me["facing_deg"])))
            self.pair_count += 1
            self.last_pair_at = now
            turned = self._say_facing_turn()      # 27 Nov: her facing replaced the kept rotation (a hand move that also turned her)
            if self.fit.calibrated and (not was or turned):
                self._say_fit()
        if mover is not None and mover.active:
            self.last_move_done = now
            self.moving = True
            return
        if self.moving:    # a move just ended in ARDY; VaM shows it 1-2 s later, so the judgement waits until she is still on screen
            self.moving = False
            self.follow_start_dist = 0.0
            self.judge = (getattr(self, "active_goal", None), now)
            self.active_goal = None
            self.track = []
        if getattr(self, "judge", None) is not None and ((now - self.judge[1] > 2.5 and self._vam_still(now)) or now - self.judge[1] > 8.0):
            g, _t0 = self.judge
            self.judge = None
            if g is not None and self._judge(g, data, now):
                self.last_move_done = now
                self.moving = True
                return
            if self.calib is None and not getattr(self.state, "approach_req", None):
                self._finish_after_move(g.get("id") if g is not None else None)      # not between calibration steps: the real walk has not happened yet then
        # calibration in progress: wait for the resting pair after each step, then the next step
        if self.calib is not None:
            if self.pair_count > self.calib["pairs"]:
                nxt = self.calib["stage"] + 1
                if nxt < len(self.CAL_STEPS) and not (self.fit and self.fit.calibrated):
                    self._start_stage(nxt, now)
                    return
                pending = self.calib.get("pending")
                self.calib = None
                if self.fit.calibrated:
                    self._say_fit()
                    if pending:
                        vx, vz, stop, label = pending
                        if not self.go_to_vam(vx, vz, stop, label, legs=2, user=self._user_xy(data), via=self.calib_via):
                            self._finish_after_move()
                else:
                    self.log("  " + self.fit.describe())
                    for line in self.fit.dump():
                        self.log("    " + line)
                    if pending:
                        self._finish_after_move()
            elif now - self.calib["since"] > self.STAGE_TIMEOUT:
                self.log("  frame link: calibration timed out (no resting position from Senses after the step); giving up for now")
                self.calib = None
                self._finish_after_move()
            return
        # a walk that waited for a turn-around (v38)
        tp = getattr(self, "turn_pending", None)
        if tp is not None:
            if not getattr(self, "turn_issued", False):
                settled = ardy_still and self._plain_standing() and now - self.last_move_done >= 1.5
                if settled or now - getattr(self, "turn_wait_since", now) > 12.0:
                    tl = self._turn_line()
                    if self._write_prompt(tl):
                        self.turn_issued = True
                        self.turn_until = now + self._turn_busy_s(tl)
                        self.last_move_done = now
                    else:
                        self.turn_pending = None
                return
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13): asked while the walk is held back for the turn (a hook that is off starts the walk now)
            if (now >= self.turn_until and ardy_still) or not gsw.fire('turn_wait', lambda: f"waiting {max(0.0, self.turn_until - now):.1f} s for the turn to play", episode=lambda: tp[3]):
                self.turn_pending = None
                vx, vz, stop, label, legs, user = tp[:6]
                via = tp[6] if len(tp) > 6 else None
                if not self.go_to_vam(vx, vz, stop, label, legs=legs, user=user, turn_first=False, via=via):
                    self._finish_after_move()
            return
        # an approach asked for by the prompter
        req = getattr(self.state, "approach_req", None)
        if req:
            self.state.approach_req = None
            vx, vz, stop, label = req
            via = getattr(self.state, "approach_via", None) or None
            self.state.approach_via = None
            started = False
            user_xy = self._user_xy(data)
            if self.fit is not None and self.fit.calibrated:
                started = self.go_to_vam(vx, vz, stop, label, legs=2, user=user_xy, via=via)
            elif self.fit is not None and mover is not None and "x" in me:
                self.log("  frame link: not learned yet; taking two short steps first, then she walks to the goal")
                self.calib = {"pending": req}
                self.calib_via = via
                self._start_stage(0, now)
                started = True
            else:
                self.log(f"  {label}: cannot plan it (no position from Senses in the world file)")
            if not started:
                self._finish_after_move()      # nothing to walk: whatever was to follow the walk happens now
            return
        # follow: only once the frame link is known
        follow = data.get("follow") or {}
        if not fresh or not follow.get("enabled") or follow.get("cmd") != "goto":
            self._social_facing(data, now, mover, me, ardy_still)
            return
        if self.fit is None or not self.fit.calibrated:
            if not self.announced:
                self.announced = True
                self.log("  follow: waiting for the frame link (ask her to 'come here' once; she calibrates with two short steps)")
            return
        if now < self.follow_paused_until:
            return
        if time.time() - st.st_mtime > float(follow.get("lease_s", 3.0)) or now - self.last_move_done < 2.0:
            return
        if not self._plain_standing() or not ardy_still:
            return
        goal = follow.get("goal") or {}
        if "x" in goal and "z" in goal:
            if self.go_to_vam(float(goal["x"]), float(goal["z"]), 0.0, "follow", turn_first=False):
                self.follow_start_dist = float((data.get("user") or {}).get("dist", 0) or 0)


def follow_loop(streamer, state, path, right_sign=1.0, poll=0.3, log=print):
    """Entry point used by ardy_stream (thread target)."""
    WorldLink(streamer, state, path, right_sign, poll, log).run()
