"""root follow model - a float32 model of the arithmetic of RebaseRoot (BVHPlayer_VaMRT.cs) on one horizontal axis.

What this is: SIMULATED. It is not the shipped C# code and it is not VaM. It repeats, with every result rounded to float32 (a struct
pack and unpack round trip, as the C# floats are), the few statements of RebaseRoot that move the root control to where her hips are
and take the same offset off the controllers, so two properties can be read before the owner runs anything. Plan 03-16, D-37; the owner's
evidence of 28 Nov: "The jolt is timed exactly with the root controller jumping to her new position, not with each step".

Per physics step (one axis; the hip's place comes from a path, the control and the offset are state):
    local = hip - rebase                    the controllers are placed at hip - pivot - rebase, the pivot being the control
    d     = local - rest                    where the hip is, in the control's frame, minus where it sits at rest
    a move happens when d is at least the threshold in size; it adds d to the control and to rebase and takes d off local
    body  = control + local                 where the body ends up; its error is body - (the control's start + hip)
Two rules are modelled:
    half   the shipped code up to v6.4: a 0.5 s timer gates the test, and a move needs |d| >= 0.05 m
    step   v6.5: every physics step, a move needs |d| >= the dead-band (rebaseMinMove, read from the shipped file with --file)

Two measures:
    root move  the biggest single move of the root control in two minutes of walking at 0.7 m/s up and down 8 m, at 45, 60, 72, 90
               and 120 physics steps a second (rest 0.013, the control starting at 0.31). The owner's jolt is this number: about 0.36 to
               0.39 m under "half", about 1 cm a step under "step".
    creep      the worst change of the body's place in two minutes motionless at 72 steps a second after walking to a spot, over 16
               cases (spot 1.37 or 3.3333; the control starting at minus the spot plus 0.003 or minus the spot minus 0.004; rest
               0.013 or 0.06; the spot reached in 397 or 400 equal steps). With no dead-band rounding residue moves the root every
               step and the body creeps; with 0.1 mm nothing moves.

Run (from the repo root, in Git Bash; standard library only, a few seconds, starts no other process):
    python vam/test/root_follow_model.py                                  the three rules side by side, exit 0
    python vam/test/root_follow_model.py --file PATH_TO_BVHPlayer_VaMRT.cs  the rule the file declares, checked: exit 0 "root follow
                                                                          model: ok", exit 1 "root follow model: FAIL", exit 2 no file
When the file declares  const float rebaseMinMove = <number>f;  the rule is "step" with that dead-band; otherwise it is "half".
"""
import math
import re
import struct
import sys

RATES = (45, 60, 72, 90, 120)       # physics steps a second
SPEED = 0.7                         # m/s, her walking pace in the stream log of 28 Nov 20:27
SPAN = 8.0                          # m, she walks up and down this far
WALK_S = 120.0
STILL_S = 120.0
REST = 0.013
CONTROL0 = 0.31
MAX_ROOT_MOVE = 0.02                # m: one physics step of walking at 45 steps a second or more (0.7 / 45 = 0.0156)
MAX_CREEP = 1e-6                    # m: one micrometre


def f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def rule_half():
    return ("half", 0.05)


def rule_step(dead_band):
    return ("step", dead_band)


def _moves(rule, hip_path, nsteps, sps, control0, rest):
    """Run nsteps physics steps. Returns (biggest move, error per step as a function of the end state, final error, arrival error list)."""
    kind, thr = rule
    dt = f32(1.0 / sps)
    thr2 = f32(f32(thr) * f32(thr))
    control = f32(control0)
    rebase = f32(0.0)
    rest = f32(rest)
    timer = f32(0.0)
    biggest = 0.0
    worst_err = 0.0
    errs = []
    for i in range(nsteps):
        hip = f32(hip_path(i))
        local = f32(hip - rebase)
        gated = False
        if kind == "half":
            timer = f32(timer + dt)
            if timer < 0.5:
                gated = True
            else:
                timer = f32(0.0)
        if not gated:
            d = f32(local - rest)
            if not (f32(d * d) < thr2):
                control = f32(control + d)
                rebase = f32(rebase + d)
                local = f32(local - d)
                if abs(d) > biggest:
                    biggest = abs(d)
        body = f32(control + local)
        err = body - (f32(control0) + hip)
        errs.append(err)
        if abs(err) > worst_err:
            worst_err = abs(err)
    return biggest, worst_err, errs


