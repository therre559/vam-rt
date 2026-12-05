"""supervisor.py - the motion supervisor and the move recovery ladder (v62 phase 2, plan 02-07, MOV-05 and MOV-06).

Design: the project working notes (02-07-PLAN.md). While a move the world link started is running, the stream's worker gives this
module each chunk's position; it says whether she is making progress, stalled, going in circles, jumped, or ran past the move
driver's own time limit, and at the end whether she is in the wrong place or the wrong pose. In the default mode "shadow" it only
PRINTS what it would do ("  SHADOW would: L2 (stall: ...)") and acts on nothing; with "on" (launch flag --recovery on, or the typed
command /recovery on) it climbs a ladder for the move in progress only and always ends in a clean stop (decision D3).

Every threshold below is a STARTING VALUE with its reason beside it, pending the watched sitting (edge probe E14: no failed move
appears in the 22-24 Nov logs, so there is nothing to fit them to; the seven logged endings missed by 0.02-0.16 m). Plan 02-12 reads
the SHADOW lines of sitting 1 and corrects whatever raised a false alarm.

Threads: the stream's worker thread feeds chunks (Watch.before_chunk, Watch.idle_chunk, Watch.hold_active); the world link's thread
judges the end of a move and carries out every rung that moves her (it polls every 0.3 s). Everything shared sits behind Watch.lock.
This module imports nothing from stream_extras (stream_extras imports this one), so a test can run it alone.
"""
import math
import re
import threading
from collections import deque

STALL_CHUNKS = 5          # chunks with no progress while the driver is MOVING before it is a stall: 5 x 0.89 s = about 4.5 s, longer than the 1-2 chunks she needs to get going from a standstill (22 Nov 14:48 log)
PROGRESS_M = 0.05         # metres closer to the goal than the best so far counts as progress (a walk covers about 0.7 m per chunk, so this only ignores wobble)
LOOP_WINDOW = 8           # chunks over which travel is added up for the loop test (about 7 s)
LOOP_TRAVEL_M = 0.8       # she moved this far in the window (not frozen) yet got no closer to the goal: a loop, not a stall
# A JUMP is a position change in ONE chunk that the chunk's own motion does not account for (a teleport, a re-placement); the BVH Player's own
# "jumps" counter rising is a second, independent trigger. It is NOT "a fast chunk": 27 Nov 17:55:41 (stream log 17:55:41.093, move m3, a "come
# here" with a second leg) a normal walk was called a jump because the old fixed limit (0.8 m) was below what one walking chunk can cover: the
# driver asked for 0.7 m/s (0.56 m per 0.8 s chunk) and the model walked about 1.2 m/s for that chunk (the next log line: "motion 1.19 m/s"),
# which moved her 0.91 m, then 0.89 m the chunk after, and "SHADOW: back to progress" came a second later. In mode "on" that false verdict is
# rung L3 (stop and re-anchor) in the middle of a good walk. So the step is compared with what the chunk's own motion accounts for:
#   explained = chunk speed (the worker's joint_speed, m/s of motion) x chunk seconds (motion seconds, 0.8 at --chunk-seconds 0.8)
#   jump when step > explained x JUMP_MARGIN + JUMP_SLACK_M
# The step is her ARDY position (stream's root_pose, before each worker chunk) against the one at the chunk before, so it is one chunk of
# motion; the chunk's mean joint speed times its seconds is at least as large as the root's travel in it (27 Nov: 1.19 m/s x 0.8 s = 0.95 m for
# 0.89-0.91 m of travel, a ratio of 0.94), so a margin of 1.25 plus a slack of 0.3 m is above every logged walking chunk and far below a real
# discontinuity (a 3 m step in a 0.7 m/s chunk explains 0.56 m). A small real jump inside a walking chunk (under about 0.5 m) is not seen by
# this test: the Player's counter is what sees those.
JUMP_MARGIN = 1.25        # x what the chunk's own motion accounts for: the root's travel is at most the mean joint speed x seconds (27 Nov 17:55:41: 0.94 of it), this leaves room for the rest
JUMP_SLACK_M = 0.30       # metres added on top (27 Nov 17:55:41): a stride-sized allowance for the chunk's measurement, so a slow chunk is not flagged for a few cm
# Used only when the chunk's motion is not known (no joint_speed, or a caller that does not pass it): the most one chunk of walking can cover.
# 27 Nov 17:55:41: 0.91 m was a normal walking chunk (so the old 0.8 was wrong); 22 Nov 14:59: text walks of 1.2-1.3 m/s (1.0 m per 0.8 s chunk); the
# driver's own top speed (/speed cap 1.6 m/s) is 1.28 m per chunk. 1.5 m is above all of those; a discontinuity larger than that is still caught, a smaller one only by the Player's counter.
JUMP_FIXED_M = 1.5        # metres in ONE chunk with no motion reading (27 Nov 17:55:41: 0.91 m was a walk; the driver's top speed covers 1.28 m)
POSE_SETTLE_CHUNKS = 6    # chunks (about 5 s) for a sit or lie to finish after its wording was written, before Senses' pose word is compared
MISS_DONE_M = 0.30        # metres: a miss above this is wrong_place; the same number as stream_extras.MISS_DONE_M (a test pins them equal)
KEEP_MAX_CHUNKS = 40      # chunks (about 35 s) a result is kept back for the pose check; after that it is printed as it stands (the follow-up was never written)
TEST_STALL_DEFAULT = 8    # /test stall N: chunks held when N is not typed (see the plan's worked numbers: one re-plan)
TEST_STALL_MAX = 40       # /test stall N: the most chunks one hold may last (30 runs the whole ladder out; more only waits)
L2_MAX = 2                # re-plans per move (plan decision D3: a bounded ladder, never an endless retry)
POSE_RETRY_MAX = 1        # times the move's own follow-up wording is written once more per move
L3_MAX = 1                # stop-and-re-anchor rungs per move

