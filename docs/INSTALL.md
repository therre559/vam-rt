# Install

Read `READ_ME_FIRST.txt` in the top folder for the one-page version. The order is: section 1 (the PC side, one script), then
section 3 (Voxta and VaM, step by step). Sections 4 to 6 are for afterwards.

## 0. Before you start
- VaM 1.22.
- **Voxta 1.13.2 or later.** That is the version this guide was written and tested on (a fresh install, 4 Dec 2026). The
  **portable version is recommended**: the regular installer kept reporting an installation that was no longer there. Voxta costs
  money (it is given to its Patreon supporters), and the voice used here, ElevenLabs, is a paid service too. Section 5 says
  what to do without ElevenLabs.
- **VoxtaTouchElite** (FutureStorm) from the Hub — optional but the demo scene references it.
- Git for Windows, a current NVIDIA driver and the Visual C++ runtime. The install script checks these and says what is missing.
  conda is found if you have one (Miniconda, Anaconda, Miniforge); if you have none, the script installs Miniforge for your Windows
  account only. No Visual Studio, no CMake, no Hugging Face account: the install skips ARDY's optional C++ extension and uses the
  Voxta team's 8-bit text encoder (not gated) instead of the gated Meta Llama one.
- Windows 10 or 11. The install script is written for Windows PowerShell 5.1, which both have, and has only been run on 5.1; by
  its code it needs 4.0 or newer. Its first step names the version it finds.
- About 25 GB of free disk space (the two models, PyTorch and the Python environment).
- An NVIDIA card. **One 24 GB or one 16 GB card runs everything on one PC.** One 16 GB card is a tested setup (a laptop, 3 and
  4 Dec 2026): with the demo scene, one text encoder and Voxta's WhisperLive set to the processor, about 9.6 GB was in use in all
  and VaM held 65 to 70 FPS. Nearly all of that is the stream window, which holds the text encoder. Two conditions:
  - **WhisperLive on the processor** (section 3, Voxta step 43: *Device* = CPU). The settings file you import there sets it to
    the graphics card, so do change it.
  - **One text encoder.** On one PC run only `Start_VaMRT.bat`, never `Start_Encoder.bat` as well: a second encoder filled the
    card (15.8 GB in use, VaM at 9 FPS, everything minutes behind).

  A 12 GB card is untested. With less than that, or if it does not fit, run the encoder on a second PC that has 10 GB or more
  (section 1, step 3); the VaM PC then needs about 1 GB on top of VaM.
  When the card is full, Windows moves the overflow into ordinary memory: nothing crashes, but her motion falls behind and
  stutters. Task Manager, Performance, GPU, *Dedicated GPU memory* shows it.
- An **OpenRouter key** with a little credit on it (section 2 says how to get one and the two places it goes), or any
  OpenAI-compatible local server for the motion prompter's small translation calls. And an **ElevenLabs key** for her voice.

## 1. PC side
1. Unzip the download into `C:\VaMRT`, so that this guide is at `C:\VaMRT\vam-rt-main\docs\INSTALL.md`. (Depending on how you
   unzipped, yours may have `vam-rt-main` twice in a row; that works too. Any short path works; the guide assumes this one.)
2. Run `pc\Install_VaMRT.bat`. It asks once for your VaM folder (Enter skips it if VaM is in `C:\VaM` or not installed yet; the
   folder can be set later in `pc\config.bat`, line `VAM_DIR`). It works through numbered steps and tests
   the result of each one: the machine-wide prerequisites, conda, the `ardy` environment, PyTorch with CUDA 12.6 (it replaces a
   processor-only build), ARDY (pinned to the version VaMRT runs on, installed without its C++ extension) and the `ardy2bvh`
   converter, gradio and bitsandbytes, the small 8-bit-encoder patch (`tools\patch_ardy_int8.py`), the scripts, and the two models
   from their own Hugging Face pages (ARDY about 2.5 GB, the encoder about 8 GB) after you have typed yes to their licences. It
   writes `pc\config.bat` (your paths; never your key) and ends with a self-test: it only says INSTALLED AND PROVEN when motion was
   generated and the converter wrote a file. Close VaM for the self-test. If a step fails, fix what it names and run it again: it
   continues where it stopped. Every step's time is in `pc\install_log.txt`.
   You are never left looking at a silent window: each long step says first how big it is and how long it usually takes, then
   prints a status line every 20 seconds (time so far, how much has been downloaded, the speed). If the count has not moved for
   a minute it says so, and that it is still trying: during the model download that is normal, because a large file is only
   counted once it is complete, and the count then jumps by a gigabyte or two. A failed step says what stopped it and what to
   do. The first step also tests that this PC can read the two model pages, before anything big is downloaded. At the end, if
   Voxta is on the PC, it offers to open the Voxta settings folder and this guide; it changes nothing in Voxta.
   A first install took 27 and 29 minutes on new Windows accounts (3 Dec), nearly all of it download; the models came at 9 to
   14 MB a second without a Hugging Face account. If only the key or the VaM folder is missing, it says INSTALLED AND
   PROVEN and names what is left with the way to do it; nothing needs installing again.
   (`pc\setup.bat` is the older, shorter installer, kept as a fallback: it checks nothing and has no self-test.)
