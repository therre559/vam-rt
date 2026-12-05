# Contributing to VaMRT

This is a prototype published so that people who know VaM, Voxta or motion models better than I do can take it further. You do
not need to run the whole stack to help: most of the interesting work is in one layer, and several layers can be worked on
without VaM, without a GPU, or without ARDY at all. Pick the row that matches what you have.

| You have | You can work on | Without |
|---|---|---|
| Python only | the prompter, world plans, move controller, frame link, the lab's rating logic, tests | VaM, GPU, Voxta |
| Python + a 24 GB GPU | ARDY wordings and constraints (`ardy_lab.py`, `constraint_probe.py`, `gait_metrics.py`) | VaM, Voxta |
| VaM + C# | the three plugins: BVH Player, Senses, Face | ARDY, Voxta (the `demo/` BVHs drive the player) |
| Voxta | the scenario script: mood model, action inference, voice tags, narration parsing | ARDY, VaM |
| Everything | the joins between layers, which is where most of the bugs are | — |

## How it fits together (the only diagram you need)

```
 you speak ──► Voxta (LLM, TTS, mood script) ──┐
                                               │ action requests / stage directions
                                               ▼
                               motion_prompter.py  ── writes ──►  C:\ARDY2BVH\prompt.txt
                               (fast paths, LLM translation,          │ one line: "A person walks forward. @4 >> A person stands upright."
                                world plans, idle life, mood style)   ▼
                                                            ardy_stream.py  (ARDY, receding horizon, 0.89 s chunks)
                                                            + stream_extras.py (holds, guards, frame link, follow)
                                                            + move_control.py (walk to a point), world_moves.py (seat / bed plans)
                                                                      │ writes
                                                                      ▼
                                                       C:\ARDY2BVH\out\latest_vam.bvh  (16 frames, atomic replace)
                                                                      │ polled every 0.1 s
                                                                      ▼
   VaM ◄── BVHPlayer_VaMRT.cs (queue, swap at clip end, blend, floor, Soft Arms) ──► Saves\PluginData\ardy_player.json (stalls, queue, speed)
    │                                                                                            ▲ read by the stream each chunk
    ├── VaMRT_Senses.cs ──► Saves\PluginData\vamrt_world.json  (objects, you, her position and facing) ──► stream + prompter
    ├── VaMRT_Face.cs   ◄── Voxta (six mood axes, face cues, speaking)
    └── VoxtaTouchElite ──► Voxta (touch and penetration events)
```

Everything crosses layer boundaries through **files**, on purpose. That is what lets you replace any one box: a different motion
model that writes the same BVH, a different engine that reads it, a different chat system that writes the same prompt line.

The file contract, in one place:

| File | Writer | Reader | Format |
|---|---|---|---|
| `prompt.txt` | prompter (or you, by hand) | stream | first line: `<wording> [@N chunks] [>> next wording]`, or `/approach x z speed`, `/goto`, `/walk`, `/stop`, `/home`, `/reset` |
| `ardy_request.json` | Voxta script via the VaM plugin | prompter | `{"request": "...", "mood": {...}}` |
| `out/latest_vam.bvh` | stream | BVH Player | 20 fps BVH, 16 frames, ARDY skeleton mapped to VaM controls |
| `Saves/PluginData/vamrt_world.json` | Senses | stream, prompter | objects with `x z yaw y tags`, `self`, `player` |
| `Saves/PluginData/ardy_player.json` | BVH Player | stream | `queued stalls stall_s swaps speed_pct fps` once a second |
| `Saves/PluginData/vamrt_frame.json` | stream | stream (next session) | `{"mirror": true, "scale": 1.0}` |
| `verified_prompts.json` | `ardy_lab.py` | prompter, stream | wordings ARDY actually performs, by key (`dance.slow`, `lie.back`, …) |

## Where help is wanted

Open issues are labelled. The ones I would most like someone else to take, roughly in order of value:

1. **Seated pose quality** — the sit stops at seat height on a mid-descent frame. ARDY supports root-height constraints; a
   constraint on "sits in a chair" would let the model settle her instead of freezing her. `constraint_probe.py` is the harness.
2. **Verified wordings** — many poses the model can do are not rated yet (`director_candidates.txt` has candidates waiting:
   `lie.back`, `lie.side`, `turn.pivot`, `walk.plain`). One lab session with a GPU adds them for everyone. No VaM code involved.
3. **HoldState consolidation** — five mechanisms (anchor, FreezeHold, StandGuard, PostureGuard, GroundSnap) share one decision,
   "is she in the pose and may we stop generating it", and they interact. One object, same rules. `stream_extras.py`.
