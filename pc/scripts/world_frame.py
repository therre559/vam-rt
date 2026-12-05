"""world_frame.py - learns how ARDY's world (where the stream thinks she is) maps onto VaM's world (where Senses measures her).

The BVH export and import can rotate, mirror and offset the horizontal plane, so a goal measured in VaM (the user, the bed) cannot
be sent to the stream as ARDY metres without knowing that transform. Rather than assuming it, this fits it from what both sides
see: every time she stands still, ARDY's root (x, z, heading) and Senses' hips (x, z, facing) are one pair. Two pairs a step apart
give the rotation and the offset; the direction she turned between them says whether one frame is the mirror of the other.

    vam = k * s * R(theta) * ardy + t    s = +1 (same handedness) or -1 (mirrored: x negated before the rotation); k = scale
    (k is fitted too, within 0.6..1.6: VaM's hips do not always travel the full ARDY distance)

Pure Python, no numpy. Tests at the bottom (python world_frame.py).
"""
import math


def _wrap(a):
    return (a + math.pi) % (2 * math.pi) - math.pi


class FrameFit:
    def __init__(self, min_spread=0.5, max_pairs=12, max_residual=0.12, scale_range=(1.0, 1.0), known_s=None):
        self.pairs = []           # (ax, az, ah, vx, vz, vh)
        # the handedness (mirror or not) is a property of the export, not of the session: once a session has settled it, the next
        # sessions start with it known and two resting points (one short step) fix rotation and offset. 22 Nov: every fit so far
        # came out mirrored; the three-step triangle existed only to tell a mirror from a rotation.
        self.known_s = known_s
        self.min_spread = min_spread
        self.max_pairs = max_pairs
        self.max_residual = max_residual
        self.dropped = None       # the last point thrown out as an outlier (for the log)
        self.dropped_n = 1
        # the BVH export is 1:1 with VaM metres (every good fit so far: scale 1.00), so the scale is fixed unless asked for: a free scale
        # let three lagged points be "fitted" with scale 0.68 and a 102-degree rotation in the 31 Oct evening test
        self.scale_range = scale_range
        self.s, self.theta, self.tx, self.tz, self.k = 1.0, 0.0, 0.0, 0.0, 1.0
        self.residual = None
        self.calibrated = False
        # 27 Nov (sitting 1, stream log 16:35:15): these used to be created only when first needed (getattr), so reset() - which runs
        # __init__ again - left them as they were. A "re-learned from scratch" after the second miss still had need_offset=True, and the
        # next single resting pair installed an unmirrored 0-degree frame as if it were an offset re-learn (line 582: "rotated 0 deg ...
        # over 1 points ... rotation kept"), 3.5 m from the truth. Every piece of state is set here, so reset() really starts over.
        self.need_offset = False          # reanchor(): the next pair sets only the offset (rotation, mirror and scale are kept)
        self.reanchored = False           # for describe(): the offset was just re-learned from one pair
        self.moved_on_screen = 0          # for describe(): how many old pairs were dropped because she was moved by hand
        self.offset_only = False          # the fit is ONE pair's offset on a kept (or facing-derived) rotation, not a fitted frame
        self.facing_turn = None           # (old deg, new deg) when her facing replaced the kept rotation; the caller logs it once
        self.rotation_from_facing = False  # the rotation in use came from her facing (one pair), not from two points

    # 27 Nov (sitting 1): Senses' facing is noisy by about 10 deg, so a facing within this of the kept rotation is noise and the kept
    # rotation stays; the hand move that mattered turned her 82 deg (-6 -> -88, log 16:34:41), far outside it.
    FACING_AGREE_DEG = 25.0

    def reset(self):
        self.__init__(self.min_spread, self.max_pairs, self.max_residual, self.scale_range, self.known_s)

    def rotation_from_heading(self, ardy_heading, vam_heading):
        """The rotation her heading implies for the current handedness (radians). With the mapping in _apply, a direction at heading h
        (0 = +Z, growing towards +X) comes out at s*h - theta, so theta = s*h - f. Checked 27 Nov against the logged pairs: mirrored,
        16:34:41 ardy -150 deg -> vam -122 deg gives 150 + 122 = 272 = -88 deg, the rotation the two-point fit found at 16:35:40.
        (The self-test at the bottom adds theta instead; it never uses the heading, so it never noticed.)"""
        return _wrap(self.s * float(ardy_heading) - float(vam_heading))

    def take_facing_turn(self):
        """(old deg, new deg) if the last pair made her facing replace the kept rotation, once; None otherwise."""
        t, self.facing_turn = self.facing_turn, None
        return t

    def reanchor(self):
        """She was moved on screen (dragged back to her mark, a scene reload) while ARDY stood still: the frame's mirror, rotation
        and scale still hold, only the offset is wrong. Keep them; the next resting pair fixes the offset on its own - no steps.
        22 Nov: every hand-placed retry cost a 90 s follow pause and a three-step recalibration."""
        if not self.calibrated:
            self.reset()
            return False
        self.pairs = []
        self.calibrated = False
        self.residual = None
        self.need_offset = True
        self.offset_only = False
        return True

    def to_dict(self):
        return {"mirror": self.s < 0, "scale": self.k}

    @staticmethod
    def from_dict(d, **kw):
        try:
            s = -1.0 if d.get("mirror") else 1.0
        except AttributeError:
            return FrameFit(**kw)
        return FrameFit(known_s=s, **kw)

    def add_pair(self, ardy_xz, ardy_heading, vam_xz, vam_heading):
        """Call only while she stands still (both sides agree then). Returns True if the pair was kept."""
        ax, az = float(ardy_xz[0]), float(ardy_xz[1])
        vx, vz = float(vam_xz[0]), float(vam_xz[1])
        for p in self.pairs:
            if math.hypot(p[0] - ax, p[1] - az) < self.min_spread and math.hypot(p[3] - vx, p[4] - vz) < self.min_spread:
                # the same spot again: refresh it (she may have drifted a little) instead of adding a duplicate
                self.pairs.remove(p)
                # 27 Nov (sitting 1, 16:35:15 -> 16:35:31): while the fit is one pair's offset, the refresh is the ONLY pair, and _fit() on
                # one pair switches the link off (calibrated = False) although its mirror, rotation and offset were fine: she stood
                # 16 s on a good one-pair frame, was then "not learned yet" and took calibration steps. Refresh the offset instead.
                if self.offset_only and not self.pairs:
                    self.need_offset = True
                break
        # 22 Nov (14:48 recording): ARDY had not moved since the session started (0.01, 0.01) but she had been dragged across the room
        # on screen, so the first resting pair was stale and the real one disagreed with it. The subset fit threw the stale point out,
        # but only after a THIRD point - a 5.5 s extra calibration wait in the clip. The same ARDY spot with a VaM position that is
        # clearly elsewhere can only mean she was moved by hand: everything taken before it is from the old placement, so drop it.
        if self.pairs:
            moved = [p for p in self.pairs
                     if math.hypot(p[0] - ax, p[1] - az) < 0.3 and math.hypot(p[3] - vx, p[4] - vz) > 0.5]
            if moved:
                self.moved_on_screen = len(self.pairs)
                self.pairs = []
                if self.calibrated:
                    # rotation and mirror still hold; only the offset is wrong (same as reanchor())
                    self.calibrated, self.residual, self.need_offset = False, None, True
        self.pairs.append((ax, az, float(ardy_heading), vx, vz, float(vam_heading)))
        self.pairs = self.pairs[-self.max_pairs:]
        if self.need_offset:
            self._facing_check(ardy_heading, vam_heading)
            rx, rz = self._apply(self.s, self.theta, 0.0, 0.0, ax, az, self.k)
            self.tx, self.tz = vx - rx, vz - rz
            self.residual, self.calibrated, self.need_offset = 0.0, True, False
            self.reanchored = True
            self.offset_only = True
            return True
        self._fit()
        return True

    def _facing_check(self, ardy_heading, vam_heading):
        """One pair re-learns only the offset on the kept rotation - right when she was merely carried, wrong when she was turned as
        well. Her facing says which: 27 Nov, sitting 1: the link kept -6 deg at 16:34:41 while her facing implied -88 (she had been
        turned 82 deg by hand), and m6 missed by 3.5 m. If the facing agrees with the kept rotation within FACING_AGREE_DEG nothing
        changes (the usual case, and the facing noise); if not, the facing's rotation is used for the next walk - the mirror stays, as
        it is a property of the export, and one pair cannot tell it anyway. The next two-point fit replaces it either way."""
        self.facing_turn = None
        th =self.rotation_from_heading(ardy_heading, vam_heading)
        if abs(_wrap(th - self.theta)) <= math.radians(self.FACING_AGREE_DEG):
            return
        self.facing_turn = (math.degrees(self.theta), math.degrees(th))
        self.theta = th
        self.rotation_from_facing = True

    def _fit(self):
        self._fit_pairs()
        n = len(self.pairs)
        if self.calibrated or n < 3:
            return
        # The points do not all agree. Usually one or two are wrong (a reading from before she was moved, a world file that lagged a
        # fast walk, the frame itself changed after a /reset) and the rest line up to a centimetre. Find the largest set of points that
        # agree with one rigid frame, preferring the newest when two sets are the same size, and drop the others. 21 Nov evening: the
        # first two points of a session (taken around a 5 m free walk) disagreed with the eight that followed, and the old single-point
        # drop could not recover; she stood "stuck" while ten points were refused.
        best = None
        hands = (self.known_s,) if self.known_s is not None else (1.0, -1.0)
        for i in range(n):
            for j in range(i + 1, n):
                pi, pj = self.pairs[i], self.pairs[j]
                if math.hypot(pi[0] - pj[0], pi[1] - pj[1]) < self.min_spread:
                    continue
                for hand in hands:
                    trial = FrameFit(self.min_spread, self.max_pairs, self.max_residual, self.scale_range, known_s=hand)
                    trial.pairs = [pi, pj]
                    trial._fit_pairs()
                    if trial.residual is None:
                        continue
                    inl = [k for k, p in enumerate(self.pairs)
                           if math.hypot(*(a - b for a, b in zip(trial.ardy_to_vam(p[0], p[1]), (p[3], p[4])))) <= self.max_residual]
                    score = (len(inl), sum(inl))      # most points, then the newest ones
                    if best is None or score > best[0]:
                        best = (score, inl)
        if best is None or len(best[1]) < 3 or len(best[1]) == n:
            return
        keep = set(best[1])
        gone = [p for k, p in enumerate(self.pairs) if k not in keep]
        self.dropped = gone[-1]
        self.dropped_n = len(gone)
        self.pairs = [p for k, p in enumerate(self.pairs) if k in keep]
        self._fit_pairs()

    def _fit_pairs(self):
        n = len(self.pairs)
        self.calibrated = False
        if n < 2:
            return
        self.offset_only = False             # two or more points: the rotation and offset below are fitted, not kept or facing-derived
        self.rotation_from_facing = False
        # handedness from the turning direction: with a mirror, heading changes have opposite signs
        votes = 0.0
        for i in range(n):
            for j in range(i + 1, n):
                da = _wrap(self.pairs[j][2] - self.pairs[i][2])
                dv = _wrap(self.pairs[j][5] - self.pairs[i][5])
                if abs(da) > math.radians(20) and abs(dv) > math.radians(20):
                    votes += math.copysign(min(abs(da), abs(dv)), da * dv)
        s = -1.0 if votes < 0 else 1.0
        sols = {cand: self._solve(cand) for cand in (1.0, -1.0)}
        # three or more spread-out points settle the handedness by fit alone; with fewer, the turning direction decides
        if n >= 3 and min(sols[1.0][4], sols[-1.0][4]) < 0.5 * max(sols[1.0][4], sols[-1.0][4]):
            s = 1.0 if sols[1.0][4] <= sols[-1.0][4] else -1.0
        elif self.known_s is not None:
            s = self.known_s
        th, tx, tz, k, res = sols[s]
        self.s, self.theta, self.tx, self.tz, self.k, self.residual = s, th, tx, tz, k, res
        spread = max(math.hypot(p[0] - q[0], p[1] - q[1]) for p in self.pairs for q in self.pairs)
        # two points on their own cannot tell a mirror from a rotation: that needs either a clear turn between them or a third
        # point off the line through the first two
        area = 0.0
        for i in range(n):
            for j in range(i + 1, n):
                for m in range(j + 1, n):
                    a, b, c = self.pairs[i], self.pairs[j], self.pairs[m]
                    area = max(area, abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])))
        decisive = abs(votes) >= math.radians(25) or area >= 0.06 or self.known_s is not None
        self.calibrated = spread >= self.min_spread and self.residual <= self.max_residual and decisive

    def _solve(self, s):
        """Least-squares rotation + translation for a given handedness (Procrustes in 2-D, closed form)."""
        n = len(self.pairs)
        amx = sum(p[0] for p in self.pairs) / n
        amz = sum(p[1] for p in self.pairs) / n
        vmx = sum(p[3] for p in self.pairs) / n
        vmz = sum(p[4] for p in self.pairs) / n
        # mirrored: negate ardy x first
        sx, sy = 0.0, 0.0   # sum of cross and dot terms
        for p in self.pairs:
            ax, az = s * (p[0] - amx), p[1] - amz
            vx, vz = p[3] - vmx, p[4] - vmz
            sy += ax * vx + az * vz          # dot
            sx += ax * vz - az * vx          # cross (z-component)
        theta = math.atan2(sx, sy) if (sx or sy) else 0.0
        aa = sum((p[0] - amx) ** 2 + (p[1] - amz) ** 2 for p in self.pairs)
        k = math.hypot(sx, sy) / aa if aa > 1e-9 else 1.0
        k = max(self.scale_range[0], min(self.scale_range[1], k))
        c, si = math.cos(theta), math.sin(theta)
        tx = vmx - k * (c * s * amx - si * amz)
        tz = vmz - k * (si * s * amx + c * amz)
        res = 0.0
        for p in self.pairs:
            x, z = self._apply(s, theta, tx, tz, p[0], p[1], k)
            res = max(res, math.hypot(x - p[3], z - p[4]))
        return theta, tx, tz, k, res

    @staticmethod
    def _apply(s, theta, tx, tz, ax, az, k=1.0):
        ax = s * ax
        c, si = math.cos(theta), math.sin(theta)
        return k * (c * ax - si * az) + tx, k * (si * ax + c * az) + tz

    def ardy_to_vam(self, ax, az):
        return self._apply(self.s, self.theta, self.tx, self.tz, ax, az, self.k)

    def vam_to_ardy(self, vx, vz):
        c, si = math.cos(self.theta), math.sin(self.theta)
        x, z = (vx - self.tx) / self.k, (vz - self.tz) / self.k
        ax, az = c * x + si * z, -si * x + c * z
        return self.s * ax, az

    def dump(self):
        """One line per resting point: ARDY (x, z, heading) -> VaM (x, z, facing). For the log when a fit fails."""
        out = []
        for p in self.pairs:
            out.append(f"ardy ({p[0]:.2f}, {p[1]:.2f}, {math.degrees(p[2]):.0f} deg) -> vam ({p[3]:.2f}, {p[4]:.2f}, {math.degrees(p[5]):.0f} deg)")
        return out

    def describe(self):
        note = ""
        if getattr(self, "moved_on_screen", 0):
            n = self.moved_on_screen
            self.moved_on_screen = 0
            note = f" (she was moved by hand before this: {n} earlier point(s) from the old placement dropped)"
            if self.rotation_from_facing:
                note += "; the rotation is from her facing"
            self.reanchored = False
        elif getattr(self, "reanchored", False):
            self.reanchored = False
            note = (" (she was moved on screen: rotation from her facing, offset re-learned from where she stands now)"
                    if self.rotation_from_facing else
                    " (she was moved on screen: rotation kept, offset re-learned from where she stands now)")
        elif self.dropped is not None:
            d = self.dropped
            dn = getattr(self, "dropped_n", 1)
            which = "one odd point was" if dn == 1 else f"{dn} points that did not agree with the rest were"
            note = (f" ({which} ignored, last: ardy ({d[0]:.2f}, {d[1]:.2f}) -> vam ({d[3]:.2f}, {d[4]:.2f}); "
                    f"a reading from before she was moved, or a world file that lagged a fast walk)")
            self.dropped = None
            self.dropped_n = 1
        if not self.calibrated:
            n = len(self.pairs)
            if n < 2:
                return f"frame link: not calibrated yet ({n} point(s); she needs to have walked somewhere)" + note
            spread = max(math.hypot(p[0] - q[0], p[1] - q[1]) for p in self.pairs for q in self.pairs)
            vspread = max(math.hypot(p[3] - q[3], p[4] - q[4]) for p in self.pairs for q in self.pairs)
            why = []
            if spread < self.min_spread:
                why.append(f"her ARDY positions are too close together ({spread * 100:.0f} cm)")
            if vspread < 0.6 * self.min_spread:
                why.append(f"her VaM position hardly moved ({vspread * 100:.0f} cm): In Place ON, or Senses is not seeing her hips travel")
            if self.residual is not None and self.residual > self.max_residual:
                why.append(f"the two tracks do not line up (best fit still {self.residual * 100:.0f} cm off, scale {self.k:.2f})")
            if not why:
                why.append("the points lie on a line and she did not turn between them (mirror undecided)")
            return f"frame link: not calibrated after {n} point(s): " + "; ".join(why) + note
        return (f"frame link: {'mirrored, ' if self.s < 0 else ''}rotated {math.degrees(self.theta):.0f} deg, scale {self.k:.2f}, offset "
                f"({self.tx:.2f}, {self.tz:.2f}), worst error {self.residual * 100:.0f} cm over {len(self.pairs)} points" + note)