3. **One PC: leave `TEXT_ENCODER_URL` in `pc\config.bat` empty, and never run `Start_Encoder.bat`.** The stream loads the one
   text encoder itself. Two PCs: copy the folder to the second one, run `Install_VaMRT.bat` there too, run `Start_Encoder.bat`
   there, and put `http://<its IP>:9550` into `TEXT_ENCODER_URL` on the VaM PC. `Start_VaMRT.bat` then waits up to three
   minutes for that encoder to answer, and the stream uses it and loads none of its own.
4. `pc\Start_VaMRT.bat` comes later, in section 3 (VaM step 11), once Voxta and VaM are set up.

## 2. The OpenRouter key
OpenRouter is the service that runs the language models: the one she talks with (in Voxta) and the small one that turns a
request into a motion prompt (the VaMRT prompter). One key serves both.

1. Go to https://openrouter.ai and create an account.
2. Open *Credits* and add credit. The models used here are paid by use; a few dollars lasts for many evenings.
3. Open *Keys*, create a key and copy it at once: it is a long string starting with `sk-` and is shown only this one time.
4. The key goes in **two places**, and in no file:
   - **Voxta**: when you install the OpenRouter module (section 3, Voxta step 11).
   - **Windows**, for the motion prompter. The easy way: double-click `pc\Set_OpenRouter_Key.bat` and paste the key when it
     asks (section 3, VaM step 10). It stores the key in the Windows variable `OPENROUTER_API_KEY` for your account, shows
     nothing while you paste and writes no file. It covers the motion prompter only; Voxta still needs the key in its own module.
     By hand instead: press the Windows key, type `environment variables`, open *Edit environment variables
     for your account*, *New*; name `OPENROUTER_API_KEY`, value = your key; OK, OK. Windows that were already open do not see it:
     close the VaMRT windows and start `Start_VaMRT.bat` again.
5. If you ever paste the key somewhere by mistake, delete it under *Keys* and make a new one; change it in both places.

A third key is made later, inside Voxta: the **Voxta API key** that the VaM plugin connects with (section 3, Voxta step 47,
under *API Keys*). It has nothing to do with OpenRouter.

## 3. Voxta and VaM setup instructions

For VaMRT 1.1, written on Voxta 1.13.2.

Thank you for downloading VaMRT, and for being willing to test a prototype. These steps take you from a fresh Voxta and a working VaM to your first conversation with her.

### Before you start

- Do the PC side first: unzip the VaMRT download into C:\VaMRT and run pc\Install_VaMRT.bat until it says INSTALLED AND PROVEN.
- The paths below assume C:\VaMRT\vam-rt-main. Depending on how you unzipped, yours may have "vam-rt-main" twice in a row. Use whichever exists.
- Have two API keys ready: one from OpenRouter (with a little credit on the account) and one from ElevenLabs.

### Voxta setup instructions

