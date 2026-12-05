"""test_supervisor.py - the motion supervisor and the move recovery ladder of plan 02-07 (MOV-05, MOV-06).

Run:  python -m unittest discover -s pc/test -p "test_supervisor.py" -v
"Simulated": a fake body that follows the REAL MoveDriver's commands (MoveDriver.next_chunk through ardy_stream.apply_typed_move), the REAL
WorldLink (its judge point and tick) on a temp world file, a fake frame link and a fake clock of 0.89 s per chunk. Nothing here runs ARDY, VaM
or Voxta, and nothing is written outside the temp folder (the live ardy-main and VaM folders are never touched).
"""
import contextlib
import io
import json
import math
import os
import re
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))
_argv = sys.argv
sys.argv = ["x", "--show-warnings"]      # ardy_stream imports without torch when this is set first (research Pitfall 2)
try:
    import ardy_stream  # noqa: E402
finally:
    sys.argv = _argv
import move_control  # noqa: E402
import stream_extras as sx  # noqa: E402
import supervisor as sv  # noqa: E402

DT = 0.89            # one chunk, seconds (--chunk-seconds 0.8 at --playback-speed 0.9)
SIT_LINE = "A person sits down. @3 >> A person sits."


class FakeFit:
    """The frame link. `off` is what it believes the VaM-minus-ARDY offset is (the real link re-learns it from her resting positions)."""
    calibrated = True

    def __init__(self):
        self.pairs = []
        self.off = (0.0, 0.0)
        self.reanchored = 0
        self.resets = 0

    def vam_to_ardy(self, x, z):
        return (x - self.off[0], z - self.off[1])

    def ardy_to_vam(self, x, z):
        return (x + self.off[0], z + self.off[1])

    def reanchor(self):
        self.reanchored += 1
        return True

    def reset(self):
        self.resets += 1


class Sim:
    """One simulated session: a body, the move driver, the world link and the supervisor's Watch, stepped one chunk at a time.
    fault: None, "freeze" (stops from walk chunk `fault_at`, resumes at `freeze_until`), "oscillate", "teleport" (1.5 m sideways at `fault_at`).
    screen_offsets: the true x offset between the screen and ARDY during walk 1, 2, 3 ... (the last one repeats); the fit learns each one when
    its walk ends, as resting pairs would."""

    def __init__(self, tmp, mode="shadow", fault=None, fault_at=3, freeze_until=None, screen_offsets=(0.0,), speed=0.8, obeys_sit=True,
                 ignore_sits=0, sit_lag=2, momentum=False):
        self.momentum = momentum                                        # 27 Nov: a body that keeps going under a stand wording unless a root point stops it
        self.user_xz = None                                             # where "the person" is in the world file (None: no position)
        self.sit_lag = sit_lag                                          # chunks from a sit wording taking effect to Senses saying "sitting or crouching"
        self.clock = time.monotonic()
        self.nchunk, self.idle_at = 0, None
        self.lines, self.stamps, self.out = [], [], io.StringIO()      # stamps: the chunk number and the clock each line was printed at
        self.ignore_sits = ignore_sits                                  # the first N sit wordings she does not obey (Senses keeps saying "standing")
        self.body = [0.0, 0.0, 0.0, 0.0, 0.0]            # x, z, heading, vx, vz in ARDY metres
        self.fault, self.fault_at, self.freeze_until = fault, fault_at, freeze_until
        self.screen_offsets, self.speed, self.obeys_sit = screen_offsets, speed, obeys_sit
        self.walk_chunks = 0
        self.gotos, self.deadlines, self.prompts, self.trace = [], [], [], []
        self.pose_word, self.pending_pose = "standing", None
        self.was_active = False
        self.mover = move_control.MoveDriver(20, speed=speed, max_move=8.0)
        self.mover.free_walk = False                                    # the launcher's default (main() sets it from --free-walk): every chunk carries a root plan
        orig_goto = self.mover.goto

        def goto(pose, goal, now, label="goto", via=(), limit=None):
            r = orig_goto(pose, goal, now, label, via=via, limit=limit)
            self.gotos.append((tuple(goal), label, r[0], self.fit.ardy_to_vam(*goal)))
            if r[0]:
                self.deadlines.append(self.mover.deadline)
                self.walk_idx = len(self.deadlines) - 1
            return r
        self.mover.goto = goto
        self.walk_idx = 0
        self.watch = sv.Watch(mode, log=self.log)
        self.state = types.SimpleNamespace(lock=threading.Lock(), facing=True, after_move=None, approach_req=None, mover=self.mover,
                                           prompt_file=None, plan=[[move_control.STAND, None]], stop=False, watch=self.watch,
                                           world_link=True, player_jumps=None, root_y=None)
        streamer = types.SimpleNamespace(root_pose=lambda: tuple(self.body), drop_anchor=lambda: None)
        self.streamer = streamer
        self.shim = types.SimpleNamespace(monotonic=lambda: self.clock, time=time.time, sleep=time.sleep)
        self.world_path = os.path.join(tmp, "vamrt_world.json")
        self.tmp = tmp
        self.link = sx.WorldLink(streamer, self.state, self.world_path, log=self.log)
        self.fit = self.link.fit = FakeFit()
        self.link._write_prompt = self._record_prompt
        self._mtime = time.time_ns()
        self.write_world()

    def log(self, text):
        self.lines.append(text)
        self.stamps.append((self.nchunk, self.clock))

    def when(self, prefix):
        """(chunk, clock) at which each line starting with `prefix` was printed."""
        return [st for ln, st in zip(self.lines, self.stamps) if ln.startswith(prefix)]

    # ---- the world around her
    def _record_prompt(self, text):
        self.prompts.append(text)
        base = text.split(" | then=")[0].lower()                       # 27 Nov: "turn >> stand | then=sit" - the sit is not in effect yet (the stream sets it later)
        if "sit" in base and self.ignore_sits > 0:
            self.ignore_sits -= 1
        elif "sit" in base and self.obeys_sit:
            self.pending_pose = [self.sit_lag, "sitting or crouching"]
        elif text == sv.STAND:
            self.pending_pose = [1, "standing"]
        return True

    def screen_offset(self):
        return self.screen_offsets[min(self.walk_idx, len(self.screen_offsets) - 1)]

    def write_world(self, pose=None):
        x, z = self.body[0] + self.screen_offset(), self.body[1]
        with open(self.world_path, "w", encoding="utf-8") as f:
            user = {} if self.user_xz is None else {"x": self.user_xz[0], "z": self.user_xz[1]}
            json.dump({"self": {"x": round(x, 4), "z": round(z, 4)}, "pose": self.pose_word if pose is None else pose, "user": user}, f)
        self._mtime += 1_000_000                                    # a new signature every write, close to the real clock (read_world checks its age)
        os.utime(self.world_path, ns=(self._mtime, self._mtime))

    def with_time(self):
        return mock.patch.object(sx, "time", self.shim)

    def start(self, vx=0.0, vz=3.0, stop=0.0, label="follow", then=None, legs=1, user=None):
        """A move the world link starts (as a request from the prompter would): returns whether the driver accepted it."""
        self.state.after_move = then
        with self.with_time():
            return self.link.go_to_vam(vx, vz, stop, label, legs=legs, user=user, turn_first=False)

    # ---- the body
    def body_step(self, text, plan=None):
        x, z, h, vx, vz = self.body
        if text != self.mover.walk_text and self.momentum:
            # 27 Nov, sitting 1 (log 16:53:01-16:53:08, "/test stall 8"): under the stand wording with no root plan her motion history carried her
            # on at about 0.5 m per chunk (ARDY x 3.56 -> 7.02). A root point is a HARD constraint: she is put on it (as MoveDriver._settle's
            # braking point and the pin do), and then she is still. No point: she keeps going the way she was.
            if plan:
                _frame, tx, tz = plan.points[0]
                d = math.hypot(tx - x, tz - z)
                k = 1.0 if d <= self.speed * DT else self.speed * DT / d
                nx, nz = x + (tx - x) * k, z + (tz - z) * k
                self.body = [nx, nz, h, (nx - x) / DT, (nz - z) / DT]
            elif text == move_control.STOP:
                # the stop wording alone brings her to rest within 0.2-0.5 m (move_control._settle, 22 Nov 15:05 log): 0.3 m along the way she was going
                v = math.hypot(vx, vz)
                k = min(0.3, v * DT) / v if v > 1e-9 else 0.0
                self.body = [x + vx * k, z + vz * k, h, 0.0, 0.0]
            else:
                self.body = [x + vx * DT, z + vz * DT, h, vx, vz]
            return
        if text != self.mover.walk_text:
            self.body = [x, z, h, 0.0, 0.0]
            return
        self.walk_chunks += 1
        gx, gz = self.mover.goal
        dx, dz = gx - x, gz - z
        dist = math.hypot(dx, dz)
        step = min(self.speed * DT, dist)
        ux, uz = (dx / dist, dz / dist) if dist > 1e-9 else (0.0, 0.0)
        if self.fault == "freeze" and self.walk_chunks >= self.fault_at and (self.freeze_until is None or self.walk_chunks < self.freeze_until):
            step = 0.0
        if self.fault == "oscillate" and self.walk_chunks >= self.fault_at:
            step = 0.4 if self.walk_chunks % 2 == 0 else -0.4
        nx, nz = x + ux * step, z + uz * step
        if self.fault == "teleport" and self.walk_chunks == self.fault_at:
            nx += 1.5
        self.body = [nx, nz, math.atan2(ux, uz) if dist > 1e-9 else h, ux * step / DT, uz * step / DT]

    def step(self, n=1):
        for _ in range(n):
            self.clock += DT
            self.nchunk += 1
            active = self.mover.active
            with contextlib.redirect_stdout(self.out):
                text, plan, _fresh, _hold, _open = ardy_stream.apply_typed_move(self.state, self.streamer, "idle", False, True, True, now=self.clock)
            if active:
                self.trace.append((text, plan is not None))
            self.body_step(text, plan)
            if self.was_active and not self.mover.active:             # the walk ended: the fit learns the offset from her resting position
                self.fit.off = (self.screen_offset(), 0.0)
                self.idle_at = self.nchunk
            self.was_active = self.mover.active
            if self.pending_pose is not None:
                self.pending_pose[0] -= 1
                if self.pending_pose[0] <= 0:
                    self.pose_word, self.pending_pose = self.pending_pose[1], None
            self.write_world()
            with self.with_time():
                self.link._tick()

    def run_until(self, pred, limit=120):
        for _ in range(limit):
            if pred():
                return True
            self.step()
        return pred()

    def type(self, line):
        """A line typed at the stream's console."""
        with contextlib.redirect_stdout(self.out):
            return (ardy_stream.handle_supervisor_command(line, self.state)
                    or ardy_stream.handle_move_command(line, self.streamer, self.state))

    # ---- what was printed
    def shadow(self):
        return [ln for ln in self.lines if ln.startswith("  SHADOW would:")]

    def back(self):
        return [ln for ln in self.lines if ln.startswith("  SHADOW: back to progress")]

    def starts(self):
        return [ln for ln in self.lines if ln.startswith("  MOVE start:")]

    def results(self):
        return [ln for ln in self.lines if ln.startswith("  MOVE result:")]

    def recovery(self):
        """The rung lines: "  RECOVERY L2: ..." (not the "  RECOVERY: nothing to do" notes)."""
        return [ln for ln in self.lines if ln.startswith("  RECOVERY ") and "not possible" not in ln]

    def rungs(self):
        """The rung names of the RECOVERY lines, in order ("L2", "pose retry" ...)."""
        return [ln[len("  RECOVERY "):].split(":")[0] for ln in self.recovery()]

    def body_file(self):
        with open(os.path.join(self.tmp, sx.BODY_FILE), "r", encoding="utf-8") as f:
            return json.load(f)


def ids(lines):
    return [ln.split("(move ")[1].split(")")[0] for ln in lines]


