# Open items before the first Hub post (19 Nov 2026)

Done since the skeleton: v5.9 player is in the var; ardy2bvh is iremoztrk/ardy2bvh (Apache-2.0) and setup.bat clones it; the
ARDY install is pinned (nv-tlabs/ardy e706e27) with `ARDY_SKIP_MOTION_CORRECTION=1` (no compiler needed); the 8-bit encoder is
handled by `pc/tools/patch_ardy_int8.py`; Start_Encoder.bat carries the working settings; VTE licence filled in (CC BY-SA);
the scenario's plugin ids read plugin#3 / plugin#1 (the demo scene's).

Still needed from the owner:
1. Done. The 8-bit encoder WITH the Llama 3 prompt header (what `patch_ardy_int8.py` installs) was tested on the owner's rig 19 Nov:
   works, nothing broken. `ARDY_TEXT_ENCODER_INT8_RAW=1` keeps the older no-header behaviour available.
2. Done: creator Gingersnap559 (the Hub username; VaM's builder uses the creator name from User Preferences), repo github.com/therre559/vam-rt (create the repo and push this tree; README links point there).
3. Done: the demo scene is the owner's VaM-saved copy (19 Nov) with her Voxta character/scenario ids stripped and the release defaults
   re-applied. Root cause of the settings not restoring: VaM's storable id for Senses is `plugin#N_VaMRT.Senses` (class name),
   not `VaMRT_Senses` (file name); the first scene used the wrong id.
4. A fresh Voxta export (.voxpak) of the scenario with the plugin ids at plugin#3 / plugin#1, for people who prefer importing a pak
   (the JSON import works without it).
5. The installer (`Install_VaMRT.bat`) was run on fresh Windows accounts on a 16 GB laptop on 3 Dec 2026 and ended INSTALLED
   AND PROVEN both times. VaM and a fresh Voxta 1.13.2 were set up on top of it on 3 and 4 Dec, and she talked and moved
   there. The older `setup.bat` is kept as a fallback and has still not been run on a clean PC.
6. DONE (3 Dec 2026): the OpenRouter key that was in Start_ARDY_rh.bat is rotated; the old key is deleted.

7. Hub upload accepted 19 Nov (evening) after the meta.json text fields were stripped of quotes, backslashes and line breaks - see PUBLISH.md.