STAND = "A person stands upright."
MODES = ("off", "shadow", "on")
VERDICTS = ("progress", "stall", "loop", "jump", "deadline", "done", "wrong_place", "wrong_pose", "unknown")
# also written, never counted: "not_judged_for_place" - the end of a social-facing step ("face"), which is about facing and gets no place verdict (27 Nov)
FAULTS = ("stall", "loop", "jump", "deadline", "wrong_place", "wrong_pose")
# the words Senses' ClassifyPose writes into vamrt_world.json ("bent over" and "in an unclear pose" also exist and are never acted on)
POSE_WORDS = ("standing", "sitting or crouching", "lying down")
RUNG_WORDS = {
    "L1": "one correction step to the exact spot",
    "L2": "re-plan from where she is to the same goal",
    "L3": "stop her, stand her up and re-anchor the frame",
    "L4": "give up with a clean stop",
    "pose retry": "write the move's own follow-up wording once more",
}

_POSE_KEY = re.compile(r"\b(?:(?P<sit>sit|sits|sitting)|(?P<lie>lie|lies|lay|lays|lying)|(?P<stand>stand|stands|standing))\b", re.I)


def expected_pose_for(then_line):
    """The pose word Senses should report once a move's follow-up wording has played: "standing" for no follow-up or a stand wording,
    "sitting or crouching" for a sit wording, "lying down" for a lie wording, None (no pose check) for anything else (a dance ...).
    A line with several parts counts the LAST pose word in it: "sits down >> stands up" ends standing."""
    if then_line is None or not str(then_line).strip():
        return "standing"
    found = None
    for m in _POSE_KEY.finditer(str(then_line)):
        found = m
    if found is None:
        return None
    if found.group("sit"):
        return "sitting or crouching"
    if found.group("lie"):
        return "lying down"
    return "standing"


def retries_text(n):
    """The count as the MOVE result line words it: "1 retry", "3 retries"."""
    return "1 retry" if n == 1 else f"{n} retries"


def failed_line(label, move_id, verdict, retries, standing=False):
    """The line the ladder's last rung (L4) prints, before the move's one MOVE result line."""
    return (f"  MOVE FAILED: {label} (move {move_id}): {verdict} after {retries_text(retries)}; "
            + ("she is standing" if standing else "she stays where she is"))


def rung_for(verdict, history, has_followup=False, l1_available=False):
    """The rung the ladder takes next for `verdict`, given the rungs already asked for in `history` (a list of "L1", "L2", "L3", "L4",
    "pose retry"). Caps per move: L2 x2, pose retry x1, L3 x1, L1 once (the existing correction step). Always ends in L4.
      stall, loop, deadline (mid-walk): L2, L2, L3, L4
      jump (her place on screen can no longer be trusted): L3 first, then L2 while its two are not used up, then L4
      wrong_place (end of the walk): L1 where the existing code takes its correction step, else L2 (x2), then L4
      wrong_pose: the pose retry (only for a move with a sit or lie follow-up), then L3, then L4"""
    n1, n2, n3, npose = (history.count(r) for r in ("L1", "L2", "L3", "pose retry"))
    if verdict == "wrong_pose":
        if has_followup and npose < POSE_RETRY_MAX:
            return "pose retry"
        return "L3" if n3 < L3_MAX else "L4"
    if verdict == "wrong_place":
        if l1_available and n1 < 1:
            return "L1"
        return "L2" if n2 < L2_MAX else "L4"
    if verdict == "jump":
        if n3 < L3_MAX:
            return "L3"
        return "L2" if n2 < L2_MAX else "L4"
    if n2 < L2_MAX:
        return "L2"
    return "L3" if n3 < L3_MAX else "L4"