def her_frame_to_vam(self_x, self_z, facing_deg, fwd, right):
    """A point given as metres ahead / to her right, in VaM world coordinates (0 deg = +Z, positive towards +X; right of +Z is +X)."""
    h = math.radians(facing_deg)
    fx, fz = math.sin(h), math.cos(h)
    rx, rz = math.cos(h), -math.sin(h)
    return self_x + fwd * fx + right * rx, self_z + fwd * fz + right * rz


def goal_short_of(from_xz, target_xz, stop):
    """The point `stop` metres short of target on the straight line from `from`. None if already within stop + 0.25 m."""
    dx, dz = target_xz[0] - from_xz[0], target_xz[1] - from_xz[1]
    d = math.hypot(dx, dz)
    if d <= stop + 0.25:
        return None
    k = (d - stop) / d
    return from_xz[0] + dx * k, from_xz[1] + dz * k


if __name__ == "__main__":
    import random

    bad = 0
    for s_true, th_true, tx_true, tz_true, k_true in [(1, 0.0, 0.0, 0.0, 1.0), (1, 0.7, 2.0, -1.0, 0.8), (-1, 0.0, 0.0, 0.0, 1.0), (-1, 2.1, -3.0, 0.5, 1.2), (1, math.pi, 1, 1, 1.0)]:
        f = FrameFit(scale_range=(0.6, 1.6)) if k_true != 1.0 else FrameFit()   # the scale is only free when asked for
        rng = random.Random(1)
        pts = [(0, 0, 0.0), (1.5, 0.3, 0.6), (0.4, 2.0, -1.2), (-1.0, 1.0, 2.0)]
        for ax, az, ah in pts:
            vx, vz = FrameFit._apply(s_true, th_true, tx_true, tz_true, ax, az, k_true)
            vx += rng.uniform(-0.03, 0.03); vz += rng.uniform(-0.03, 0.03)
            vh = s_true * ah + th_true   # heading maps the same way (mirror flips the turning direction)
            # 27 Nov: only the SIGN of heading changes is used here (the mirror vote), so this passes. The real mapping is s*h - theta
            # (rotation_from_heading, checked on the logged pairs in pc/test/test_frame_link.py); do not copy this line for a facing check.
            f.add_pair((ax, az), ah, (vx, vz), vh)
        gx, gz = f.vam_to_ardy(*FrameFit._apply(s_true, th_true, tx_true, tz_true, 2.0, -1.0, k_true))
        ok = f.calibrated and f.s == s_true and abs(_wrap(f.theta - th_true)) < 0.05 and abs(gx - 2.0) < 0.1 and abs(gz + 1.0) < 0.1
        bad += not ok
        print("ok " if ok else "BAD", s_true, round(th_true, 2), "->", f.describe(), "| test goal", round(gx, 2), round(gz, 2))
    # two points only, mirrored: the turning direction must settle the handedness
    f = FrameFit()
    f.add_pair((0, 0), 0.0, (0, 0), 0.0)
    f.add_pair((1.0, 1.0), 0.8, FrameFit._apply(-1, 0.0, 0, 0, 1.0, 1.0), -0.8)
    ok = f.calibrated and f.s == -1
    bad += not ok
    print("ok " if ok else "BAD", "two-point mirror:", f.describe())
    x, z = her_frame_to_vam(1, 1, 90, 2, 0)
    ok = abs(x - 3) < 1e-6 and abs(z - 1) < 1e-6
    bad += not ok
    print("ok " if ok else "BAD", "her frame facing +X, 2 m ahead ->", round(x, 2), round(z, 2))
    print(goal_short_of((0, 0), (3, 4), 1.0))
    raise SystemExit(bad)
