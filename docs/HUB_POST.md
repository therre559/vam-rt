[B]VaMRT - a real-time, AI-driven NPC for VaM (NVIDIA ARDY + Voxta). Prototype.[/B]

She listens (Voxta), decides what to do (an LLM), and moves - not from canned animations but from a motion model that generates
her body live, 0.9 s at a time: "come here" and she walks over, "sit in that chair" and she walks round it, turns and sits,
"bend over and hold it" and she holds it. Her face follows her mood from the conversation; her eyes find you.

[B]What is new in 1.1[/B]
- She remembers. Her relationship with you and her personality are saved per character and user, and loaded at the start of
  each chat.
- A Relationship Lab in the Face plugin: sliders for her feelings and personality, and a hold switch.
- A "Why did she do that?" box that gives the reasons for each decision and refusal, including when she has withdrawn.
- Her yes or no is decided before she answers. The same request in the same state always gets the same decision.
- The Face plugin's panel is sorted into five tabs: Face, Setup, Mood, Relationship, Contact.
- BVH Player 6.5: the jolt between motion chunks is gone.
- Ask her to jump and she jumps.
- One 16 GB graphics card is enough. Tested on a 16 GB laptop: with the demo scene, one text encoder and Voxta's WhisperLive
  set to the processor, about 9.6 GB was in use and VaM held 65 to 70 FPS. A 12 GB card is untested.
- A new install script, Install_VaMRT.bat: it checks the PC first, tests every step, says what it is doing while it downloads,
  continues where it stopped, and ends with a self-test that generates motion. No compiler and no Hugging Face account needed.
- Check_VaMRT.bat says at any time what is working and what is missing; Collect_Logs.bat packs the logs for a bug report.
- A step-by-step guide for Voxta and VaM, written during a fresh install of Voxta 1.13.2: 48 steps for Voxta, 12 for VaM. With
  it come four Voxta settings files to import and a starter character.
- The OpenRouter key is read from a Windows user variable and no longer written into a file.
- The stream and the prompter each write a timed log file per launch.
- For tinkerers: a deploy tool that shows the diff before each copy, and a test set.
- Updating from 1.0: import the new scenario in Voxta and start a new chat.
- Not in yet: furniture by name, the sit and lie fixes, the walk fix, recovery, handstands and the like.

[B]What is in the var[/B]
- BVH Player (VaMRT build) - ElkVR/VRAdultFun's player with streaming reload, chunk blending, world travel, a root control that
  follows her and a bounded stay-on-floor.
- VaMRT_Senses - tells the AI what is in the room (tag furniture [sit] / [lie] in the atom name), where you are, where she is.
- VaMRT_Face - resting expression from six mood axes, passing expressions from her own stage directions, eye contact, head turns.
  No morph mapping to do: it finds the expression morphs the character has.
- A demo scene with everything wired, a Voxta scenario (mood model + action inference), a VoxtaTouchElite message pack.

Optional, for the best faces: AshAuryn's 2022 Expressions Pack 2 and ascorad's asco Expressions (Hub). VaMRT_Face finds them by name and falls back to the built-in Genesis 2 morphs without them.

[B]What is NOT in the var (the PC side)[/B]
The motion model runs outside VaM: NVIDIA ARDY (free weights) plus the VaMRT stream and prompter scripts. Install_VaMRT.bat
installs it and proves the result with a self-test (about half an hour, nearly all of it download; about 25 GB of disk):
[URL]https://github.com/therre559/vam-rt[/URL] (downloads incl. this var: [URL]https://github.com/therre559/vam-rt/releases/tag/v1.1[/URL]). Needs an NVIDIA GPU - 16 GB or more on one PC (16 and 24 GB are tested, 12 GB is not), or a second
PC with 10 GB for the text encoder (the VaM PC then needs about 1 GB beside VaM) - Git, Voxta 1.13.2 or later (the portable version is recommended), an ElevenLabs key for her voice, and an OpenRouter key (or a local LLM) for the prompter. conda is used if you
have it; if not, the script installs Miniforge for your Windows account.

[B]Honest state of things[/B]
This is one person's working rig, cleaned up so others can run it and, I hope, improve it. Walking, sitting on a chair, holding
poses, mood-driven expression and gaze work; lying on a bed is rough; seated pose quality depends on the chair; the whole
setup has been done from nothing on one PC other than the one it was built on (new Windows accounts and a fresh Voxta 1.13.2
on a 16 GB laptop), by the author, not yet by a stranger. KNOWN_ISSUES.md in the repo lists where help is wanted. If this interests people
who write real VaM plugins, that is exactly the point of posting it.

[B]Credits[/B]
ElkVR / VRAdultFun (BVH Player 1.1.3, CC BY), NVIDIA (ARDY, Apache-2.0 code / Open Model weights), iremoztrk (ardy2bvh),
AcidBubbles (Voxta, Timeline), FutureStorm (VoxtaTouchElite), AshAuryn and ascorad (expressions), the Voxta team (the 8-bit
text encoder).