class Ladder:
    """The rungs used for ONE move id. One counting rule, used by every line, file and test: retries = the rungs that ACTED on her for
    that move (L1, L2, the pose retry, L3). L4 only ends the move and is never counted. `attempts` is what the caps count (a rung that was
    asked for but could not act still uses up its place, so a refused rung cannot repeat for ever); in shadow it holds what the ladder
    WOULD have done, so a later fault in the same move shows the next rung."""

    def __init__(self, move_id):
        self.move_id = move_id
        self.attempts = []
        self.acted = []

    @property
    def retries(self):
        return len(self.acted)

    def next(self, verdict, has_followup=False, l1_available=False):
        return rung_for(verdict, self.attempts, has_followup, l1_available)

    def use(self, rung):
        self.attempts.append(rung)

    def act(self, rung):
        """The rung really acted on her (counted as a retry unless it is L4)."""
        if rung != "L4":
            self.acted.append(rung)


class MoveSupervisor:
    """What the chunks of one move say. start() names the move, observe() is called once per chunk while the move driver is moving, finish()
    at the end of the walk and finish_pose() once per chunk after the follow-up wording was written. `counts` has how often each verdict began."""

    def __init__(self, enabled=True):
        self.enabled = enabled
        self.counts = {v: 0 for v in VERDICTS}
        self.move_id = None
        self.goal = None
        self.expected_pose = None
        self.verdict = "progress"
        self.detail = ""
        self.pose_pending = False
        self._pose_wait = 0
        self._walk()

    def _walk(self):
        self.best = None                       # the closest she has been to the goal since the counters last started
        self.stall_n = 0                       # chunks without PROGRESS_M of progress
        self.points = deque(maxlen=LOOP_WINDOW + 1)
        self.last = None
        self.last_jumps = None
        self.deadline = False                  # the driver's own time limit passed (stays set until the counters restart)

    def start(self, move_id, goal_xz, expected_pose=None):
        """A move (or a new goal of the same move: a leg, a correction step, a re-plan) begins; the counters start from zero."""
        self.move_id = move_id
        self.goal = (float(goal_xz[0]), float(goal_xz[1]))
        self.expected_pose = expected_pose
        self.verdict, self.detail = "progress", ""
        self.pose_pending, self._pose_wait = False, 0
        self._walk()

    def restart_counters(self):
        """After a rung: the fault counters start again from zero, so the next rung comes no sooner than STALL_CHUNKS chunks later."""
        self.verdict, self.detail = "progress", ""
        self._walk()

    def _set(self, verdict, detail=""):
        if verdict != self.verdict:
            self.counts[verdict] = self.counts.get(verdict, 0) + 1
        self.verdict, self.detail = verdict, detail
        return verdict

    def observe(self, pos_xz, driver_state, deadline_passed=False, player_jumps=None, chunk_speed=None, chunk_seconds=None):
        """One chunk of the move: her position (ARDY metres, the end of the last chunk), the move driver's state ("moving", "settling",
        "braking", "idle"), whether the driver's own deadline had passed, the BVH Player's "jumps" counter (None when unknown), and the motion of
        the chunk that brought her here: its mean joint speed `chunk_speed` (m/s, the worker's joint_speed) and its length `chunk_seconds`
        (seconds of motion); both None when unknown, which means the fixed limit JUMP_FIXED_M. Returns progress, stall, loop, jump or deadline."""
        if not self.enabled or self.goal is None:
            return self.verdict
        x, z = float(pos_xz[0]), float(pos_xz[1])
        step = math.hypot(x - self.last[0], z - self.last[1]) if self.last is not None else 0.0
        jumped_player = (player_jumps is not None and self.last_jumps is not None and player_jumps > self.last_jumps)
        self.last, self.last_jumps = (x, z), (player_jumps if player_jumps is not None else self.last_jumps)
        dist = math.hypot(self.goal[0] - x, self.goal[1] - z)
        explained = None                                      # the metres the chunk's own motion accounts for (None: not known)
        if (chunk_speed is not None and chunk_seconds is not None and math.isfinite(chunk_speed) and math.isfinite(chunk_seconds)
                and chunk_speed >= 0.0 and chunk_seconds > 0.0):
            explained = float(chunk_speed) * float(chunk_seconds)
        limit = JUMP_FIXED_M if explained is None else explained * JUMP_MARGIN + JUMP_SLACK_M
        discontinuity = step > limit
        if discontinuity or jumped_player:
            self.best, self.stall_n = dist, 0                 # the baseline moves with her: no stall is counted across a jump
            self.points.clear()
            self.points.append((x, z))
            if not discontinuity:
                return self._set("jump", "the BVH Player reports a clip that started far from where the last one ended")
            return self._set("jump", f"her position jumped {step:.2f} m in one chunk; " + (
                f"its own motion accounts for {explained:.2f} m" if explained is not None
                else f"no motion reading for it, fixed limit {JUMP_FIXED_M:g} m"))
        if deadline_passed:
            self.deadline = True
        if self.deadline:
            return self._set("deadline", f"the move's own time limit passed, {dist:.2f} m to go")
        if driver_state != "moving":                          # settling on arrival, or braking (her own /stop, or the driver's): nothing to judge
            self.points.clear()
            self.points.append((x, z))
            return self._set("progress")
        self.points.append((x, z))
        if self.best is None or dist < self.best - PROGRESS_M:
            self.best, self.stall_n = dist, 0
            self.points.clear()
            self.points.append((x, z))
            return self._set("progress")
        self.stall_n += 1
        if self.stall_n < STALL_CHUNKS:
            return self._set("progress")
        pts = list(self.points)[-(min(self.stall_n, LOOP_WINDOW) + 1):]
        travel = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))
        if travel >= LOOP_TRAVEL_M:
            return self._set("loop", f"moved {travel:.2f} m in {len(pts) - 1} chunks but no closer, {dist:.2f} m to go")
        return self._set("stall", f"no progress for {self.stall_n} chunks, {dist:.2f} m to go")

    def finish(self, end_xz, pose, miss_m):
        """The end of the walk, at the world link's judge point. `miss_m` is her distance on screen from the goal (None: no position from
        Senses). Returns done, wrong_place (miss above MISS_DONE_M), wrong_pose (only for a move that should end STANDING: a sit or lie
        follow-up is checked later, by finish_pose, once its wording has played) or unknown (no position: no verdict is given)."""
        if miss_m is None:
            return self._set("unknown", "no position from Senses")
        miss = round(float(miss_m), 2)
        if miss > MISS_DONE_M:
            return self._set("wrong_place", f"ended {miss:.2f} m from the goal")
        if self.expected_pose == "standing" and pose in POSE_WORDS and pose != "standing":
            return self._set("wrong_pose", f"expected standing, Senses says {pose}")
        return self._set("done")

    def followup_written(self, extra=0):
        """The follow-up wording (or the stand wording of a rung) was just written: the pose check counts POSE_SETTLE_CHUNKS from here.
        `extra` chunks are added when the chunk the write happened in is still generated from the wording before it (27 Nov: the worker
        writes the sit part of a sequence in the chunk where the turn's last part is still being generated)."""
        self.pose_pending, self._pose_wait = True, POSE_SETTLE_CHUNKS + extra

    def finish_pose(self, pose_word):
        """Called once per chunk while a pose check is pending. None until POSE_SETTLE_CHUNKS chunks have passed; then done (the word equals
        the expected pose), wrong_pose (another of POSE_WORDS) or unknown (any other word, or no world data: no verdict, never acted on)."""
        if not self.pose_pending:
            return None
        self._pose_wait -= 1
        if self._pose_wait > 0:
            return None
        self.pose_pending = False
        if self.expected_pose not in POSE_WORDS or pose_word not in POSE_WORDS:
            return "unknown"
        if pose_word == self.expected_pose:
            return self._set("done")
        return self._set("wrong_pose", f"expected {self.expected_pose}, Senses says {pose_word}")


