"""Typed moves for the live test: walk N metres, go to a point, come home, stop. Pure Python (no GPU), easy to test.

The stream asks the driver once per chunk what to do. While a move is active the driver answers with the text to generate
("walks forward" / "stands upright") and a root plan from ardy_control.steer_plan, planned from where ARDY says she is
(closed loop). A move ends by itself: on arrival she settles for a couple of chunks and control goes back to the normal prompt
flow; a timeout brakes her if she has not arrived in good time and gives up if even that fails; /stop brakes her at once.

Everything is in ARDY's world frame (metres; she starts at the origin facing +Z). A pose is (x, z, heading, vx, vz) where the
heading is 0 for +Z and grows towards +X (the same convention as ardy_control.steer_plan and Streamer.root_pose).

Not for following a moving user: ARDY's pose is the END of the last generated chunk, which VaM plays 2-4 seconds later, so a goal
relative to it is only right while she is standing still. Give moves while she stands.
"""

import math
import threading

import ardy_control as ctl

# 28 Nov, D-00f: guard switch hook (restructure only; plan 03-12 adds the modes)
try:
    import guard_switch as gsw  # noqa: E402  (every guard decision asks gsw.fire(...); in this copy it always says act)
except ImportError:      # without it every guard acts as before (the stand-in says nothing: a missing-file warning would be new log text, plan 03-12 adds it)
    class gsw:
        @staticmethod
        def fire(name, reason=None, episode=None):
            return True

WALK = "A person walks forward."
STAND = "A person stands upright."
STOP = "A person stops walking and stands still."   # the first settle chunk when she arrives with speed (the run guard's wording)

MIN_SPEED, MAX_SPEED = 0.5, 1.6
MIN_ACCEL, MAX_ACCEL = 0.5, 2.0


