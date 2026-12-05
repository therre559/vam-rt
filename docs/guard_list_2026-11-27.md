# Guard list, 27 Nov 2026 (read-only inventory)

Step one of the guard audit: the list only. Nothing here was tested, switched off or changed. Line numbers are in the repo
(`pc/scripts/...`) as of commit `e588ead`. The live copies in `ardy-main\scripts` were the same as the repo when this was written
(compared byte for byte, line endings aside).

Logs read:

| Log | Span | Code |
|---|---|---|
| `logs\stream_20261127_144846.log` ("14:48 run") | 14:48-16:16 | older code: no motion supervisor, no SHADOW lines |
| `logs\stream_20261127_161959.log` ("16:19 run", the live sitting) | 16:19 onward. Read at 17:32:56, 290,875 bytes. No guard line after 17:18:15 | plan 02-07 code (watcher in shadow) |
| `logs\prompter_20261127_144848.log` ("prompter 14:48") | 14:48-16:16 | |
| `logs\prompter_20261127_162002.log` ("prompter 16:20") | 16:20-16:54 | |
| Older: 8 stream logs and 9 prompter logs, 22-25 Nov | log files start on 22 Nov | |

Move ids (m1..m15) come from the `MOVE start` lines of the 16:19 run. "after mN" means the event came after that move had ended.

## Summary

I found **96 rows**: 29 in the prompter, 18 stream guards on the generated motion (5 of them act on the request, not the motion),
14 holds and pins, 24 move and frame rules, and 11 in the new Phase 2 watcher (watch-only). Two rows point to other rows (H13 and
W9), so there are 94 distinct entries.
**32 of them leave no log line of their own when they act (or act mostly unlogged).** You cannot count them from the logs. They are
listed together under "Silent restrictions". **52 can already be switched off** (or loosened) without a code change: a launch flag,
a typed command, an environment variable, or the Follow toggle in Senses. The other 44 need a code change. Two of the 52 are only
partial: the seat-height hold goes off only together with every sit hold, and `--stand-guard 0` covers only the crouch part of H2.
No entry has a config-file switch.

Most firings today. These counts add the two stream logs together, and the two prompter logs together:
(1) the prompter's **lifetimes**, which give an open-ended walk or wave an end (38, all in the 14:48 prompter log, all on
"walk forward" or "wave your hand");
(2) the **move settle**, which overrides the wording for the last 2 chunks of every move (58 lines: 30 "settled, standing",
24 "settled: stopping", 4 "settled: braking");
(3) the **run guard** (20; 18 of the 19 in the 14:48 run came 6-7 s after a 4-second timed walk);
(4) the **watcher's SHADOW lines** (13, watch-only);
(5) **idle life stopping itself** when a request came in (11).
The fast path answered 55 requests without the LLM. That is a routing rule more than a guard, so it is listed but not ranked.
Three holds that the owner named also fired: the **seat-height hold** fired 6 times (3 in each run, always at 0.52-0.56 m), the
**upside-down block** once (16:34:59, m6), and the **deep-crouch stand-up** 6 times.

## Prompter

File `pc/scripts/motion_prompter.py` unless named. The whole file is "present at the 22 Nov import" (`ea2f612`); later commits
(`a081371`, `cf2c913`, 22 Nov) only added the log file. The dates quoted come from the comments.