1. Download Voxta 1.13.2 or later. The portable version is preferable.
2. Install or extract it at C:\Voxta.
3. Run the Voxta server, then open http://localhost:5384/ in your browser.
4. Agree to both and proceed.
5. Set your name (your characters will refer to you by this name).
6. Set your physical description (characters may reference it).
7. Set a password (optional).
8. Decide on encryption (untested with this setup).
9. Select "Set up manually" and confirm.
10. When prompted to install a text module, select OpenRouter > Add and install.
11. Enter your OpenRouter API key. If you do not have it ready, enter anything in the field; you can change it later.
12. Click Save and install > Continue.
13. Turn off Computer vision, Image generation and Video generation.
14. Click Apply > Continue.
15. When prompted to select a voice module, choose ElevenLabs > Add and install.
16. Enter your ElevenLabs API key. If Voxta says the key is not valid, make sure the key has no restrictions on the ElevenLabs site, and click Save before you click Check.
17. Save and install.
18. Apply > Continue.
19. For speech transcription select WhisperLive > Add and continue. This is the slowest install of the whole setup: it builds its own Python environment and shows little progress, so let it run. It may go faster if you are logged into Hugging Face.
20. When it is done click Continue.
21. Choose "faster-whisper-small.en" for both.
22. Click "Download 1 model".
23. Let the model install, then select Apply > Continue.
24. For computer vision select Continue (no module).
25. For memory select Microsoft Semantic Kernel > "Download now" under the default model.
26. Save and install > Continue.
27. Click Continue on the image generation and motion generation pages (no module for either).
28. On the recommended modules page, the LiveKit turn detector is optional. Voxta’s built-in turn detector works fine and so does this one, so install it or skip it.
29. Apply > Start using Voxta.
30. Click the three lines in the top left > Characters > the three dots in the top right > Import.
31. Import the VaMRT starter character card, "VaMRT starter character.json", located at C:\VaMRT\vam-rt-main\voxta.
32. Edit her name, content maturity level and anything else if desired. Check that she has a voice: if the voice field is empty, choose one (I use "Abby" from ElevenLabs). Without a voice she stays silent.
33. Save changes, then on the left go to Scenarios and repeat the process for the scenario file "scenario mood v64.json".
34. Click Settings in the bottom left.
35. In the Configuration tab start at the top with OpenRouter.
36. Click the gear icon > Import in the bottom left.
37. Browse to C:\VaMRT\vam-rt-main\voxta\settings.
38. Select the DeepSeek file (deepseek_v3_2.json) and click it on the left so it is active > Save and close. This also makes it the default for action inference.
39. Next click the gear icon next to Microsoft Semantic Kernel > three dots > Import.
40. Select the matching file (microsoft_semantic_kernel.json) > Save and close.
41. In the Visuals field, click the green slider on the right of both items to switch them off. They are off when they are no longer green.
42. At the top click Audio and do the same import steps for WhisperLive (whisper_live.json) and ElevenLabs (elevenlabs.json). You may have to enter your API key again.
43. In WhisperLive, check that "Device" is set to CPU (unless your card has more than 16 GB of VRAM).
44. Save and close.
45. Voxta normally picks your default microphone by itself. If she cannot hear you later, come back here and choose your microphone under the audio input.
46. In the top right select the profile dropdown > Manage configurations > Create new > name it "VaMRT" or something you will remember. A new configuration is made the active one automatically.
47. On the left side bar select API Keys > Create API Key > name it "VaMRT" > select Chats and Interface > Create.
48. Save the key somewhere safe (no, a text document on your desktop is not safe).

### VaM setup instructions

1. Open your VaM installation (not included).
2. Go to the Hub browser and install the VaMRT plugin. The same file, Gingersnap559.VaMRT.2.var, is also in the VaMRT folder if you would rather copy it into AddonPackages yourself.
3. Load the scene included in the VaMRT plugin called "VaMRT Demo".
4. The Voxta plugin’s API key popup should be there on load. If it is not, click Edit, select your character atom > select root > Plugins > click "Open custom UI" on the top plugin, and it should be in the Connect tab.
5. Paste your Voxta API key (the one you made called "VaMRT"). If it asks for an address, use 127.0.0.1:5384. The word "localhost" is rejected.
6. Check that the box in the UI says "Connected".
7. Click the Chat tab > Select scenario > "VaMRT 1.1 (mood v64)".
8. The character should load automatically.
9. Go to C:\VaMRT\vam-rt-main\pc in your file browser.
10. First time only: double-click "Set_OpenRouter_Key.bat" and paste your OpenRouter key. Nothing shows while you paste. This stores the key in Windows for the motion prompter; the copy you gave Voxta is separate, and both are needed.
11. Double-click "Start_VaMRT.bat". It will open three CMD terminals; you are free to close the FIRST one. Wait until the stream window says "Type a prompt to change what the character does". On a one-PC setup do NOT also run "Start_Encoder.bat": that one is only for running the text encoder on a second PC, and running both puts two copies on your graphics card.
12. Click Start chat.

### Some optional settings changes

1. Open the "BVH Player" plugin > set "Speed (%)" to 90 > check the unchecked "Soft Arms" box > uncheck the "In Place" box > click the "Feature Controls" button > check "Skip Neck and Head (for E-Motion)".
2. Open the "Senses" plugin > check the "Send to Voxta context" box and set it to slot 1.
3. Open the "Voxta Touch Elite" plugin, click "Awareness", enable "Write Physical State to Voxta Context" and set the slot to 2.
4. You can enable touch responses on an atom by adding it in the "Touch" tab.
5. If you would like your character to control her own wardrobe, add the "SmartWardrobe" plugin (free on the Hub) in slot #5, click Analyze Wardrobe, then Auto-hide undressed clothing. Go through the items with the slider and set the hide delay slider to 0.0 for each. Clothing requests only work with SmartWardrobe in slot 5.
6. Ensure that the only active auto behavior is lip sync and that it is set to "physics".