class StreamSim(Sim):
    """A Sim whose prompt writes go on into the REAL stream state (ardy_stream.State) through the REAL ardy_stream.apply_line, the function the
    prompt-file watcher calls for every line it reads. 27 Nov (the owner's request): the plain Sim only RECORDS what the world link writes, so it
    could never show whether a line the stream drops as "already doing that" (a pose retry that writes the same wording again) takes effect.
    Not exercised: the watcher's own read of the file (it takes the first line and calls apply_line, and it re-reads a rewritten file because
    the modification time changes) - the model, the text encoder and the file are replaced by a fake `prefetch` and a direct call."""

    def __init__(self, tmp, **kw):
        Sim.__init__(self, tmp, **kw)
        steps = ardy_stream.parse_plan(ardy_stream.SAFE_PROMPT, DT, 2.0)
        real = ardy_stream.State(steps, ardy_stream.describe_plan(steps))
        for k, v in vars(self.state).items():
            if k not in ("lock", "plan"):
                setattr(real, k, v)
        self.state = self.link.state = real
        self.streamer.prefetch = lambda prompt: 0.0                    # the text encoder: nothing to encode here
        self.applied = []                                               # (line, took effect?) for every line the stream was handed
        self.prompt_file = self.state.prompt_file = os.path.join(tmp, "prompt.txt")     # where the worker writes a sequence's next part
        self.seq_at = []                                                # the chunk at which each "next in the sequence" line was written

    def _record_prompt(self, text):
        Sim._record_prompt(self, text)
        with contextlib.redirect_stdout(self.out):
            took = ardy_stream.apply_line(self.streamer, self.state, text, DT, 2.0, "file")
        self.applied.append((text, took))
        return True

    def step(self, n=1):
        """One chunk in the worker's own order (27 Nov): take the plan's part, let a finished timed plan write its queued next part to the
        prompt file (ardy_stream.advance_sequence), generate the chunk, then the prompt-file watcher reads that file a moment later."""
        for _ in range(n):
            with contextlib.redirect_stdout(self.out):
                self.state.take()
                ardy_stream.advance_sequence(self.state, self.prompt_file)
            Sim.step(self, 1)
            if os.path.exists(self.prompt_file):
                with open(self.prompt_file, "r", encoding="utf-8") as f:
                    text = f.readline().strip()
                os.remove(self.prompt_file)
                self.seq_at.append(self.nchunk)
                self._record_prompt(text)

    def took(self, line):
        return [t for (ln, t) in self.applied if ln == line]


def feed(sup, positions, state="moving"):
    """Give the supervisor one position per chunk; returns the verdicts."""
    return [sup.observe(p, state, False, None) for p in positions]


class Thresholds(unittest.TestCase):
    def test_every_threshold_constant_has_its_reason_on_its_line(self):
        with open(os.path.join(HERE, "..", "scripts", "supervisor.py"), "r", encoding="utf-8") as f:
            src = f.read()
        commented = re.findall(r"^[A-Z_]+ = [0-9.]+ +#", src, re.M)
        self.assertGreaterEqual(len(commented), 6)
        for name in ("STALL_CHUNKS", "PROGRESS_M", "LOOP_WINDOW", "LOOP_TRAVEL_M", "JUMP_MARGIN", "JUMP_SLACK_M", "JUMP_FIXED_M", "POSE_SETTLE_CHUNKS"):
            self.assertTrue(any(c.startswith(name + " =") for c in commented), name)

    def test_the_done_distance_is_the_one_the_result_line_uses(self):
        self.assertEqual(sv.MISS_DONE_M, sx.MISS_DONE_M)

    def test_starting_values(self):
        self.assertEqual((sv.STALL_CHUNKS, sv.PROGRESS_M, sv.LOOP_WINDOW, sv.LOOP_TRAVEL_M, sv.POSE_SETTLE_CHUNKS),
                         (5, 0.05, 8, 0.8, 6))
        self.assertEqual((sv.JUMP_MARGIN, sv.JUMP_SLACK_M, sv.JUMP_FIXED_M), (1.25, 0.3, 1.5))    # 27 Nov 17:55:41 (replaces JUMP_M 0.8)


class ExpectedPose(unittest.TestCase):
    def test_stand_for_no_followup_or_a_stand_wording(self):
        self.assertEqual(sv.expected_pose_for(None), "standing")
        self.assertEqual(sv.expected_pose_for(""), "standing")
        self.assertEqual(sv.expected_pose_for("A person stands upright."), "standing")

    def test_sit_and_lie_wordings(self):
        for line in ("A person sits down.", "A person sits down in a chair. @3 >> A person sits in a chair.", "A person is sitting."):
            self.assertEqual(sv.expected_pose_for(line), "sitting or crouching", line)
        for line in ("A person lies down. >> A person lies on their back.", "A person lies on the bed.", "A person is lying down.", "A person lay down."):
            self.assertEqual(sv.expected_pose_for(line), "lying down", line)

    def test_a_dance_wording_has_no_pose_check(self):
        self.assertIsNone(sv.expected_pose_for("A person dances. [free]"))

    def test_the_last_pose_word_counts(self):
        self.assertEqual(sv.expected_pose_for("A person sits down. | then=A person stands up."), "standing")


class Verdicts(unittest.TestCase):
    def sup(self, goal=(0.0, 3.0)):
        s = sv.MoveSupervisor()
        s.start("m1", goal)
        return s

    def test_a_normal_walk_is_progress_all_the_way(self):
        s = self.sup()
        v = feed(s, [(0.0, 0.7 * i) for i in range(5)])
        self.assertEqual(set(v), {"progress"})

    def test_a_stall_is_called_after_exactly_STALL_CHUNKS_chunks_without_progress(self):
        s = self.sup()
        v = feed(s, [(0.0, 0.0), (0.0, 0.7), (0.0, 1.4)] + [(0.0, 1.4)] * 6)
        first = v.index("stall")
        self.assertEqual(first, 2 + sv.STALL_CHUNKS)                      # chunk 3 was the last one that made progress
        self.assertEqual(v[:first], ["progress"] * first)
        self.assertEqual(s.detail, "no progress for %d chunks, 1.60 m to go" % (len(v) - 1 - 2))      # counted since the last chunk that made progress

    def test_the_stall_detail_has_the_numbers(self):
        s = self.sup()
        feed(s, [(0.0, 0.0), (0.0, 0.5)] + [(0.0, 0.5)] * sv.STALL_CHUNKS)
        self.assertEqual(s.verdict, "stall")
        self.assertEqual(s.detail, "no progress for 5 chunks, 2.50 m to go")

    def test_moving_back_and_forth_is_a_loop_not_a_stall(self):
        s = self.sup()
        v = feed(s, [(0.0, 0.0), (0.0, 0.6)] + [(0.0, 0.6 - 0.4 * (i % 2)) for i in range(7)])
        self.assertIn("loop", v)
        self.assertNotIn("stall", v)

    def test_a_jump_in_one_chunk_is_called_at_once_and_does_not_leave_a_stall_behind(self):
        s = self.sup()
        v = feed(s, [(0.0, 0.0), (0.0, 0.7), (1.5, 1.4), (1.5, 2.1)])
        self.assertEqual(v, ["progress", "progress", "jump", "progress"])

    def test_the_players_jumps_counter_rising_is_a_jump(self):
        s = self.sup()
        v = [s.observe((0.0, 0.7 * i), "moving", False, j) for i, j in enumerate([3, 3, 4, 4])]
        self.assertEqual(v, ["progress", "progress", "jump", "progress"])
        self.assertEqual(s.counts["jump"], 1)

    def test_a_first_counter_value_is_a_baseline_not_a_jump(self):
        s = self.sup()
        self.assertEqual(s.observe((0.0, 0.0), "moving", False, 7), "progress")

    def test_the_drivers_own_deadline_is_the_verdict_deadline_until_the_counters_restart(self):
        s = self.sup()
        self.assertEqual(s.observe((0.0, 0.0), "moving", False, None), "progress")
        self.assertEqual(s.observe((0.0, 0.7), "moving", True, None), "deadline")
        self.assertEqual(s.observe((0.0, 0.7), "braking", False, None), "deadline")
        s.restart_counters()
        self.assertEqual(s.observe((0.0, 0.7), "moving", False, None), "progress")

    def test_arriving_or_braking_is_not_judged(self):
        s = self.sup()
        v = feed(s, [(0.0, 2.9)] * 8, state="settling")
        self.assertEqual(set(v), {"progress"})
        v = feed(self.sup(), [(0.0, 2.9)] * 8, state="braking")
        self.assertEqual(set(v), {"progress"})

    def test_finish_done_and_wrong_place_at_the_edge(self):
        s = self.sup()
        self.assertEqual(s.finish((0, 0), "standing", 0.30), "done")
        self.assertEqual(s.finish((0, 0), "standing", 0.31), "wrong_place")
        self.assertEqual(s.detail, "ended 0.31 m from the goal")
        self.assertEqual(s.finish((0, 0), "standing", None), "unknown")

    def test_finish_checks_the_pose_only_for_a_move_meant_to_end_standing(self):
        s = sv.MoveSupervisor()
        s.start("m1", (0, 3), expected_pose="standing")
        self.assertEqual(s.finish((0, 3), "sitting or crouching", 0.1), "wrong_pose")
        self.assertEqual(s.detail, "expected standing, Senses says sitting or crouching")
        self.assertEqual(s.finish((0, 3), "bent over", 0.1), "done")                # not one of the three clear words: never acted on
        self.assertEqual(s.finish((0, 3), None, 0.1), "done")
        s.start("m2", (0, 3), expected_pose="sitting or crouching")
        self.assertEqual(s.finish((0, 3), "standing", 0.1), "done")                  # the follow-up has not been written: finish_pose checks it later
        s.start("m3", (0, 3), expected_pose=None)
        self.assertEqual(s.finish((0, 3), "lying down", 0.1), "done")

    def test_finish_pose_gives_no_verdict_before_POSE_SETTLE_CHUNKS(self):
        s = sv.MoveSupervisor()
        s.start("m1", (0, 3), expected_pose="sitting or crouching")
        self.assertIsNone(s.finish_pose("standing"))                                 # nothing pending yet
        s.followup_written()
        v = [s.finish_pose("standing") for _ in range(sv.POSE_SETTLE_CHUNKS)]
        self.assertEqual(v[:-1], [None] * (sv.POSE_SETTLE_CHUNKS - 1))
        self.assertEqual(v[-1], "wrong_pose")
        self.assertEqual(s.detail, "expected sitting or crouching, Senses says standing")
        self.assertIsNone(s.finish_pose("standing"))                                 # answered once

    def test_finish_pose_done_and_unknown(self):
        for word, want in (("sitting or crouching", "done"), ("bent over", "unknown"), ("in an unclear pose", "unknown"), (None, "unknown")):
            s = sv.MoveSupervisor()
            s.start("m1", (0, 3), expected_pose="sitting or crouching")
            s.followup_written()
            v = [s.finish_pose(word) for _ in range(sv.POSE_SETTLE_CHUNKS)]
            self.assertEqual(v[-1], want, word)

    def test_a_disabled_supervisor_says_nothing(self):
        s = sv.MoveSupervisor(enabled=False)
        s.start("m1", (0, 3))
        self.assertEqual(s.observe((0, 0), "moving", False, None), "progress")