| # | Name | Trigger | Effect | Added, why | Fired today | Older logs | Switch |
|---|---|---|---|---|---|---|---|
| P1 | `validate()` format rules, :276-308 | a line that is empty, has a character outside `A-Za-z0-9 ,.'-@>[]`, has more than 4 parts, has `@N` on the last part or outside 1-180 s, does not start "A person ", does not end with ".", or has a part outside 12-140 characters | the line is rejected. Inside `propose` the LLM is asked again (3 tries); only the final failure prints `  rejected ({err}); leaving the prompt as it is` | 22 Nov import. The docstring (:24-25) says "only a strictly checked line ever reaches the prompt file". No log cited | `rejected`: 0. Rejections that a re-ask fixed: silent | 0 | none |
| P2 | `validate()` banned words `_BANNED`, :193-197, :312-314 | any part containing one of the words quoted under "Refusal lists" (includes **jump/jumps/jumping**, upside, flip, handstand, bed, couch, sofa, table, desk, she, he, woman ...) | rejected: `it uses 'jump', which must not appear (use 'A person', no unsafe poses)` (re-ask, then `rejected`) | 22 Nov import, no reason cited at the list. Comment at :1164: "Poses the motion model must never be asked for (the validator rejects them anyway)" | 0 printed (no jump request today) | 0 | none |
| P3 | `validate()` clothing words, :309-311 (`_CLOTHES_WORDS` :1087-1091) | a part that mentions clothing or "removes", "reveal", "bare", "strip" ... | rejected: `it mentions '...': clothing is not a motion` | comment :1084-1086: "take off my skirt and stand up slowly ..." once produced "A person stands upright with their skirt removed." and "she drifted into twisted poses until /reset". No date | 0 | 0 | none |
| P4 | `validate()` `[free]` and posture rules, :316-332 | `[free]` on a last part that is not dancing, walking, waving, jogging, running, clapping, swaying, marching, pacing or stretching; a held sit with no sit-down before it; standing while seated without a get-up; a walk or dance while seated | rejected (the reason is in the message) | 22 Nov import, no log cited | 0 | 0 | none |
| P5 | `repair()`, :258-273 | every LLM answer | rewrites silently: "A woman/girl/man/..." becomes "A person", her/his becomes their, **any capitalised word after the first becomes "someone"** (:270-271: "ARDY prompts must not contain names ('slaps Alex playfully')") | 22 Nov import | silent | silent | none |
| P6 | `autofix()`, :479-495 | a 2-part answer whose posture does not follow | adds "A person sits down. @3 >>" or "A person stands up from a chair. >>" in front, silently | 22 Nov import, no log cited | silent | silent | none |
| P7 | `propose()` copy and refusal handling, :501-541 | the LLM's line equals what she is doing now; or the LLM answers "No."/"invalid"/"cannot" (`_REFUSAL` :498) | asks once more, then answers KEEP ("no change"). A refusal is re-asked with "Do not refuse" | comment :367 and :529: the LLM answered "No." / "The request is invalid." to "turn around and bend over". No date | silent (only the final "no change" shows) | silent | none |
| P8 | LLM system prompt rules, free mode :154-156; strict mode :78-82 | every LLM call. Free (the default): "REPLY KEEP ONLY when ... not a body movement ... Upside-down poses ... must become the nearest upright version, or KEEP". Strict: "CANNOT DO: ... jumping ..." | the LLM answers KEEP or an upright substitute. Shows as `no change (nothing in that request ...)` without `(fast path` before it | 22 Nov import | LLM KEEPs: 0 (the one "no change" today came from the fast path) | 0 | `--strict` picks the stricter list; nothing removes the KEEP rule |
| P9 | constrained output, :366-424 | only on a server with `/api/v1/generate` (KoboldCpp) | forces the grammar `KEEP` or up to 3 "A person ..." parts (`[a-z0-9 ,']` only) | comment :367-370 (the refusal above) | not active: `using plain chat instead` at 15:24:46 (OpenRouter has no such API) | 1 | env `MOTION_NO_GRAMMAR` |
| P10 | `strip_clothing()`, run_request :1715-1721 | any clause with a clothing word | the clause is dropped: `(clothing left out of the movement request: ...)`; `no change (that was only about clothing)` if nothing is left | same comment as P3 | 0 | 0 | none |
| P11 | fast path scene-note guard, :1160-1163 (`_SCENE_NOTE` :1077-1081) | a request that looks like Senses' scene text ("a chair (close, ahead-left)") | KEEP | comment: "a chair (close, ahead-left)" made her sit down. No date | not separable from P16 (0 KEEPs today) | 0 | `--no-fast` |
| P12 | fast path unsafe poses `_UNSAFE_REQ`, :1103, :1164-1167 | handstand, headstand, cartwheel, flip, somersault, upside down | KEEP, with no LLM call | comment :1164-1165: "Asking the LLM first cost 25-40 s per 'jumping jacks' request in the first play test, and the rejected answer left the old dance running" | 0 | 0 | `--no-fast` (P2 still rejects the LLM's line) |
| P13 | **fast path jump rewrite** `_JUMPY`, :1104, :1168-1172 | `jump...` or `hop...` anywhere in the request | standing: replaced by `A person bounces playfully. @4 >> A person stands upright.`. Not standing: KEEP | comment: "a bounce is the closest thing she does well (the wording worked on the real model)". No date | 0 | 0 | `--no-fast` (then P2 rejects any LLM line with "jump") |
| P14 | fast path decline list, :996-1005, :1325-1326 | no supported intent and a word from `_DECLINE_FREE` (default) or `_DECLINE` (`--strict`) | KEEP | 22 Nov import; :1000 "freedom mode declines only what is not a body movement" | not separable (0 KEEPs) | 0 | `--no-fast` |
| P15 | fast path substitutions and posture KEEPs, :1152-1159, :1206-1221, :1293-1300, :1341, :1182, :1352-1355 | "come closer"/"approach X" becomes "take two steps forward"; "towards Alex" is dropped or becomes "and stop"; "faster/harder" with no dance is KEEP; grind/ride/thrust/straddle becomes the sexy dance @8 (KEEP if not standing); "pose provocatively" becomes hands on hips @12; "sit" when not standing and "lie down" when the prompt file says lying are KEEP; a dance style word is dropped unless verified or `--styles` | the request is replaced by a fixed wording, or answered KEEP | comments cite: hip sway measured dead in the lab ("0.01 m/s", :1217); styles "untested against ARDY (the first one produced a frozen pose, 0.01 m/s)" (:793-795); "lie down" "used to answer KEEP ... more often than not" (:1173). No dates | 1 KEEP: 16:47:48 "lay down", answered from the file's "lying" (see details) | 0 | `--no-fast`; `--styles` for the dance styles |
| P16 | fast path in general, :1147-1374 | an "obvious" request (stand, sit, walk, wave, dance, turn, kneel, lie, bend ...) | a fixed table wording replaces the LLM: `(fast path: no LLM call)` | 22 Nov import | 55 (prompter 14:48: 47; 16:20: 8) | 3 | `--no-fast` |
| P17 | **lifetimes** `apply_lifetime()`, :931-982 (`_LIFETIMES` :790, `GESTURE_SECONDS` 4, `DEFAULT_SECONDS` 12, :872-873) | the last part of a line is a movement, not a pose (unknown verbs count as movements, :944-945) | gets `@N` and a return pose: walk 4 s, stroll/jog/march 5, pace 10, sway 20, dance 60, gesture 4, other 12; doubled for "keep/continue/more/again/longer/forever". Prints `(timed: ... -> it ends and she goes back)` | comment :789: "10 s walked her 12 m out of the room"; :932-933 "If it is a movement it would run until someone interrupts it" | **38** (all prompter 14:48: 34 walks, 4 waves) | 1 | `--no-lifetime` |
| P18 | translation cache KEEP replay, `TranslationCache` :1552-1650 | the same request seen before in the exact same state | the stored answer is reused, including stored KEEPs: `(remembered from an earlier translation: no LLM call)` | 22 Nov import (:1555-1557: 3-5 s per LLM call slowed Voxta replies by about 3 s) | 0 hits. `C:\ARDY2BVH\translation_cache.json` holds 58 answers, **35 of them KEEP** (for example "lay down", "go lay on the bed", "spread your legs", "nod head affirmatively") | 0 | `--no-cache`, `--clear-cache` |
| P19 | `compose_clauses()`, :1120-1144 | the LLM answered KEEP/nothing to a request with several clauses | keeps only the clauses the fast path can do: "stand up and jump" becomes just the stand-up. Prints `doing the parts it can` | 22 Nov import | 0 | 0 | `--no-fast` |
| P20 | `literal_rewrite()` and the final reject, :442-466, :1810-1817 | the LLM gave nothing valid | the request's own words, if they pass P1-P4; else `rejected (...)` and nothing changes. Also appends to `prompter_failures.jsonl` beside the prompt file | 22 Nov import | 0 (`C:\ARDY2BVH\prompter_failures.jsonl` does not exist) | 0 | none |
| P21 | "already faces you", run_request :1725-1737 (`_FACE_USER` :1683) | "turn to face Alex / look at me" while standing and Senses puts him less than 60 deg off her front | `no change (she already faces you: ...)`; otherwise a fixed 180 turn @4 | 22 Nov import | 0 | 0 | none |
| P22 | world-move KEEPs, `world_moves.py` :411, :444, :458, :485, :502, :506 | already within reach (0.9 m + 0.25), already at the object, or Senses gives no user position | `no change (she is already within reach)` and similar | 22 Nov import | 0 | 0 | `--no-moves` |
| P23 | world-move negation, `world_moves.py` :85, :376 | don't, do not, never, stop, no anywhere in the request | not treated as a move; it falls through to the fast path or the LLM | 22 Nov import | silent | silent | `--no-moves` |
| P24 | world-move distance clamp, `world_moves.py` :62 (`MAX_MOVE = 7.5`), :241-245 | a `/go` goal farther than 7.5 m | shortened to 7.5 m. For `/approach` only the note shows 7.5 m; the stream then truncates (M9) | comment :62: "the stream refuses longer moves (--max-move 8)" | 4 notes read "(7.5 m)": 16:30:26, 16:31:44, 16:52:42, 16:54:06 | not counted | `--no-moves` |
| P25 | narrated place not in the scene, :1779-1786 | the mood tag says `src=self` (Eva narrated it) and Senses has no such object | `no change (she said she goes to the ..., but Senses reports no ...)` | 22 Nov import | 0 | 0 | none |
| P26 | follow-up not translatable, :1763-1769 | the "then" part of "walk to X and Y" gives KEEP/nothing | `(could not turn ... into a motion; she will only walk there)` | 22 Nov import | 0 | 0 | none |
| P27 | mood restyle, `mood_style.py` :1-14 | a mood tag from Voxta | adds manner words to walks and gestures ("slowly with their arms crossed" when guarded); the final hold is never touched | 22 Nov import | 0 | 2 | `--no-mood` |
| P28 | idle life restrictions, `idle_life.py` :24-41, :134-144; prompter :1464-1468 | a request arrives during an idle motion; the stream reports busy; group weights | the idle motion is cut short: `(idle: stopped, a request came in)`; no idle while moving or calibrating (silent); `idle.glance_back` weight 0 (:27: "the model often makes it a half turn, and the facing guard then turns her back", 20 Nov); travelling groups (`idle.pace`) left out | 22 Nov import | 11 stops (prompter 14:48: 8; 16:20: 3) | 0 | `--no-idle`; `--idle-allow idle.pace` |
| P29 | seat and bed hint writer, :1686-1705 (`world_moves.py` `_seat_plan` :336-362, `_lie_plan` :307-333) | a sit or lie on a known object | writes `vamrt_seat.json`: hip height = seat (object y, or y + 0.45 m) + 0.09 m; bed top = y, or y + 0.50 m. This feeds H6 and H10 | `world_moves.py` :24: "the 7 Nov chair hold was at 0.54 for a 0.45 seat" | 7 seat hints, 3 bed hints | 0 | `--no-moves` (no plan, no hint) |

## Stream: guards on generated motion

`pc/scripts/ardy_stream.py` unless named. Every class here is "present at the 22 Nov import" (`ea2f612`, checked with `git log -S`).
The last five rows (G14-G18) act on the request line, not on the generated motion.

| # | Name | Trigger | Effect | Added, why | Fired today | Older logs | Switch |
|---|---|---|---|---|---|---|---|
| G1 | **upside-down block** `Streamer.is_inverted` :304-317, worker :1058-1072, `recover_from_block` :868-881 | at any frame of the chunk, both feet more than 0.15 m above the head | the chunk is never shown (rolled back). 1st time: retry, `BLOCKED: that chunk was upside down (feet above head) ... Trying again.` 2nd in a row: plan set to standing, `still upside down: dropping that motion and going back to standing.` 3rd: motion history reset to the origin, `still upside down from that pose: restarting ...` | docstring: "VaM's physics body can't cope with that"; :869-870 "The last safe pose can itself be the start of the flip (it was, for 'the splits')". No date | 1 BLOCKED 16:34:59 (m6) + 1 "still upside down" 16:35:00 (m6) | 0 | `--allow-inverted` |
| G2 | **run guard** (she keeps moving), worker :1075-1086 | the plan is plain "stands upright", held, more than 0.35 m/s average joint speed for 3 chunks in a row, no move running, not frozen | the move driver brakes if a move is active, else `apply_line("A person stops walking and stands still. @2 >> A person stands upright.")`. Log: `run guard: she keeps moving (0.66 m/s) while asked to stand still: asking her to stop` | 22 Nov import, inline, no comment. The `--run-speed` help says "a walk that should not be happening" | **20**: 14:48 run 19 (14:57:15, 14:57:55, 14:59:46, 15:01:26, 15:01:59, 15:04:07, 15:05:53, 15:08:22, 15:10:50, 15:13:18 +9 more); 16:19 run 1 (16:41:04, after m8) | 0 | `--run-speed 0`; `--run-chunks N` |
| G3 | duration guard `RunawayGuard` :797-831, worker :1087-1093 | the open-ended last part keeps moving (0.12 m/s or more) for 60 s without 2 calm chunks | plan replaced by the last settled pose or standing: `duration guard: '...' kept moving for 60s without settling; going back to '...'` | docstring: "a movement ... never does [settle], so if one gets through it would run until something interrupts it". No date | 0 | 0 | `--runaway-seconds 0` |
| G4 | no-motion watchdog `watchdog()` :884-900 | a timed or `[free]` part with a `??` fallback runs below 0.05 m/s for 3 chunks | switches to the plain fallback wording: `no-motion watchdog: '...' produced no movement for 3 chunks ...` | 22 Nov import (styled dances that froze, `motion_prompter.py` :793-795) | 0 | 0 | `--dead-chunks 0`, `--dead-speed` |
| G5 | stand guard, release `StandGuard.observe` :733-747, worker :1103-1107 | anchored plain standing, hip height more than 6% below her learned standing height (about 0.95 m) for 2 chunks | the anchor is dropped: `stand guard: the anchored standing pose is crouched (...); letting go of it` | docstring :693-697: knees-bent stand "150+ chunks, about five minutes, in the first play test" | 0 | 1 | `--stand-guard 0` |
| G6 | **stand guard, deep crouch** `StandGuard.deep_crouch` :717-731, worker :1124-1131 | plain standing held, hips below 80% of standing height for 4 chunks (a chunk below 50% counts double); 20 s cooldown | plan replaced by `A person stands up.` (~2 s) `>> A person stands upright.`: `stand guard: she has been crouched for a while (hip height 0.10 m against her usual 0.95 m); asking the model to stand up` | :724 "a fall (hips below half her height: 0.09 m against 0.94 on 21 Nov) counts double" | **6**: 14:48 run 3 (14:55:33, 14:56:32, 15:25:40); 16:19 run 3 (16:35:00 after the m6 block; 16:40:58 after m8; 16:45:58 after m11) | 0 | `--stand-guard 0` |
| G7 | posture guard `PostureGuard` :750-794, worker :1108-1119 | plain standing, a hand above its shoulder or head more than 0.30 m off the hips: release after 3 chunks (if anchored); ask after 6 more; 20 s cooldown | release: anchor dropped. Ask: plan replaced by `A person lowers their arms and stands upright.` (~2 s) then standing: `posture guard: she is still not standing plainly; asking the model to lower her arms ...` | docstring: "20 Nov: she stood for minutes with an arm across her face" | 4 asks: 14:50:32, 15:20:38, 16:16:30; 16:32:29 (after m3). 0 releases | 23 asks, 1 release | none |
| G8 | pose guard `PoseHoldGuard`, `stream_extras.py` :20-51; worker :1166-1173 | a held pose (not standing) whose anchor is released 3 times in a row (15 calm chunks reset the count) | the pose is dropped for standing: `pose guard: '...' keeps coming apart ...; going back to standing before it flips` | `stream_extras.py` :3-6: "left alone it ends in a flip (the splits did)" | 0 | 0 | `--pose-hold-releases 0` (`--pose-hold-seconds` adds a time limit; 0 by default) |
| G9 | freeze-hold sanity check `FreezeHold._sane`, `stream_extras.py` :539-551 | the frame it would hold has a joint below -0.25 m, or feet 0.15 m above the head | that pose is not held (the hold resets and leaves it to the other guards); silent | 22 Nov import | silent | silent | `--freeze-holds ""` (removes the whole freeze-hold) |
| G10 | step governor `StepGovernor`, `stream_extras.py` :88-123 | a chunk cost more than 78% of the chunk length | one fewer denoising step per chunk, down to 4; one added back after 20 fast chunks (never added back during a move) | docstring: the 3090 is shared with VaM, Chatterbox and Whisper | 0 | 6 | `--steps-min 0` |
| G11 | export retry, worker :1225-1236 | writing `latest_vam.bvh` fails | 5 tries, then the chunk is dropped: `chunk could NOT be written; expect a jump in the motion` | 22 Nov import | 0 | 0 | none |
| G12 | player queue hold-back, worker :1002-1006 | the BVH Player has 2 or more clips waiting and more than 0.25 s is left | the next chunk waits (keeps the player from dropping clips); silent | 22 Nov import | silent | silent | none |
| G13 | facing sign vote `_vote_face` :420-441 | she walked against the direction the hip line calls forward | flips the facing sign: `facing: corrected ...`. A diagnostic correction, included because it changes where moves aim | 22 Nov import | 0 | 0 | none |
| G14 | duplicate-line drop `apply_line` :1443-1450 (`State.raw` :642-649) | a prompt line equal to the plan in effect (a timed plan counts as different once it has played out) | dropped silently ("already doing that"). Since 27 Nov the pose retry can force one repeat (`take_reapply` :1414-1426, `065088a`) | :1431 docstring; 27 Nov (the owner): the pose retry "did nothing" | silent | silent | none |
| G15 | part-length cap `MAX_PART_SECONDS = 180` :1338, `parse_plan` :1359 | a timed part longer than 180 s | clamped to 180 s, silently | 22 Nov import | silent | silent | none |
| G16 | launch options in a prompt `prepare_line` :1390-1401 | `--anything` inside a prompt line | everything from it on is cut: `note: ignored '...'` | 22 Nov import | 0 | 0 | none |
| G17 | prompt-file reset after a command, `prompt_file_watcher` :1520-1522; move end :930-931 | a `/command` that was refused, was instant, or a move that ended while the file still says `/...` | the prompt file is rewritten to "A person stands upright."; silent | :1521 "the file must not keep saying /go" | silent | silent | none |
| G18 | unknown command :1519 | a `/word` the stream does not know | ignored: `prompt file: unknown command ...` | 22 Nov import | 0 | 0 | none |

## Stream: holds and pins

| # | Name | Trigger | Effect | Added, why | Fired today | Older logs | Switch |
|---|---|---|---|---|---|---|---|
| H1 | hold anchor (hold-settle), `begin_chunk`/`end_chunk` :325-344, worker :1174-1185 | the open-ended part is held (not `[free]`), not anchored yet, below 0.05 m/s for 2 chunks | saves the motion history; every later chunk restarts from that same saved history, so the pose cannot drift. Shown only as `anchored hold` on the chunk lines that get printed | docstring of `--hold-settle`: "stops slow drift". No date | silent: chunk lines are printed only "on news", so cannot be counted | silent | `--hold-settle 0` |
| H2 | anchor refusals, worker :1179-1184 | plain standing that is crouched (G5's 6% test) or not upright (G7's test); or a sit/lie/bend the freeze-hold is still waiting for (`watching_drop`, `stream_extras.py` :423-428) | the pose is not anchored; silent | :1181 "21 Nov: ... 'lies on the ground' after a walk was anchored standing after 2 still chunks, and once anchored the model could not lie down at all (0 cm in 20 s)" | silent | silent | `--stand-guard 0` covers the crouch test only |
| H3 | anchor release, worker :1144-1163 | anchored, and the chunk ended more than 0.06 m (average per joint) from the anchor pose. **One such chunk is enough** (:1148-1150), although the `--hold-release` help (:1768-1770) still says "2 of the last 4" | anchor dropped: `anchor released: the model keeps moving away from the anchored pose (0.13 m off); generating freely again` (for a "still" class pose, H7 holds it instead) | 22 Nov import | 6: 14:48 run 4 (14:55:01, 15:37:23, 15:40:44, 15:48:45); 16:19 run 2 (16:46:35 m12; 17:18:15 seated) | 7 | `--hold-release <m>` (a larger number releases later) |
| H4 | hold blend `hold_blend.pull_to_pose`, `hold_blend.py` :105-128; worker :1204-1211 | an anchored chunk that ended within 0.06 m of the anchor | the last 20 and first 6 frames are eased onto the anchor pose; silent | `hold_blend.py` :3-10: the periodic twitch, "19 cm on a leg in one play-test log" | silent | silent | `--hold-return 0` |
| H5 | freeze-hold, turning point and time-out, `FreezeHold.observe`, `stream_extras.py` :595-689 (`MIN_DROP` :403, `STILL_MPS` :408) | a final pose of class bend, low (squat, kneel, crouch, lie, splits) or seat: once the head (bend) or hips have come down at least 0.25/0.28/0.25 m and come back up 0.05 m, or after 4 s with the last frames below 0.12 m/s | generation stops: that frame is played (with a 0.004 m breath) until the prompt changes, and the model history is pinned at it. `hold: '...' - she has reached it` / `- no turning point in 4s; holding the lowest point so far` | docstring :389-392: the bend played "as bend-stand-bend-stand" (the 2 Nov log). :637-639, 7 Nov: "held at hip height 0.84". :661-662, 7 Nov: "the hunched-over chair" | 6: reached 1 (15:25:13 kneel); no turning point 5 (15:00:25, 15:21:24; 16:28:48 and 16:29:48 after m1, sit, hips 0.50/0.52; 16:45:15 after m11, lie, hips 0.10) | 2 | `--freeze-holds` (a comma list of classes, empty = off); `--freeze-search` (4 s); `--freeze-breath` |
| H6 | **seat-height hold**, `stream_extras.py` :612-635, seat read :493-517, hint max age 120 s :365 | class seat, a seat hint (P29) less than 120 s old, and the hips start at least 0.12 m above the hint: **the first frame whose hips are at or below hint + 0.02 m** (0.54 + 0.02 = 0.56 m for a 0.45 m seat). There is no stillness test on this branch | that frame is held and the rest of the chunk replaced by it: `hold: 'A person sits in a chair.' - her hips are down at the chair (0.56 m); holding that pose until the prompt changes` | :494-496: "on 7 Nov she walked to the chair, turned, and sat on the floor in front of it" | **6**: 14:48 run 14:54:07 (0.55 m), 14:56:15 (0.52), 15:02:28 (0.53, "the floor"); 16:19 run **16:33:02 (m4), 16:34:12 (m5), 16:36:57 (m8), all 0.56 m** | 0 | only by dropping `seat` from `--freeze-holds` (that drops all sit holds), or `--no-moves` on the prompter (no hint) |
| H7 | freeze-hold "still" class, `stream_extras.py` :580-594 | any other non-standing final pose (arms crossed, hands on hips ...) once anchored, when the model tries to leave it | eased back and frozen: `hold: the model tried to leave '...'; holding the pose she settled into instead` | 22 Nov import (v37) | 0 | 0 | `--freeze-holds` without `still` |
| H8 | freeze-hold give-ups, `stream_extras.py` :615-621, :640-669 (`giveup_s` 20 s :411, `LIE_MAX_HIP` 0.25 m :406) | the pose never comes within 20 s (a lie that has not started after 8 s gives up early); a lie with hips above 0.25 m keeps waiting | the hold is given up and the model keeps the pose: `(freeze-hold: she never got down into '...' (0 cm below where she started); leaving that pose to the model)` and 3 other wordings | :404-405, 20 Nov: "'lies down on the ground' was held at hip height 0.34 m"; :641-642 "the 15:45 log: 0 cm in 20 s" (21 Nov) | 4: 16:36:00 (m7), 16:36:20 (m7), 16:47:01 (m12) never got down (0-1 cm); 16:55:27 (m15) never came down to the seat | 0 | part of `--freeze-holds` |
| H9 | lie-down retry, `_give_up` :430-437, worker :1191-1200 | a lie-down that dropped less than 8 cm, once per wording | the same plan is asked for again from a clean anchor: `retry: '...' never started (0 cm); asking for it once more` | :1191 "21 Nov: a lie-down the model ignored outright (no drop at all in 20 s)" | 1: 16:36:00 (m7) | 0 | none |
| H10 | bed raise and scoot, `stream_extras.py` :328-336, :606-611, :711-720; applied by `GroundSnap` :295-322 | a lie with a bed hint: the pose is raised towards the mattress top (0.50 m) as her hips come down; once held, slid 0.30 m (face down) or 0.45 m (on her back) onto the bed | the whole pose is moved up and sideways. The raise is silent; the slide logs `hold: lying on ...: sliding her ...` | :329-332, 21 Nov: "her hips land about where her feet were, legs off the edge" | slide 0; raise silent (3 bed hints today) | 0 | `--freeze-holds` without `low` |
| H11 | frozen frame playback, `FreezeHold.chunk` :729-746, history pin `_pin`/`_freeze` :694-726 | while a hold is frozen | no generation at all (`gen 0 ms ... held`); the model history is cut back to the held frame | :385-387 docstring | it acts during every H5/H6 hold; held chunks cannot be told apart from other chunk lines | | as H5 |
| H12 | ground snap `GroundSnap`, `stream_extras.py` :267-325; worker :976-977, :1222-1223 | lowest joint more than 0.03 m above the floor (0.01 m) | the whole chunk is slid down, at most 0.015 m per chunk, at most 0.3 m in total; never lifted (except H10 and `--lift`). Shown only as `, floor -0.0x m` on printed chunk lines | docstring: "root y 0.94 -> 1.09 in one session ... she floats" | 5 printed lines (16:35:00 m6; 16:36:08, 16:36:16 m7; 16:46:48, 16:46:58 m12). Too low: chunk lines are not all printed | 87 printed lines | `--no-ground-snap`; `--lift <m>` |
| H13 | move settle pin, `move_control.py` `_settle` :256-283 | the 2 chunks after a move arrives | see M6 (listed there) | | | | |
| H14 | `/test stall` hold, `ardy_stream.py` :935-938 (`supervisor.py` `hold_active`) | typed `/test stall N` while a world-link move runs | for N chunks (default 8, at most 40) the move's chunk is replaced by the stand wording with no root plan: `[TEST hold: stand wording, no root plan]` | 27 Nov, `00498a2` (plan 02-07): a forced fault for testing | 7 chunk lines, 16:53:02-16:53:07 (m13) | 0 | typed by hand only |

## Stream: move and frame rules

`pc/scripts/move_control.py` (M1-M7), `stream_extras.py` `WorldLink` (M8-M21), `world_frame.py` (M13). All present at the 22 Nov
import except M22 (27 Nov, `0c3dc40`).

| # | Name | Trigger | Effect | Added, why | Fired today | Older logs | Switch |
|---|---|---|---|---|---|---|---|
| M1 | a move overrides the prompt, `ardy_stream.py` `apply_typed_move` :903-941 | any typed or world-link move is running | each chunk's wording and root plan come from the driver; the prompt flow waits; the anchor and the duration guard are off for those chunks | :940 comment | every move (15 in the 16:19 run) | | `--max-move 0` (all moves off) |
| M2 | move refusals, `goto` :76-89; `ardy_stream.py` :1625-1666 | a goal farther than `--max-move` (8 m; `/home` up to `--max-home` 60 m); within 0.25 m already; moves off | `approach refused: 28.5 m is farther than the limit of 8 m (--max-move)`, `refused: she is already there` | :47-48 done radius: "she shuffle[s] back and forth across the goal (seen in the first live test)" | 2: 15:02:21 (28.5 m, 14:48 run); 16:46:36 (m12 correction step: already there). Two more `refused:` lines at 16:52:50 and 16:54:44 are /test refusals (watcher) | 0 | `--max-move`, `--max-home` |
| M3 | speed and acceleration clamps, :24-25, :40, :50, :67-73 | `/speed` outside 0.5-1.6 m/s, `/accel` outside 0.5-2.0 m/s² | clamped (the printed value shows it) | 22 Nov import | 0 | 0 | none |
| M4 | move deadline, :101, :156, :166-168, `_brake` :131-142 | the move takes longer than max(8 s, 3 × length / speed + 6 s) | she brakes to a stop point (v²/2a ahead) with a 6 s limit; move lines then read `move: braking: ...` | 22 Nov import | 0 | 0 | none |
| M5 | arrival radius, :158-165 | within 0.25 m (standing) or up to 0.6 m (0.7 × speed when walking) of the goal | the move ends where she is; silent | :158-160, 22 Nov 14:48 recording: "walked on through it ... the next chunk's goal waypoint yanked her back" | silent | silent | none |
| M6 | **move settle**, `_settle` :256-283 | the 2 chunks after arrival | chunk 1: "A person stops walking and stands still." (with a stop point 0.35-0.5 × v ahead when above 1 m/s); chunk 2: "A person stands upright." with her root pinned where she is. `settled: braking from ...`, `settled: stopping from ...`, `settled, standing ...` | :264-266, 21 Nov 17:44 and 18:14 logs: a collapse (hips at 0.09-0.13 m); :268-270, 22 Nov 15:05: "a leap (2.1 m walked for a 1.2 m step)" | 58 lines: braking 4 (14:55:30; 16:31:47 m2, 16:34:01 m5, 16:36:43 m8); stopping 24 (4 + 20); standing 30 (7 + 23) | braking 2, stopping 21, standing 23 | none |
| M7 | free text walk off, :169-199; stream :1861-1863 | far goals while lined up | with it off (the default since 22 Nov) she walks the whole way on the sliding root waypoint at the set speed (0.7 m/s today), never by the text alone | `--free-walk` help: "in three logs the text walk ran 1.2, 1.3 and 2.0 m/s on a 0.7 m/s walk" (22 Nov) | in effect for every move (`Free text walk: off` at 16:20:30) | | `--free-walk` turns it on |
| M8 | turn first, `go_to_vam` :969-1003 | the first target is 110 deg or more round from where she faces and at least 0.8 m away | a 180 turn wording is played first; the walk waits in `turn_pending`: `approach: the goal is 138 deg round from where she faces: she turns around first, then walks` | :975-976 "the 7 Nov chair: she walked 2 s the wrong way"; :997-998 "a turn written straight after a walk ... came out as an 8 m run" | 9: 14:48 run 3 (14:53:39, 14:55:48, 15:02:15); 16:19 run 6 (before m2 16:30:26, m3 16:31:53, m11 16:42:00, m12 16:46:10, m14 16:54:06; a further leg of m15 16:54:46) | 2 | none |
| M9 | leg truncation and staging skip, `go_to_vam` :984, :1005-1007 | a goal farther than `--max-move` with no staging point; a staging point within 0.4 m | shortened to max-move - 0.2 = 7.8 m, and the next leg continues; the staging point is skipped. Silent (shows only as "7.8 m to go") | :1005 comment | 4 legs cut to 7.8 m: m2 (16:30:31), m3 (16:31:58), m14 (16:54:12), m15's second leg (16:54:52); 3 `another leg` (16:30:48 m2, 16:32:14 m3, 16:54:46 m15) | not counted | `--max-move` |
| M10 | correction step, `_after_move` :1046-1055 | a placed goal (something follows the walk) missed by more than 0.3 m and up to 1.2 m, once per move | one more planned step to the exact spot; the follow-up waits: `approach: one correction step to the exact spot before what follows` | :1046-1047, 21 Nov: "The 20 Nov bed: 0.9 m to the side, lay down on the floor" | 1: 16:46:36 (m12); refused at once (already there) | 0 | none |
| M11 | re-anchor and re-learn, `_after_move` :1056-1076; `world_frame.py` `reanchor` :42-53 | a move missed by more than 1.2 m | rotation kept, offset re-learned, follow paused 8 s: `she ended 3.6 m ... she was moved on screen; keeping the frame's rotation ...`. A second miss in a row: the frame is re-learned from scratch, follow paused 30 s | `world_frame.py` :45, 22 Nov: "every hand-placed retry cost a 90 s follow pause and a three-step recalibration" | 3 re-anchors (15:10:36; 16:34:06 m5; 16:34:51 m6) + 1 `second miss in a row` (16:34:51 m6) | 0 | none |
| M12 | frame forgotten, `_tick` :1578-1583 | her ARDY position jumps more than 2.5 m with no move running | the frame link is reset: `frame link: forgotten ...` | :1576 comment (/reset) | 0 | 0 | none |
| M13 | frame outliers, `world_frame.py` `add_pair`/`_fit` :66-134 (`max_residual` 0.12 m, `min_spread` 0.5 m) | a resting pair that disagrees with the rest; the same ARDY spot (within 0.3 m) with a VaM spot more than 0.5 m away | the pair(s) are dropped: `(one odd point was ignored, last: ...)`, `(... earlier point(s) from the old placement dropped)` | :75-78, 22 Nov 14:48 recording; :106-108, 21 Nov evening: "ten points were refused" | 4: 14:55:48; 16:31:53 (as m3 started), 16:52:54 ×2 (as m13 started) | 3 | none |
| M14 | resting-pair gating, `_tick` :1588-1598 | she or VaM is moving, hips below 0.6 m, less than 3 s after a move, a scoot in effect, within 8 s of start | no frame pair is taken; silent | :1594 "no resting pair from a fallen or crouched pose" | silent | silent | none |
| M15 | calibration steps and time-out, :848-853, :1625-1649 | the first approach while the frame is not learned | 1-3 planned calibration steps first (1.2 m ahead, then 0.8/0.8); 25 s time-out: `calibration timed out ...; giving up for now` | :849-850, 31 Oct tests: a text walk "took 3-6 m to come to a stop" | 0 | 0 | none (the remembered handedness shortens it) |
| M16 | social facing, :855-871, :1450-1511 | you stand more than 75 deg off her front, 0.8-6 m away, for 6 s (12 s when guarded); 25 s cooldown; not while withdrawn/disengaged, not for 90 s after she walked away | writes a turn line, or a 0.5 m step toward you: `facing: you have been 120 deg off her front for a while: she turns around` / `... a step toward you so she faces you` | :864-865 and :869, the 2 Nov log (turns of 6-32 deg; @4 needed) | 4: turn 1 (16:35:09, after m6); steps 3 (15:10:18; 16:41:13 m9, 16:41:38 m10) | 3 turns, 1 step | `--no-facing` |
| M17 | follow gating, :1693-1712 | Senses' Follow is on | only once the frame is learned, not while paused (8-30 s after a miss), only while plainly standing and still | 22 Nov import | 0 | 0 | the Follow toggle in Senses |
| M18 | "cannot plan" / no position, :1689 | no position for her in the world file | `approach: cannot plan it (no position from Senses ...)`; the follow-up runs at once | 22 Nov import | 0 | 0 | none |
| M19 | then-sequence hand-off, `ardy_stream.py` :1016-1022, :1446-1449 | a `then=` part waits for the timed part before it to play out | the rest of the sequence is held back until then: `next in the sequence: ...` | v38 | 14 (3 + 11) | 1 | none |
| M20 | turn wait, :1651-1670; `_turn_busy_s` :881-889 | a walk queued behind a turn | the walk waits for the turn's `@N` + 1 s (3-8 s) and for her to be still; a turn is forced after 12 s | :882-883, 21 Nov: "why does a sit take 15 s" | as M8 | | none |
| M21 | world-link exceptions, `run` :1530-1536 | any error in a tick | the tick is skipped: `world link: ignored (...)` | 22 Nov import | 0 | 0 | none |
| M22 | MOVE result judgement, `stream_extras.py` :751-836 (`MISS_DONE_M` 0.30 m) | the end of every world-link move | report only: `MOVE result: approach (move m5): missed, 3.63 m from the goal, 0 retries` | 27 Nov, `0c3dc40` (plan 02-06). :757: "The seven move endings in the 22-24 Nov logs were all within 0.16 m: a start value" | 15: 8 done (m1, m2, m3, m4, m7, m8, m14, m15), 7 missed (m5, m6, m9, m10, m11, m12, m13) | 0 (did not exist) | none (it only reports) |
| M23 | `/home` staging and limit, :104-111 | `/home` typed | goes by a point 2.5 m behind the origin; limit 60 m | 22 Nov import | 0 | 0 | `--max-home` |
| M24 | typed-move warning, `ardy_stream.py` :1664-1665 | a move typed while she moves above 0.3 m/s | the move runs; a warning is added | 22 Nov import | 0 | 0 | none |

## Phase 2 watcher (supervisor.py)

All **new, watch-only (shadow)**: added 27 Nov in `057220a` and `00498a2` (plan 02-07). In the default `shadow` mode they print
`  SHADOW would: <rung> (<verdict>: <detail>)` and change nothing. With `--recovery on` (or typed `/recovery on`) the ladder (W7) acts.

| # | Name | Trigger | Effect | Added, why | Fired today | Older logs | Switch |
|---|---|---|---|---|---|---|---|
| W1 | stall, `MoveSupervisor.observe` :178-216 | the driver is moving and she has not got 0.05 m closer than her best for 5 chunks (about 4.5 s) | verdict stall | :22 cites the 22 Nov 14:48 log (1-2 chunks to get going) | 0 | n/a | `--recovery off\|shadow\|on`, `/recovery` |
| W2 | loop, same | as W1, but she moved 0.8 m or more in the last 8 chunks | verdict loop | :25 | 0 | n/a | as W1 |
| W3 | jump, same | more than 0.8 m in one chunk, or the BVH Player's jump counter rises | verdict jump | :26 | 0 | n/a | as W1 |
| W4 | deadline, same | the driver's own deadline passed (M4) | verdict deadline | :195-198 | 0 | n/a | as W1 |
| W5 | wrong place, `finish` :218-229 | the miss is above 0.30 m at the judge point | verdict wrong_place | :28 (same number as M22) | 7: 16:34:06 (m5), 16:34:51 (m6), 16:41:20 (m9), 16:41:46 (m10), 16:42:25 (m11), 16:46:36 (m12), 16:53:12 (m13) | n/a | as W1 |
| W6 | wrong pose, `finish` / `finish_pose` :231-248 (`POSE_SETTLE_CHUNKS` 6) | 6 chunks after the follow-up was written, Senses' pose word is not the expected one | verdict wrong_pose | :27 | 6: 16:32:59 (m4), 16:34:10 (m5), 16:34:56 (m6), 16:35:52 (m7), 16:36:53 (m8), 16:46:41 (m12) | n/a | as W1 |
| W7 | recovery ladder, `rung_for` :82-104; `stream_extras.py` :1187-1318 | `on` mode only | L1 correction step, L2 re-plan (×2), L3 stop and re-anchor or stand (×1), pose retry (×1), L4 `MOVE FAILED` (her follow-up is dropped) | 27 Nov, `00498a2`; decision D3 (a bounded ladder) | 0 (shadow all day) | n/a | `--recovery on` |
| W8 | result kept back, `keep_result` / `KEEP_MAX_CHUNKS` 40 | a move with a sit or lie follow-up | its MOVE result line waits up to 40 chunks for the pose check | 27 Nov | in effect for m4-m8, m12, m15 | n/a | `--recovery off` |
| W9 | `/test stall N` | typed | see H14 | 27 Nov | 7 chunks (m13) | n/a | typed only |
| W10 | `/test pose` | typed | the next sit or lie follow-up is replaced once by the stand wording | 27 Nov | 0 (refused at 16:54:44: no world-link move running) | n/a | typed only |
| W11 | `/test` refusals | `/test stall` or `/test pose` with no world-link move | `refused: /test stall needs a move the world link started ...` | 27 Nov | 2: 16:52:50, 16:54:44 | n/a | none |

## Details

**Seat-height hold (H6), seen today.** At 16:33:02 (m4) "sits down" started at 16:32:58 with her hips at 0.93 m, and the hold
came 4 chunks later at 0.56 m. At 16:34:12 (m5) it held her at 0.56 m "at the bed", 3.6 m from where the move was meant to end (M11
re-anchored the frame at 16:34:06). At 16:36:57 (m8) the hold fired inside a chunk that moved at 0.71 m/s: the chunk before was at
0.39 m/s and hips 0.85 m. The code takes the first frame at or below hint + 0.02 m (0.56 m) and does not check that she has slowed
down. Only the time-out branch (H5) checks for stillness (`STILL_MPS`). In the 14:48 run the same hold fired 3 times. At 15:02:28
it fired "at the floor" (0.53 m): "sit on the floor" matched an object named "floor" and became a chair sit (prompter 15:02:15).
After the m8 hold, "stand up" (16:40:55) started with her hips at 0.13 m (chunk 1494). G6 fired at 16:40:58 and G2 at 16:41:04
(0.66 m/s while she was getting up). Nobody tested whether she would have sat well without the hold.

**Upside-down block (G1), seen today.** At 16:34:59 (m6) the chunk after "A person lies on their back." (written at 16:34:55, after
a move that missed by 3.51 m) was blocked. The retry was blocked too, so the plan went to standing at 16:35:00. The next chunk had
her hips at 0.17 m at 0.64 m/s, and the deep crouch (G6) asked her to stand up at 16:35:00. The blocked frames were never shown,
so the log cannot say how they would have looked in VaM.

**Run guard (G2), seen today.** In the 14:48 run, 18 of the 19 firings came 6-7 s after a fast-path "walk forward" that the
prompter had timed to `@4 >> A person stands upright.` (P17). The walk was still going (0.4-1.4 m/s) when the stand wording took over. The 19th
followed a stretch (15:18:22). Each firing also writes `prompt set (run guard): ...`, which is why that log shows 38 "run guard"
lines for 19 firings. In the 16:19 run it fired once (16:41:04) during the stand-up from the chair.

**The one KEEP today (P15).** At 16:47:48 "lay down" got `no change (nothing in that request is something the motion model does
reliably, or she is already doing it)`. The prompt file said "A person lies on their back." (m12's follow-up), so the fast path read
her posture as lying and answered KEEP (:1182-1183). But the freeze-hold had given up at 16:47:01 ("never got down", 1 cm), and
Senses had said "standing" at 16:46:41 (W6). The general KEEP message gives the wrong reason here.

**Freeze-hold give-up message (H8).** At 16:55:27 it reads `she never came down to the the seat (nan m)`. `self.reset()` runs
(:618) before the message uses `self.seat_y` and `self.seat_name`. This is a readability fault in the log line, not a change in behaviour.

**Anchor release (H3).** The `--hold-release` help says "Release the anchor if 2 of the last 4 hold chunks end this many metres
... away". The code (:1147-1150) releases after one chunk, and its comment says why.

**Watcher wrong_pose (W6), seen today.** The SHADOW line for m4 (16:32:59) and m8 (16:36:53) came 0.4-0.8 s after the sit wording was
written, while Senses still said standing. Both moves ended "done" and she was held seated 3-4 s later (H6). Inference, not
checked: the 6-chunk pose wait seems to count from the turn line written before the sit, not from the sit itself. Sitting 1 already
recorded 3 false alarms.

**Typed `/test` commands (W10, W11), 28 Nov.** 28 Nov (sitting A, stream log 17:56:00 and 18:10:02): /test pose arms at any time and stays armed until a move that starts consumes it; it printed no 'refused' line. The wording here is stale. (Rows W10 and W11 above are left as written.)

**Lie-downs (H8, H9).** m7 (16:36:00, 16:36:20) and m12 (16:47:01): "A person lies on their back." never started (0-1 cm). The
retry at 16:36:00 did not change that. The time-outs worked as written; whether the model would have lain down later is unknown.

**Re-anchor (M11).** m5 and m6 both ended about 3.5 m off. The second miss in a row (16:34:51) reset the frame from scratch.

## Silent restrictions

These act without a log line of their own. Their firings cannot be counted from the logs.

- Prompter: P1-P4 rejections that a re-ask fixed (only the final `rejected` is printed); P5 `repair()` rewrites, including names
  becoming "someone"; P6 `autofix()`; P7 copy-of-current and refusal re-asks; P11-P15 (the fast path prints only
  `(fast path: no LLM call)`, never which rule acted); the dance style words dropped while `--styles` is off (P15); P23 negation;
  P24 the 7.5 m clamp (visible only as "7.5 m" in the note); P28 idle hold-off while the stream is busy, `idle.glance_back` at
  weight 0, `idle.pace` left out.
- Stream, motion: G9 freeze-hold sanity check; G12 player queue hold-back; G14 the duplicate-line drop; G15 the 180 s part cap;
  G17 the prompt file reset to standing after a command or a move.
- Holds: H1 anchor (only partly visible as `anchored hold` on the chunk lines that get printed); H2 anchor refusals (crouch, arm up,
  waiting for a drop); H4 hold blend; H10 bed raise; H11 history pin; H12 ground snap (only visible on printed chunk lines).
- Moves and frame: M5 arrival radius; M9 leg truncation to 7.8 m and staging-point skip; M14 resting-pair gating; the social-facing
  hold-offs inside M16 (mood, 90 s after walking away, cooldowns); M17 follow gating; M20 turn wait.

## Refusal lists in the prompter

Quoted from `pc/scripts/motion_prompter.py` unless named.

- **`_BANNED`, :193-197** (used by `validate`, so it applies to every LLM answer, every cache entry and every fast-path line):
  `woman|women|girl|man|men|boy|lady|guy|she|he|him|female|male|handstand|headstand|cartwheel|flip|flips|somersault|upside|jump|jumps|jumping|bed|couch|sofa|table|desk|--\w+`.
  **This is where "jump" is refused**: any line containing jump, jumps or jumping is rejected, whoever wrote it.
- **`_JUMPY`, :1104** (fast path, :1168-1172): `\b(?:jump\w*|hop\w*)\b`. A request with jump or hop never reaches the LLM. Standing,
  she gets `A person bounces playfully. @4 >> A person stands upright.`. In any other posture the answer is KEEP. Comment: "jumping
  about: a bounce is the closest thing she does well (the wording worked on the real model)". With `--no-fast` the request goes to
  the LLM, and `_BANNED` rejects any answer that says jump.
- **`_UNSAFE_REQ`, :1103** (fast path, KEEP): `hand[\s-]?stand|head[\s-]?stand|cartwheel\w*|(?:back|front)?flips?|somersault\w*|upside[\s-]?down`.
- **`_DECLINE_FREE`, :1001-1005** (default mode, KEEP when nothing else in the request is supported): `say, says, saying, speak*, talk*,
  tell*, greet*, hello, hi, introduc*, whisper*, sing*, smil*, frown*, laugh*, cry*, wink*, blink*, look*, glanc*, stare*, respon*,
  reply/replies/replied, answer*, yell*, scream*, shout*, sarcas*`, "touch myself/yourself/herself...", "play with myself/...".
- **`_DECLINE`, :997-999** (`--strict` only): `jump*, hop*, clap*, flap*, nod*, smil*, frown*, laugh*, cry*, wink*, blink*, hug*, kiss*,
  spank*, handstand, headstand, cartwheel, flip*, somersault, look*, glanc*, stare*, tilt*, shak*`.
- **Strict system prompt, :78-82**: "CANNOT DO: emotions and facial expressions, upside-down poses (handstand, headstand, cartwheel,
  flips), jumping, fast repetitive exercises, fine hand or finger gestures, touching specific body parts, hugging, picking up or using
  objects, furniture other than a chair (a bed or sofa is mimed on the floor). If the request is about any of those, reply with
  exactly: KEEP ... Prefer KEEP over guessing." The strict examples include `("jump for joy", "KEEP")` (:111).
- **Free system prompt (default), :154-156**: "REPLY KEEP ONLY when the request is not a body movement at all: speech or greetings
  ('say hello'), facial expressions, emotions, clothing, things that are not there, or when the character is already doing exactly
  what was asked. Upside-down poses (handstand, headstand, cartwheel, flips) must become the nearest upright version, or KEEP."
  Free example `("do a handstand", "KEEP")` (:178).
- **`_CLOTHES_WORDS`, :1087-1090** (rejected in `validate`, stripped from requests): `skirts?, shirts?, tops?, blouses?, bras?, panties,
  underwear, lingerie, dress(es/ed/ing), clothes, clothing, outfits?, pants, jeans, shorts, shoes, socks, stockings, tights, jackets?,
  coats?, naked, nude, topless, undress*, unbutton*, unzip*, strip(s/ped/ping), removes?, removed, removing, takes? off, taking off,
  take off, reveal*, expos*, bare, bared`.
- **`_SCENE_NOTE`, :1077-1081** (KEEP): text such as "(... ahead / behind / within reach / m away / can be sat on ...)", "what ... is
  aware of", "it can be sat on".
- **Not refusals, but they send the request to the LLM instead of the fast path** (`_BLOCKERS` :1007-1009, `_BEND_BLOCK` :1015-1018,
  `_TURN_BEND_BLOCK` :1107-1109, `_KNEEL_BLOCK` :1021, `_LIE_BLOCK` :1013, `_NOD_BLOCK` :1011, `_WALK_QUAL` :1029-1031). Several of them
  contain jump/hop, foot/feet/legs, lie/bed, don't/not/never.
- **`world_moves.py` `_NEG`, :85**: `don'?t|do not|never|stop|no`. With one of these words the request is not treated as a move.
- **Translation cache**: 35 stored KEEP answers in `C:\ARDY2BVH\translation_cache.json`. They come back only for the exact same
  request and exact same current line.
- **Idle**: `idle_life.py` :27 `idle.glance_back` weight 0 (20 Nov); :41 `TRAVELS = {"idle.pace"}`.

## Counting notes and what could not be determined

- Each count is the number of times that entry's log line appears. Uncertain or shared lines:
  - The fast path's `(fast path: no LLM call)` (P11-P16) does not name the rule that acted.
  - The general `no change (nothing in that request ...)` comes from the fast path, the LLM's KEEP (P8), the copy rule (P7) and the cache (P18) alike.
  - `refused:` is shared by M2 and W11; they were separated by reading each line.
  - The run guard's 19 firings in the 14:48 run appear as 38 lines that mention "run guard".
  - Chunk lines are printed only "on news", so anything shown only on chunk lines (H1 `anchored hold`, H11 `held`, H12
    `floor`) is undercounted.
- `m` labels on lines between moves name the move before them. A line printed just before a `MOVE start` (a turn-first, a 7.8 m
  leg, a frame fit) belongs to the move that starts next; those were checked by hand.
- Two rows are cross-references, not separate guards: H13 points to M6, and W9 is H14.
- Older logs exist only from 22 Nov (that is when log files started). Older totals are over 8 stream logs and 9 prompter logs, 22-25 Nov.
  The 14:48 run today had no watcher, so its W counts are "n/a".
- Not determined: when entries without a dated comment were first written (the repo starts at the 22 Nov import). The
  claude.ai design notes may hold more history; they were not read. Whether any blocked or frozen motion "would have gone fine"
  cannot be told from the logs: blocked chunks are never written, and nothing was run with a guard off.

## What this report does not do

It does not test anything, switch anything off, or decide what to keep. Words like "seen today" give what the log shows, not a
verdict. The audit itself (each entry tested with it switched off, keeping only those that still prevent real damage, and the
prompter trying untested requests and logging them as untested) is the first task of the movement phase:
`the project working notes (2026-11-27-guard-audit-at-the-start-of-the-movement-phase.md)`.
