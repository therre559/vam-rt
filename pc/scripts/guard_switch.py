"""guard_switch.py - the guard table and the hook every guard decision of the stream passes through (phase 3: D-01, D-03, D-03a, D-00f).

What the switch is for: the guard audit of phase 3 needs every guard to be switchable (act, watch, off) mid-sitting, one group at a time, so that
a fault can be traced to one group and nothing is taken away blind. This file holds the table of the 31 guards (GUARDS, five groups, GROUPS) and
the record of every other guard-list row (NOT_SWITCHED): the guard list of 27 Nov (guard_list_2026-11-27.md in the docs folder) has 96 rows, and
none may be left without a switch or a written reason.

In this copy the switch is a hook that always says "act" (28 Nov, D-00f, second plan check: "a refactor and a behaviour change never go out in
the same deploy"). The rewiring goes out alone, in Deploy R (plan 03-11); plan 03-12 adds the modes, the command, the launch flag and the
lines a person can see, in a later copy of its own. This file adds no guard, deletes none and changes what none of them does.
Standard library only; Python 3.11 syntax.
"""

GROUPS = {
    "A": "sit and lie holds",
    "B": "upside-down block",
    "C": "standing guards and the standing anchor",
    "D": "move rules",
    "E": "request-line rules",
}

# One entry per guard that can be switched: name, rows (the guard-list rows it covers), group, where (the module that holds its decision) and
# what (one plain sentence). The 15 whose where is "ardy_stream" are wired in plan 03-01; the 12 of "stream_extras" and the 4 of "move_control"
# in plan 03-02. A test ties the ardy_stream names to their call sites.
GUARDS = [
    # ---- group A: sit and lie holds
    {"name": "seat_hold", "rows": ("H6",), "group": "A", "where": "stream_extras",
     "what": "Holds her at the seat height when her hips come down to a chair she was sent to, instead of letting the sit finish."},
    {"name": "freeze_hold", "rows": ("H5", "H7", "H8", "H11"), "group": "A", "where": "stream_extras",
     "what": "Stops asking the model once she has reached a bend, a low pose or a seat, plays that frame until the prompt changes, and gives up when she never gets down."},
    {"name": "lie_retry", "rows": ("H9",), "group": "A", "where": "ardy_stream",
     "what": "Asks once more, from a clean start, for a lie-down the model ignored (it brought her down by less than 8 cm)."},
    {"name": "bed_raise", "rows": ("H10",), "group": "A", "where": "stream_extras",
     "what": "Raises a lie-down towards the top of the bed as her hips come down, and slides her onto the bed once the pose is held."},
    {"name": "hold_sanity", "rows": ("G9",), "group": "A", "where": "stream_extras",
     "what": "Refuses to hold a frame that is below the floor or upside down, and leaves it to the other guards."},
    {"name": "pose_guard", "rows": ("G8",), "group": "A", "where": "ardy_stream",
     "what": "Sends her back to standing when a held pose keeps coming apart (its anchor was released 3 times in a row)."},
    # ---- group B: the upside-down block
    {"name": "upside_down", "rows": ("G1",), "group": "B", "where": "ardy_stream",
     "what": "Throws away a chunk in which both feet are above the head, then tries again, then goes back to standing, then restarts her motion."},
    # ---- group C: standing guards and the standing anchor
    {"name": "run_guard", "rows": ("G2",), "group": "C", "where": "ardy_stream",
     "what": "Tells her to stop when she keeps moving fast for 3 chunks although she was asked to stand still."},
    {"name": "duration_guard", "rows": ("G3",), "group": "C", "where": "ardy_stream",
     "what": "Goes back to the last settled pose when an open-ended movement keeps moving for 60 seconds without calming down."},
    {"name": "dead_watchdog", "rows": ("G4",), "group": "C", "where": "ardy_stream",
     "what": "Switches a styled movement to its plain wording when it produces no movement for 3 chunks."},
    {"name": "stand_release", "rows": ("G5",), "group": "C", "where": "ardy_stream",
     "what": "Lets go of an anchored standing pose that is crouched (hips more than 6% below her usual standing height)."},
    {"name": "deep_crouch", "rows": ("G6",), "group": "C", "where": "ardy_stream",
     "what": "Asks her to stand up when she has stayed far below her standing height for 4 chunks."},
    {"name": "posture", "rows": ("G7",), "group": "C", "where": "ardy_stream",
     "what": "Lets go of an anchored standing pose with a hand raised or a lean, and later asks her to lower her arms and stand upright."},
    {"name": "hold_anchor", "rows": ("H1",), "group": "C", "where": "ardy_stream",
     "what": "Saves the pose she has settled into, so that every later chunk restarts from it and the pose cannot drift."},
    {"name": "anchor_refusal", "rows": ("H2",), "group": "C", "where": "ardy_stream",
     "what": "Refuses to save a standing pose that is crouched or not upright, or a sit or lie that the freeze-hold is still waiting for."},
    {"name": "anchor_release", "rows": ("H3",), "group": "C", "where": "ardy_stream",
     "what": "Drops the saved pose when a chunk ends more than 6 cm (on average per joint) away from it."},
    {"name": "hold_blend", "rows": ("H4",), "group": "C", "where": "ardy_stream",
     "what": "Eases the start and end of a chunk onto the saved pose so that a held pose does not twitch."},
    {"name": "ground_snap", "rows": ("H12",), "group": "C", "where": "stream_extras",
     "what": "Slides a chunk down (at most 1.5 cm per chunk and 30 cm in all) when her lowest joint floats above the floor."},
    # ---- group D: move rules
    {"name": "move_limit", "rows": ("M2",), "group": "D", "where": "move_control",
     "what": "Refuses a move to a goal farther than the move limit (8 m, /home 60 m) or one she is already at."},
    {"name": "move_deadline", "rows": ("M4",), "group": "D", "where": "move_control",
     "what": "Past max(8 s, 3 x length / speed + 6 s) a move is over: she brakes to a stop."},
    {"name": "arrival_radius", "rows": ("M5",), "group": "D", "where": "move_control",
     "what": "Ends a move as soon as she is within the arrival radius of the goal, wherever she is."},
    {"name": "move_settle", "rows": ("M6", "H13"), "group": "D", "where": "move_control",
     "what": "Overrides the wording for the 2 chunks after a move arrives so that she brakes, stops and stands where she is."},
    {"name": "turn_first", "rows": ("M8",), "group": "D", "where": "stream_extras",
     "what": "Plays a half turn first, and waits, when the goal is 110 degrees or more round from where she faces."},
    {"name": "staging_skip", "rows": ("M9",), "group": "D", "where": "stream_extras",
     "what": "Skips the staging point of a move when it is within 0.4 m of her."},
    {"name": "leg_cut", "rows": ("M9",), "group": "D", "where": "stream_extras",
     "what": "Cuts a goal farther than --max-move to max-move minus 0.2 m and walks the rest as another leg."},
    {"name": "correction_step", "rows": ("M10",), "group": "D", "where": "stream_extras",
     "what": "Adds one planned step to the exact spot when a move with something to follow missed its goal by 0.3 to 1.2 m."},
    {"name": "reanchor", "rows": ("M11",), "group": "D", "where": "stream_extras",
     "what": "Re-learns where she is on screen (and pauses follow) when a move missed its goal by more than 1.2 m."},
    {"name": "social_facing", "rows": ("M16",), "group": "D", "where": "stream_extras",
     "what": "Turns her, or steps her, towards you when you have stood more than 75 degrees off her front for 6 seconds."},
    {"name": "turn_wait", "rows": ("M20",), "group": "D", "where": "stream_extras",
     "what": "Makes a walk wait for the turn queued before it, and forces the turn after 12 seconds."},
    # ---- group E: request-line rules
    {"name": "repeat_drop", "rows": ("G14",), "group": "E", "where": "ardy_stream",
     "what": "Drops a prompt line that equals the plan in effect, as 'already doing that'."},
    {"name": "part_cap", "rows": ("G15",), "group": "E", "where": "ardy_stream",
     "what": "Cuts a timed part longer than 180 seconds to 180 seconds."},
]