class JumpMeansADiscontinuity(unittest.TestCase):
    """27 Nov 17:55:41 (stream log 17:55:41.093, move m3): a "come here" with a second leg, walking normally, was called a jump ("her position
    jumped 0.91 m in one chunk") because the driver asked for 0.7 m/s and the model walked about 1.2 m/s for one chunk (log: motion 1.19 m/s).
    A jump is now a position change that the chunk's own motion does not account for (JUMP_MARGIN x speed x chunk seconds + JUMP_SLACK_M);
    the fixed JUMP_FIXED_M is used only when the chunk's motion is not known; the BVH Player's own jump counter stays an independent trigger."""
    CHUNK_S = 0.8          # seconds of motion in one chunk (--chunk-seconds 0.8): what the worker passes beside the chunk's speed

    def two_chunks(self, step, speed, chunk_s=CHUNK_S):
        """The verdict for a chunk that moved her `step` metres sideways from where the first chunk ended; `speed` (m/s) is that chunk's motion."""
        s = sv.MoveSupervisor()
        s.start("m3", (0.0, 20.0))
        s.observe((0.0, 0.0), "moving", False, None)
        return s, s.observe((0.0, step), "moving", False, None, speed, chunk_s)

    def test_the_logged_fast_walking_chunk_is_not_a_jump(self):
        s, v = self.two_chunks(0.91, 1.19)               # 17:55:41.093: 0.91 m in a chunk whose motion was 1.19 m/s
        self.assertEqual(v, "progress")
        self.assertEqual(s.counts["jump"], 0)

    def test_a_real_discontinuity_is_still_a_jump(self):
        s, v = self.two_chunks(3.0, 0.7)                 # 3 m in a chunk that walked at 0.7 m/s: a teleport or a re-placement
        self.assertEqual(v, "jump")
        self.assertIn("jumped 3.00 m in one chunk", s.detail)
        self.assertIn("accounts for 0.56 m", s.detail)   # the detail says what the motion explained

    def test_a_slow_chunk_with_a_displacement_its_motion_does_not_explain_is_a_jump(self):
        s, v = self.two_chunks(0.9, 0.3)                 # 0.9 m while the chunk's own motion covers 0.24 m
        self.assertEqual(v, "jump")

    def test_the_edge_of_what_the_motion_explains(self):
        explained = 1.0 * self.CHUNK_S
        limit = explained * sv.JUMP_MARGIN + sv.JUMP_SLACK_M
        self.assertEqual(self.two_chunks(limit - 0.01, 1.0)[1], "progress")
        self.assertEqual(self.two_chunks(limit + 0.01, 1.0)[1], "jump")

    def test_the_players_own_jump_counter_is_still_a_trigger_whatever_the_motion_says(self):
        s = sv.MoveSupervisor()
        s.start("m3", (0.0, 20.0))
        s.observe((0.0, 0.0), "moving", False, 3, 1.19, self.CHUNK_S)
        v = s.observe((0.0, 0.7), "moving", False, 4, 1.19, self.CHUNK_S)       # a normal step, but the counter rose
        self.assertEqual(v, "jump")
        self.assertIn("BVH Player", s.detail)

    def test_with_no_motion_reading_the_fixed_limit_is_used(self):
        for speed, chunk_s in ((None, None), (None, self.CHUNK_S), (1.19, None), (float("nan"), self.CHUNK_S), (1.19, 0.0)):
            s, v = self.two_chunks(0.91, speed, chunk_s)
            self.assertEqual(v, "progress", (speed, chunk_s))                  # the logged 0.91 m is no jump by the fixed limit either
            s, v = self.two_chunks(sv.JUMP_FIXED_M + 0.1, speed, chunk_s)
            self.assertEqual(v, "jump", (speed, chunk_s))
            self.assertIn("no motion reading", s.detail)
            self.assertIn(f"{sv.JUMP_FIXED_M:g} m", s.detail)

    def test_the_constants_and_the_reason_beside_them(self):
        with open(os.path.join(HERE, "..", "scripts", "supervisor.py"), "r", encoding="utf-8") as f:
            src = f.read()
        for name in ("JUMP_MARGIN", "JUMP_SLACK_M", "JUMP_FIXED_M"):
            m = re.search(r"^" + name + r" = [0-9.]+ +#(.*)$", src, re.M)
            self.assertIsNotNone(m, name)
            self.assertIn("17:55:41", src[max(0, m.start() - 900):m.end()], name)          # the log that caused it is cited at the constants
        self.assertNotIn("a walk covers well under it", src)                              # the false premise is gone

    def test_the_worker_hands_the_chunks_own_motion_to_the_supervisor(self):
        """The Watch reads state.chunk_speed / state.chunk_seconds (the worker sets them after joint_speed) and passes them to observe()."""
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=20.0, label="approach")
            sim.step(3)
            last = sim.watch.sup.last
            sim.body[0], sim.body[1] = last[0], last[1] + 0.91                     # the next chunk covers 0.91 m
            sim.state.chunk_speed, sim.state.chunk_seconds = 1.19, 0.8             # ... and its motion was 1.19 m/s (log: chunk 596/597)
            sim.step(1)
            self.assertEqual(sim.shadow(), [])
            self.assertEqual(sim.watch.sup.counts["jump"], 0)
            last = sim.watch.sup.last
            sim.body[0], sim.body[1] = last[0], last[1] + 3.0                      # a real discontinuity
            sim.step(1)
            self.assertEqual(len(sim.shadow()), 1)
            self.assertRegex(sim.shadow()[0], r"^  SHADOW would: L3 \(jump: her position jumped 3\.\d\d m in one chunk; its own motion accounts for 0\.95 m\)$")
            self.assertEqual(sim.watch.errors, [])


class RungTable(unittest.TestCase):
    def test_stall_ladder(self):
        h = []
        for want in ("L2", "L2", "L3", "L4"):
            got = sv.rung_for("stall", h)
            self.assertEqual(got, want)
            h.append(got)

    def test_jump_takes_L3_first_then_L2_then_L4(self):
        h = []
        for want in ("L3", "L2", "L2", "L4"):
            got = sv.rung_for("jump", h)
            self.assertEqual(got, want)
            h.append(got)

    def test_wrong_place_takes_L1_where_the_existing_code_does(self):
        self.assertEqual(sv.rung_for("wrong_place", [], l1_available=True), "L1")
        self.assertEqual(sv.rung_for("wrong_place", []), "L2")
        self.assertEqual(sv.rung_for("wrong_place", ["L1", "L2", "L2"]), "L4")

    def test_wrong_pose_takes_the_retry_once_then_L3_then_L4(self):
        h = []
        for want in ("pose retry", "L3", "L4"):
            got = sv.rung_for("wrong_pose", h, has_followup=True)
            self.assertEqual(got, want)
            h.append(got)
        self.assertEqual(sv.rung_for("wrong_pose", [], has_followup=False), "L3")     # a move meant to end standing: the L3 stand IS the retry

    def test_ladder_counts_only_the_rungs_that_acted_and_never_L4(self):
        lad = sv.Ladder("m1")
        for r in ("L2", "L2", "L3", "L4"):
            lad.use(r)
        lad.act("L2")
        lad.act("L3")
        lad.act("L4")
        self.assertEqual(lad.retries, 2)
        self.assertEqual(sv.retries_text(1), "1 retry")
        self.assertEqual(sv.retries_text(3), "3 retries")
        self.assertEqual(sv.failed_line("approach", "m1", "stall", 3), "  MOVE FAILED: approach (move m1): stall after 3 retries; she stays where she is")
        self.assertEqual(sv.failed_line("approach", "m1", "wrong_pose", 2, standing=True),
                         "  MOVE FAILED: approach (move m1): wrong_pose after 2 retries; she is standing")


class ShadowRuns(unittest.TestCase):
    """Whole simulated moves: the real driver, the real world link, the supervisor in shadow."""

    def test_a_move_that_goes_well_leaves_no_shadow_line_and_one_start_and_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp)
            self.assertTrue(sim.start())
            self.assertTrue(sim.run_until(lambda: sim.results()))
            self.assertEqual(sim.shadow() + sim.back(), [])
            self.assertEqual(ids(sim.starts()), ["m1"])
            self.assertRegex(sim.results()[0], r"^  MOVE result: follow \(move m1\): done, 0\.[01]\d m from the goal, 0 retries$")
            self.assertEqual(len(sim.results()), 1)
            self.assertEqual(sim.watch.errors, [])
            mv = sim.body_file()["move"]
            self.assertEqual((mv["state"], mv["verdict"]), ("done", "done"))

    def test_a_freeze_gives_one_shadow_line_at_STALL_CHUNKS_and_none_while_it_holds(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, fault="freeze", fault_at=3)
            sim.start(vz=6.0)                                # a long walk: the driver's own deadline is far off
            sim.step(3 + sv.STALL_CHUNKS - 1)                # she freezes from walk chunk 3; the chunks up to one short of the stall
            self.assertEqual(sim.shadow(), [])
            sim.step(1)
            self.assertEqual(len(sim.shadow()), 1)
            self.assertTrue(sim.shadow()[0].startswith("  SHADOW would: L2 (stall: no progress for 5 chunks, "), sim.shadow())
            sim.step(8)                                      # it holds: no second line
            self.assertEqual(len(sim.shadow()), 1)
            self.assertEqual(sim.body_file()["move"]["verdict"], "stall")

    def test_a_freeze_that_clears_gives_one_back_to_progress_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, fault="freeze", fault_at=3, freeze_until=3 + sv.STALL_CHUNKS + 2)
            sim.start(vz=6.0)
            sim.run_until(lambda: sim.back())
            self.assertEqual(len(sim.shadow()), 1)
            self.assertEqual(len(sim.back()), 1)
            self.assertEqual(sim.body_file()["move"]["verdict"], "progress")

    def test_oscillating_is_a_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, fault="oscillate", fault_at=3)
            sim.start(vz=6.0)
            sim.step(3 + sv.STALL_CHUNKS + 1)
            self.assertEqual(len(sim.shadow()), 1)
            self.assertIn("(loop: moved ", sim.shadow()[0])

    def test_a_teleport_is_a_jump(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, fault="teleport", fault_at=3)
            sim.start(vz=6.0)
            sim.step(5)
            self.assertEqual(len(sim.shadow()), 1)
            self.assertRegex(sim.shadow()[0], r"^  SHADOW would: L3 \(jump: her position jumped 1\.\d\d m in one chunk; no motion reading for it, fixed limit 1\.5 m\)$")

    def test_ending_0_6_m_off_on_screen_is_wrong_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, screen_offsets=(0.6,))
            sim.start(label="approach")                      # an approach with nothing following: no correction step, so the miss stands
            self.assertTrue(sim.run_until(lambda: sim.results()))
            self.assertEqual(len(sim.shadow()), 1)
            self.assertRegex(sim.shadow()[0], r"^  SHADOW would: L2 \(wrong_place: ended 0\.6\d m from the goal\)$")
            self.assertRegex(sim.results()[0], r"^  MOVE result: approach \(move m1\): missed, 0\.6\d m from the goal, 0 retries$")
            self.assertEqual(sim.body_file()["move"]["verdict"], "wrong_place")

    def test_a_typed_move_without_an_id_is_not_supervised(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, fault="freeze", fault_at=2)
            ok, _msg = sim.mover.goto(tuple(sim.body), (0.0, 6.0), sim.clock, "goto")        # as a typed /goto does: no world link, no id
            self.assertTrue(ok)
            sim.step(12)
            self.assertEqual([ln for ln in sim.lines if "SHADOW" in ln or "MOVE" in ln], [])
            self.assertIsNone(sim.watch.active_move(sim.mover))

    def test_a_typed_goto_that_replaces_a_world_link_move_is_not_judged_against_the_old_goal(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, fault="freeze", fault_at=2)
            sim.start(vz=6.0)
            sim.step(2)
            sim.mover.goto(tuple(sim.body), (3.0, 1.0), sim.clock, "goto")                  # the owner typed /goto: another goal, no id
            sim.step(10)
            self.assertEqual(sim.shadow(), [])

    def test_off_mode_says_nothing_and_acts_on_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="off", fault="freeze", fault_at=3)
            sim.start(vz=6.0)
            sim.step(14)
            self.assertEqual([ln for ln in sim.lines if "SHADOW" in ln or "RECOVERY" in ln], [])
            self.assertIsNone(sim.body_file()["move"]["verdict"])


