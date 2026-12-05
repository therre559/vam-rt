# Known issues and where help is wanted

- **Seated pose quality.** The sit is stopped at seat height, which is a mid-descent frame: she perches forward. The right fix is
  a root-height *constraint* on "sits in a chair" so the model settles her back (ARDY supports constraints; `constraint_probe.py`).
- **Lying down** is raised onto the bed by lifting the floor pose; alignment with the bed's long axis is approximate (`LIE_HALF`,
  `LIE_STAND` in `world_moves.py`).
- **Furniture collision can stay on** while she sits or lies, as long as the BVH Player's "Attempt To Stay On Floor" is off (its
  default). With that setting on, a body held up by furniture is lowered toward the floor, up to 8 cm since player v5.9 ("Floor:
  max lowering"), which presses her into the chair or bed and risks a physics explosion. (Corrected 28 Nov: the owner's rig runs
  with collision on and the setting off; an earlier version of this line said collision had to be off.)
- **Plugin ids are slot numbers.** The Voxta script addresses the BVH Player and the Face plugin by `plugin#N_...`; add a plugin in
  front of them and the numbers change. A stable addressing scheme would be very welcome.
- **No lip-sync of its own.** Voxta's plugin (or SpeechBlend) does the mouth; Face owns everything else.
- **Pose wordings** come from a lab (`ardy_lab.py`, `verified_prompts.json`); many poses the model can do are not verified yet.
- **Gaze** looks at the player only; Senses knows where objects are, so looking at what she talks about is a small addition.
- **Latency** is ~1.3 s from request to visible motion (0.9 s chunks + player buffer). The 8-frame ARDY model halves it at some
  quality cost (`--model core8`).
- **E-Motion** conflicts with Face (both write morphs) and crashes on this stack; it is not used.
- **Her words can refuse what her body does** (mood script v64). On a request she is always fine with ("sit down", "stand up",
  "turn around") the motion is sent at once, but the language model is not told, so her reply can refuse or stall while she
  does it (seen 28 Nov). Fixed in the next script version, which has not had its live run yet.
- **Handstand, headstand, cartwheel and flip requests in chat are not heard as movement requests** (mood script v64): nothing
  happens. Typed into the stream window they are generated, and the stream blocks any chunk that is upside down (VaM's physics
  cannot take it) and puts her back on her feet. A jump works both ways.
- **Her stage directions that name the user** ("*walks over to Alex*") are only read as "to him" when the user's character is
  called Alex: the name is a fixed entry in three word lists (mood script, prompter, walk planner). "him" and "you" work for
  everyone. The fix, taking the user's name from Voxta, is planned.
- **The "Why did she do that?" box can be out of date when you open it.** A decision made while the Relationship tab was not
  showing may not appear when you open the tab; make one more request with the box open and the missed ones appear with it.
  And the first request of every chat is never listed: it is decided before her saved values have loaded, and such a decision is
  not sent to the box. Both are on the list for after 1.1.
- **Clothing state does not carry from one chat to the next** (mood script v64). A new chat starts from "she is dressed", whatever
  the figure in VaM is wearing. Seen on 3 Dec: undressed in one chat, asked in the next to "put them back on", the script did not
  hear a request, Action Inference chose `put_on_clothing`, and that action answered "she is already dressed" and did nothing. A
  request that names the piece ("put your skirt back on") was heard and carried out. Reloading the scene before a new chat avoids
  it.
- **Clothing requests need SmartWardrobe, in plugin slot 5.** The demo scene does not contain it. Until you add it as the install
  guide says (section 3, the optional settings), a clothing request does nothing and VaM's log says `storable 'plugin#5_Bplus.SmartWardrobe' not
  found on atom Person`. The scenario addresses a fixed slot number: in a scene of your own where SmartWardrobe sits elsewhere,
  change `plugin#5_Bplus.SmartWardrobe` in the scenario (once in the mood script, four times in the three clothing actions).