And that’s it! In as little as **66** steps, you too can have a character that moves, responds, and shit talks you to your face. Remember, she will get pissed if you are a dick to her, and she will remember that shit. If you want her to forget something, you have to root around in her Voxta memory book.

There are a LOT of settings in these plugins, so mess around with them and find the ones you like. But remember to save the scene first to store your default settings for most of the plugins (working on a fix for them not saving sometimes).

### If something goes wrong

- Run pc\Check_VaMRT.bat. It tests each piece and tells you in plain words what is missing.
- "Sequence contains no matching element" when a chat starts: your Voxta configuration points at a module or preset that is not installed. Open the configuration and check every line.
- "Unable to generate speech ... voice ... received null": she has no voice chosen, or the voice service is not ElevenLabs.
- "The required setting API Key has no value": the ElevenLabs key has not been entered in Voxta.
- Everything slows to a crawl and VaM drops to a few frames a second: two copies of the text encoder are on your graphics card. Close the "VaMRT text encoder" window (the one Start_Encoder.bat opened).
- Known rough edges are listed in docs\KNOWN_ISSUES.md. Check there first.

### Reporting issues

Bug reports are the most useful thing you can give this project. To send one:

1. Double-click pc\Collect_Logs.bat. It gathers the logs into one zip file on your Desktop and checks that no API key is in them. The logs do contain your Windows user name in file paths, so look before you share.
2. Post in the VaMRT discussion thread on the VaM Hub, or open an issue at https://github.com/therre559/vam-rt, and attach the zip.
3. Say what you did, what you expected, what happened instead, and roughly what time it happened.

Thank you again for downloading VaMRT. Every report makes the next version better.

## 4. Checking an install, and reporting a problem
- **`pc\Check_VaMRT.bat`**, at any time: it tests each piece and says in plain words what works and what is missing, with the
  fix for each. It checks everything the installer checks (the OpenRouter variable is set, without reading it; the models are
  there and can be read), runs the self-test (the text encoder answers, ARDY loads and generates motion, the converter
  writes a file), and adds: is Voxta running, is the VaM folder of `config.bat` found with the VaMRT var in it,
  is enough graphics card memory free right now. It installs and changes nothing. The self-test loads the models onto the
  card for half a minute, so on a card below 24 GB close VaM and the VaMRT windows first. A portable Voxta in a folder of its
  own is only seen while it is running.
- **`pc\Collect_Logs.bat`**, for a bug report: it puts the installer log, the three newest stream and prompter logs
  (`Start_VaMRT.bat` writes them into `pc\logs`) and VaM's log into one zip on your Desktop. It searches them for keys first and makes no zip if it finds one. It asks before it adds
  Voxta's log, because that one contains the chat. **All of these logs contain your Windows user name in file paths**; it
  tells you so again before you share the zip. Attach the zip to an issue at https://github.com/therre559/vam-rt/issues and
  say what you did, what you expected, and the time it happened. With a portable Voxta, tell it where Voxta is:
  `pc\Collect_Logs.bat -VoxtaDir "C:\Voxta\Voxta.DesktopApp.v1.13.2"` (your folder).
- **Voxta's log has to be switched on.** Voxta writes a log file only when file logging is on, and without it a report lacks
  the one log that shows what the mood script decided (its MOVE, CONSENT and GEAR lines). We found no switch for it in Voxta's
  own interface, so it is a small file edit (found on Voxta 1.10.3; not checked again on 1.13.2): close Voxta; in Voxta's
  folder open `Data\appsettings.User.json` in
  Notepad. If it has a `"Settings": {` block, add `"EnableFileLogging": true` inside it (with a comma after the entry before
  it). If the file is not there, create it with exactly this in it: `{ "Settings": { "EnableFileLogging": true } }`. Start
  Voxta; from then on there is one log a day in `Data\Logs`.
- The first session is described in [FIRST_FIVE_MINUTES.md](FIRST_FIVE_MINUTES.md): the order to start things in, requests
  that work in 1.1, and the known faults.

## 5. First test
What a good run looks like in the prompter window (19 Nov, from voice): `sit down in that chair` → walks round to the front of
the chair via a staging point, turns, sits, `hold: her hips are down at the chair (0.57 m)`; `come here` from the chair →
`stands up first, then walks up to you`, a second leg if you were farther than one move; `bend over and hold that position` →
held until the next request.
Say: *"come here"*, *"sit down in that chair"*, *"bend over and hold that position"*, *"lie on the bed"*. Watch the prompter
window: `(move: walks round to the front of the Chair, up to it, turns her back to it, then sits)`. Press the Face plugin's test
buttons to see the expression layer without Voxta.
