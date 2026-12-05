"""bvh_replay.py - read a saved BVH chunk back into the arrays the stream's guards take.

Why it exists (plan 03-10, D-01: the guard audit is run offline first; research F3, F10): the saved chunks in the moves folder
(<VaM folder>\\Saves\\Animation\\ardy\\moves, written with `--keep-moves`) are the only record of what was really played. The stream's
guard classes take plain numpy arrays and need no GPU, so a chunk read here can be handed to them with the guard switched off or on,
with no sitting. Plan 03-04 builds the replay and the audit report on this.

What it returns (the key names of hold_blend.py, each with a leading batch axis of 1, like the stream's own step output):
  local_rot_mats  [1, T, J, 3, 3]  local rotation of each joint
  root_positions  [1, T, 3]        the root's position, metres
  posed_joints    [1, T, J, 3]     world position of each joint, metres (forward kinematics from the file's offsets)
  names           the J joint names IN FILE ORDER (depth first, as the file lists them; the file holds VaM bone names)
  fps             1 / Frame Time
The joint axis is in FILE order. It is NOT ARDY's own bone order (ardy2bvh writes the joints depth first): use ardy_idx(names) to find
a joint, never a fixed number.

Convention (confirmed against ardy2bvh.write_bvh by the round trip in pc/test/test_bvh_replay.py): the rotation channels of a joint
are INTRINSIC rotations in the order the file lists them, so "Zrotation Xrotation Yrotation" gives R = Rz @ Rx @ Ry (scipy's "ZXY").
OFFSET and position channels are centimetres in the file and metres here (the stream writes positions times 100). The file is only
ever opened for reading; this module writes nothing.

numpy and the standard library only (ardy_to_vam imports only the standard library at the top), so it runs without scipy, torch or a GPU.

Command line:  python pc/scripts/bvh_replay.py --summary <folder>   counts the chunk files per wording and gives the first and last time
"""
import argparse
import os
import re
import sys

import numpy as np

try:
    from ardy_to_vam import VAM_NAMES
except ImportError:  # run as a script from another folder
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from ardy_to_vam import VAM_NAMES

ROT = "local_rot_mats"       # [1, T, J, 3, 3]
ROOT = "root_positions"      # [1, T, 3]
JOINTS = "posed_joints"      # [1, T, J, 3]

_AXIS = {"X": 0, "Y": 1, "Z": 2}
_ARDY_OF = {vam: ardy for ardy, vam in VAM_NAMES.items()}     # VaM bone name -> ARDY joint name


# --------------------------------------------------------------------------- reading
def _axis_rotation(axis, degrees):
    """Rotation matrices [..., 3, 3] about one axis (0 = X, 1 = Y, 2 = Z) for angles in degrees [...]; the right-handed standard form."""
    a = np.radians(np.asarray(degrees, dtype=np.float64))
    c, s = np.cos(a), np.sin(a)
    R = np.zeros(a.shape + (3, 3))
    i, j = (axis + 1) % 3, (axis + 2) % 3
    R[..., axis, axis] = 1.0
    R[..., i, i] = c
    R[..., i, j] = -s
    R[..., j, i] = s
    R[..., j, j] = c
    return R


def parse_bvh(text):
    """The text of a BVH -> (names, parents, offsets_cm [J,3], channels [per joint list of names], frames [T, columns], frame_time)."""
    tok = text.split()
    names, parents, offsets, channels = [], [], [], []
    stack = []            # joint index of each open brace; None for an End Site
    pending = None
    n = len(tok)
    p = 0
    while p < n and tok[p] != "MOTION":
        t = tok[p]
        if t in ("ROOT", "JOINT"):
            parent = next((s for s in reversed(stack) if s is not None), -1)
            names.append(tok[p + 1])
            parents.append(parent)
            offsets.append([0.0, 0.0, 0.0])
            channels.append([])
            pending = len(names) - 1
            p += 2
        elif t == "End":                      # End Site: a leaf marker, skipped
            pending = None
            p += 2
        elif t == "{":
            stack.append(pending)
            p += 1
        elif t == "}":
            stack.pop()
            p += 1
        elif t == "OFFSET":
            if stack and stack[-1] is not None:
                offsets[stack[-1]] = [float(tok[p + 1]), float(tok[p + 2]), float(tok[p + 3])]
            p += 4
        elif t == "CHANNELS":
            k = int(tok[p + 1])
            channels[stack[-1]] = tok[p + 2:p + 2 + k]
            p += 2 + k
        else:
            p += 1
    if not names or p >= n:
        raise ValueError("no HIERARCHY or no MOTION in this BVH")
    # MOTION, "Frames:", N, "Frame", "Time:", dt, then the numbers
    frames_n = int(tok[p + 2])
    frame_time = float(tok[p + 5])
    cols = sum(len(c) for c in channels)
    data = np.asarray(tok[p + 6:], dtype=np.float64)
    if data.size != frames_n * cols:
        raise ValueError(f"BVH says {frames_n} frames of {cols} values but holds {data.size} numbers")
    return names, parents, np.asarray(offsets, dtype=np.float64), channels, data.reshape(frames_n, cols), frame_time


