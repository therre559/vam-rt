VaMRT 1.1 - read me first
=========================

1. PUT THIS FOLDER IN C:\VaMRT
   Unzip the download into C:\VaMRT, so that this file is at
       C:\VaMRT\vam-rt-main\READ_ME_FIRST.txt
   (If yours has "vam-rt-main" twice in a row, that works too.)

2. INSTALL THE PC SIDE
   Double-click  pc\Install_VaMRT.bat  and let it run until it says INSTALLED AND PROVEN.
   About half an hour, nearly all of it download; about 25 GB of disk. If it stops, fix what it names
   and run it again: it continues where it stopped.

3. SET UP VOXTA AND VAM
   Follow  docs\INSTALL.md , section 3, "Voxta and VaM setup instructions", step by step.
   - Voxta 1.13.2 or later. The portable version is recommended.
   - Have two keys ready: OpenRouter (with a little credit) and ElevenLabs.
   - In VaM, the Voxta plugin's address is  127.0.0.1:5384  (the word "localhost" is rejected).
     Its API key is made in Voxta, under "API Keys".

4. START
   Voxta first, then  pc\Start_VaMRT.bat , then VaM and the scene "VaMRT Demo".
   ON ONE PC RUN ONLY Start_VaMRT.bat. NEVER Start_Encoder.bat AS WELL: that one is for a second PC.
   Running both puts two text encoders on your graphics card and everything slows to a crawl.

Graphics card: one 16 GB card is a tested setup (about 9.6 GB in use with the demo scene, one text
encoder and Voxta's WhisperLive set to the processor). A 12 GB card is untested.

Your first session:        docs\FIRST_FIVE_MINUTES.md
Something does not work:   pc\Check_VaMRT.bat  tests each piece and says what is missing.
Known rough edges:         docs\KNOWN_ISSUES.md
Reporting a problem:       pc\Collect_Logs.bat  makes one zip of the logs on your Desktop.
                           https://github.com/therre559/vam-rt/issues

This is a prototype. Thank you for trying it.