class PoseCheck(unittest.TestCase):
    def test_a_sit_that_does_not_happen_is_wrong_pose_after_POSE_SETTLE_CHUNKS_and_the_result_waits_for_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, obeys_sit=False)
            sim.start(label="approach", then=SIT_LINE)
            sim.run_until(lambda: sim.prompts)                               # the follow-up wording is written at the judge point
            self.assertEqual(sim.prompts, [SIT_LINE])
            self.assertEqual(sim.results(), [])                              # the result is kept back, and the status stays busy
            self.assertIs(sim.body_file()["busy"], True)
            sim.step(sv.POSE_SETTLE_CHUNKS - 1)
            self.assertEqual(sim.results(), [])
            self.assertEqual(sim.shadow(), [])                               # no verdict before POSE_SETTLE_CHUNKS
            sim.step(1)
            self.assertEqual(sim.shadow(), ["  SHADOW would: pose retry (wrong_pose: expected sitting or crouching, Senses says standing)"])
            self.assertEqual(len(sim.results()), 1)
            self.assertRegex(sim.results()[0], r"^  MOVE result: approach \(move m1\): done, 0\.[01]\d m from the goal, 0 retries$")
            self.assertEqual(sim.prompts, [SIT_LINE])                        # shadow wrote nothing more
            mv = sim.body_file()
            self.assertIs(mv["busy"], False)
            self.assertEqual(mv["move"]["verdict"], "wrong_pose")
            self.assertEqual(ids(sim.starts()), ids(sim.results()))
            sim.step(20)
            self.assertEqual(len(sim.results()), 1)                          # once

    def test_a_sit_that_works_is_done_and_prints_no_shadow_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp)
            sim.start(label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results()))
            self.assertEqual(sim.shadow() + sim.back(), [])
            after = [i for i, ln in enumerate(sim.lines) if ln.startswith("  after the walk:")]
            res = [i for i, ln in enumerate(sim.lines) if ln.startswith("  MOVE result:")]
            self.assertTrue(after and res and after[0] < res[0])             # the result is the last line of the move
            self.assertEqual(sim.body_file()["move"]["verdict"], "done")

    def test_a_pose_word_that_is_not_clear_is_never_acted_on(self):
        for word in ("bent over", "in an unclear pose", None):
            with tempfile.TemporaryDirectory() as tmp:
                sim = Sim(tmp, obeys_sit=False)
                sim.start(label="approach", then=SIT_LINE)
                sim.run_until(lambda: sim.prompts)
                sim.pose_word = word
                sim.step(sv.POSE_SETTLE_CHUNKS + 2)
                self.assertEqual(sim.shadow(), [], word)
                self.assertEqual(len(sim.results()), 1, word)

    def test_a_move_meant_to_end_standing_is_checked_at_the_judge_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp)
            sim.start(label="approach")
            sim.run_until(lambda: not sim.mover.active)
            sim.pose_word = "sitting or crouching"
            sim.run_until(lambda: sim.results())
            self.assertEqual(sim.shadow(), ["  SHADOW would: L3 (wrong_pose: expected standing, Senses says sitting or crouching)"])
            self.assertEqual(len(sim.results()), 1)

    def test_a_follow_up_that_is_a_dance_has_no_pose_check_and_prints_at_the_judge_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp)
            sim.start(label="approach", then="A person dances. [free]")
            self.assertTrue(sim.run_until(lambda: sim.results()))
            self.assertEqual(sim.shadow(), [])

    def test_off_mode_prints_the_result_at_the_judge_point_and_has_no_pose_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="off", obeys_sit=False)
            sim.start(label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results()))
            self.assertEqual(sim.prompts, [SIT_LINE])                        # the wording is written as it always was; nothing is checked
            sim.step(sv.POSE_SETTLE_CHUNKS + 2)
            self.assertEqual(sim.shadow(), [])
            self.assertEqual(len(sim.results()), 1)

    def test_a_new_move_while_a_result_is_kept_back_prints_the_kept_result_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, obeys_sit=False)
            sim.start(label="approach", then=SIT_LINE)
            sim.run_until(lambda: sim.prompts)
            self.assertEqual(sim.results(), [])
            sim.step(1)
            self.assertTrue(sim.start(vx=2.0, vz=1.0, label="approach"))
            first_result = [i for i, ln in enumerate(sim.lines) if ln.startswith("  MOVE result:")]
            second_start = [i for i, ln in enumerate(sim.lines) if ln.startswith("  MOVE start:")]
            self.assertEqual(len(first_result), 1)
            self.assertEqual(len(second_start), 2)
            self.assertLess(first_result[0], second_start[1])
            self.assertEqual(ids(sim.results()), ["m1"])
            self.assertEqual(ids(sim.starts()), ["m1", "m2"])

    def test_a_result_is_not_kept_for_ever_when_the_follow_up_is_never_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp)
            sim.start(label="approach", then=SIT_LINE)
            sim.run_until(lambda: not sim.mover.active)
            sim.link._finish_after_move = lambda *a, **k: None                           # something stops the wording from being written
            sim.step(sv.KEEP_MAX_CHUNKS + 8)
            self.assertEqual(len(sim.results()), 1)


def assert_clean(tc, sim):
    """What must hold at the end of every simulated run: nothing swallowed, one result per start, no world-link error."""
    tc.assertEqual(sim.watch.errors, [])
    tc.assertEqual(ids(sim.starts()), ids(sim.results()))
    for ln in sim.lines:
        tc.assertNotIn("world link: ignored", ln)