class MoveDriver:
    IDLE, MOVING, SETTLING = "idle", "moving", "settling"
    CARROT_S = 2.5     # seconds ahead the sliding waypoint sits on a far walk (inside the model's window; see next_chunk)

    def __init__(self, fps, speed=1.0, max_move=8.0, settle_chunks=2, done_radius=0.25, max_accel=1.0, max_home=60.0,
                 staging=2.5, via_radius=0.6, free_walk=True, free_align_deg=15.0, free_min_dist=1.8, mode="sparse"):
        self.mode = mode                        # sparse: one goal waypoint, the model plans the walk; dense: a planned path
        self.walk_text = WALK                   # the wording used while she walks (the stream sets a mood-coloured one per move)
        self.free_walk = free_walk              # walk by text (no root constraint) while lined up with the goal
        self.free_align = math.radians(free_align_deg)
        self.free_min_dist = free_min_dist
        self.fps = fps
        self.speed = max(MIN_SPEED, min(MAX_SPEED, speed))
        self.max_move = max_move          # the farthest a single move may ask for (metres); 0 = moves are off
        self.max_home = max_home          # /home may come from farther away than any other move
        self.staging = staging            # /home aims for a point this far behind the origin first, so she arrives facing forward
        self.via_radius = via_radius
        self.via = []                     # waypoints still to pass before the goal
        self.settle_chunks = settle_chunks
        # A move is finished within this of its goal. Not smaller: ARDY cannot translate by less than about one step, so asking her to
        # creep the last few centimetres makes her shuffle back and forth across the goal (seen in the first live test).
        self.done_radius = done_radius
        self.max_accel = max(MIN_ACCEL, min(MAX_ACCEL, max_accel))   # how hard she speeds up and brakes (m/s^2)
        self.start_pose = None            # where the current / last move began
        self._lock = threading.Lock()
        self.state = self.IDLE
        self.goal = (0.0, 0.0)
        self.label = ""
        self.braking = False
        self.deadline = 0.0
        self.settle_left = 0
        self.free_now = False             # walking by text alone right now (see next_chunk)
        self.free_block = 0               # chunks of constrained walking forced after a free walk that did not move her
        self.free_last_dist = None

    @property
    def active(self):
        return self.state != self.IDLE

    def set_speed(self, v):
        self.speed = max(MIN_SPEED, min(MAX_SPEED, float(v)))
        return self.speed

    def set_accel(self, a):
        self.max_accel = max(MIN_ACCEL, min(MAX_ACCEL, float(a)))
        return self.max_accel

    # ------------------------------------------------------------------ starting a move (called from the console thread)
    def goto(self, pose, goal_xz, now, label="goto", via=(), limit=None):
        """Walk to a point, optionally passing the `via` points first. Returns (ok, message)."""
        if self.max_move <= 0:
            return False, "moves are switched off (--max-move 0)"
        gx, gz = float(goal_xz[0]), float(goal_xz[1])
        if not (math.isfinite(gx) and math.isfinite(gz)):
            return False, "that is not a number"
        limit = self.max_move if limit is None else limit
        dist = math.hypot(gx - pose[0], gz - pose[1])
        # 28 Nov, D-00f: rewiring only (watch: plan 03-13). The episode is the goal asked for: self.goal is only set once the move is accepted.
        if dist > limit and gsw.fire('move_limit', lambda: f"{dist:.1f} m is farther than the limit of {limit:g} m", episode=(gx, gz)):
            which = "--max-home" if limit == self.max_home and limit != self.max_move else "--max-move"
            return False, f"{dist:.1f} m is farther than the limit of {limit:g} m ({which})"
        if dist <= self.done_radius and not via:
            return False, "she is already there"
        route = [tuple(pose[:2])] + [tuple(v) for v in via] + [(gx, gz)]
        length = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(route, route[1:]))
        with self._lock:
            self.state = self.MOVING
            self.goal = (gx, gz)
            self.via = [tuple(v) for v in via]
            self.label = label
            self.braking = False
            self.start_pose = tuple(pose)
            self.free_now = False
            self.free_block, self.free_last_dist, self.free_stall = 0, None, 0
            self.deadline = now + max(8.0, 3.0 * length / self.speed + 6.0)
        return True, f"{label}: {length:.1f} m to go at {self.speed:g} m/s"

    def home(self, pose, now):
        """Walk back to the origin from anywhere (up to --max-home) and arrive FACING FORWARD: she faces the way she travels, so she walks to a
        staging point behind the origin first and then straight onto it."""
        dist = math.hypot(pose[0], pose[1])
        heading = (pose[2] + math.pi) % (2 * math.pi) - math.pi
        if dist <= self.done_radius and abs(math.degrees(heading)) < 30:
            return False, "she is already home, facing forward"
        return self.goto(pose, (0.0, 0.0), now, "home", via=[(0.0, -self.staging)], limit=self.max_home)

    def walk(self, pose, distance, now):
        h = pose[2]
        return self.goto(pose, (pose[0] + math.sin(h) * distance, pose[1] + math.cos(h) * distance), now, f"walk {distance:g} m")

    def go_relative(self, pose, forward, right, now):
        h = pose[2]
        gx = pose[0] + forward * math.sin(h) + right * math.cos(h)      # forward = (sin h, cos h), right = (cos h, -sin h)
        gz = pose[1] + forward * math.cos(h) - right * math.sin(h)
        return self.goto(pose, (gx, gz), now, f"go {forward:g} ahead, {right:g} right")

    def stop(self, pose, now):
        """Brake: aim for the point she would stop at (v^2 / 2a ahead) and settle there. Returns (ok, message)."""
        with self._lock:
            if self.state == self.IDLE:
                return False, "she is not on a move"
            self._brake(pose, now)
        return True, "braking"

    def _brake(self, pose, now):
        v = math.hypot(pose[3], pose[4])
        if v < 0.05:
            self.goal = (pose[0], pose[1])
        else:
            d = v * v / (2.0 * self.max_accel)
            self.goal = (pose[0] + pose[3] / v * d, pose[1] + pose[4] / v * d)
        self.via = []
        self.braking = True
        self.label = "braking"
        self.state = self.MOVING
        self.deadline = now + 6.0

    # ------------------------------------------------------------------ once per chunk (called from the generation thread)
    def next_chunk(self, pose, now):
        """None when idle (the normal prompt flow runs), else (prompt, plan, note)."""
        with self._lock:
            if self.state == self.IDLE:
                return None
            if self.state == self.SETTLING:
                return self._settle(pose)
            x, z = pose[0], pose[1]
            while self.via and self._passed(pose):
                self.via.pop(0)
            dist = math.hypot(self.goal[0] - x, self.goal[1] - z)
            expired = now > self.deadline
            speed_now = math.hypot(pose[3], pose[4])
            # 22 Nov (14:48 recording): at 0.7-1 m/s she reached the goal mid-chunk, walked on through it (x 3.14 -> 3.64) and the next
            # chunk's goal waypoint yanked her back (-> 3.56): the "back tracked a few times" in the clip. Within the distance she
            # covers in about 0.7 s, the right move is to STOP where she is, not to aim at the point again. Standing, 25 cm still counts.
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13): the speed-widened radius and the settle on arrival ask the hook; the plain radius is what
            # a switched-off arrival_radius would leave. Asked only while she moves (at a standstill there is no widening to decide on).
            arrive = (self.done_radius if speed_now < 0.3 or not gsw.fire('arrival_radius', lambda: f"would end the move {max(self.done_radius, min(0.6, speed_now * 0.7)):.2f} m from the goal at {speed_now:.1f} m/s",
                episode=self.goal) else max(self.done_radius, min(0.6, speed_now * 0.7)))
            if (dist <= arrive and not self.via and gsw.fire('move_settle', lambda: f"{self.settle_chunks} settle chunks after arriving at {speed_now:.1f} m/s", episode=self.goal)) or (expired and self.braking):
                self.state = self.SETTLING
                self.settle_left = self.settle_chunks
                return self._settle(pose)
            # 28 Nov, D-00f: rewiring only (watch: plan 03-13); expired and self.deadline are computed as before (the Phase 2 watcher's deadline verdict reads them)
            # (the reason says how far past the deadline she is: how long it was planned for is not kept anywhere, and a new attribute would be a change)
            if expired and gsw.fire('move_deadline', lambda: f"the move has run past its deadline ({now - self.deadline:.0f} s over)", episode=self.goal):   # far too long: brake instead of walking on
                self._brake(pose, now)
                dist = math.hypot(self.goal[0] - x, self.goal[1] - z)
            # 21 Nov (16:14 recording, arms flailing): a root waypoint is a HARD constraint - the root is overwritten and the body does
            # what it must, every chunk, from a fresh target. Lined up with a far goal there is nothing to steer, so she walks by TEXT
            # alone (the model's own gait, the one the lab wordings were rated on); the constraint comes back to turn her when she
            # drifts off the line, and for the last stretch, to stop her on the spot. This branch existed but sat below the sparse
            # one and never ran.
            if self.free_block > 0:
                self.free_block -= 1
                self.free_now = False
            # 22 Nov (13:57 log): from a standstill the text "walks forward" produced 22 s of standing and slowly turning before the
            # constraint took over. The text walk is for a walk already under way: the first chunk or two are constrained (that gets
            # her moving), and a free walk that stops moving her hands back to the constraint for a few chunks.
            moving = speed_now > 0.25 or self.free_now
            if self.free_now:
                if self.free_last_dist is not None and self.free_last_dist - dist < 0.12:
                    self.free_stall = getattr(self, "free_stall", 0) + 1
                else:
                    self.free_stall = 0
                if self.free_stall >= 2:
                    self.free_now, self.free_block, self.free_stall = False, 3, 0
                    moving = False
            self.free_last_dist = dist
            if self.free_walk and not self.via and not self.braking and dist > self.free_min_dist and moving and self.free_block == 0:
                err = (math.atan2(self.goal[0] - x, self.goal[1] - z) - pose[2] + math.pi) % (2 * math.pi) - math.pi
                # hysteresis (16:30 log: free / free / planned / free / planned - every switch is a change of gait, felt as a stop
                # every few steps; the facing estimate wobbles +-10 deg on its own). Free once within free_align; back to the
                # constraint only when she has drifted past twice that.
                limit = self.free_align * (2.0 if self.free_now else 1.0)
                if abs(err) <= limit:
                    self.free_now = True
                    return self.walk_text, None, f"{self.label}: {dist:.1f} m to go, lined up: walking freely (no root constraint)"
                self.free_now = False
            if self.mode == "sparse" and not self.via and not self.braking:
                # 21 Nov: far goals used to be asked for "in 4 s" whatever the distance (the cap kept the waypoint inside the model's
                # window): 6.9 m in 4 s is a 1.7 m/s sprint that slows as she nears - the hair-flying, halting walk in the 15:57
                # recording. Now a far goal is walked at the set speed: the waypoint is a CARROT, a point CARROT_S seconds ahead along
                # the line to the goal at that speed, re-planned every chunk; the goal itself is the waypoint only for the last stretch.
                reach = self.speed * self.CARROT_S
                if dist > reach + 0.4:
                    k = reach / dist
                    cx, cz = x + (self.goal[0] - x) * k, z + (self.goal[1] - z) * k
                    k2 = min(1.0, (reach + self.speed) / dist)
                    nx, nz = x + (self.goal[0] - x) * k2, z + (self.goal[1] - z) * k2
                    off = int(round(self.CARROT_S * self.fps))
                    plan = ctl.RootPlan([(off, cx, cz), (off + int(self.fps), nx, nz)])
                    return self.walk_text, plan, f"{self.label}: {dist:.1f} m to go, walking at {self.speed:.1f} m/s (the model plans the steps)"
                # a second for getting going from a standstill (a 0.6 m goal in 1 s from standstill made her lunge and crouch); already
                # walking, the goal is reached at the current pace - a 1 s slack on a 1.5 m stretch at 0.9 m/s put the waypoint 2.7 s
                # out and she overshot it on the way (14:48 recording, see arrive above)
                pace = max(self.speed, speed_now) if speed_now > 0.3 else self.speed
                slack = 1.0 if speed_now < 0.3 else 0.3
                secs = max(1.0 if speed_now >= 0.3 else 1.5, min(4.0, dist / pace + slack))
                off = int(round(secs * self.fps))
                pts = [(off, self.goal[0], self.goal[1]), (off + int(self.fps), self.goal[0], self.goal[1])]
                paced = ""
                if speed_now < 0.3 and dist > 0.8 and off >= 2 * int(self.fps):
                    # 22 Nov (14:48, 14:59, 15:05 logs - the same pattern three times): from a standstill, with only the goal as a
                    # target, the model stood for the first chunk and then covered 0.65 / 1.0 / 0.74 m in the next one, arriving at
                    # 0.9-1.5 m/s: the lunge at the start of every calibration step. One more point half-way in time, a third of the
                    # way in distance (she is still getting going then), tells it the pace without dictating the steps.
                    half = off // 2
                    pts.insert(0, (half, x + (self.goal[0] - x) * 0.35, z + (self.goal[1] - z) * 0.35))
                    paced = ", paced"
                plan = ctl.RootPlan(pts)
                return self.walk_text, plan, f"{self.label}: {dist:.1f} m to go (goal in {secs:.1f} s{paced}, the model plans the walk)"
            # arrive_radius is tiny here on purpose: the planner's usual "stand still within 35 cm" would stop her short of a typed goal
            plan = ctl.steer_plan((x, z), (pose[3], pose[4]), pose[2], self.goal, self.speed, self.fps, max_accel=self.max_accel,
                                  arrive_radius=0.02, via=self.via, via_radius=self.via_radius)
            # The text stays "walks forward" until the move is done: with "stands upright" and a plan that still moves her she shuffles.
            note = f"{self.label}: {dist:.1f} m to go" + (f", via a staging point" if self.via else "")
            return self.walk_text, plan, note

    def _passed(self, pose):
        """Has she already gone past the next staging point? Within its radius, or beyond it along the way to the next target."""
        p = self.via[0]
        nxt = self.via[1] if len(self.via) > 1 else self.goal
        if math.hypot(pose[0] - p[0], pose[1] - p[1]) <= self.via_radius:
            return True
        ax, az = nxt[0] - p[0], nxt[1] - p[1]
        length = math.hypot(ax, az)
        if length < 1e-6:
            return True
        t = ((pose[0] - p[0]) * ax + (pose[1] - p[1]) * az) / length
        perp = abs((pose[0] - p[0]) * az - (pose[1] - p[1]) * ax) / length
        # only BETWEEN the staging point and the next target counts (at least 0.5 m short of it): standing on the goal, or beyond it, has not
        # gone through the staging point at all, and she still has to go round it to arrive facing the right way
        return 0 <= t <= length - 0.5 and perp <= 1.0

    def _settle(self, pose):
        if self.settle_left <= 0:
            self.state = self.IDLE
            return None
        first = self.settle_left == self.settle_chunks
        self.settle_left -= 1
        v = math.hypot(pose[3], pose[4])
        if first and v > 0.25:
            # 21 Nov (17:44 and 18:14 logs): arriving at 0.7-1.3 m/s, the old settle pinned her root where she stood AND asked for
            # "stands upright" in the same chunk; twice the model answered with a collapse (hips at 0.09-0.13 m) that took the stand
            # guard 5-15 s to undo. The first settle chunk now lets the text stop her, with no root constraint; the pin comes next chunk.
            if v > 1.0:
                # 22 Nov (15:05 log): a calibration step reached 1.5 m/s; the STOP text alone, with no root target, let the momentum
                # carry her 1.3 m further at 1.7 m/s with her hips at 0.84 m - a leap (2.1 m walked for a 1.2 m step). At a walk the
                # text alone stops her within 0.2-0.5 m, so that stays as it was; above 1 m/s she gets a point to stop ON: where a
                # steady 1 s of braking ends (v/2 metres ahead, along the way she is moving), reached in 1 s and held.
                d = 0.5 * v
                if self.goal is not None:      # not past the goal if a firmer stop still reaches it (never firmer than 0.35 v)
                    along = ((self.goal[0] - pose[0]) * pose[3] + (self.goal[1] - pose[1]) * pose[4]) / v
                    d = max(0.35 * v, min(d, along))
                sx, sz = pose[0] + pose[3] / v * d, pose[1] + pose[4] / v * d
                off = int(round(1.0 * self.fps))
                plan = ctl.RootPlan([(off, sx, sz), (off + int(self.fps), sx, sz)])
                return STOP, plan, (f"settled: braking from {v:.1f} m/s to a stop {d:.1f} m ahead "
                                    f"({self.settle_left} chunk(s) before control goes back to the normal prompts)")
            return STOP, None, f"settled: stopping from {v:.1f} m/s ({self.settle_left} chunk(s) before control goes back to the normal prompts)"
        plan = ctl.steer_plan((pose[0], pose[1]), (pose[3], pose[4]), pose[2], (pose[0], pose[1]), self.speed, self.fps)
        return STAND, plan, f"settled, standing ({self.settle_left} chunk(s) before control goes back to the normal prompts)"

    def result(self, pose):
        """One line describing the move that just ended: from where to where, in ARDY metres."""
        sp = self.start_pose or pose
        return (f"from ({sp[0]:.2f}, {sp[1]:.2f}) to ({pose[0]:.2f}, {pose[1]:.2f}), "
                f"{math.hypot(pose[0] - sp[0], pose[1] - sp[1]):.2f} m, facing {math.degrees(pose[2]):.0f} deg")