class Watch:
    """The one place the stream, the world link and the typed commands meet the supervisor (one per stream, state.watch).
    mode off: no supervisor output and no judging (the two typed test commands still work); shadow (default): prints what the ladder
    would do and acts on nothing; on: the ladder acts, for the move in progress only (same move id, same goal)."""

    FAULTS = FAULTS

    def __init__(self, mode="shadow", log=print):
        self.mode = mode if mode in MODES else "shadow"
        self.log = log
        self.lock = threading.RLock()
        self.sup = MoveSupervisor()
        self.ladder = None
        self.cur = None            # the move the world link started: id, label, goal_ardy, then, expected, serial (published by go_to_vam)
        self.link = None
        self.errors = []           # diagnostics that failed and were swallowed (a test asserts this stays empty)
        self._serial = 0
        self._seen = None
        self.shown = "progress"
        self.requests = []         # asks for the world link's thread: {"kind": "fault" | "pose_fault", ...}
        self.hold_left = 0
        self.hold_id = None
        self.hold_pin = None       # the fixed point /test stall stops her on (set by the worker in the hold's first chunk, see ardy_stream.hold_chunk)
        self.test_pose_armed = False
        self.kept = None           # a result held back until the pose check has answered
        self.awaiting_seq = False  # the kept result's sit or lie wording is the queued "then=" part of a sequence that has not been written yet
        self.stopped = set()       # move ids the owner braked herself (/stop): not a fault of the stream, no verdict, no rung
        self.give_up = {}          # move id -> {verdict, detail}: L4 was asked while she was walking; the judge point ends the move
        self.walk_fault = {}       # move id -> the last fault verdict seen while she walked (names the failure at L4)

    # ------------------------------------------------------------------ plumbing
    def attach(self, link):
        self.link = link

    def set_mode(self, mode):
        if mode not in MODES:
            return False
        with self.lock:
            self.mode = mode
            self.shown = "progress"
        self.log(f"  recovery: {mode}")
        if mode == "off":
            self.flush_kept("the supervisor was switched off")      # a result kept back for the pose check must not wait for ever
        return True

    def _guard(self, where, exc):
        """A failing diagnostic must never take the stream's worker thread down: say so once per distinct message and carry on."""
        msg = f"{where}: {type(exc).__name__}: {exc}"
        if msg not in self.errors:
            self.errors.append(msg)
            self.log(f"  WARNING: supervisor {msg} (ignored; the stream carries on)")

    def _ladder_for(self, move_id):
        if self.ladder is None or self.ladder.move_id != move_id:
            self.ladder = Ladder(move_id)
        return self.ladder

    # ------------------------------------------------------------------ the world link publishes and judges
    def move_started(self, goal, goal_ardy, then, new):
        """go_to_vam started (or continued) a move: publish its id, goal in ARDY metres and follow-up wording for the worker."""
        with self.lock:
            self._serial += 1
            self.cur = {"id": goal.get("id"), "label": goal.get("label"), "goal_ardy": (float(goal_ardy[0]), float(goal_ardy[1])),
                        "then": then, "expected": expected_pose_for(then), "serial": self._serial}
            self._ladder_for(self.cur["id"])
            if new:
                self.stopped.discard(self.cur["id"])

    def note_l1(self, move_id):
        """The existing correction step (rung L1) started: it acted on her."""
        with self.lock:
            lad = self._ladder_for(move_id)
            lad.use("L1")
            lad.act("L1")

    def user_stop(self):
        """The owner typed /stop: that move ends however it ends, without a verdict or a rung."""
        with self.lock:
            if self.cur is not None:
                self.stopped.add(self.cur["id"])
            self._end_hold()

    def was_stopped(self, move_id):
        with self.lock:
            return move_id in self.stopped

    def judge(self, goal, end_xz, pose, miss_m):
        """The judge point (world link's thread): the verdict for the end of the walk. Returns (verdict, detail)."""
        with self.lock:
            mid = goal.get("id")
            cur = self.cur if (self.cur is not None and self.cur["id"] == mid) else None
            if self.sup.move_id != mid:                        # the move ended before the worker saw a chunk of it
                self.sup.start(mid, cur["goal_ardy"] if cur else (0.0, 0.0), cur["expected"] if cur else "standing")
            v = self.sup.finish(end_xz, pose, miss_m)
            self.shown = "progress"
            return v, self.sup.detail

    def has_followup(self, move_id):
        """True when the move's follow-up asks for a sit or a lie (the pose is then checked after that wording has played)."""
        with self.lock:
            cur = self.cur
            return bool(cur is not None and cur["id"] == move_id and cur["expected"] in POSE_WORDS and cur["expected"] != "standing")

    def then_for(self, move_id):
        with self.lock:
            cur = self.cur
            return cur["then"] if (cur is not None and cur["id"] == move_id) else None

    def next_rung(self, move_id, verdict):
        with self.lock:
            return self._ladder_for(move_id).next(verdict, has_followup=self.has_followup(move_id))

    def shadow_would(self, move_id, verdict, detail):
        """Shadow: print what the ladder would do, and remember it so the next fault of this move shows the next rung."""
        with self.lock:
            rung = self.next_rung(move_id, verdict)
            self._ladder_for(move_id).use(rung)
            self.log(f"  SHADOW would: {rung} ({verdict}: {detail})")
            return rung

    def say_rung(self, rung, verdict, detail):
        self.log(f"  RECOVERY {rung}: {RUNG_WORDS[rung]} ({verdict}: {detail})")

    def ladder_use(self, move_id, rung):
        """The rung was asked for (it counts against its cap whether or not it could act)."""
        with self.lock:
            self._ladder_for(move_id).use(rung)

    def ladder_act(self, move_id, rung):
        """The rung really acted on her: a retry (never L4)."""
        with self.lock:
            self._ladder_for(move_id).act(rung)

    def retries_for(self, move_id):
        with self.lock:
            return self.ladder.retries if (self.ladder is not None and self.ladder.move_id == move_id) else 0

    def note_walk_fault(self, move_id, verdict):
        """The fault that started the climb while she walked: it names the move's failure if the end of the walk then runs out of rungs."""
        with self.lock:
            self.walk_fault[move_id] = verdict

    def failed_name(self, move_id, verdict):
        """The verdict MOVE FAILED names: a wrong place at the end of a walk that had stalled is reported as the stall."""
        with self.lock:
            if verdict == "wrong_place" and move_id in self.walk_fault:
                return self.walk_fault[move_id]
            return verdict

    def drop_kept(self):
        """The move is being reported now (given up): nothing is kept back for a pose check any more."""
        with self.lock:
            self.kept = None
            self.sup.pose_pending = False
            self.awaiting_seq = False

    def stamp(self, res):
        """Every result the world link reports passes here: the retries count is the ladder's (one counting rule)."""
        with self.lock:
            if self.mode != "off" and self.ladder is not None and self.ladder.move_id == res.get("id"):
                res["retries"] = self.ladder.retries
            return res

    def followup_line(self, line, move_id=None):
        """The world link is about to write the follow-up wording. An armed /test pose swaps in the stand wording, once, for the sit or lie
        follow-up of a move that STARTED (`move_id` is that move's id: the supervisor has a move to judge); the supervisor still expects the
        original pose, so the pose check then reports wrong_pose. 27 Nov: it may have been typed before the request, so a follow-up of another
        kind passes untouched and leaves it armed; and (17:58:04, "go sit in the chair", approach refused as farther than --max-move) a follow-up
        written for a request that started no move (`move_id` None) passes untouched too, leaves it armed and says so: with no move id there is
        nothing to judge and the test would be spent for nothing."""
        with self.lock:
            want = expected_pose_for(line) if line else None
            if self.test_pose_armed and want in POSE_WORDS and want != "standing":
                if move_id is None:
                    self.log("  TEST: /test pose stays armed: that request started no move")
                    return line
                self.test_pose_armed = False
                self.log(f"  TEST: she will stand instead of '{self._pose_wording(line)[:70]}' (simulated wrong pose)")
                return STAND
            return line

    @staticmethod
    def _pose_wording(line):
        """The sit or lie wording of a follow-up line, for the log: the part after the last " | then=" ("turn >> stand | then=sit >> sits"
        names the sit, not the turn before it), else the line itself."""
        text = str(line)
        return (text.rpartition(" | then=")[2] if " | then=" in text else text).strip()

    def _sit_part_is_queued(self, line):
        """True when `line` is a sequence ("<turn ...> | then=<sit or lie wording>") whose then-part is the pose this move expects: the sit or
        lie wording is not the prompt in effect yet, only the turn before it is (the same split apply_line makes)."""
        line = str(line or "")
        if " | then=" not in line or line.lstrip().startswith("/"):
            return False
        want = self.sup.expected_pose
        return want in POSE_WORDS and want != "standing" and expected_pose_for(line.partition(" | then=")[2]) == want

    def followup_written(self, line=None):
        """The world link wrote the move's follow-up. 27 Nov (sitting 1, log 16:32:54-16:33:02, m4/m5/m8 sits and m6/m7/m12 lies): the line
        begins with a 5-chunk turn-around and carries the sit as its "then=" part, which the stream writes only when the turn has played out
        ("next in the sequence"). The settle count therefore does not start here for such a line; sequence_next starts it."""
        with self.lock:
            if self.mode != "off" and self.kept is not None:
                if line is not None and self._sit_part_is_queued(line):
                    self.awaiting_seq = True
                    return
                self.awaiting_seq = False
                self.sup.followup_written()

    def sequence_next(self, line, in_worker=False):
        """The stream wrote the queued next part of a sequence ("next in the sequence", ardy_stream.advance_sequence / apply_line). If it is the
        sit or lie wording this move's pose check was waiting for, the 6-chunk settle count starts now. From the worker the write happens in the
        chunk whose text is still the turn's last part (take() came first), so that chunk is not counted."""
        try:
            with self.lock:
                if str(line).lstrip().startswith("/"):
                    return                    # a queued move command (log 16:33:54.399) carries the sit further on; it is not the wording itself
                if (self.awaiting_seq and self.mode != "off" and self.kept is not None
                        and expected_pose_for(line) == self.sup.expected_pose):
                    self.awaiting_seq = False
                    self.sup.followup_written(extra=1 if in_worker else 0)
        except Exception as e:  # never let a diagnostic take the stream down
            self._guard("sequence_next", e)

    def pose_rung_done(self, line=None):
        """A pose rung acted (wording or stand written): count POSE_SETTLE_CHUNKS again before the pose is compared. `line` is the wording the
        pose retry wrote (the whole follow-up, turn-around included): the count then waits for its sit part as followup_written does."""
        with self.lock:
            if line is not None and self._sit_part_is_queued(line):
                self.sup.pose_pending, self.awaiting_seq = False, True
            else:
                self.awaiting_seq = False
                self.sup.followup_written()
            if self.kept is not None:
                self.kept["chunks"] = 0

    def keep_result(self, res, report):
        """A move with a sit or lie follow-up: its MOVE result waits for the pose check."""
        with self.lock:
            self.kept = {"res": res, "report": report, "chunks": 0}
            self.awaiting_seq = False

    def flush_kept(self, why="", verdict=None):
        """Print the kept result (once), as it stands, with the verdict if one is given."""
        with self.lock:
            k, self.kept = self.kept, None
            self.sup.pose_pending = False
            self.awaiting_seq = False
        if k is None:
            return False
        res = k["res"]
        if verdict is not None and res.get("verdict") != "wrong_place":
            res["verdict"] = verdict
        k["report"](res, self.link._last_pose if self.link is not None else None)
        return True

    def take_requests(self):
        with self.lock:
            out, self.requests = self.requests, []
            return out

    def take_give_up(self, move_id):
        with self.lock:
            return self.give_up.pop(move_id, None)

    def ask_give_up(self, move_id, verdict, detail):
        with self.lock:
            self.give_up[move_id] = {"verdict": verdict, "detail": detail}

    def end_hold(self, why=""):
        with self.lock:
            self._end_hold()

    def _end_hold(self):
        self.hold_pin = None
        if self.hold_left > 0:
            self.hold_left = 0
            self.log("  TEST: hold over")

    # ------------------------------------------------------------------ the stream's worker thread
    def active_move(self, mover):
        """The published move while it is the one the driver is walking (a typed /walk or /goto replaces the goal: then it is not)."""
        with self.lock:
            cur = self.cur
            if cur is None or mover is None or not mover.active:
                return None
            if not mover.braking and math.hypot(mover.goal[0] - cur["goal_ardy"][0], mover.goal[1] - cur["goal_ardy"][1]) > 0.05:
                return None
            return cur

    def before_chunk(self, state, pose, mover, now, expired):
        """Once per chunk while a move runs, before the driver is asked for the chunk's text. Feeds the supervisor; shadow prints, on forwards
        a fault to the world link (which carries out the rung)."""
        try:
            self._before_chunk(state, pose, mover, expired)
        except Exception as e:  # never let a diagnostic take the stream down
            self._guard("before_chunk", e)

    def _before_chunk(self, state, pose, mover, expired):
        if self.mode == "off":
            return
        with self.lock:
            cur = self.active_move(mover)
            if cur is None:
                return
            if self._seen != cur["serial"]:                    # a new goal (first chunk, a leg, a correction step, a re-plan): counters from zero
                self._seen = cur["serial"]
                self.sup.start(cur["id"], cur["goal_ardy"], cur["expected"])
                self.shown = "progress"
            if cur["id"] in self.stopped:
                return
            obs_state = "braking" if mover.braking else mover.state
            # the motion of the chunk that brought her to `pose` (the worker stores it after generating each chunk, see ardy_stream.worker)
            v = self.sup.observe((pose[0], pose[1]), obs_state, bool(expired), getattr(state, "player_jumps", None),
                                 getattr(state, "chunk_speed", None), getattr(state, "chunk_seconds", None))
            if v == self.shown:
                return
            prev, self.shown = self.shown, v
            self._write_verdict(v)
            if v in FAULTS:
                if self.mode == "shadow":
                    self.shadow_would(cur["id"], v, self.sup.detail)
                else:
                    self.requests.append({"kind": "fault", "id": cur["id"], "verdict": v, "detail": self.sup.detail})
                    self.sup.restart_counters()                # the next rung comes no sooner than STALL_CHUNKS chunks from now
                    self.shown = "progress"
            elif prev in FAULTS and self.mode == "shadow":
                self.log("  SHADOW: back to progress")

    def _write_verdict(self, verdict):
        if self.link is not None:
            self.link.write_moving(verdict)

    def hold_active(self, mover):
        """After the driver gave the chunk its text and plan: True while /test stall holds her. The caller then stops her the way the normal
        settle does (ardy_stream.hold_chunk: the STOP wording and a root point at the braking distance, then the stand wording pinned to that
        point); the driver itself stays MOVING with its goal unchanged and keeps its own clock."""
        try:
            with self.lock:
                if self.hold_left <= 0:
                    return False
                cur = self.active_move(mover)
                if cur is None or cur["id"] != self.hold_id or mover.braking:
                    self._end_hold()                           # the move it was typed for is over, or something stopped her
                    return False
                self.hold_left -= 1
                if self.hold_left == 0:
                    self.log("  TEST: hold over")
                return True
        except Exception as e:  # never let a diagnostic take the stream down
            self._guard("hold_active", e)
            return False

    def move_over(self):
        """The driver went idle: a hold typed for that move ends with it."""
        try:
            with self.lock:
                self._end_hold()
        except Exception as e:  # never let a diagnostic take the stream down
            self._guard("move_over", e)

    def idle_chunk(self, state, now=None):
        """Once per chunk while no move runs: the pose check after a follow-up wording, and the guard on a result kept back for ever."""
        try:
            self._idle_chunk()
        except Exception as e:  # never let a diagnostic take the stream down
            self._guard("idle_chunk", e)

    def _idle_chunk(self):
        if self.mode == "off":
            return
        with self.lock:
            k = self.kept
            if k is None:
                return
            k["chunks"] += 1
            if not self.sup.pose_pending:
                # waiting for the follow-up wording to be written, or for the world link to carry out a pose rung: not for ever
                if k["chunks"] > KEEP_MAX_CHUNKS and not self._pose_request_waiting():
                    self.flush_kept("the follow-up was never written")
                return
            word = self.link._last_pose if self.link is not None else None
            v = self.sup.finish_pose(word)
            if v is None:
                return
            mid = k["res"].get("id")
            if v == "wrong_pose":
                if self.mode == "shadow":
                    self.shadow_would(mid, "wrong_pose", self.sup.detail)
                    self.flush_kept("", "wrong_pose")
                else:
                    self.requests.append({"kind": "pose_fault", "id": mid, "verdict": "wrong_pose", "detail": self.sup.detail})
            else:
                self.flush_kept("", "done" if v == "done" else None)

    def _pose_request_waiting(self):
        return any(r.get("kind") == "pose_fault" for r in self.requests)

    # ------------------------------------------------------------------ the typed commands
    def test_stall(self, mover, n=None):
        """/test stall N: hold her still for N chunks so a stall can be forced live. Works in every mode."""
        with self.lock:
            cur = self.active_move(mover)
            if cur is None:
                # 27 Nov (sitting 1, log 16:52:50.808): typed 1 s after a move had finished, the old text blamed "a typed /walk or /goto" that
                # nobody had typed. Say which of the two it is.
                if mover is not None and mover.active:
                    self.log("  refused: /test stall: the move that is running is a typed /walk or /goto, which the supervisor does not watch; "
                             "use a request such as 'come here' or 'sit on the chair'")
                else:
                    self.log("  refused: /test stall: no move is running yet. Type it while she walks a move that a request started "
                             "(for example 'come here' or 'sit on the chair'), not before")
                return False
            n = TEST_STALL_DEFAULT if n is None else int(n)
            if n < 1:
                self.log("  usage: /test stall 8   (chunks, 1 to %d)" % TEST_STALL_MAX)
                return False
            if n > TEST_STALL_MAX:
                self.log(f"  TEST: {n} is more than {TEST_STALL_MAX}: cut to {TEST_STALL_MAX}")
                n = TEST_STALL_MAX
            self.hold_left, self.hold_id, self.hold_pin = n, cur["id"], None
            self.log(f"  TEST: holding her still for {n} chunks (simulated stall)")
            return True

    def test_pose(self, mover=None, state=None, off=False):
        """/test pose: arm it; the next time a move's sit or lie follow-up would be written, the stand wording is written instead, once, and it
        is used up. /test pose off clears it. Works in every mode and at any time: before the request, during the walk, or after (then it is
        for the next move). 27 Nov (sitting 1, log 1253-1254, move m15): it was only accepted while a move with a sit or lie follow-up ran, and
        was refused 1.5 s after the walk ended although the follow-up was written 1.5 s later still. `mover` and `state` are not needed any
        more; they stay in the signature for the caller."""
        with self.lock:
            if off:
                if self.test_pose_armed:
                    self.test_pose_armed = False
                    self.log("  TEST: /test pose cleared: the next sit or lie follow-up is written as it is")
                else:
                    self.log("  TEST: /test pose was not armed")
                return True
            self.test_pose_armed = True
            self.log("  TEST: /test pose armed: the next time a move's sit or lie follow-up would be written she gets the stand wording instead, "
                     "once ('/test pose off' clears it)")
            return True