def _tri(x, span):
    """A position that goes 0..span..0.. as x grows."""
    p = x % (2.0 * span)
    return p if p <= span else 2.0 * span - p


def root_move(rule, sps):
    n = int(WALK_S * sps)

    def hip(i):
        return REST + _tri(SPEED * (i / float(sps)), SPAN)

    biggest, worst_err, _ = _moves(rule, hip, n, sps, CONTROL0, REST)
    return biggest, worst_err


def creep_cases():
    for spot in (1.37, 3.3333):
        for start in (-spot + 0.003, -spot - 0.004):
            for rest in (0.013, 0.06):
                for arrive in (397, 400):
                    yield spot, start, rest, arrive


def worst_creep(rule):
    sps = 72
    worst = 0.0
    for spot, start, rest, arrive in creep_cases():
        still = int(STILL_S * sps)

        def hip(i, spot=spot, rest=rest, arrive=arrive):
            return rest + spot * (min(i, arrive) / float(arrive))

        _, _, errs = _moves(rule, hip, arrive + still, sps, start, rest)
        creep = abs(errs[-1] - errs[arrive])       # the error at the end minus the error on arrival
        if creep > worst:
            worst = creep
    return worst


def read_rule(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    m = re.search(r"const\s+float\s+rebaseMinMove\s*=\s*([0-9.]+(?:[eE][-+]?[0-9]+)?)f?\s*;", text)
    if m:
        return rule_step(float(m.group(1))), "every physics step, dead-band %s m (rebaseMinMove read from the file)" % m.group(1)
    return rule_half(), "half a second and 5 cm (the file declares no rebaseMinMove)"


def measure(rule):
    moves = []
    drift = 0.0
    for sps in RATES:
        big, werr = root_move(rule, sps)
        moves.append((sps, big))
        drift = max(drift, werr)
    return moves, worst_creep(rule), drift


def side_by_side():
    rules = [("half a second and 5 cm", rule_half()), ("every step, no dead-band", rule_step(0.0)), ("every step, 0.1 mm", rule_step(0.0001))]
    print("root follow model (float32, one axis; SIMULATED, not the shipped code and not VaM)")
    print("  biggest root move in %.0f s of walking at %.1f m/s, m, at %s steps a second" % (WALK_S, SPEED, " / ".join(str(r) for r in RATES)))
    for name, rule in rules:
        moves, creep, drift = measure(rule)
        print("  %-26s root move %s   worst creep %.3g m   body drift while walking %.3g m"
              % (name, " / ".join("%.4f" % m for _, m in moves), creep, drift))
    return 0


def check_file(path):
    try:
        rule, said = read_rule(path)
    except OSError as e:
        print("root follow model: cannot read %s: %s" % (path, e))
        return 2
    print("root follow model (float32, one axis; SIMULATED, not the shipped code and not VaM)")
    print("  rule modelled: %s" % said)
    moves, creep, drift = measure(rule)
    ok = True
    for sps, big in moves:
        good = big <= MAX_ROOT_MOVE
        ok = ok and good
        print("  root move at %3d steps a second: %.4f m (limit %.2f m): %s" % (sps, big, MAX_ROOT_MOVE, "ok" if good else "FAIL"))
    good = creep <= MAX_CREEP
    ok = ok and good
    print("  worst creep motionless, 16 cases: %.3g m (limit %.0e m): %s" % (creep, MAX_CREEP, "ok" if good else "FAIL"))
    print("  body drift against the motion's own path while walking: %.3g m (information only)" % drift)
    print("root follow model: %s" % ("ok" if ok else "FAIL"))
    return 0 if ok else 1


def main(argv):
    if len(argv) >= 2 and argv[0] == "--file":
        return check_file(argv[1])
    if argv:
        print("usage: python vam/test/root_follow_model.py [--file PATH_TO_BVHPlayer_VaMRT.cs]")
        return 2
    return side_by_side()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