def read_bvh(path):
    """Read one saved chunk. Returns {local_rot_mats, root_positions, posed_joints, names, fps} (see the module docstring)."""
    with open(path, "r") as f:                # read only, never written
        names, parents, offsets, channels, frames, frame_time = parse_bvh(f.read())
    T, J = frames.shape[0], len(names)
    rot = np.zeros((T, J, 3, 3))
    local_t = np.zeros((T, J, 3))             # offset + position channels, metres, in the parent's frame
    col = 0
    for j in range(J):
        R = np.broadcast_to(np.eye(3), (T, 3, 3))
        move = np.tile(offsets[j] / 100.0, (T, 1))
        for ch in channels[j]:
            vals = frames[:, col]
            col += 1
            axis = _AXIS[ch[0].upper()]
            if ch.lower().endswith("position"):
                move[:, axis] += vals / 100.0
            else:                                 # intrinsic: each rotation is applied in the frame the previous ones made
                R = R @ _axis_rotation(axis, vals)
        rot[:, j] = R
        local_t[:, j] = move
    # forward kinematics: file order lists a parent before its children
    world_rot = np.zeros((T, J, 3, 3))
    pos = np.zeros((T, J, 3))
    for j in range(J):
        q = parents[j]
        if q < 0:
            world_rot[:, j] = rot[:, j]
            pos[:, j] = local_t[:, j]
        else:
            world_rot[:, j] = world_rot[:, q] @ rot[:, j]
            pos[:, j] = pos[:, q] + np.einsum("tab,tb->ta", world_rot[:, q], local_t[:, j])
    roots = [j for j in range(J) if parents[j] < 0]
    return {ROT: rot[None], ROOT: pos[None, :, roots[0], :], JOINTS: pos[None], "names": names, "fps": 1.0 / frame_time}


def ardy_idx(names):
    """The joint keys of ardy_stream._joint_indices (head, rfoot, lfoot, lhip, rhip, lhand, rhand, lshoulder, rshoulder, hips)
    as indices into `names`. Both VaM bone names (a saved chunk) and ARDY names (a file straight from ardy2bvh) are understood.
    None if head or a foot is missing, as the stream's function does; optional keys whose joint is missing are left out."""
    where = {}
    for i, name in enumerate(names):
        where.setdefault(_ARDY_OF.get(name, name), i)
    if not all(k in where for k in ("Head", "RightFoot", "LeftFoot")):
        return None
    wanted = {"head": "Head", "rfoot": "RightFoot", "lfoot": "LeftFoot", "lhip": "LeftUpLeg", "rhip": "RightUpLeg",
              "lhand": "LeftHand", "rhand": "RightHand", "lshoulder": "LeftArm", "rshoulder": "RightArm", "hips": "Hips"}
    return {key: where[joint] for key, joint in wanted.items() if joint in where}


# --------------------------------------------------------------------------- the folder summary
# 28 Nov, D-01: offline first; split from plan 03-04. Names look like HHMMSS_<wording, lowercased, truncated>_<chunk number>.bvh
_NAME = re.compile(r"^(?:(\d{6})_)?(.+?)(?:_(\d+))?\.bvh$", re.IGNORECASE)


def summarize_folder(path):
    """Count the chunk files per wording and give the first and last HHMMSS, reading the NAMES only (no file is opened).
    Returns {"total", "first", "last", "groups": {wording: {"count", "first", "last"}}}; a name without a time has None for first/last.
    The times are compared as text, so a folder that crosses midnight is not ordered by day (the 27 Nov chunks are one day)."""
    groups = {}
    times = []
    total = 0
    for fn in sorted(os.listdir(path)):
        m = _NAME.match(fn)
        if not m:
            continue
        stamp, wording = m.group(1), m.group(2)
        g = groups.setdefault(wording, {"count": 0, "first": None, "last": None})
        g["count"] += 1
        total += 1
        if stamp:
            times.append(stamp)
            g["first"] = stamp if g["first"] is None else min(g["first"], stamp)
            g["last"] = stamp if g["last"] is None else max(g["last"], stamp)
    return {"total": total, "first": min(times) if times else None, "last": max(times) if times else None, "groups": groups}


def format_summary(summary):
    """The per-wording table and the total, as lines of text."""
    lines = ["  count  first   last    wording"]
    for wording, g in sorted(summary["groups"].items(), key=lambda kv: (-kv[1]["count"], kv[0])):
        lines.append(f"  {g['count']:5d}  {g['first'] or '-':6}  {g['last'] or '-':6}  {wording}")
    lines.append(f"total {summary['total']} files in {len(summary['groups'])} groups, first {summary['first'] or '-'}, "
                 f"last {summary['last'] or '-'}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read saved BVH chunks (read only).")
    ap.add_argument("--summary", metavar="FOLDER", required=True, help="count the chunk files per wording; reads the names only")
    args = ap.parse_args(argv)
    if not os.path.isdir(args.summary):
        print(f"ERROR: not a folder: {args.summary}")
        return 2
    for line in format_summary(summarize_folder(args.summary)):
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