class RecoveryLadder(unittest.TestCase):
    """The ladder with the supervisor switched on: the move in progress only, caps, one counting rule, a clean stop at the end."""

    def test_a_held_stall_runs_L2_L2_L3_L4_and_ends_gave_up_with_three_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", fault="freeze", fault_at=3)
            sim.start(vz=6.0, then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
            self.assertEqual(sim.rungs(), ["L2", "L2", "L3", "L4"])
            self.assertEqual(sim.lines.count("  MOVE FAILED: follow (move m1): stall after 3 retries; she stays where she is"), 1)
            self.assertEqual(len(sim.results()), 1)
            self.assertRegex(sim.results()[0], r"^  MOVE result: follow \(move m1\): gave_up, \d\.\d\d m from the goal, 3 retries$")
            failed = [i for i, ln in enumerate(sim.lines) if ln.startswith("  MOVE FAILED")]
            result = [i for i, ln in enumerate(sim.lines) if ln.startswith("  MOVE result")]
            self.assertEqual(result[0], failed[0] + 1)                       # MOVE FAILED, then the move's one MOVE result line
            body = sim.body_file()
            self.assertEqual((body["move"]["state"], body["move"]["retries"], body["move"]["id"], body["move"]["verdict"], body["busy"]),
                             ("gave_up", 3, "m1", "stall", False))
            self.assertEqual(sim.watch.ladder.retries, 3)                    # the ladder's count and the record's are one
            sim.step(25)
            self.assertEqual(sim.prompts, [])                                # the follow-up wording was dropped: nothing is written after a given-up move
            self.assertEqual(len(sim.results()), 1)
            assert_clean(self, sim)

    def test_the_rungs_come_no_closer_than_STALL_CHUNKS_and_L4_comes_when_the_L3_stop_has_settled(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", fault="freeze", fault_at=3)
            sim.start(vz=6.0)
            sim.run_until(lambda: sim.results(), limit=150)
            at = [c for c, _t in sim.when("  RECOVERY L")]
            self.assertEqual(len(at), 4)
            for a, b in zip(at[:2], at[1:3]):
                self.assertGreaterEqual(b - a, sv.STALL_CHUNKS)
            self.assertEqual(at[0], 3 + sv.STALL_CHUNKS)                       # the first stall is called STALL_CHUNKS after the freeze began
            self.assertIsNotNone(sim.idle_at)
            self.assertLessEqual(at[3] - sim.idle_at, 4)                       # L4 at the judge point after the stop, not another STALL_CHUNKS later
            self.assertLess(at[3] - at[2], 2 * sv.STALL_CHUNKS)

    def test_a_freeze_that_clears_after_the_first_L2_ends_done_with_one_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", fault="freeze", fault_at=3, freeze_until=3 + sv.STALL_CHUNKS + 3)
            sim.start(vz=6.0, label="approach")                              # an approach: no correction step of its own to muddle the count
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
            self.assertEqual(sim.rungs(), ["L2"])
            self.assertRegex(sim.results()[0], r"^  MOVE result: approach \(move m1\): done, \d\.\d\d m from the goal, 1 retry$")
            self.assertEqual(sim.body_file()["move"]["retries"], 1)
            assert_clean(self, sim)

    def test_a_wrong_place_gives_L1_then_L2_and_two_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", screen_offsets=(0.6, 1.1, 1.1))
            sim.start(vz=3.0, label="follow")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
            self.assertEqual(sim.watch.ladder.acted, ["L1", "L2"])
            self.assertEqual(sim.rungs(), ["L2"])                             # L1 is the existing correction step, which prints its own line
            self.assertTrue(any("one correction step to the exact spot" in ln for ln in sim.lines))
            self.assertRegex(sim.results()[0], r"^  MOVE result: follow \(move m1\): done, 0\.\d\d m from the goal, 2 retries$")
            self.assertEqual(len(sim.gotos), 3)
            for _goal_ardy, _label, ok, goal_vam in sim.gotos:                 # every rung's target is the original goal, in VaM coordinates
                self.assertTrue(ok)
                self.assertAlmostEqual(goal_vam[0], 0.0, places=6)
                self.assertAlmostEqual(goal_vam[1], 3.0, places=6)
            self.assertEqual(ids(sim.starts()), ["m1"])                       # one move id from the first walk to the last
            assert_clean(self, sim)

    def test_a_wrong_place_that_never_gets_better_ends_given_up_after_L1_L2_L2(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", screen_offsets=(0.6, 1.1, 1.6, 2.1, 2.6, 3.1))
            sim.start(vz=3.0, label="follow")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=250))
            self.assertEqual(sim.rungs(), ["L2", "L2", "L4"])
            self.assertEqual(sim.watch.ladder.acted, ["L1", "L2", "L2"])
            self.assertIn("  MOVE FAILED: follow (move m1): wrong_place after 3 retries; she stays where she is", sim.lines)
            self.assertRegex(sim.results()[0], r"gave_up, \d\.\d\d m from the goal, 3 retries$")
            self.assertEqual(len(sim.gotos), 4)

    def test_no_rung_runs_when_no_move_is_active_and_nothing_is_started(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            with sim.watch.lock:
                sim.watch.requests.append({"kind": "fault", "id": "m9", "verdict": "stall", "detail": "no progress for 5 chunks, 2.00 m to go"})
            sim.step(2)
            self.assertEqual(sim.gotos, [])
            self.assertEqual(sim.prompts, [])
            self.assertEqual(sim.recovery(), [])
            self.assertTrue(any("nothing to do for move m9" in ln for ln in sim.lines))
            sim.start(vz=3.0)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(len(sim.gotos), 1)                               # a move that went well: no rung ever started another one

    def test_a_fault_queued_for_a_move_that_has_ended_is_not_acted_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            sim.start(vz=3.0)
            sim.run_until(lambda: not sim.mover.active)
            with sim.watch.lock:
                sim.watch.requests.append({"kind": "fault", "id": "m1", "verdict": "stall", "detail": "x"})
            sim.step(1)
            self.assertEqual(len(sim.gotos), 1)
            self.assertEqual(sim.recovery(), [])

    def test_lynns_own_stop_is_not_a_fault_and_starts_no_rung(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            sim.start(vz=6.0)
            sim.step(3)
            self.assertTrue(sim.type("/stop"))
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=60))
            self.assertEqual(sim.recovery() + sim.shadow(), [])
            self.assertEqual(len(sim.gotos), 1)
            self.assertIn("missed", sim.results()[0])
            assert_clean(self, sim)

    def test_a_jump_takes_L3_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", fault="teleport", fault_at=3)
            sim.start(vz=6.0)
            sim.run_until(lambda: sim.recovery(), limit=30)
            self.assertEqual(sim.rungs(), ["L3"])
            self.assertEqual(sim.fit.reanchored, 1)                           # the frame link was told to re-learn its offset
            sim.run_until(lambda: sim.results(), limit=200)
            self.assertEqual(sim.rungs()[0], "L3")
            self.assertEqual(len(sim.results()), 1)

    def test_shadow_and_off_issue_the_same_driver_targets_and_prompts_for_the_same_fault(self):
        runs = {}
        for mode in ("off", "shadow"):
            with tempfile.TemporaryDirectory() as tmp:
                sim = Sim(tmp, mode=mode, fault="freeze", fault_at=3)
                sim.start(vz=6.0, then=SIT_LINE)
                sim.step(45)                                                   # through the stall, the driver's own deadline, the judge point
                runs[mode] = ([g[:3] for g in sim.gotos], list(sim.prompts), list(sim.trace), [round(v, 6) for v in sim.body])
        self.assertEqual(runs["off"], runs["shadow"])
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", fault="freeze", fault_at=3)
            sim.start(vz=6.0, then=SIT_LINE)
            sim.step(45)
            self.assertNotEqual([g[:3] for g in sim.gotos], runs["off"][0])    # only "on" acts


class TestCommands(unittest.TestCase):
    """/test stall N and /test pose: the owner's own typed input, in every mode."""

    def test_stall_holds_the_stand_wording_and_no_plan_for_N_chunks_then_the_driver_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=6.0)
            sim.step(3)
            self.assertTrue(sim.type("/test stall 8"))
            self.assertIn("  TEST: holding her still for 8 chunks (simulated stall)", sim.lines)
            n0 = len(sim.trace)
            sim.step(9)
            held, after = sim.trace[n0:n0 + 8], sim.trace[n0 + 8]
            # 27 Nov: the hold stops her as the normal settle does: the STOP wording first, then the stand wording, a root point in every chunk
            self.assertEqual(held, [(move_control.STOP, True)] + [(move_control.STAND, True)] * 7)
            self.assertEqual(after, (sim.mover.walk_text, True))                 # the ninth chunk is the driver's own text and plan again
            self.assertEqual(sim.mover.state, "moving")                         # the driver itself stayed MOVING all along
            self.assertIn("  TEST: hold over", sim.lines)
            self.assertEqual(len(sim.shadow()), 1)                               # shadow: one line for the stall, nothing else
            self.assertEqual(sim.recovery(), [])
            self.assertEqual(len(sim.gotos), 1)
            self.assertEqual(sim.prompts, [])
            sim.run_until(lambda: sim.results(), limit=100)
            assert_clean(self, sim)

    def test_the_hold_really_stops_her_and_the_supervisors_stall_verdict_fires(self):
        """FIX 6, 27 Nov (sitting 1, log 16:53:01.697 "/test stall 8" on move m13): the old hold only swapped the text to the stand wording and
        dropped the root plan; her motion history carried her on (ARDY x 3.56 -> 7.02, 0.5 m per chunk), she arrived, move_over ended the hold and
        the supervisor never saw a stall. The body here keeps its momentum under a stand wording unless a root point stops it."""
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", momentum=True)
            sim.start(vz=6.0)
            sim.step(3)
            z0 = sim.body[1]
            self.assertTrue(sim.type("/test stall 8"))
            sim.step(8)
            self.assertLess(sim.body[1] - z0, 0.6)                               # held: one braking distance (v^2 / 2a), not 8 chunks of walking
            self.assertLess(math.hypot(sim.body[3], sim.body[4]), 0.05)         # and she is standing still
            self.assertEqual(len(sim.shadow()), 1)                               # the stall verdict, once
            self.assertRegex(sim.shadow()[0], r"^  SHADOW would: L2 \(stall: no progress for \d chunks, \d\.\d\d m to go\)$")
            self.assertIn("  TEST: hold over", sim.lines)
            self.assertEqual(sim.mover.state, "moving")                          # the driver's goal was never touched: still in progress
            self.assertAlmostEqual(sim.mover.goal[1], 6.0, places=6)
            self.assertEqual(sim.recovery(), [])
            self.assertEqual(len(sim.gotos), 1)
            self.assertEqual(sim.prompts, [])
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))     # when the hold is over she walks on to the goal
            self.assertEqual(len(sim.results()), 1)
            self.assertRegex(sim.results()[0], r"^  MOVE result: follow \(move m1\): done, 0\.\d\d m from the goal, 0 retries$")
            self.assertTrue(any("back to progress" in ln for ln in sim.lines))
            assert_clean(self, sim)

    def test_the_hold_pins_her_to_the_braking_point_it_took_in_its_first_chunk(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", momentum=True)
            sim.start(vz=6.0)
            sim.step(3)
            v = math.hypot(sim.body[3], sim.body[4])
            z0 = sim.body[1]
            sim.type("/test stall 8")
            sim.step(1)
            pin = sim.watch.hold_pin
            self.assertAlmostEqual(pin[1] - z0, v * v / (2.0 * sim.mover.max_accel), places=6)   # MoveDriver._brake's distance
            sim.step(7)
            self.assertEqual(sim.watch.hold_pin, pin)                            # the same fixed point all the way
            self.assertLess(math.hypot(sim.body[0] - pin[0], sim.body[1] - pin[1]), 0.05)

    def test_a_hold_typed_while_she_stands_in_the_driver_still_pins_her_where_she_is(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", momentum=True)
            sim.start(vz=6.0)
            sim.type("/test stall 4")                                             # typed before the first chunk: she has no speed yet
            sim.step(4)
            self.assertEqual(sim.trace[0][1], True)
            self.assertLess(abs(sim.body[1]), 0.05)

    def test_the_hold_stall_with_recovery_on_gets_one_L2_and_ends_done_with_a_body_that_keeps_momentum(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", momentum=True)
            sim.start(vz=3.0)
            sim.step(2)
            sim.type("/test stall 8")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.rungs(), ["L2"])
            self.assertEqual(len(sim.results()), 1)
            assert_clean(self, sim)

    def test_the_refusal_without_a_running_move_says_so_plainly(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test stall 8")                                             # nothing is running (log 16:52:50.808)
            refused = [ln for ln in sim.lines if ln.startswith("  refused: /test stall")]
            self.assertEqual(refused, ["  refused: /test stall: no move is running yet. Type it while she walks a move that a request started "
                                       "(for example 'come here' or 'sit on the chair'), not before"])
            self.assertNotIn("/goto", refused[0])                                  # it used to talk about a typed /walk or /goto that nobody typed
            ok, _msg = sim.mover.goto(tuple(sim.body), (0.0, 6.0), sim.clock, "goto")
            self.assertTrue(ok)
            sim.step(1)
            sim.type("/test stall 8")                                             # a typed /goto IS running: that is the other message
            refused = [ln for ln in sim.lines if ln.startswith("  refused: /test stall")]
            self.assertEqual(len(refused), 2)
            self.assertIn("typed /walk or /goto", refused[1])

    def test_stall_works_with_the_supervisor_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="off")
            sim.start(vz=6.0)
            sim.step(2)
            sim.type("/test stall 4")
            n0 = len(sim.trace)
            sim.step(5)
            self.assertEqual(sim.trace[n0:n0 + 4], [(move_control.STOP, True)] + [(move_control.STAND, True)] * 3)
            self.assertEqual(sim.trace[n0 + 4], (sim.mover.walk_text, True))
            self.assertEqual(sim.shadow(), [])

    def test_a_stall_count_above_the_cap_is_cut_to_40(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=6.0)
            sim.step(1)
            sim.type("/test stall 99")
            self.assertIn("  TEST: 99 is more than 40: cut to 40", sim.lines)
            self.assertEqual(sim.watch.hold_left, 40)
            self.assertIn("  TEST: holding her still for 40 chunks (simulated stall)", sim.lines)

    def test_the_default_hold_is_8_chunks(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=6.0)
            sim.step(1)
            sim.type("/test stall")
            self.assertEqual(sim.watch.hold_left, 8)

    def test_stall_is_refused_without_a_supervised_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test stall")                                              # no move at all
            ok, _msg = sim.mover.goto(tuple(sim.body), (0.0, 6.0), sim.clock, "goto")   # a typed /goto: a move, but no move id
            self.assertTrue(ok)
            sim.step(2)
            sim.type("/test stall 5")
            refused = [ln for ln in sim.lines if ln.startswith("  refused: /test stall")]
            self.assertEqual(len(refused), 2)
            self.assertEqual(sim.watch.hold_left, 0)
            n0 = len(sim.trace)
            sim.step(3)
            self.assertTrue(all(t == (sim.mover.walk_text, True) for t in sim.trace[n0:]))

    def test_the_hold_ends_early_when_the_move_it_was_typed_for_ends(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=1.0)
            sim.step(1)
            sim.type("/test stall 40")
            self.assertTrue(sim.type("/stop"))                                   # the owner's own stop ends the move, and with it the hold
            sim.step(8)
            self.assertEqual(sim.watch.hold_left, 0)
            self.assertIn("  TEST: hold over", sim.lines)

    def test_with_recovery_on_a_hold_of_8_on_a_3_m_walk_gets_exactly_one_L2_and_ends_done(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            sim.start(vz=3.0)
            sim.step(2)
            sim.type("/test stall 8")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.rungs(), ["L2"])
            self.assertRegex(sim.results()[0], r"^  MOVE result: follow \(move m1\): done, 0\.\d\d m from the goal, 1 retry$")
            self.assertEqual(sim.watch.ladder.acted, ["L2"])
            assert_clean(self, sim)

    def test_with_recovery_on_a_hold_of_30_runs_the_ladder_out_and_the_drivers_deadline_never_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            sim.start(vz=3.0)
            sim.step(2)
            sim.type("/test stall 30")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
            self.assertEqual(sim.rungs(), ["L2", "L2", "L3", "L4"])
            self.assertEqual(sim.watch.ladder.retries, 3)
            self.assertIn("  TEST: hold over", sim.lines)
            self.assertIn("  MOVE FAILED: follow (move m1): stall after 3 retries; she stays where she is", sim.lines)
            self.assertEqual([ln for ln in sim.lines if "(deadline:" in ln], [])      # the driver's own time limit never ended it
            rung_clock = [t for _c, t in sim.when("  RECOVERY L")]
            for deadline, next_rung in zip(sim.deadlines, rung_clock):                # each goto's deadline lies after the next rung
                self.assertGreater(deadline, next_rung)
            assert_clean(self, sim)

    def test_a_hold_longer_than_the_drivers_deadline_in_shadow_ends_the_move_by_the_drivers_own_brake(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=1.0, label="approach")
            sim.type("/test stall 30")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(len([ln for ln in sim.shadow() if "(stall:" in ln]), 1)
            self.assertEqual(len([ln for ln in sim.shadow() if "(deadline:" in ln]), 1)
            self.assertEqual(sim.recovery(), [])
            self.assertEqual(len(sim.gotos), 1)                                   # no rung: the driver braked and ended it itself
            self.assertRegex(sim.results()[0], r"^  MOVE result: approach \(move m1\): missed, 1\.0\d m from the goal, 0 retries$")
            assert_clean(self, sim)

    def test_test_pose_writes_the_stand_wording_instead_in_shadow_and_the_supervisor_still_expects_the_sit(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(label="approach", then=SIT_LINE)
            sim.step(1)
            self.assertTrue(sim.type("/test pose"))
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.prompts, [sv.STAND])                             # only its own stand wording; no rung followed
            self.assertTrue(any(ln.startswith("  TEST: she will stand instead of 'A person sits down. @3 >> A person sits.'") for ln in sim.lines))
            self.assertEqual(sim.shadow(), ["  SHADOW would: pose retry (wrong_pose: expected sitting or crouching, Senses says standing)"])
            self.assertEqual(sim.recovery(), [])
            self.assertEqual(sim.body_file()["move"]["verdict"], "wrong_pose")
            assert_clean(self, sim)

    def test_test_pose_with_recovery_on_is_cured_by_the_pose_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            sim.start(label="approach", then=SIT_LINE)
            sim.step(1)
            sim.type("/test pose")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.prompts, [sv.STAND, SIT_LINE])                   # her stand wording, then the move's own follow-up once more
            self.assertEqual(sim.rungs(), ["pose retry"])
            self.assertRegex(sim.results()[0], r"done, 0\.\d\d m from the goal, 1 retry$")
            assert_clean(self, sim)

    def test_test_pose_works_with_the_supervisor_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="off")
            sim.start(label="approach", then=SIT_LINE)
            sim.type("/test pose")
            sim.run_until(lambda: sim.prompts)
            self.assertEqual(sim.prompts, [sv.STAND])
            sim.step(10)
            self.assertEqual(sim.shadow() + sim.recovery(), [])

    # ---- FIX 7, 27 Nov (sitting 1, log 1253-1254, move m15): "/test pose" typed 1.5 s after the walk ended was refused ("needs a move ... while it
    # runs") although the sit follow-up was not written until 1.5 s later. It is now ARMED when typed, in any state, and fires once at the next
    # sit or lie follow-up write of a move; "/test pose off" clears it. Typing it during a walk whose follow-up is pending works as before.
    ARMED_LINE = ("  TEST: /test pose armed: the next time a move's sit or lie follow-up would be written she gets the stand wording instead, once "
                  "('/test pose off' clears it)")

    def test_test_pose_typed_before_the_request_is_armed_and_fires_at_the_next_sit_follow_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            self.assertTrue(sim.type("/test pose"))                              # nothing is running: it used to be refused
            self.assertIn(self.ARMED_LINE, sim.lines)
            self.assertTrue(sim.watch.test_pose_armed)
            self.assertEqual([ln for ln in sim.lines if ln.startswith("  refused")], [])
            sim.step(3)
            self.assertEqual(sim.prompts, [])                                    # arming wrote nothing
            sim.start(label="approach", then=SIT_LINE)                           # the request comes after
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.prompts, [sv.STAND])                            # the stand wording instead of the sit
            fired = [ln for ln in sim.lines if ln.startswith("  TEST: she will stand instead of 'A person sits down. @3 >> A person sits.'")]
            self.assertEqual(len(fired), 1)
            self.assertFalse(sim.watch.test_pose_armed)                          # used up
            self.assertEqual(sim.shadow(), ["  SHADOW would: pose retry (wrong_pose: expected sitting or crouching, Senses says standing)"])
            assert_clean(self, sim)

    def test_test_pose_is_used_up_after_one_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            sim.start(label="approach", then=SIT_LINE)
            sim.run_until(lambda: sim.results(), limit=100)
            sim.step(2)
            sim.start(vx=0.0, vz=1.5, label="approach", then=SIT_LINE)           # the next sit is written as it is
            self.assertTrue(sim.run_until(lambda: len(sim.results()) == 2, limit=100))
            self.assertEqual(sim.prompts, [sv.STAND, SIT_LINE])
            self.assertEqual(len([ln for ln in sim.lines if ln.startswith("  TEST: she will stand instead of")]), 1)
            self.assertEqual(len(sim.shadow()), 1)                               # only the first move had a wrong pose

    def test_test_pose_off_clears_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            self.assertTrue(sim.type("/test pose off"))
            self.assertIn("  TEST: /test pose cleared: the next sit or lie follow-up is written as it is", sim.lines)
            self.assertFalse(sim.watch.test_pose_armed)
            sim.start(label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.prompts, [SIT_LINE])
            self.assertEqual(sim.shadow(), [])
            sim.type("/test pose off")                                           # not armed any more: said plainly, nothing breaks
            self.assertIn("  TEST: /test pose was not armed", sim.lines)

    def test_test_pose_typed_during_a_walk_with_the_follow_up_still_pending_keeps_working(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            sim.start(label="approach", then=SIT_LINE)
            sim.step(2)
            self.assertTrue(sim.mover.active)
            sim.type("/test pose")
            self.assertIn(self.ARMED_LINE, sim.lines)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.prompts, [sv.STAND, SIT_LINE])                   # fired once, then the retry wrote the move's own follow-up
            self.assertEqual(sim.rungs(), ["pose retry"])
            assert_clean(self, sim)

    def test_test_pose_stays_armed_through_moves_that_have_no_sit_or_lie_follow_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            sim.start(label="approach")                                          # a move that ends standing
            sim.run_until(lambda: sim.results(), limit=100)
            sim.step(2)
            sim.start(vz=1.5, label="approach", then="A person dances. [free]")  # a dance follow-up
            sim.run_until(lambda: len(sim.results()) == 2, limit=100)
            self.assertEqual(sim.prompts, ["A person dances. [free]"])           # neither was touched
            self.assertTrue(sim.watch.test_pose_armed)
            self.assertEqual([ln for ln in sim.lines if ln.startswith("  TEST: she will stand")], [])

    def test_test_pose_typed_after_this_moves_follow_up_was_written_is_armed_for_the_next_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(label="approach", then=SIT_LINE)
            sim.run_until(lambda: sim.prompts)
            sim.type("/test pose")
            self.assertIn(self.ARMED_LINE, sim.lines)                            # not refused
            self.assertEqual(sim.prompts, [SIT_LINE])                            # and this move's sit was not touched
            sim.run_until(lambda: sim.results(), limit=100)
            self.assertEqual(sim.shadow(), [])
            self.assertTrue(sim.watch.test_pose_armed)

    def test_test_pose_works_for_a_lie_follow_up_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            lie = "A person lies down. @3 >> A person lies on their back."
            sim.start(label="approach", then=lie)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.prompts, [sv.STAND])
            self.assertEqual(sim.shadow(), ["  SHADOW would: pose retry (wrong_pose: expected lying down, Senses says standing)"])

    def test_the_help_texts_name_the_new_usage(self):
        self.assertIn("/test pose [off]", ardy_stream.SUPERVISOR_HELP)
        self.assertIn("before the request", ardy_stream.SUPERVISOR_HELP)
        with open(os.path.join(HERE, "..", "scripts", "ardy_stream.py"), "r", encoding="utf-8") as f:
            src = f.read()
        self.assertIn("/test stall 8  /test pose [off]", src)                     # the start-up line

    def test_recovery_command_sets_and_reports_the_mode(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/recovery on")
            self.assertEqual(sim.watch.mode, "on")
            self.assertIn("  recovery: on", sim.lines)
            sim.type("/recovery off")
            self.assertIn("  recovery: off", sim.lines)
            sim.type("/recovery sideways")
            self.assertEqual(sim.watch.mode, "off")
            self.assertIn("usage: /recovery off|shadow|on", sim.out.getvalue())


class TestPoseOnlyForAMoveThatStarted(unittest.TestCase):
    """27 Nov (stream log 17:57:41.750-17:58:04.292, prompter log 44-48): "/test pose" was armed, then "go sit in the chair" came; its approach was
    refused ("10.6 m is farther than the limit of 8 m"), so no move started and there was no move id, yet the follow-up (turn, stand, sit) was
    written and the armed test fired on it ("TEST: she will stand instead of 'A person turns on the spot to face the o'"): nothing could be
    judged and the test was spent. It now fires only for a move that started (a move id), and the line names the sit wording it replaced."""
    CHAIR_LINE = ("A person turns on the spot to face the other way. @4 >> A person stands upright. | then=A person sits down. @3 >> "
                  "A person sits in a chair.")
    CHAIR_SIT = "A person sits down. @3 >> A person sits in a chair."
    STAYS = "  TEST: /test pose stays armed: that request started no move"

    def refuse(self, sim, then=None):
        """The logged request: an approach through a staging point whose path (10.6 m) is farther than the driver's limit (8 m), with a follow-up."""
        sim.state.after_move = then or self.CHAIR_LINE
        sim.state.approach_req = (0.0, 10.6, 0.0, "approach")
        sim.state.approach_via = [(0.0, 5.0)]
        sim.step(2)

    def test_the_logged_case_leaves_the_test_armed_and_writes_the_follow_up_as_it_is(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            self.refuse(sim)
            self.assertEqual([ln for ln in sim.lines if "approach refused" in ln].__len__(), 1)      # the refusal is the movement code's, unchanged
            self.assertEqual(sim.starts(), [])                                                       # no move started
            self.assertEqual(sim.prompts, [self.CHAIR_LINE])                                         # written as it is
            self.assertTrue(sim.watch.test_pose_armed)
            self.assertEqual([ln for ln in sim.lines if ln.startswith("  TEST: she will stand")], [])
            self.assertEqual(sim.lines.count(self.STAYS), 1)                                         # and one readable line says so
            self.assertEqual(sim.shadow(), [])
            assert_clean(self, sim)

    def test_the_next_real_move_with_a_sit_follow_up_fires_it_once_and_names_the_sit_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            self.refuse(sim)
            sim.start(label="approach", then=self.CHAIR_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            fired = [ln for ln in sim.lines if ln.startswith("  TEST: she will stand")]
            self.assertEqual(fired, [f"  TEST: she will stand instead of '{self.CHAIR_SIT}' (simulated wrong pose)"])
            self.assertEqual(sim.prompts, [self.CHAIR_LINE, sv.STAND])                               # the refused request's line as it was, then the stand
            self.assertFalse(sim.watch.test_pose_armed)                                              # used up
            self.assertEqual(sim.shadow(), ["  SHADOW would: pose retry (wrong_pose: expected sitting or crouching, Senses says standing)"])
            self.assertEqual(sim.lines.count(self.STAYS), 1)                                         # not said again at the move that fired it
            assert_clean(self, sim)

    def test_a_move_that_never_started_leaves_it_armed_in_every_mode(self):
        for mode in ("off", "shadow", "on"):
            with tempfile.TemporaryDirectory() as tmp:
                sim = Sim(tmp, mode=mode)
                sim.type("/test pose")
                self.refuse(sim, then=SIT_LINE)
                self.assertEqual(sim.prompts, [SIT_LINE], mode)
                self.assertTrue(sim.watch.test_pose_armed, mode)
                self.assertEqual(sim.rungs(), [], mode)

    def test_a_request_with_no_sit_or_lie_follow_up_says_nothing_about_the_armed_test(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            self.refuse(sim, then="A person dances. [free]")
            self.assertTrue(sim.watch.test_pose_armed)
            self.assertNotIn(self.STAYS, sim.lines)                                                  # nothing would have fired: no line

    def test_when_it_is_not_armed_nothing_is_said(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            self.refuse(sim)
            self.assertEqual(sim.prompts, [self.CHAIR_LINE])
            self.assertNotIn(self.STAYS, sim.lines)

    def test_the_watch_itself_fires_only_with_a_move_id(self):
        w = sv.Watch("shadow", log=lambda t: None)
        w.test_pose_armed = True
        self.assertEqual(w.followup_line(SIT_LINE), SIT_LINE)                    # no move id: untouched
        self.assertTrue(w.test_pose_armed)
        self.assertEqual(w.followup_line(SIT_LINE, move_id="m4"), sv.STAND)
        self.assertFalse(w.test_pose_armed)

    def test_a_lie_follow_up_after_a_turn_names_the_lie_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.type("/test pose")
            line = "A person turns around. @4 >> A person stands upright. | then=A person lies down. @3 >> A person lies on their back."
            sim.start(label="approach", then=line)
            sim.run_until(lambda: sim.results(), limit=100)
            self.assertIn("  TEST: she will stand instead of 'A person lies down. @3 >> A person lies on their back.' (simulated wrong pose)", sim.lines)


class PoseLadder(unittest.TestCase):
    """The pose retry and L3 for a wrong pose (decision D2), recovery on."""

    def test_a_sit_that_works_the_second_time_ends_done_with_one_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", ignore_sits=1)
            sim.start(label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.prompts, [SIT_LINE, SIT_LINE])                   # the same wording once more, nothing else
            self.assertEqual(sim.rungs(), ["pose retry"])
            self.assertRegex(sim.results()[0], r"done, 0\.\d\d m from the goal, 1 retry$")
            self.assertEqual(sim.body_file()["move"]["retries"], 1)
            assert_clean(self, sim)

    def test_a_sit_that_never_happens_runs_pose_retry_then_L3_then_L4_standing(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on", obeys_sit=False)
            sim.start(label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
            self.assertEqual(sim.rungs(), ["pose retry", "L3", "L4"])
            self.assertEqual(sim.prompts, [SIT_LINE, SIT_LINE, sv.STAND])         # the pose retry ran once; L3 wrote the stand wording
            self.assertIn("  MOVE FAILED: approach (move m1): wrong_pose after 2 retries; she is standing", sim.lines)
            self.assertRegex(sim.results()[0], r"gave_up, 0\.\d\d m from the goal, 2 retries$")
            self.assertEqual(sim.body_file()["move"]["state"], "gave_up")
            self.assertEqual(sim.fit.reanchored, 1)
            sim.step(15)
            self.assertEqual(len(sim.results()), 1)
            assert_clean(self, sim)

    def test_a_walk_that_ends_sitting_goes_straight_to_L3_and_is_done_once_she_stands(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="on")
            sim.start(label="approach")
            sim.run_until(lambda: not sim.mover.active)
            sim.pose_word = "sitting or crouching"
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.rungs(), ["L3"])
            self.assertEqual(sim.prompts, [sv.STAND])
            self.assertRegex(sim.results()[0], r"done, 0\.\d\d m from the goal, 1 retry$")
            assert_clean(self, sim)

    def test_an_unclear_pose_never_starts_a_rung(self):
        for word in ("in an unclear pose", "bent over", None):
            with tempfile.TemporaryDirectory() as tmp:
                sim = Sim(tmp, mode="on", obeys_sit=False)
                sim.start(label="approach", then=SIT_LINE)
                sim.run_until(lambda: sim.prompts)
                sim.pose_word = word
                sim.step(sv.POSE_SETTLE_CHUNKS + 3)
                self.assertEqual(sim.recovery(), [], word)
                self.assertEqual(sim.prompts, [SIT_LINE], word)
                self.assertEqual(len(sim.results()), 1, word)

    def test_in_shadow_the_same_wrong_pose_writes_no_prompt_beyond_the_follow_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", obeys_sit=False)
            sim.start(label="approach", then=SIT_LINE)
            sim.step(60)
            self.assertEqual(sim.prompts, [SIT_LINE])
            self.assertEqual(len(sim.shadow()), 1)

    def test_every_rung_writes_only_the_moves_own_wording_or_the_stand_wording(self):
        for obeys in (True, False):
            with tempfile.TemporaryDirectory() as tmp:
                sim = Sim(tmp, mode="on", obeys_sit=obeys)
                sim.start(label="approach", then=SIT_LINE)
                sim.step(80)
                self.assertTrue(set(sim.prompts) <= {SIT_LINE, sv.STAND}, sim.prompts)
                self.assertLessEqual(sim.prompts.count(SIT_LINE), 1 + sv.POSE_RETRY_MAX)


class PoseRetryReachesTheStream(unittest.TestCase):
    """27 Nov, the owner's request: "if the stream drops a prompt line equal to the one in effect, the retry does nothing. Make the retry reach the
    stream, and add a test that shows it does." The line the retry writes goes through the REAL ardy_stream.apply_line (StreamSim), and the
    test asks whether the stream's plan was re-applied, not only whether a line was written.
    Established from the code and these tests (simulated, not seen in a live log): apply_line drops a line whose plan text equals the plan in
    effect, and State.raw() lets go of the plan only once a TIMED first part has played out. So the retry took effect for the usual wordings
    ('A person sits down. @3 >> A person sits in a chair.': the part is over after about 4 chunks, the pose check comes 6 chunks after the
    write) and was dropped for a wording with no timed part, or with a timed part still playing when the pose check came."""

    SINGLE = "A person sits in a chair."                                  # no timed part: the plan equals itself for ever
    LONG = "A person sits down. @8 >> A person sits in a chair."          # about 9 chunks: still playing when the pose check comes (6 chunks)

    def test_the_usual_timed_wording_was_already_restarted_by_the_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="on", ignore_sits=1)
            sim.start(label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.rungs(), ["pose retry"])
            self.assertEqual(sim.took(SIT_LINE), [True, True])            # first write, then the retry: both took effect

    def test_a_wording_with_no_timed_part_is_started_again_by_the_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="on", ignore_sits=1)
            sim.start(label="approach", then=self.SINGLE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.rungs(), ["pose retry"])
            self.assertEqual(sim.took(self.SINGLE), [True, True])         # fails on the 26 Nov code: the second write is dropped as "already doing that"
            self.assertRegex(sim.results()[0], r"done, 0\.\d\d m from the goal, 1 retry$")
            assert_clean(self, sim)

    def test_a_timed_part_that_is_still_playing_when_the_pose_check_comes_is_started_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="on", ignore_sits=1)
            sim.start(label="approach", then=self.LONG)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.rungs(), ["pose retry"])
            self.assertEqual(sim.took(self.LONG), [True, True])
            assert_clean(self, sim)

    def test_the_retry_is_honoured_once_and_the_second_wrong_pose_goes_on_to_the_next_rung(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="on", obeys_sit=False)
            sim.start(label="approach", then=self.SINGLE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
            self.assertEqual(sim.rungs(), ["pose retry", "L3", "L4"])      # D2 unchanged: one retry, then L3, then a clean stop
            self.assertEqual(sim.took(self.SINGLE), [True, True])          # written twice in all, both took effect
            self.assertEqual(sim.took(sv.STAND), [True])
            self.assertIsNone(sim.state.reapply)                           # the request was used up, nothing stays armed
            self.assertIn("  MOVE FAILED: approach (move m1): wrong_pose after 2 retries; she is standing", sim.lines)
            sim.step(20)
            self.assertEqual(sim.took(self.SINGLE), [True, True])          # nothing wrote it a third time
            assert_clean(self, sim)

    def test_an_ordinary_equal_line_is_still_dropped(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="on")
            for line in (self.SINGLE, SIT_LINE):
                with contextlib.redirect_stdout(sim.out):
                    first = ardy_stream.apply_line(sim.streamer, sim.state, line, DT, 2.0, "file")
                    again = ardy_stream.apply_line(sim.streamer, sim.state, line, DT, 2.0, "file")   # the prompter writes it once more
                self.assertEqual((first, again), (True, False), line)
                sim.state.take()
            # a request for one wording never licenses another, and a request that has gone stale is ignored
            with contextlib.redirect_stdout(sim.out):
                self.assertTrue(ardy_stream.apply_line(sim.streamer, sim.state, self.SINGLE, DT, 2.0, "file"))   # the plan in effect is now SINGLE
                self.assertFalse(ardy_stream.apply_line(sim.streamer, sim.state, self.SINGLE, DT, 2.0, "file"))
                sim.state.reapply = (self.SINGLE, time.time())
                self.assertTrue(ardy_stream.apply_line(sim.streamer, sim.state, self.SINGLE, DT, 2.0, "file"))
                self.assertIsNone(sim.state.reapply)
                sim.state.reapply = (self.SINGLE, time.time())
                self.assertTrue(ardy_stream.apply_line(sim.streamer, sim.state, "A person sits on a chair.", DT, 2.0, "file"))   # another wording: applied as always
                self.assertIsNone(sim.state.reapply)                        # ... and the request is used up either way
                self.assertFalse(ardy_stream.apply_line(sim.streamer, sim.state, "A person sits on a chair.", DT, 2.0, "file"))
                sim.state.reapply = ("A person sits on a chair.", time.time() - 60)
                self.assertFalse(ardy_stream.apply_line(sim.streamer, sim.state, "A person sits on a chair.", DT, 2.0, "file"))

    def test_shadow_still_acts_on_nothing(self):
        for obeys in (True, False):
            with tempfile.TemporaryDirectory() as tmp:
                sim = StreamSim(tmp, mode="shadow", obeys_sit=obeys)
                sim.start(label="approach", then=self.SINGLE)
                sim.step(60)
                self.assertEqual(sim.applied, [(self.SINGLE, True)])        # the follow-up only; no retry, no stand wording
                self.assertIsNone(sim.state.reapply)

    def test_test_pose_keeps_its_documented_behaviour_with_the_stream_in_the_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="shadow")
            sim.start(label="approach", then=self.SINGLE)
            sim.step(1)
            sim.type("/test pose")
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.applied, [(sv.STAND, False)])              # the stand wording equals the plan in effect: dropped, as before
            self.assertEqual(sim.recovery(), [])
            self.assertIsNone(sim.state.reapply)


class PoseSettleStartsWithTheSitWording(unittest.TestCase):
    """FIX 1, 27 Nov (the owner, after sitting 1). The stream log of 27 Nov 16:32:54-16:33:02 (move m4, and the same on m5 and m8; the lies m6, m7,
    m12): the world link wrote the whole after-move line "turn (5 chunks) >> stand | then=sit" at 16:32:54.555, the pose check began counting its
    6 chunks there, the turn used 5 of them, and the verdict came on the first sit chunk (SHADOW wrong_pose 16:32:59.066) although her hips were
    down at 16:33:02.1. The sit wording is only the prompt in effect when the stream writes "next in the sequence" (16:32:58.276). The count
    must start there. Simulated through the real ardy_stream.State, apply_line and advance_sequence."""

    TURN = "A person turns on the spot to face the other way. @4 >> A person stands upright."
    LINE = TURN + " | then=" + SIT_LINE

    def run_sit(self, tmp, **kw):
        sim = StreamSim(tmp, **kw)
        sim.start(label="approach", then=self.LINE)
        self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
        return sim

    def test_a_follow_up_with_a_turn_first_gives_no_wrong_pose_when_the_sit_arrives_within_the_settle_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.run_sit(tmp, mode="shadow", sit_lag=5)             # she is sitting 5 chunks after the sit wording took effect (< 6)
            self.assertEqual(len(sim.seq_at), 1)                           # the sit part was written by the stream, once
            self.assertEqual(sim.shadow(), [])                             # fails on the 26 Nov code: wrong_pose during the turn
            self.assertEqual(sim.body_file()["move"]["verdict"], "done")
            self.assertEqual(len(sim.results()), 1)
            assert_clean(self, sim)

    def test_a_real_failure_after_a_turn_still_gives_wrong_pose_once_and_POSE_SETTLE_CHUNKS_after_the_sit_wording(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.run_sit(tmp, mode="shadow", obeys_sit=False)
            self.assertEqual(sim.shadow(), ["  SHADOW would: pose retry (wrong_pose: expected sitting or crouching, Senses says standing)"])
            self.assertEqual(len(sim.seq_at), 1)
            verdict_chunk = sim.when("  SHADOW would")[0][0]
            self.assertEqual(verdict_chunk - sim.seq_at[0], sv.POSE_SETTLE_CHUNKS)     # six chunks of the sit wording, not of the turn
            self.assertEqual(sim.body_file()["move"]["verdict"], "wrong_pose")
            sim.step(25)
            self.assertEqual(len(sim.shadow()), 1)                         # once
            self.assertEqual(len(sim.results()), 1)
            assert_clean(self, sim)

    def test_a_follow_up_with_no_turn_counts_from_the_write_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="shadow", obeys_sit=False)
            sim.start(label="approach", then=SIT_LINE)
            sim.run_until(lambda: sim.shadow(), limit=150)
            wrote = sim.when("  after the walk:")[0][0]
            self.assertEqual(sim.seq_at, [])                               # no sequence: nothing was queued
            self.assertEqual(sim.when("  SHADOW would")[0][0] - wrote, sv.POSE_SETTLE_CHUNKS)

    def test_a_pose_retry_that_writes_the_turn_again_is_counted_from_its_sit_wording_too(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.run_sit(tmp, mode="on", ignore_sits=1, sit_lag=3)   # the first sit is not obeyed, the retry's is
            self.assertEqual(sim.rungs(), ["pose retry"])                  # no L3 stand: the retry's own turn did not raise a second verdict
            self.assertRegex(sim.results()[0], r"done, 0\.\d\d m from the goal, 1 retry$")
            self.assertEqual(len(sim.seq_at), 2)
            assert_clean(self, sim)

    def test_a_queued_command_line_is_not_the_sit_wording(self):
        """Stream log 16:33:54.399: "next in the sequence: /approach ... | then=<turn> | then=<sit>" is a MOVE command that carries the sit
        further on; it must not start the settle count of an older result that waits for its own sit wording."""
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="shadow")
            sim.start(label="approach", then=self.LINE)
            sim.run_until(lambda: sim.prompts)
            self.assertTrue(sim.watch.awaiting_seq)
            sim.watch.sequence_next("/approach 0.0 -0.96 0 | via=0.0,-0.11 | then=" + SIT_LINE, in_worker=True)
            self.assertTrue(sim.watch.awaiting_seq)                            # still waiting for the sit wording itself
            self.assertFalse(sim.watch.sup.pose_pending)

    def test_a_sequence_that_is_never_written_does_not_hold_the_result_for_ever(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = StreamSim(tmp, mode="shadow")
            sim.start(label="approach", then=self.LINE)
            sim.run_until(lambda: sim.prompts)
            sim.state.after_plan = None                                    # something replaced the queued sit part
            sim.step(sv.KEEP_MAX_CHUNKS + 8)
            self.assertEqual(len(sim.results()), 1)
            self.assertEqual(sim.shadow(), [])


class FaceStep(unittest.TestCase):
    """FIX 4, 27 Nov (the owner, after sitting 1). Stream log 16:41:13-16:41:20 (move m9) and 16:41:38 on (m10): the social-facing step (label
    "face", go_to_vam(..., "face"): one pace toward you so she faces you) was judged for place: "SHADOW would: L2 (wrong_place: ended 1.11 m
    from the goal)" and "MOVE result: face (move m9): missed, 1.11 m". The step is about facing, not about where she ends: it still gets its
    MOVE start / MOVE result pair and the miss is still printed, but no place verdict, no SHADOW line and no rung."""

    def run_face(self, tmp, mode):
        sim = Sim(tmp, mode=mode, screen_offsets=(1.1,))                    # the frame link puts her 1.1 m off, as m9 (1.11 m; the sim's walk ends 1.16 m off)
        self.assertTrue(sim.start(vz=3.0, stop=0.5, label="face"))            # stop > 0 as _social_facing asks (dist - step)
        self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
        return sim

    def test_a_face_step_that_ends_1_1_m_off_is_reported_without_a_place_verdict_in_shadow(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.run_face(tmp, "shadow")
            self.assertEqual(sim.shadow(), [])                                # no "SHADOW would"
            self.assertEqual(sim.results(), ["  MOVE result: face (move m1): done, 1.16 m from the goal (a step to face you: place not judged), 0 retries"])
            self.assertEqual(ids(sim.starts()), ["m1"])
            mv = sim.body_file()["move"]
            self.assertEqual((mv["state"], mv["miss_m"], mv["verdict"], mv["retries"]), ("done", 1.16, "not_judged_for_place", 0))
            self.assertEqual(mv["reason"], "a step to face you: place not judged")
            self.assertIs(sim.body_file()["busy"], False)
            assert_clean(self, sim)

    def test_a_face_step_gets_no_rung_with_recovery_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.run_face(tmp, "on")
            self.assertEqual(sim.recovery() + sim.shadow(), [])
            self.assertEqual(len(sim.gotos), 1)                               # no re-plan, no correction step
            self.assertEqual(sim.prompts, [])
            self.assertEqual(sim.watch.ladder.retries, 0)
            self.assertRegex(sim.results()[0], r"done, 1\.16 m from the goal \(a step to face you: place not judged\), 0 retries$")
            assert_clean(self, sim)

    def test_the_record_says_the_same_with_the_supervisor_off(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.run_face(tmp, "off")
            self.assertRegex(sim.results()[0], r"done, 1\.16 m from the goal \(a step to face you: place not judged\), 0 retries$")
            self.assertIsNone(sim.body_file()["move"]["verdict"])             # verdicts are the supervisor's: none while it is off

    def test_an_approach_that_ends_as_far_off_is_still_judged_for_place(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", screen_offsets=(1.1,))
            sim.start(vz=3.0, stop=0.5, label="approach")
            sim.run_until(lambda: sim.results(), limit=100)
            self.assertEqual(len(sim.shadow()), 1)
            self.assertIn("wrong_place", sim.shadow()[0])
            self.assertIn("missed, 1.16 m from the goal", sim.results()[0])

    def test_a_face_step_that_misses_is_reported_by_move_result_as_done_with_the_miss_shown(self):
        res = sx.move_result({"label": "face", "goal_vam": (0.0, 2.5), "id": "m9", "retries": 0}, {"x": 0.48, "z": -0.07}, 0)
        self.assertEqual((res["state"], res["miss_m"]), ("done", 2.61))
        self.assertEqual(res["reason"], "a step to face you: place not judged")
        self.assertEqual(sx.result_line(res), "  MOVE result: face (move m9): done, 2.61 m from the goal (a step to face you: place not judged), 0 retries")
        none = sx.move_result({"label": "face", "goal_vam": (0.0, 2.5), "id": "m9", "retries": 0}, None, 0)
        self.assertEqual(none["state"], "unknown")                           # no position: still unknown, as for every move


class FirstGoalKept(unittest.TestCase):
    """FIX 8, record half, 27 Nov (sitting 1, stream log 1239-1295, move m15 "sit down in the chair"; prompter log
    C:\\VaMRT\\logs\\prompter_20261127_162002.log line 144). The chair was reached (16:54:46.149, 0.04 m), the person was 8.0 m away, the
    approach took a further leg toward her (behind her: a turn first), and the sit follow-up was written while that turn was pending. Each
    leg's go_to_vam overwrote the move's goal with its own, and the republished move had then=None: m15 was judged "done, 0.03 m" against the
    last leg's point near the owner and no pose was expected. A move now keeps the goal of its first leg (the request's target) and its follow-up
    across correction steps and further legs, and the record is judged against them. Which legs are walked is not changed here.
    The first goal is kept for a move that has a follow-up (a seat, a bed: a fixed point). A plain approach to a person keeps re-aiming at where
    the person is (plan 02-06: judged by the point she was sent to, never by the distance to the person), so there the leg's goal is judged."""

    def m15(self, tmp, mode="shadow"):
        sim = Sim(tmp, mode=mode, obeys_sit=False)                     # Senses keeps saying "standing", as in the log
        sim.user_xz = (0.0, -6.0)                                       # the person is behind her, 8 m from the chair
        self.assertTrue(sim.start(vx=0.0, vz=2.0, stop=0.0, label="approach", then=SIT_LINE, legs=2, user=(0.0, 2.0)))
        self.assertTrue(sim.run_until(lambda: sim.results(), limit=200))
        return sim

    def test_a_second_leg_that_goes_elsewhere_is_judged_against_the_first_goal(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.m15(tmp)
            self.assertEqual(len(sim.gotos), 2)                          # two legs were walked (not changed here), the second toward the person
            self.assertEqual(ids(sim.starts()), ["m1"])
            self.assertEqual(len(sim.results()), 1)
            self.assertRegex(sim.results()[0], r"^  MOVE result: approach \(move m1\): missed, [78]\.\d\d m from the goal, 0 retries$")
            body = sim.body_file()
            self.assertEqual(body["move"]["goal_vam"], [0.0, 2.0])      # the chair, not the leg near the person
            self.assertEqual((body["move"]["state"], body["move"]["verdict"], body["busy"]), ("missed", "wrong_place", False))
            self.assertGreater(body["move"]["miss_m"], 7.0)
            self.assertEqual(len(sim.shadow()), 1)
            self.assertRegex(sim.shadow()[0], r"^  SHADOW would: L2 \(wrong_place: ended [78]\.\d\d m from the goal\)$")
            assert_clean(self, sim)

    def test_the_expected_pose_survives_the_further_leg(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", obeys_sit=False)
            sim.user_xz = (0.0, -6.0)
            sim.start(vx=0.0, vz=2.0, stop=0.0, label="approach", then=SIT_LINE, legs=2, user=(0.0, 2.0))
            self.assertEqual(sim.watch.cur["expected"], "sitting or crouching")
            self.assertTrue(sim.run_until(lambda: len(sim.gotos) == 2 and sim.mover.active, limit=100))
            self.assertIsNone(sim.state.after_move)                      # the sit was written while the second leg waited for its turn
            self.assertIn(SIT_LINE, sim.prompts)
            sim.step(2)
            cur = sim.watch.cur
            self.assertEqual((cur["id"], cur["expected"], cur["then"]), ("m1", "sitting or crouching", SIT_LINE))   # fails on the 26 Nov code: standing, None
            self.assertEqual(sim.watch.sup.expected_pose, "sitting or crouching")
            self.assertTrue(sim.watch.has_followup("m1"))
            self.assertEqual(sim.watch.then_for("m1"), SIT_LINE)

    def test_a_single_leg_move_is_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=3.0, label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.body_file()["move"]["goal_vam"], [0.0, 3.0])
            self.assertEqual(sim.shadow() + sim.back(), [])
            self.assertRegex(sim.results()[0], r"^  MOVE result: approach \(move m1\): done, 0\.[01]\d m from the goal, 0 retries$")
            self.assertEqual(ids(sim.starts()), ["m1"])
            self.assertEqual(ids(sim.results()), ["m1"])

    def test_a_correction_step_keeps_the_first_goal_and_the_follow_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", screen_offsets=(0.6, 0.0))      # the first walk ends 0.6 m off on screen: the one correction step
            sim.start(vz=3.0, label="approach", then=SIT_LINE)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=150))
            self.assertEqual(len(sim.gotos), 2)
            self.assertEqual(sim.body_file()["move"]["goal_vam"], [0.0, 3.0])
            self.assertEqual(sim.watch.cur["expected"], "sitting or crouching")
            self.assertEqual(ids(sim.starts()), ["m1"])
            self.assertEqual(len(sim.results()), 1)
            assert_clean(self, sim)

    def test_a_plain_approach_to_a_person_is_still_judged_against_the_leg_it_ended(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.user_xz = (0.0, -6.0)
            self.assertTrue(sim.start(vx=0.0, vz=2.0, stop=0.0, label="approach", legs=2, user=(0.0, 2.0)))     # no follow-up: not a placed move
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=200))
            self.assertEqual(len(sim.gotos), 2)
            self.assertRegex(sim.results()[0], r"^  MOVE result: approach \(move m1\): done, 0\.\d\d m from the goal, 0 retries$")
            self.assertEqual(sim.shadow(), [])
            self.assertEqual(sim.body_file()["move"]["goal_vam"][1], -6.0)

    def test_the_first_goal_is_still_one_start_and_one_result_with_recovery_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = self.m15(tmp, mode="on")
            self.assertEqual(len(sim.results()), 1)
            self.assertEqual(ids(sim.starts()), ["m1"])
            self.assertEqual(sim.body_file()["move"]["goal_vam"], [0.0, 2.0])
            assert_clean(self, sim)


class Robustness(unittest.TestCase):
    def test_a_failing_diagnostic_is_swallowed_once_and_never_reaches_the_worker_thread(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.start(vz=3.0)
            with mock.patch.object(sim.watch.sup, "observe", side_effect=RuntimeError("boom")):
                sim.step(4)                                                      # apply_typed_move must not raise
            warnings = [ln for ln in sim.lines if "WARNING: supervisor before_chunk" in ln]
            self.assertEqual(len(warnings), 1)                                   # once per distinct message
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=60))      # the move itself carried on

    def test_switching_the_supervisor_off_prints_a_result_kept_back_for_the_pose_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow", obeys_sit=False)
            sim.start(label="approach", then=SIT_LINE)
            sim.run_until(lambda: sim.prompts)
            self.assertEqual(sim.results(), [])
            sim.type("/recovery off")
            self.assertEqual(len(sim.results()), 1)

    def test_a_given_up_move_with_no_position_still_has_a_readable_result_line(self):
        res = {"id": "m3", "label": "approach", "goal_vam": [1.0, 2.0], "end_vam": None, "miss_m": None, "retries": 2,
               "state": "gave_up", "reason": "wrong_pose: expected standing, Senses says lying down", "verdict": "wrong_pose"}
        self.assertEqual(sx.result_line(res),
                         "  MOVE result: approach (move m3): gave_up (wrong_pose: expected standing, Senses says lying down), 2 retries")

    def test_without_a_watch_the_world_link_behaves_as_plan_02_06_left_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            sim = Sim(tmp, mode="shadow")
            sim.state.watch = None
            sim.link.watch = None
            sim.start(vz=3.0)
            self.assertTrue(sim.run_until(lambda: sim.results(), limit=100))
            self.assertEqual(sim.shadow(), [])
            self.assertEqual(len(sim.results()), 1)
            self.assertIsNone(sim.body_file()["move"]["verdict"])


if __name__ == "__main__":
    unittest.main()