_PROMPTER = "prompter (D-12)"
_WATCHER = "watcher"
_NOT = "not a guard"

# Every guard-list row that no GUARDS entry cites, with its kind and one plain sentence saying why it is not on the switch (first plan check of
# 28 Nov: no row may be left without a switch or a recorded reason before sitting B). H13 is not here: move_settle cites it.
NOT_SWITCHED = {
    # ---- the prompter: not on the stream's switch, because in phase 3 the prompter is only loosened (D-04); plan 03-04 lists offline what it
    # refuses, its verdict comes under D-12 and its removal in phase 03.2
    "P1": (_PROMPTER, "A prompter rule (the format check of a line: characters, parts, @N, length), not on the stream's switch; it is loosened, not switched (D-04), and judged under D-12; no switch of its own."),
    "P2": (_PROMPTER, "A prompter rule (the banned words, jump among them), not on the stream's switch; plan 03-04 lists what it refuses, its verdict comes under D-12; no switch of its own."),
    "P3": (_PROMPTER, "A prompter rule (clothing words are not a motion), not on the stream's switch; judged under D-12; no switch of its own."),
    "P4": (_PROMPTER, "A prompter rule (the free-marker and posture-order checks), not on the stream's switch; judged under D-12; no switch of its own."),
    "P5": (_PROMPTER, "A prompter rule (silent rewrites of the model's line, names become someone), not on the stream's switch; judged under D-12; no switch of its own."),
    "P6": (_PROMPTER, "A prompter rule (adds the missing sit-down or stand-up before a part), not on the stream's switch; judged under D-12; no switch of its own."),
    "P7": (_PROMPTER, "A prompter rule (a copy of the current line or a refusal is asked again, then KEEP), not on the stream's switch; judged under D-12; no switch of its own."),
    "P8": (_PROMPTER, "A prompter rule (the language model's own KEEP and upright-substitute instructions), not on the stream's switch; judged under D-12; --strict picks the stricter list, nothing removes the KEEP rule."),
    "P9": (_PROMPTER, "A prompter rule (constrained output on a server that offers it), not on the stream's switch; judged under D-12; own switch: environment variable MOTION_NO_GRAMMAR."),
    "P10": (_PROMPTER, "A prompter rule (clothing clauses are dropped from a request), not on the stream's switch; judged under D-12; no switch of its own."),
    "P11": (_PROMPTER, "A prompter rule (a fast-path KEEP for scene text), not on the stream's switch; judged under D-12; own switch: --no-fast."),
    "P12": (_PROMPTER, "A prompter rule (a fast-path KEEP for handstands, flips and the like), not on the stream's switch; judged under D-12; own switch: --no-fast."),
    "P13": (_PROMPTER, "A prompter rule (the fast-path rewrite of jump and hop to a bounce), not on the stream's switch; judged under D-12; own switch: --no-fast."),
    "P14": (_PROMPTER, "A prompter rule (the fast-path decline list), not on the stream's switch; judged under D-12; own switch: --no-fast."),
    "P15": (_PROMPTER, "A prompter rule (fast-path substitutions and posture KEEPs), not on the stream's switch; judged under D-12; own switches: --no-fast, --styles."),
    "P16": (_PROMPTER, "A prompter rule (the fast path in general, a fixed wording instead of the language model), not on the stream's switch; judged under D-12; own switch: --no-fast."),
    "P17": (_PROMPTER, "A prompter rule (lifetimes: an open-ended walk or wave gets an end), not on the stream's switch; judged under D-12; own switch: --no-lifetime."),
    "P18": (_PROMPTER, "A prompter rule (the translation cache replays stored answers, KEEPs included), not on the stream's switch; judged under D-12; own switches: --no-cache, --clear-cache."),
    "P19": (_PROMPTER, "A prompter rule (keeps only the clauses the fast path can do), not on the stream's switch; judged under D-12; own switch: --no-fast."),
    "P20": (_PROMPTER, "A prompter rule (the final reject when nothing valid was produced), not on the stream's switch; judged under D-12; no switch of its own."),
    "P21": (_PROMPTER, "A prompter rule (she already faces you, so no turn), not on the stream's switch; judged under D-12; no switch of its own."),
    "P22": (_PROMPTER, "A prompter rule (world-move KEEPs: already within reach, already there), not on the stream's switch; judged under D-12; own switch: --no-moves."),
    "P23": (_PROMPTER, "A prompter rule (a negation in the request is not a move), not on the stream's switch; judged under D-12; own switch: --no-moves."),
    "P24": (_PROMPTER, "A prompter rule (a /go goal farther than 7.5 m is shortened), not on the stream's switch; judged under D-12; own switch: --no-moves."),
    "P25": (_PROMPTER, "A prompter rule (a narrated place that Senses does not report), not on the stream's switch; judged under D-12; no switch of its own."),
    "P26": (_PROMPTER, "A prompter rule (a follow-up that cannot be turned into a motion), not on the stream's switch; judged under D-12; no switch of its own."),
    "P27": (_PROMPTER, "A prompter rule (the mood restyle of walks and gestures), not on the stream's switch; judged under D-12; own switch: --no-mood."),
    "P28": (_PROMPTER, "A prompter rule (idle life restrictions and weights), not on the stream's switch; judged under D-12; own switches: --no-idle, --idle-allow idle.pace."),
    "P29": (_PROMPTER, "A prompter rule (writes the seat and bed hints that the sit and bed holds read), not on the stream's switch; judged under D-12; own switch: --no-moves."),
    # ---- the stream's rows that are not guards
    "G10": (_NOT, "A performance control: it drops one denoising step when a chunk takes too long and changes no pose, plan or request; own switch --steps-min 0, and it is held while a seed is active (plan 03-03)."),
    "G11": (_NOT, "A retry of the latest_vam.bvh write: file plumbing, it changes nothing she does."),
    "G12": (_NOT, "Playback timing: the next chunk waits while the BVH Player has clips queued so that none is dropped; the motion itself is unchanged."),
    "G13": (_NOT, "A calibration of the stream's facing sign from her own walking: nothing is refused, held or rewritten."),
    "G16": (_NOT, "Input hygiene: a launch option inside a prompt line belongs on the launch command, and a note is printed."),
    "G17": (_NOT, "File plumbing: the prompt file must not keep saying a command after it ran."),
    "G18": (_NOT, "An unknown command has nothing to run, and a line is printed."),
    "H14": (_NOT, "A forced fault for testing the watcher, typed by hand only (plan 02-07)."),
    # ---- move and frame rows that are not guards
    "M1": (_NOT, "How a move drives the chunks: turning it off means no moves at all (--max-move 0)."),
    "M3": (_NOT, "Input bounds of the typed /speed and /accel commands; the printed value shows the clamp."),
    "M7": (_NOT, "A walk mode with its own flag (--free-walk)."),
    "M12": (_NOT, "Frame-link bookkeeping after a jump of her position with no move running."),
    "M13": (_NOT, "Which points the frame fit learns from."),
    "M14": (_NOT, "When a resting pair is taken for the frame fit."),
    "M15": (_NOT, "How the frame link is learned before the first approach, without which no move can be aimed."),
    "M17": (_NOT, "The Follow feature's own start conditions; its switch is the Follow toggle in Senses."),
    "M18": (_NOT, "No position from Senses, so there is nothing to aim at, and a line is printed."),
    "M19": (_NOT, "The sequencing of a then= line."),
    "M21": (_NOT, "Error handling in the world link: a failed tick is skipped with a line."),
    "M22": (_NOT, "The MOVE result report, which only reports."),
    "M23": (_NOT, "The route /home takes; its 60 m limit is checked at the move_limit site (M2) and obeys that switch."),
    "M24": (_NOT, "A warning: the move runs."),
    # ---- the Phase 2 watcher: already watch-only by default (shadow), own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)
    "W1": (_WATCHER, "The Phase 2 watcher (stall verdict): watch-only by default (shadow), own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)."),
    "W2": (_WATCHER, "The Phase 2 watcher (loop verdict): watch-only by default (shadow), own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)."),
    "W3": (_WATCHER, "The Phase 2 watcher (jump verdict): watch-only by default (shadow), own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)."),
    "W4": (_WATCHER, "The Phase 2 watcher (deadline verdict): watch-only by default (shadow), own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)."),
    "W5": (_WATCHER, "The Phase 2 watcher (wrong place verdict): watch-only by default (shadow), own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)."),
    "W6": (_WATCHER, "The Phase 2 watcher (wrong pose verdict): watch-only by default (shadow), own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)."),
    "W7": (_WATCHER, "The Phase 2 recovery ladder: acts only with --recovery on, own switch --recovery and /recovery, switched on last in phase 03.4 (D-00b)."),
    "W8": (_WATCHER, "The Phase 2 watcher keeps a move's result line back for the pose check: own switch --recovery, switched on last in phase 03.4 (D-00b)."),
    "W9": ("cross-reference", "The same entry as H14 (the typed /test stall), recorded there."),
    "W10": (_WATCHER, "The typed /test pose of the Phase 2 watcher: a forced fault for testing, typed by hand only, so it never acts by itself."),
    "W11": (_WATCHER, "The refusals of the typed /test commands of the Phase 2 watcher: they only print a line, no switch of its own."),
}


def fire(name, reason=None, episode=None):
    """28 Nov, D-00f: in this copy every guard acts. reason and episode may be values or zero-argument callables; they are not used here
    (plan 03-12 prints them for a guard on watch)."""
    return True
