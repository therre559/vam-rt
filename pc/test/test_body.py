"""test_body.py - the move result record of plan 02-06 (MOV-06): MOVE start / MOVE result lines and vamrt_body.json.

Run:  python -m unittest discover -s pc/test -p "test_body.py" -v
"Simulated": a fake world dict, a fake move driver and a fake frame in a temp folder. Nothing here runs ARDY, VaM or Voxta, and nothing
is written outside the temp folder (the live ardy-main and VaM folders are never touched).
"""
import json
import os
import sys
import tempfile
import threading
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import stream_extras as sx  # noqa: E402

BODY_KEYS = {"v", "writer", "session", "seq", "time", "busy", "pose", "move"}
MOVE_KEYS = {"id", "label", "goal_vam", "end_vam", "miss_m", "retries", "state", "reason", "verdict"}    # verdict: plan 02-07, null while the supervisor is off


class FakeMover:
    """The move driver: accepts every goto and records the calls, so a test can show that reporting made none."""
    max_move = 4.0

    def __init__(self):
        self.active = False
        self.calls = []

    def goto(self, pose, short, now, label, via=None):
        self.calls.append((tuple(short), label))
        return True, "walking to the goal"


class FakeFit:
    """The frame link, VaM to ARDY one to one."""
    calibrated = True

    def __init__(self):
        self.pairs = []
        self.reanchored = 0
        self.resets = 0

    def vam_to_ardy(self, x, z):
        return (x, z)

    def ardy_to_vam(self, x, z):
        return (x, z)

    def reanchor(self):
        self.reanchored += 1
        return True

    def reset(self):
        self.resets += 1


class FakeStreamer:
    def root_pose(self):
        return (0.0, 0.0, 0.0, 0.0, 0.0)


def make_link(tmp):
    """A WorldLink on a temp world file, with a fake streamer, state, mover and frame. Returns (link, log lines, mover)."""
    lines = []
    mover = FakeMover()
    state = types.SimpleNamespace(lock=threading.Lock(), facing=True, after_move=None, approach_req=None, mover=mover,
                                  prompt_file=None, plan=[], stop=False)
    link = sx.WorldLink(FakeStreamer(), state, os.path.join(tmp, "vamrt_world.json"), log=lines.append)
    link.fit = FakeFit()
    return link, lines, mover


def goal(label="approach", gx=1.0, gz=2.0, move_id="m1", retries=0, **extra):
    g = {"label": label, "target": (gx, gz), "stop": 0.0, "legs": 0, "goal_vam": (gx, gz), "id": move_id, "retries": retries}
    g.update(extra)
    return g


def world(x=None, z=None, pose="standing"):
    me = {}
    if x is not None:
        me["x"] = x
    if z is not None:
        me["z"] = z
    return {"self": me, "pose": pose, "user": {}}


def read_body(tmp):
    with open(os.path.join(tmp, sx.BODY_FILE), "r", encoding="utf-8") as f:
        return json.load(f)


class ResultRules(unittest.TestCase):
    def test_miss_of_exactly_0_30_m_is_done(self):                                    # E15, the edge
        res = sx.move_result(goal(gx=1.0, gz=2.0), {"x": 1.3, "z": 2.0}, 0)
        self.assertEqual(res["state"], "done")
        self.assertEqual(res["miss_m"], 0.30)
        self.assertEqual(res["reason"], "")

    def test_miss_of_0_31_m_is_missed_with_its_reason(self):                          # E15, one step over
        res = sx.move_result(goal(gx=1.0, gz=2.0), {"x": 1.31, "z": 2.0}, 0)
        self.assertEqual(res["state"], "missed")
        self.assertEqual(res["reason"], "0.31 m from the goal")

    def test_a_miss_that_rounds_to_0_30_is_done(self):                                # the rounded number decides, as the line prints it
        res = sx.move_result(goal(gx=0.0, gz=0.0), {"x": 0.3049, "z": 0.0}, 0)
        self.assertEqual(res["miss_m"], 0.30)
        self.assertEqual(res["state"], "done")

    def test_result_line_wording(self):
        self.assertEqual(sx.result_line(sx.move_result(goal(), {"x": 1.05, "z": 2.0}, 0)),
                         "  MOVE result: approach (move m1): done, 0.05 m from the goal, 0 retries")
        self.assertEqual(sx.result_line(sx.move_result(goal(), {"x": 1.05, "z": 2.0}, 1)),
                         "  MOVE result: approach (move m1): done, 0.05 m from the goal, 1 retry")
        self.assertEqual(sx.result_line(sx.move_result(goal(), {"x": 1.05, "z": 2.0}, 2)),
                         "  MOVE result: approach (move m1): done, 0.05 m from the goal, 2 retries")