4. **Prompter split** — `motion_prompter.py` is ~2,000 lines: request parsing, LLM translation, posture inference, world dispatch,
   idle life, mood. It works; it is hard to change safely. Structure only, behaviour unchanged, `--selftest` is the regression.
5. **Stable plugin addressing** — the Voxta script addresses the BVH Player and Face by `plugin#N_…`; add a plugin in front and
   the numbers change. Anyone who knows a stable scheme in VaM's storable API would fix a whole class of support questions.
6. **Voice tags** — the model rarely emits the style tags the mood asks for; Voxta reply prefixing is the next thing to try.
7. **Gaze at objects** — Face looks at the player only; Senses knows where everything is.
8. **Follow at close range** — short follow hops when you are under a metre away end in odd facings; probably a minimum distance.

Smaller, self-contained: a `demo/` folder of lab BVHs so the player can be tested without ARDY; unit tests for `world_frame.FrameFit` (it has a known-answer: see the tests in
`world_frame.py`'s docstring).

## Running things without the whole stack

- **Prompter alone**: `python pc\scripts\motion_prompter.py --selftest` runs the fast-path table against expected prompt lines.
  Add a case when you add a fast path.
- **Stream alone (needs ARDY + GPU, no VaM)**: `python pc\scripts\ardy_stream.py --no-moves --metrics-file metrics.tsv` and type
  prompts; the seam meter and `root y` / `lowest joint` columns tell you most of what VaM would show.
- **Lab**: `python pc\scripts\ardy_lab.py --suite poses` plays each candidate wording for 6 s and asks you to rate it; results
  go to `verified_prompts.json`. VaM is only needed to *watch*; a BVH viewer works too.
- **Player alone**: load the var, point the BVH Player at any 20 fps BVH, use the test-walk button. For streaming behaviour, copy
  BVHs into `out\latest_vam.bvh` by hand and watch the Watch Status line (`stalls`, `queued`, `clip every`).
- **Voxta script alone**: `node voxta\harness62.js` runs scenes A-F through the real embedded script (the copy inside the scenario JSON, not a
  pasted one), then all node tests, and exits non-zero if any fails. No Voxta needed (`--dry-run` on the prompter prints prompt lines without writing them).
  - `node --import ./voxta/test/register.mjs --test "voxta/test/*.test.mjs"` runs just the node tests (quote the glob; a directory argument fails on Node 24).
    `register.mjs` stubs `@voxta`, so the tests import the scripts extracted from the scenario file: `voxta/scenario mood v62 (owner rig).json`
    in the working repo, the release scenario `voxta/scenario mood vNN.json` in a release tree (`voxta/test/load.mjs` picks).
  - `python voxta/sync_scenarios.py --check` says whether both scenario files embed exactly `voxta/mood62.js` plus the three plugin-id lines of the rig; `--write` fixes them.
    Edit `mood62.js`, run `--write`, then import the scenario files into Voxta by hand.

## Conventions

- **Fix root causes, not symptoms.** Nearly every mechanism in `stream_extras.py` exists because of a specific log; the comment
  above it says which. Keep doing that: when you add a guard, say what you saw.
- **Measure in the lab before changing a wording.** A wording that looks right in your head may flail; the lab exists so we
  stop guessing. The same goes for timing changes: `--metrics-file` and the player's status file are the ground truth, not the eye.
- **Keep the file contract stable.** Add fields; do not rename or remove them. Both sides are versioned loosely and people run
  mixed versions.
- **C# must compile on VaM's Mono 5 / C# 6.** No `?.` on Unity objects, no `out var`, no reflection (VaM's plugin scan rejects
  it), no tuples. Check with `mcs` if you have it; the error list should be only missing-Unity-type errors.
- **No keys in the repo, and none in any file.** The OpenRouter key lives in the Windows user variable `OPENROUTER_API_KEY`; `pc\config.bat`
  (gitignored; `config.example.bat` shows the shape) only names that variable. Before a
  PR: `git log -S sk-or- --all --oneline -- . ':(exclude)*.md'` should print nothing.
- **Logs are the interface.** Users will paste the stream console into an issue; a change that makes the log less readable is a
  regression even if the motion is better.

## Sending changes

Fork, branch, PR. Say which layer you touched, what log line or behaviour it fixes, and how you tested it (lab run, selftest,
VaM session). A short clip beats a paragraph for anything visual. Include the stream log for anything about timing or movement.

If you would rather talk first: open an issue titled with the layer (`stream:`, `prompter:`, `player:`, `face:`, `senses:`,
`voxta:`) and what you want to change. I answer those.

## Licence

MIT for everything in this repo. The BVH Player is derived from ElkVR / VRAdultFun's (CC BY); ARDY is NVIDIA's under the Open
Model Agreement; the text encoder is the Voxta team's build. Keep attributions when you move code around.
