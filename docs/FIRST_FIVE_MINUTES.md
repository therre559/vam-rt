# Your first five minutes

For the first session after the install (docs/INSTALL.md). It says how to start everything, what to say to her that works in
1.1, and what is known not to work, so that you can tell a fault of yours from a fault of ours.

## Start things in this order
1. **Voxta** (1.13.2 or later). Wait until it is ready.
2. **`pc\Start_VaMRT.bat`.** Three windows open; the first one, the launcher, can be closed. The stream window is ready when
   it prints *Type a prompt to change what the character does*; the prompter window is ready when it says it is connected.
   Leave those two open. **On one PC run only this file, never `Start_Encoder.bat` as well:** the stream window holds the text
   encoder, and a second copy fills the graphics card.
3. **VaM**, and load the scene *VaMRT Demo* that comes inside the package `Gingersnap559.VaMRT.2` (in the scene browser it
   is listed under that package name).
4. On the Person, in the **Voxta plugin**: it must say *Connected*. If it asks, the address is `127.0.0.1:5384` (the word
   `localhost` is rejected) and the API key is the one you made in Voxta under *API Keys*. Choose the scenario
   *VaMRT 1.1 (mood v64)* and click *Start chat*.
5. **The first time only**, set the scene up as docs/INSTALL.md, section 3, *Some optional settings changes* says, and save
   it under a name of your own (*Save Scene As*): BVH Player *Speed (%)* 90; VaMRT_Senses *Context slot* 1; VoxtaTouchElite
   *Context Slot* 2; and, if you want clothing requests to work, SmartWardrobe added so that it is `plugin#5`.
   From then on load your saved scene instead.
6. In the **BVH Player** panel, *Clips loaded* should start counting up within a few seconds. If it stays at 0, the stream is
   not reaching VaM: check `VAM_DIR` in `pc\config.bat`, and run `pc\Check_VaMRT.bat`.

Not sure everything is in place? `pc\Check_VaMRT.bat` tests each piece and says what is missing, at any time.

## Known up front (1.1)
- **She starts every chat a little shy** and warms up over a few friendly turns. That is the script, not a fault.
- **Her words and her body can disagree.** Now and then she says no and does it anyway, or says yes and stands still.
- **Lying down is rough.** She may not get all the way down, or lie beside the bed's line.
- **Sitting works on a chair she can walk round.** She perches forward; how good it looks depends on the chair.
- **Handstands, cartwheels, flips, turning round on request and dancing** are not in 1.1's tested set. She may try, refuse, or
  do something else.
- **The *Why did she do that?* box can look out of date.** If you open the Relationship tab after a request, the box may not
  show it yet: make one more request with the box open and it catches up. The first request of every chat is never listed.
- **She can lose track of what she is wearing.** The script assumes she is dressed when a chat starts. If she was undressed
  in the chat before and the scene was not reloaded, "put your clothes back on" can be answered with words only. Name the
  piece ("put your skirt back on"), or reload the scene before a new chat.
- **Clothing requests do nothing until SmartWardrobe is set up** (docs/INSTALL.md, section 3, the optional settings), and
  only if it sits in plugin slot 5. An outfit change needs outfits of your own (docs/KNOWN_ISSUES.md).
- **The BVH Player's *Speed (%)* opens at 100.** Set it to 90; until you do she moves a little quick.
- **About a second and a half** passes between your words and her first movement.
- **One 16 GB graphics card is a tested setup**: with the demo scene, one text encoder and Voxta's WhisperLive set to the
  processor, about 9.6 GB was in use in all and VaM held 65 to 70 FPS (docs/INSTALL.md, section 0). A 12 GB card is
  untested. If her motion stutters or falls minutes behind, look at *Dedicated GPU memory* in Task Manager first: a full card
  most often means a second text encoder (a `Start_Encoder.bat` window; close it) or WhisperLive on the card.
- The longer list is in docs/KNOWN_ISSUES.md.

## Things to say that work
Each of these was said in the author's own sessions of 27 and 28 November and the logs show the request heard, sent and
turned into motion. How good it looks is for you to judge. Say them plainly, one at a time, and wait for her to finish.

| Say | What should happen |
|---|---|
| "Come here." | She walks up to you. From a chair she stands up first. |
| "Walk forward." | A few steps forward, then she stops. |
| "Wave your hand." | She waves, then goes back to standing. |
| "Sit down in that chair." (also: "Go sit in the chair.") | She walks round to the front of the chair, turns and sits, and stays seated. |
| "Stand up." | She gets up and stands. |
| "Jump up and down for me." | She jumps, then stands. |
| "Go lay on the bed." | She walks to the bed and lies down on her back. Rough, see above. |

How you ask matters. A polite request and a bare order are heard as the same request, but she keeps score:
a string of bare orders cools her down, and then she starts to say no. An apology helps. The Face plugin has a box,
*Why did she do that?*, that gives her reasons for each yes and no.

If you type instead of talking, the same sentences work in Voxta's chat box.

## She remembers earlier chats
That is Voxta's memory, not VaMRT's. Voxta makes a memory book for her at her first chat. Each time you start a **new** chat,
it first reads the chat before it and writes down what she learned: a few memories, and an *understanding* of you. So in the
next chat she may bring up what you asked of her last time, clothes included. (Her feelings about you are kept separately, by
VaMRT, and show in the Face plugin's Relationship tab.)
To see or clear what she has learned: in Voxta open *Memory Books* and the book that carries her name. Its *Memories* can be
edited or deleted one by one; the *Understanding* tab shows what she has concluded about you and can forget it entirely.
Deleting the memory book makes her start from nothing; Voxta makes a new one at the next chat.

## When something does not work
1. Run `pc\Check_VaMRT.bat` and read what it marks MISSING or FAILED.
2. Look at the prompter window: for every request it prints what it understood, or why it did nothing.
3. Still stuck: run `pc\Collect_Logs.bat`. It puts the logs a bug report needs into one zip on your Desktop, after searching
   them for keys, and tells you what is in them before you share it. Attach the zip to an issue at
   https://github.com/therre559/vam-rt/issues and say what you did, what you expected, and the time it happened.
   For "she did not react" and "she refused" problems the report needs Voxta's log, and Voxta only writes one after file
   logging has been switched on: docs/INSTALL.md, section 4, says how. Do that before you repeat the problem.