class StatusFile(unittest.TestCase):
    def test_two_writes_in_one_second_are_ordered_and_carry_the_documented_keys(self):    # E17
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, sx.BODY_FILE)
            rec = {"busy": False, "pose": None, "move": sx.move_result(goal(), {"x": 1.0, "z": 2.0}, 0)}
            with mock.patch.object(sx.time, "time", return_value=1000.04):               # the same second, both writes
                a = sx.write_status(path, rec)
                with open(path, "r", encoding="utf-8") as f:
                    first = json.load(f)
                b = sx.write_status(path, rec)
                with open(path, "r", encoding="utf-8") as f:
                    second = json.load(f)
            self.assertEqual((a, b), (1, 2))
            self.assertEqual((first["seq"], second["seq"]), (1, 2))
            self.assertEqual(first["session"], second["session"])
            self.assertEqual(len(first["session"]), 8)
            self.assertEqual(second["v"], 1)
            self.assertEqual(second["writer"], "stream")
            self.assertEqual(set(second), BODY_KEYS)
            self.assertEqual(set(second["move"]), MOVE_KEYS)

    def test_two_threads_never_repeat_or_skip_a_seq(self):                            # the lock
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, sx.BODY_FILE)
            seen, errors = [], []

            def worker():
                try:
                    for _ in range(50):
                        seen.append(sx.write_status(path, {"busy": False, "pose": None, "move": None}))
                except Exception as e:                                                   # a thread must not die quietly
                    errors.append(e)

            threads = [threading.Thread(target=worker) for _ in range(2)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(errors, [])
            self.assertEqual(sorted(seen), list(range(1, 101)))
            with open(path, "r", encoding="utf-8") as f:
                self.assertEqual(json.load(f)["seq"], 100)


class JudgePoint(unittest.TestCase):
    def test_judge_prints_one_result_line_keeps_the_old_line_and_writes_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            again = link._judge(goal(gx=1.0, gz=2.0), world(1.05, 2.0, "standing"), 0.0)
            self.assertFalse(again)
            results = [ln for ln in lines if ln.startswith("  MOVE result:")]
            self.assertEqual(results, ["  MOVE result: approach (move m1): done, 0.05 m from the goal, 0 retries"])
            self.assertTrue(any("on screen she is at VaM" in ln for ln in lines), lines)   # the old line stays word for word
            body = read_body(tmp)
            self.assertIs(body["busy"], False)
            self.assertEqual(body["pose"], "standing")
            self.assertEqual(body["move"]["state"], "done")
            self.assertEqual(body["move"]["miss_m"], 0.05)
            self.assertEqual(body["move"]["retries"], 0)
            self.assertEqual(body["move"]["id"], "m1")

    def test_judge_returns_what_after_move_returns_and_calls_nothing_on_the_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            for value in (True, False):
                with mock.patch.object(link, "_after_move", return_value=value):
                    self.assertIs(link._judge(goal(), world(1.0, 2.0), 0.0), value)
            self.assertEqual(mover.calls, [])


def starts(lines):
    return [ln for ln in lines if ln.startswith("  MOVE start:")]


def results(lines):
    return [ln for ln in lines if ln.startswith("  MOVE result:")]


class MoveLifecycle(unittest.TestCase):
    """The file and the lines from the start of a move to its end, under one id (plan 02-06 task 2)."""

    def test_a_started_move_writes_moving_and_prints_one_start_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link._last_pose = "standing"
            self.assertTrue(link.go_to_vam(1.0, 2.0, 0.0, "approach", turn_first=False))
            self.assertEqual(starts(lines), ["  MOVE start: approach (move m1)"])
            self.assertEqual(lines.index("  approach: walking to the goal") + 1, lines.index("  MOVE start: approach (move m1)"))
            body = read_body(tmp)
            self.assertIs(body["busy"], True)
            self.assertEqual(body["pose"], "standing")
            mv = body["move"]
            self.assertEqual((mv["id"], mv["state"], mv["end_vam"], mv["miss_m"], mv["retries"], mv["reason"]),
                             ("m1", "moving", None, None, 0, ""))
            self.assertEqual(mv["goal_vam"], [1.0, 2.0])

    def test_a_correction_step_keeps_the_id_and_counts_one_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.state.after_move = "A person sits down."          # a placed goal: the one correction step applies
            link.go_to_vam(1.0, 2.0, 0.0, "approach", turn_first=False)
            g1 = link.active_goal
            link.active_goal = None
            again = link._judge(g1, world(1.0, 2.9, "standing"), 0.0)          # 0.9 m off
            self.assertTrue(again)
            self.assertEqual(results(lines), [])                                # a move that goes on prints no result
            self.assertEqual(starts(lines), ["  MOVE start: approach (move m1)"])   # and no second start
            self.assertEqual((link.active_goal["id"], link.active_goal["retries"]), ("m1", 1))
            body = read_body(tmp)
            self.assertIs(body["busy"], True)
            self.assertEqual((body["move"]["state"], body["move"]["retries"], body["move"]["id"]), ("moving", 1, "m1"))
            g2 = link.active_goal
            link.active_goal = None
            self.assertFalse(link._judge(g2, world(1.0, 2.05, "standing"), 1.0))
            self.assertEqual(results(lines), ["  MOVE result: approach (move m1): done, 0.05 m from the goal, 1 retry"])
            self.assertEqual(read_body(tmp)["move"]["retries"], 1)

    def test_a_further_leg_keeps_the_id_and_zero_retries(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.go_to_vam(5.0, 5.0, 0.8, "approach", legs=2, user=(5.0, 5.0), turn_first=False)   # walk to the person
            g1 = link.active_goal
            link.active_goal = None
            data = world(g1["goal_vam"][0], g1["goal_vam"][1], "standing")
            data["user"] = {"x": 9.0, "z": 9.0}                                 # the person walked off: she is still far, another leg
            self.assertTrue(link._judge(g1, data, 0.0))
            self.assertEqual((link.active_goal["id"], link.active_goal["retries"]), ("m1", 0))
            self.assertEqual(starts(lines), ["  MOVE start: approach (move m1)"])
            self.assertEqual(results(lines), [])
            self.assertEqual(read_body(tmp)["move"]["state"], "moving")

    def test_a_further_leg_behind_a_turn_keeps_the_id_and_orphans_close_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.go_to_vam(5.0, 5.0, 0.8, "approach", legs=2, user=(5.0, 5.0), turn_first=False)
            g1 = link.active_goal
            link.active_goal = None
            data = world(g1["goal_vam"][0], g1["goal_vam"][1], "standing")
            data["user"] = {"x": -9.0, "z": -9.0}                               # behind her: the further leg waits for a turn-around
            self.assertTrue(link._judge(g1, data, 0.0))
            self.assertIsNotNone(link.turn_pending)
            self.assertIsNone(link.active_goal)
            link._close_orphan()                                                 # the turn is still queued: nothing to close yet
            self.assertEqual(results(lines), [])
            tp = link.turn_pending
            link.turn_pending = None                                             # the turn has played; the walk starts
            self.assertTrue(link.go_to_vam(tp[0], tp[1], tp[2], tp[3], legs=tp[4], user=tp[5], turn_first=False))
            self.assertEqual((link.active_goal["id"], link.active_goal["retries"]), ("m1", 0))
            self.assertEqual(starts(lines), ["  MOVE start: approach (move m1)"])
            link._close_orphan()                                                 # a walk is running under the id: nothing to close
            self.assertEqual(results(lines), [])

    def test_a_queued_walk_that_never_starts_still_gets_its_one_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.go_to_vam(5.0, 5.0, 0.8, "approach", legs=2, user=(5.0, 5.0), turn_first=False)
            g1 = link.active_goal
            link.active_goal = None
            data = world(g1["goal_vam"][0], g1["goal_vam"][1], "standing")
            data["user"] = {"x": -9.0, "z": -9.0}
            self.assertTrue(link._judge(g1, data, 0.0))
            link.turn_pending = None                                            # the turn could not be written: the walk is dropped
            link._close_orphan()
            link._close_orphan()                                                # a second call must not print a second line
            self.assertEqual(results(lines), ["  MOVE result: approach (move m1): done, 0.00 m from the goal, 0 retries"])
            self.assertEqual(read_body(tmp)["move"]["state"], "done")
            self.assertIs(read_body(tmp)["busy"], False)

    def test_every_start_has_exactly_one_result_with_the_same_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.state.after_move = "A person sits down."
            link.go_to_vam(1.0, 2.0, 0.0, "approach", turn_first=False)      # m1, with one correction step
            g = link.active_goal
            link.active_goal = None
            link._judge(g, world(1.0, 2.9), 0.0)
            g = link.active_goal
            link.active_goal = None
            link._judge(g, world(1.0, 2.0), 1.0)
            link.state.after_move = None
            link.go_to_vam(3.0, 1.0, 0.0, "follow", turn_first=False)         # m2, a follow move that ends 1.45 m away
            g = link.active_goal
            link.active_goal = None
            link._judge(g, world(4.45, 1.0), 2.0)
            link.go_to_vam(0.5, 0.5, 0.0, "follow", turn_first=False)         # m3, ends with no position at all
            g = link.active_goal
            link.active_goal = None
            link._judge(g, {"self": {}, "pose": "standing"}, 3.0)
            ids = lambda ls: [ln.split("(move ")[1].split(")")[0] for ln in ls]
            self.assertEqual(ids(starts(lines)), ["m1", "m2", "m3"])
            self.assertEqual(ids(results(lines)), ["m1", "m2", "m3"])

    def test_a_new_move_before_the_last_one_was_judged_closes_the_last_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.go_to_vam(1.0, 2.0, 0.0, "approach", turn_first=False)           # m1 ends, its judge is still waiting ...
            link.judge = (link.active_goal, sx.time.monotonic())
            link.active_goal = None
            link.go_to_vam(2.0, 1.0, 0.0, "approach", turn_first=False)           # ... when a second request starts m2
            self.assertIsNone(link.judge)
            self.assertEqual(results(lines), ["  MOVE result: approach (move m1): unknown (a newer move started), 0 retries"])
            self.assertEqual([ln.split("(move ")[1][:2] for ln in starts(lines)], ["m1", "m2"])
            self.assertEqual(read_body(tmp)["move"]["id"], "m2")                   # the last write is m2's start
            self.assertIs(read_body(tmp)["busy"], True)

    def test_a_refused_move_prints_no_start_and_leaves_a_pending_judge_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.judge = (goal(), sx.time.monotonic())
            with mock.patch.object(mover, "goto", return_value=(False, "too short")):
                self.assertFalse(link.go_to_vam(2.0, 1.0, 0.0, "approach", turn_first=False))
            self.assertEqual(starts(lines) + results(lines), [])
            self.assertIsNotNone(link.judge)
            self.assertFalse(os.path.exists(os.path.join(tmp, sx.BODY_FILE)))

    def test_no_position_gives_unknown_never_done_or_missed(self):               # E16
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            self.assertFalse(link._judge(goal(), {"self": {}, "pose": "standing"}, 0.0))
            self.assertEqual(results(lines), ["  MOVE result: approach (move m1): unknown (no position from Senses), 0 retries"])
            mv = read_body(tmp)["move"]
            self.assertEqual((mv["state"], mv["reason"], mv["end_vam"], mv["miss_m"]), ("unknown", "no position from Senses", None, None))

    def test_a_world_file_with_x_but_no_z_is_unknown_and_the_old_error_still_surfaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            with self.assertRaises(KeyError):                                      # _after_move reads me["z"]: the tick logs "ignored"
                link._judge(goal(), {"self": {"x": 1.0}, "pose": "standing"}, 0.0)
            self.assertEqual(results(lines), ["  MOVE result: approach (move m1): unknown (no position from Senses), 0 retries"])

    def test_a_miss_of_1_45_m_is_missed_and_the_reanchor_happens_as_before(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            self.assertFalse(link._judge(goal(gx=1.0, gz=2.0), world(2.45, 2.0), 0.0))
            self.assertEqual(results(lines), ["  MOVE result: approach (move m1): missed, 1.45 m from the goal, 0 retries"])
            self.assertEqual(link.fit.reanchored, 1)
            self.assertEqual(mover.calls, [])
            self.assertEqual(read_body(tmp)["move"]["reason"], "1.45 m from the goal")

    def test_a_follow_goal_is_reported_under_its_own_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link._judge(goal(label="follow"), world(1.0, 2.0), 0.0)
            self.assertEqual(results(lines), ["  MOVE result: follow (move m1): done, 0.00 m from the goal, 0 retries"])

    def test_a_pose_that_is_missing_or_not_a_string_becomes_null(self):
        for pose in (None, 5, ["standing"], "missing"):
            with tempfile.TemporaryDirectory() as tmp:
                link, lines, mover = make_link(tmp)
                data = world(1.0, 2.0)
                if pose == "missing":
                    del data["pose"]
                else:
                    data["pose"] = pose
                link._judge(goal(), data, 0.0)
                self.assertIsNone(read_body(tmp)["pose"], pose)

    def test_the_file_holds_only_code_chosen_words(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link._judge(goal(label="approach"), world(1.8, 2.0, "sitting or crouching"), 0.0)
            with open(os.path.join(tmp, sx.BODY_FILE), "r", encoding="utf-8") as f:
                body = json.load(f)
            words = set()

            def walk(v):
                if isinstance(v, str):
                    words.add(v)
                elif isinstance(v, dict):
                    for k, x in v.items():
                        words.add(k)
                        walk(x)
                elif isinstance(v, list):
                    for x in v:
                        walk(x)
            walk(body)
            allowed = {"v", "writer", "session", "seq", "time", "busy", "pose", "move", "id", "label", "goal_vam", "end_vam", "miss_m",
                       "retries", "state", "reason", "verdict", "stream", body["session"], "sitting or crouching", "m1", "approach", "missed",
                       "0.80 m from the goal"}
            self.assertEqual(words - allowed, set())

    def test_write_fails_when_replace_raises_and_the_stream_carries_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link._judge(goal(move_id="m1"), world(1.0, 2.0), 0.0)               # one good write first
            path = os.path.join(tmp, sx.BODY_FILE)
            with open(path, "rb") as f:
                before = f.read()
            with mock.patch.object(sx.os, "replace", side_effect=PermissionError("VaM holds the file")):
                link._judge(goal(move_id="m2"), world(1.0, 2.0), 1.0)           # no exception may leave write_status
                link._judge(goal(move_id="m3"), world(1.0, 2.0), 2.0)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), before)                               # the earlier file stays whole
            self.assertFalse(os.path.exists(path + ".tmp"))
            self.assertEqual(len(results(lines)), 3)                              # the result lines are still printed
            warnings = [ln for ln in lines if "WARNING: status file vamrt_body.json" in ln]
            self.assertEqual(len(warnings), 1)                                   # one WARNING per distinct error
            self.assertIn("PermissionError", warnings[0])

    def test_a_failed_write_does_not_use_up_a_seq(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, sx.BODY_FILE)
            lines = []
            self.assertEqual(sx.write_status(path, {"busy": False}, lines.append), 1)
            with mock.patch.object(sx.os, "replace", side_effect=PermissionError("held")):
                self.assertIs(sx.write_status(path, {"busy": False}, lines.append), False)
            self.assertEqual(sx.write_status(path, {"busy": False}, lines.append), 2)

    # WR-01 (code review of 27 Nov, found by reading the code, not seen in a live log): a status write that failed (VaM had the file open) was
    # never tried again, so the file could keep saying busy: true after the move was over, and a later failure with the same text was silent.
    def test_a_failed_final_write_is_retried_on_the_next_tick_until_it_lands(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link._last_pose = "standing"
            link.go_to_vam(1.0, 2.0, 0.0, "approach", turn_first=False)
            self.assertIs(read_body(tmp)["busy"], True)
            with mock.patch.object(sx.os, "replace", side_effect=PermissionError("VaM holds the file")):
                link._judge(goal(move_id="m1"), world(1.0, 2.0), 1.0)           # the final write (busy false) fails
                self.assertIs(read_body(tmp)["busy"], True)                      # the file still says she is walking
                link._tick()                                                     # still held: tried, still fails, nothing raised
                self.assertIs(read_body(tmp)["busy"], True)
            link._tick()                                                         # VaM let go: the next tick lands it
            body = read_body(tmp)
            self.assertIs(body["busy"], False)
            self.assertEqual(body["move"]["id"], "m1")
            self.assertEqual(body["move"]["state"], "done")
            self.assertEqual(len(results(lines)), 1)                             # the MOVE result line is printed once, not again by the retry
            link._tick()
            self.assertEqual(read_body(tmp)["seq"], body["seq"])                 # landed: nothing left to write

    def test_a_retry_never_overwrites_a_newer_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link._last_pose = "standing"
            with mock.patch.object(sx.os, "replace", side_effect=PermissionError("VaM holds the file")):
                link._judge(goal(move_id="m1"), world(1.0, 2.0), 0.0)           # m1's result is lost
            self.assertTrue(link.go_to_vam(3.0, 4.0, 1.0, "approach", turn_first=False))   # m2 starts and its busy true lands
            link._tick()
            body = read_body(tmp)
            self.assertIs(body["busy"], True)                                    # the old busy false must not come back over it
            self.assertEqual(body["move"]["state"], "moving")

    def test_a_retry_still_failing_does_not_repeat_the_warning(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, sx.BODY_FILE)
            lines = []
            with mock.patch.object(sx.os, "replace", side_effect=PermissionError("held")):
                self.assertIs(sx.write_status(path, {"busy": False}, lines.append), False)
                for _ in range(3):
                    self.assertIs(sx.retry_status(path, lines.append), False)
            self.assertEqual(len([ln for ln in lines if "WARNING" in ln]), 1)
            self.assertFalse(os.path.exists(path + ".tmp"))
            self.assertEqual(sx.retry_status(path, lines.append), 1)             # lands; the failed attempts used up no seq
            self.assertTrue(any("written after" in ln for ln in lines), lines)   # the log says it caught up
            self.assertIsNone(sx.retry_status(path, lines.append))               # nothing pending any more

    def test_a_new_failure_after_a_success_warns_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, sx.BODY_FILE)
            lines = []
            for _ in range(2):                                                   # same error text both times
                with mock.patch.object(sx.os, "replace", side_effect=PermissionError("held")):
                    sx.write_status(path, {"busy": False}, lines.append)
                sx.write_status(path, {"busy": False}, lines.append)             # a write lands in between
            self.assertEqual(len([ln for ln in lines if "WARNING" in ln]), 2)

    def test_the_retry_writes_the_latest_failed_record_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, sx.BODY_FILE)
            with mock.patch.object(sx.os, "replace", side_effect=PermissionError("held")):
                sx.write_status(path, {"busy": True, "n": 1}, lambda m: None)
                sx.write_status(path, {"busy": False, "n": 2}, lambda m: None)
            sx.retry_status(path, lambda m: None)
            with open(path, "r", encoding="utf-8") as f:
                body = json.load(f)
            self.assertEqual((body["busy"], body["n"]), (False, 2))

    def test_the_tick_reports_through_the_judge_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            link, lines, mover = make_link(tmp)
            link.go_to_vam(1.0, 2.0, 0.0, "approach", turn_first=False)
            g = link.active_goal
            link.active_goal = None
            link.judge = (g, sx.time.monotonic() - 10.0)                          # the move ended 10 s ago: judged on this tick
            with open(link.path, "w", encoding="utf-8") as f:
                json.dump(world(1.02, 2.0, "standing"), f)
            link._tick()
            self.assertEqual(results(lines), ["  MOVE result: approach (move m1): done, 0.02 m from the goal, 0 retries"])
            self.assertEqual(read_body(tmp)["pose"], "standing")


if __name__ == "__main__":
    unittest.main()