- **The mood script has a backstory and a pronoun built in** (v64). Its own wording calls the user "him", the scenario text
  says the two have known each other since childhood and are at her place, and she starts every relationship with high trust
  and affection (the starting numbers are in the script, and the Relationship Lab's sliders can move them). It also tells the
  model at every turn whether she is in her "shy gear" or her "confident gear", and every chat starts shy. If you rewrite the
  character's backstory or play a user who is not "him", the script still behaves this way; the starter character is written
  to fit it. Taking these out of the script's fixed text is on the list for after 1.1.
- **The character echoing event lines** as speech is a model behaviour; the narration pack makes it silent, not gone.
- **The outfit-change action uses the author's own outfit names.** The scenario's `change_outfit` action offers `Fully_dressed`,
  `Nude_A`, `Lewd_A`, `lewd_B` and `Fulley_lewd`: the names of SmartWardrobe presets on the author's PC. On yours an outfit
  change does nothing until you make SmartWardrobe presets of your own and put their names into that action (in Voxta: the
  scenario, Actions, `change_outfit`, the list in its argument's description and its script). Taking a piece off and putting
  clothes back on do not need this.
- **The BVH Player's *Speed (%)* opens at 100** in the demo scene, and the stream is run at 90. Set it to 90 (install guide,
  section 3, the optional settings) and save the scene under a name of your own. Nothing breaks at 100: the stream follows the
  slider, and she moves about a tenth quicker.
- **"OpCode 12 not implemented"** appeared once in the Voxta plugin in VaM while connecting (4 Dec). Connect again. The text is
  in no VaMRT file; the cause is not known.
- **A refused request and an outfit change have not been run on the new Action Inference setting.** Since 3 Dec Action
  Inference uses the same preset as her replies (*deepseek-v3.2*). On that setting a request she refuses and an outfit change
  have not been run yet.

## Install
- **One 16 GB card works; two text encoders on it do not.** On one PC run only `Start_VaMRT.bat`. With `Start_Encoder.bat`
  running as well, two copies of the text encoder sat on a 16 GB card (4 Dec): 15.8 GB in use, VaM at 9 FPS, motion minutes
  behind. `Start_VaMRT.bat` now tells the stream which encoder to use, so the stream no longer loads a second one by itself;
  an encoder window you open on the same PC is still a second copy. Close it.
- **Two PCs: the new launcher was tested on one machine only.** With `TEXT_ENCODER_URL` set, `Start_VaMRT.bat` now waits for
  the encoder service and tells the stream to use it. That was run once (4 Dec) with the address `http://127.0.0.1:9550` and
  `Start_Encoder.bat` started first on the same PC: the launcher found the encoder and she moved. It has not been run with
  the encoder on a second PC over the network. If the launcher says the encoder did not answer, check the address in
  `config.bat` and the second PC's firewall (port 9550).
- **WhisperLive is the slowest module to install** in Voxta: it builds its own Python environment and shows little while it
  does. Let it run.
- **Voxta: the portable version is recommended** (1.13.2 or later is what VaMRT is tested with). The regular installer kept
  reporting an installation that had been deleted. The check tool and the installer only look for Voxta in the usual
  folders: a portable Voxta in a folder of its own is found while it is running, and `Collect_Logs.bat` needs
  `-VoxtaDir "your Voxta folder"` to include its log.
- **A Voxta configuration or backup made on another PC does not load on a fresh Voxta 1.13.2** ("Sequence contains no matching
  element": it still links presets the fresh install does not have). 1.1 therefore ships no configuration file; the guide has
  you create one and import four module settings files.
- **1.0 users: `setup.bat` fails with "Set-Content : A parameter cannot be found that matches parameter name 'NoNewline'"** and
  then says "wrote config.bat" although no file was written (reported by a Hub user). 1.0's `setup.bat` needs a newer
  PowerShell than that PC has. Either use 1.1, which no longer uses that parameter, or in 1.0's `pc\setup.bat` replace
  `Set-Content -NoNewline '%ROOT%config.bat' $c` by `[System.IO.File]::WriteAllText('%ROOT%config.bat', $c)` (the reporter's
  own fix), or simply copy `pc\config.example.bat` to `pc\config.bat` and set `VAM_DIR` and `CONDA_ROOT` in it by hand.
  1.1's installer is written for Windows PowerShell 5.1 (every Windows 10 and 11 has it) and has only been run on 5.1; by its
  code it needs 4.0 or newer, and its first step names the version it finds.
- **Updating from 1.0, or a 1.0 install that never started:** the 1.0 setup fetched an ARDY version whose default model is SOMA,
  and the stream stops with `This script only supports the Core skeleton (got ...SOMA...)`. `Start_VaMRT.bat` now adds
  `--model core` by itself; with a 1.0 launcher, add ` --model core` to the end of the `STREAM_OPTS` line in `pc\config.bat`
  (inside the quotes). Read from the code, not run on a 1.0 install.
- **A `config.bat` from 1.0 names a model that is gone.** 1.0's `config.bat` has `MOTION_LLM_MODEL=sao10k/l3.1-euryale-70b`, and
  OpenRouter stopped serving that model (seen 3 Dec 2026). `Start_VaMRT.bat` then says the language model did not answer, and
  only the built-in requests (sit, stand, walk, wave) work. Change the line in `pc\config.bat` to
  `set "MOTION_LLM_MODEL=deepseek/deepseek-v3.2"`, the model 1.1 is run with. The installer never overwrites an existing
  `config.bat`, so this is yours to do.
- The install (`Install_VaMRT.bat`) pins ARDY to nv-tlabs/ardy b9c869c: the first commit, which the scripts were developed on, plus the
  switch that installs it without a C++ compiler. If its self-test does not end with PROVEN, send `pc\install_log.txt`.
  The 8-bit text encoder patch (`tools/patch_ardy_int8.py`) applies to that version and was compile-checked; the header path is the tested one (19 Nov); if the stream fails while loading the encoder, run it with
  `--full-encoder` in STREAM_OPTS (NVIDIA's bf16 encoder: 15 GB VRAM and a Hugging Face token with Llama 3 access) and report it.
- ARDY is pinned to one commit. A newer ARDY may rename the loader internals the VaMRT scripts import (`ardy.model.loading`,
  `ardy.model.registry`); move the pin only after a test.
