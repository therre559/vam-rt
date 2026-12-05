using System;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using SimpleJSON;
using UnityEngine;

// VaMRT_Face 0.15.0 - her face and her eyes, driven by the mood script (Voxta) with no hand-made morph mapping.
//
//   0.15.0 (25 Nov): the 'Why did she do that?' box also shows a refusal she made because she has disengaged or withdrawn (plan 02-11,
//         AGN-08, todo 2): the script sends op 'decision' with out 'no' and a 'stance' word and without willing, asks and score; the Face words
//         it with MindText.Refusal (what was asked and how, that she had disengaged so it was never weighed, and why) and saves it like any
//         refusal. Any other record without the three numbers is still refused with a line in VaM's log. Needs mood script v64 for the entry.
//   0.14.1 (24 Nov): a line of dashes between the entries of the 'Why did she do that?' box (the owner, Full run of 24 Nov, step 14: the five
//         entries could be read only by scrolling and one ran into the next). Nothing else changed.
//   0.14.0 (24 Nov): 'Why did she do that?' - a box on the Relationship Lab tab (plan 01-10, AGN-08) with her last 5 decisions, newest
//         first: the time, the request in quotes, how it was put, the outcome, willing - asks = score and, for a refusal, the biggest
//         reasons the script computed (D-09, D-10). New ops from the script: 'decision' and 'event'. A no, a not yet, a pushed order and an
//         offence that cost trust or respect are saved in the dated event log (D-11); a plain yes is shown, not saved. After a restart or a
//         new chat the box opens with the saved events, dated (D-12). By the owner's decision of 24 Nov (D-19) a saved event may make the save
//         file (the card's values as hers plus the event), and saving an event never moves the file's revision number. The save format is
//         as before.
//   0.13.0 (24 Nov): The Relationship Lab's safety net (plan 01-09; four new controls on that tab): 'Restore session start' (her nine values
//         back to how they were when this chat began, saved at once), 'Reset <name> to her card' (two presses within 4 s; keeps a copy of what
//         was there and clears the event log to one entry), 'Undo the last reset' and 'Ease (this chat only)' (a slider that goes to the
//         script and is never saved). Turning hold on or off is now written to the event log as your action. The copies are files beside the
//         save (.session.json, .prereset.json); a save that cannot be read can only be left through Reset, which keeps the broken files.
//         The save format is as before (the session copy has one extra key, "run").
//   0.12.1 (24 Nov): Morph pickers you can read - each picker has its own line above it (the face key, what drives it, and 'now:' the
//         morph it uses, kept current after a pick and after Reload face map); the list gets most of the row with the key as a short
//         label and opens taller (the owner, 24 Nov: the description took the row, the list was a sliver). No storable, save or channel
//         changed.
//   0.12: Tabs - the panel is five pages (Face, Mood Lab, Relationship Lab, Contact, Setup and tests) with the status box on every page,
//         and the Relationship Lab says when it is waiting for the first message of a chat (24 Nov, the owner's feedback on the skeleton run
//         of 23 Nov). No storable, save or channel changed.
//   0.11: Relationship - the storable "Relationship" (JSON from the mood script, MIND PROTOCOL v1: ops hello and set) and her saved
//         relationship + personality, one file per character+user pair (the MindStore at the end of this file). Face answers each hello
//         with one block of Voxta flags (rl_set ... rl_ok) and takes a set only against the file's rev; nothing else reaches the save.
//   0.10: Morph mapping - a filterable picker per face key (any morph on the character; saved in the scene and in the face map file).
//         Contact - E-Motion's Auto Kissing / Auto Blowjob / Auto Sex done again on landmarks (LipTrigger, MouthTrigger, VaginaTrigger,
//         the partner's penisTipControl) and E-Motion's Arousal Effects Gloss (skin Gloss / Specular rise with heat).
//
//   Mood  (String storable "Mood",  e.g. "w=0.3 i=0 e=0.5 c=0.8 h=0 a=0.1 st=engage") -> a resting expression that is always there:
//          warmth smiles, irritation frowns, hurt sags, arousal parts the lips and softens the eyes, energy sets how lively it all is.
//   Cue   (String storable "Face Cue", e.g. "smiles warmly | bites her lip") -> a passing expression over the resting one, 1-4 s.
//          These come from her own *stage directions*; the model does not write them every turn, and it does not have to.
//   Gaze  her eyes look at the player (the camera, desktop or VR) with glances away; the head turns too, within limits, when
//          "Drive head" is on (then set "Skip Neck and Head" ON in the BVH Player, so the two do not fight).
//   Life  blinks are VaM's own (Auto Behaviours); this adds saccades, brow flickers and small smile changes, scaled by energy.
//
// The morphs it uses are the expression morphs every Genesis 2 character has (Smile Full Face, Frown, Flirting, Desire, Surprise ...),
// looked up by name; the status box lists any it could not find. Remove E-Motion from the atom first - two plugins writing the
// same morphs is a fight the character loses.
namespace VaMRT
{
    public class VaMRT_Face : MVRScript
    {
        // ---- storables set from Voxta (mood script v42) ----
        JSONStorableString _mood, _cue, _status, _debug;
        JSONStorableBool _speaking, _userSpeaking;
        JSONStorableBool _on, _driveEyes, _driveHead, _life;
        JSONStorableFloat _expressionAmount, _arousalAmount, _headWeight, _headSpeed, _glanceRate, _lookAtPlayer;

        // ---- mood state ----
        float w = 0.25f, irr = 0f, en = 0.5f, com = 0.8f, hurt = 0f, ar = 0.1f;
        string stance = "engage";
        float _moodT = -1e9f;

        // ---- morphs ----
        GenerateDAZMorphsControlUI _mc;
        readonly Dictionary<string, DAZMorph> _m = new Dictionary<string, DAZMorph>();
        readonly Dictionary<string, float> _cur = new Dictionary<string, float>();
        readonly Dictionary<string, float> _target = new Dictionary<string, float>();
        readonly List<string> _missing = new List<string>();
        readonly List<string> _keys = new List<string>();          // the morphs found, in order (VaM's compiler cannot enumerate a Dictionary)
        // a logical name -> the display names to try, in order. Ava's character carries AshAuryn's expression packs ("AA ..."), which are
        // complete, natural faces; the plain Genesis 2 names come after them for a character that lacks the packs.
        static readonly Dictionary<string, string[]> ALT = new Dictionary<string, string[]>() {
            // The owner's pick on Ava (19 Nov): Parted Smile 1.0 with Patient Smile 0.5 - "smile2" always rides at half of "smile"
            { "smile", new[] { "asco - Parted Smile", "asco - Lovely Smile", "AA 2022 Smile Subtle ", "Smile Full Face", "Mouth Smile" } },
            { "smile2", new[] { "asco - Patient Smile", "asco - Closed Smile" } },
            { "smile_open", new[] { "asco - Joyful Smile", "asco - Open Smile", "Timbo Amazing Smile v10", "AA 2022 Big Smile", "Smile Open Full Face" } },
            { "smile_simple", new[] { "asco - Lovely Smile", "asco - Closed Smile", "AA 2022 Smile Confident", "Mouth Smile Simple" } },
            { "smirk", new[] { "AA 2022 Cocky Smile", "AA Brat 1", "Mouth Smile Simple Left" } },
            { "laugh", new[] { "AA 2022 Laughter Stifled", "AA 2022 Cheese Smile", "Smile Open Full Face" } },
            { "cute", new[] { "AA Cute 1", "AA Cute 2", "Pleased" } },
            { "silly", new[] { "AA - Silly 1", "AA 2022 Cheese Smile 2" } },
            { "pleased", new[] { "AA Cute 3", "AA - Smile 2", "Pleased" } },
            { "frown", new[] { "AA 2022 Unhappy", "Frown" } },
            { "displeased", new[] { "AA Displeased ", "AA Displeased", "AA - Annoyed 1", "Frown" } },
            { "annoyed", new[] { "AA - Annoyed 1", "AA 2022 Mistrust" } },
            { "brow_down", new[] { "Brow Down", "AAbrowlow", "Brow Inner Down" } },
            { "brow_up", new[] { "Brow Up", "AAbrowhigh", "Brow Inner Up" } },
            { "brow_up_l", new[] { "Brow Up Left", "AAbrowraiseL", "Brow Outer Up Left", "Brow Up" } },
            { "brow_up_r", new[] { "Brow Up Right", "AAbrowraiseR", "Brow Outer Up Right" } },
            { "flirt", new[] { "AA - Sexy 1", "Flirting" } },
            { "desire", new[] { "AA - Sexy 2", "Desire" } },
            { "pleasure_mm", new[] { "AA Pleasure MM 1", "AA Pleasure HU 1" } },
            { "pleasure_ah", new[] { "AA Pleasure AH 1", "AA Pleasure OH 1", "Mouth Open" } },
            { "excitement", new[] { "AA Excitement 1" } },
            { "sad", new[] { "AA - Sad 1", "Sad" } },
            { "anger", new[] { "AA 2022 Anger 1 Redone", "AA - Anger 1", "Anger" } },
            { "fear", new[] { "AA Fear 1", "Fear" } },
            { "nervous", new[] { "AA 2022 Nervous", "AA - Worry 1", "Fear" } },
            { "worry", new[] { "AA - Worry 1", "AA Trepidation 1 Rig Fix" } },
            { "surprise", new[] { "AA Surprise 1", "Surprise" } },
            { "happy_surprise", new[] { "AA 2022 Happy Surprise", "AA Surprise 1", "Surprise" } },
            { "gasp", new[] { "AA Gasp 1", "Surprise" } },
            { "shock", new[] { "AA Woah 1", "Shock", "Surprise" } },
            { "disgust", new[] { "AA 2022 Disgust", "Disgust" } },
            { "confused", new[] { "AA 2022 Incredulous Redone", "AA - Incredulous", "Confused" } },
            { "suspicious", new[] { "AA Suspicious", "AA 2022 Mistrust", "Concentrate" } },
            { "concentrate", new[] { "Concentrate" } },
            { "pain", new[] { "AA 2022 Pain 1 Redone", "Pain" } },
            { "mouth_open", new[] { "AA Mouth Open 2", "Mouth Open", "Mouth Open Wide" } },
            { "lips_part", new[] { "Lips Part", "Mouth Open" } },
            { "kiss", new[] { "AA Kiss 1 Rig Fix", "AA - Kiss 1", "Lips Pucker", "Kiss Lips" } },
            { "pucker", new[] { "Lips Pucker", "AA Kiss 2 Rig Fix" } },
            { "pout", new[] { "AA Pout 1", "Pout", "Lips Pucker" } },
            { "lip_bite", new[] { "Lip Bite", "AA 2022 Cute Lip Bite", "AA Lip Bite 1 Rig Fix" } },
            { "flirting_g2", new[] { "Flirting", "AA - Sexy 1" } },
            { "lip_bite_hot", new[] { "AA 2022 Excited Bite Lip", "AA Lip Bite 2 Rig Fix", "Lip Bite" } },
            { "tongue", new[] { "AA Lick 1", "AA - Tongue 1", "Tongue Out" } },
            { "exhale", new[] { "AA Exhale 1", "AA Gently Blow" } },
            { "eyes_closed", new[] { "AA Eyes Closed 2 Calm", "AA Eyes Closed 1", "Eyes Closed" } },
            { "eyes_closed_l", new[] { "AA Eyes Wink L", "AA Eyes Closed 1 L", "Eyes Closed Left" } },
            { "eyes_closed_r", new[] { "AA Eyes Wink R", "AA Eyes Closed 1 R", "Eyes Closed Right" } },
            { "squint", new[] { "Eyes Squint", "AA_basicsquint1" } },
            { "nose", new[] { "Nose Wrinkle" } },
            // 0.10: contact faces (E-Motion used the same VaM morphs; a character without them just skips that part)
            { "bj_lips", new[] { "Blowjob Lips", "Mouth O", "Lips Pucker" } },
            { "cheek_sink", new[] { "Cheek Sink", "Cheeks Sink" } },
            { "deep_throat", new[] { "Deep Throat", "Throat Bulge" } },
        };
        static readonly string[] ORDER = { "smile", "smile2", "smile_open", "smile_simple", "smirk", "laugh", "cute", "silly", "pleased", "frown", "displeased", "annoyed",
            "brow_down", "brow_up", "brow_up_l", "brow_up_r", "flirt", "desire", "pleasure_mm", "pleasure_ah", "excitement", "sad", "anger", "fear", "nervous",
            "worry", "surprise", "happy_surprise", "gasp", "shock", "disgust", "confused", "suspicious", "concentrate", "pain", "mouth_open", "lips_part",
            "kiss", "pucker", "pout", "lip_bite", "flirting_g2", "lip_bite_hot", "tongue", "exhale", "eyes_closed", "eyes_closed_l", "eyes_closed_r", "squint", "nose",
            "bj_lips", "cheek_sink", "deep_throat" };
        // 0.10: the keys that get a morph picker in the panel, with what each one is used for
        static readonly string[] PICK = { "flirt", "desire", "pleasure_mm", "eyes_closed", "lips_part", "smile", "smile2", "smile_simple", "cute", "smile_open",
            "displeased", "anger", "sad", "nervous", "suspicious", "squint", "kiss", "mouth_open", "pleasure_ah", "bj_lips", "cheek_sink", "deep_throat", "brow_up", "brow_down", "nose" };
        static readonly string[] PICK_WHAT = { "arousal, the main face", "arousal 0.7+", "arousal 0.55+ (closed-mouth mm)", "arousal: heavy lids; kiss / sex", "arousal 0.5+; kiss lead-in",
            "warmth", "rides with smile at half", "warmth 0.35+", "warmth x comfort", "warmth x high energy",
            "irritation", "irritation 0.65+", "hurt", "low comfort", "guarded / withdrawn", "irritation, twitches", "kissing (pucker)", "blowjob lead-in; cues", "sex (open-mouth ah)",
            "blowjob: lips", "blowjob: cheeks", "blowjob: deep", "twitches, sex", "twitches", "twitches" };
        const string PICK_DEFAULT = "(default: built-in list / face map)";
        // 0.12.1 (24 Nov): picker layout - the owner could not read the pickers (the description took the row, the list was a sliver)
        const float PICK_LABEL_W = 160f;   // the label is the key alone; the longest key, "smile_simple", is 12 characters
        const float PICK_LIST_H = 600f;    // the open list's height: it only ever grows from VaM's own default
        const float PICK_NOTE_H = 80f;     // the description line above each picker: two short lines, the first may wrap

        // ---- cues ----
        class Cue {
            public List<string> mk = new List<string>(); public List<float> mv = new List<float>();
            public float hold, t0, inT = 0.25f, outT = 0.8f; public string gaze; public float tilt; public string name;
            public bool Has(string k) { return mk.IndexOf(k) >= 0; }
            public void Set(string k, float v) { int i = mk.IndexOf(k); if (i < 0) { mk.Add(k); mv.Add(v); } else if (mv[i] < v) mv[i] = v; }
        }
        readonly List<Cue> _cues = new List<Cue>();
        string _lastCueText = "";
        float _lastCueT = -1e9f;

        // ---- gaze / head ----
        FreeControllerV3 _eyeTarget, _head, _chest;
        JSONStorableStringChooser _lookMode;
        string _savedLookMode = null;
        Vector3 _gazeAim;                  // where the eyes are aimed now (world)
        Vector3 _saccade;                  // small offset, re-rolled often
        float _saccadeT, _glanceUntil = -1f, _nextGlance = 4f, _userSpokeT = -1e9f;
        string _glanceKind = "";
        float _glanceSide = 1f;
        Quaternion _headRot;
        bool _headInit = false;
        float _microT = 2f;
        string _microKey = null; float _microVal = 0f;
        float _microUntil = -1f;
        float _tiltNow = 0f, _tiltTarget = 0f;
        float _nodPhase = 0f;
        System.Random _rng = new System.Random();

        // ---- Mood Lab (0.9): sliders for the six mood axes, presets, hold, and a push back to Voxta's mood script ----
        JSONStorableBool _labHold, _labLock;
        JSONStorableFloat _labDecay, _microAmount, _microEvery, _twitchAmount, _twitchEvery;
        float _twitchT = 3f, _twitchUntil = -1f; string _twitchKey = null; float _twitchVal = 0f;
        const string MAP_PATH = "Saves/PluginData/vamrt_face_map.txt";
        string _voxtaStateSeen = null; float _decayResendT = -100f; int _decaySentCode = -1; bool _lockSent = false;
        JSONStorableFloat _labW, _labI, _labE, _labC, _labH, _labA;
        JSONStorableStringChooser _labStance;
        JSONStorableString _labInfo;
        string _parkedMood = "";          // the last Voxta push that arrived while Hold was on
        bool _labSetting = false;         // true while the sliders are being written from code (no callbacks)
        MVRScript _voxta; float _voxtaCheckT = -100f;
        static readonly string[] STANCES = { "engage", "playful", "tender", "guarded", "withdrawn" };
        // the same presets as the mood script's "mood test ..." (v37); w = warmth -1..1, the rest 0..1
        static readonly string[] PRESET_NAMES = { "warm", "aroused", "tired", "cold", "guarded", "hurt", "withdrawn", "furious" };
        static readonly float[][] PRESETS = {
            new[] { 0.7f, 0.0f, 0.6f, 0.9f, 0.0f, 0.12f },   // warm
            new[] { 0.6f, 0.0f, 0.6f, 0.9f, 0.0f, 0.6f },    // aroused
            new[] { 0.3f, 0.0f, 0.12f, 0.8f, 0.0f, 0.05f },  // tired
            new[] { 0.1f, 0.4f, 0.45f, 0.6f, 0.1f, 0.05f },  // cold
            new[] { 0.1f, 0.4f, 0.45f, 0.6f, 0.1f, 0.05f },  // guarded
            new[] { 0.0f, 0.3f, 0.35f, 0.4f, 0.6f, 0.0f },   // hurt
            new[] { -0.1f, 0.5f, 0.35f, 0.3f, 0.5f, 0.0f },  // withdrawn
            new[] { -0.3f, 0.95f, 0.7f, 0.3f, 0.3f, 0.0f },  // furious
        };
        static readonly string[] PRESET_STANCE = { "engage", "playful", "engage", "guarded", "guarded", "withdrawn", "withdrawn", "guarded" };

        // ---- 0.10: morph pickers ----
        readonly Dictionary<string, JSONStorableStringChooser> _pick = new Dictionary<string, JSONStorableStringChooser>();
        bool _picking = false;             // true while the pickers are being written from code
        // 0.12.1 (24 Nov): the description line of each key (never registered, so a scene does not save it)
        readonly Dictionary<string, JSONStorableString> _pickNote = new Dictionary<string, JSONStorableString>();

        // ---- 0.10: contact (kiss / blowjob / sex) and gloss ----
        JSONStorableBool _glossOn, _kissOn, _bjOn, _sexOn;
        JSONStorableFloat _glossMult, _kissMult, _bjMult, _sexMult, _kissDist;
        JSONStorableStringChooser _partner;
        JSONStorableString _contactInfo;
        Transform _lip, _mouth, _throat, _vagina, _deepVagina;
        float _landmarkT = -100f;
        Atom _partnerAtom; Transform _tip; float _partnerScanT = -100f; string _partnerLine = "none";
        float _kiss, _bj, _bjOpen, _sex, _heat, _thrust, _sexPhase, _pitchExtra;
        Vector3 _tipPrev; bool _tipPrevOk;
        bool _glossCaptured; float _glossT;
        readonly List<MaterialOptions> _skin = new List<MaterialOptions>();
        readonly List<float> _baseGloss = new List<float>(), _baseSpec = new List<float>(), _baseBump = new List<float>();
        string _skinLine = "";

        // ---- 0.11: the Relationship channel (MIND PROTOCOL v1) ----
        // Script -> Face: only this storable (chat.appTrigger). Face -> script: only Voxta flags (one "block" per answer). Nothing here
        // ever writes into the chat history (D-00b).
        // RL_BATCH is the flag batch size the Voxta spike chose (docs/spikes_phase1.md, line "RL_BATCH = 0"): 0 = one SetFlags line per
        // block, 9 = at most nine codes per line on consecutive ticks. voxta/test/contract.test.mjs keeps the two in step.
        const int RL_BATCH = 0;
        // the nine value codes in protocol order: trust affection respect familiarity | pride boldness trustfulness agreeableness forgiveness
        static readonly string[] RL_CODES = { "rl_t", "rl_a", "rl_r", "rl_f", "ps_p", "ps_b", "ps_t", "ps_a", "ps_f" };
        const string REL_DIR = "Saves/PluginData/";
        const string REL_LAST = "Saves/PluginData/vamrt_mind_last.json";    // { c, u }: the last pair, so the Lab shows her values at VaM start
        const int REL_MAX_CHARS = 8000;
        JSONStorableString _rel;
        MindStore _store;                          // her saved values (plan 01-13); every write of the save goes through it
        string _relC = "", _relU = "", _relRun = "";
        bool _relNamed = false;                    // a chat (hello or set) has named the pair this session; false = shown from the sidecar only
        MindVals _relSeed = null;                  // the latest hello's seed (card values) for this pair
        float _relEase = -1f;                      // the ease the script last told us (shown, never saved); -1 = none yet
        float _relEaseOut = 0f;                    // the ease we send back when a block carries rl_z (a Lab ease control, plan 01-09)
        readonly Queue<string> _relQueue = new Queue<string>();
        readonly Dictionary<string, string> _relSent = new Dictionary<string, string>();    // category -> the code last sent, for '!previous'
        float _relSendT = -100f;
        string _relNote = "";                      // the last thing that happened, for the Lab text and the status box
        bool _relBigLogged = false, _relOpLogged = false, _relTickLogged = false;

        // ---- 0.12 (24 Nov): tabs ----
        // The owner's feedback on the skeleton run of 23 Nov: everything was on one long page. The panel is now five pages (FaceTabs, at the
        // end of this file). Every control is still made once, on the line where it was made before, with the same storable, the same
        // Register call and the same callback; TabAdd(FaceTabs.X, Create...(...)) only remembers the control and hides it while another
        // tab is showing. Controls are hidden and shown, never destroyed or re-made (a storable stays bound to its control for the
        // plugin's life, and RelTick may change a button's text from any tab). A later plan puts a new control on a page with one call:
        // TabAdd(FaceTabs.Rel, CreateButton("...", true)). A control made outside TabAdd needs the line comment "// always visible"
        // (voxta/test/face_ui.test.mjs checks both).
        int _tab = FaceTabs.Face;                                          // the page that is showing; not saved (a new storable is not allowed here)
        readonly List<GameObject> _tabObjects = new List<GameObject>();    // the controls, and below, the page each one belongs to
        readonly List<int> _tabOf = new List<int>();
        readonly UIDynamicButton[] _tabButtons = new UIDynamicButton[FaceTabs.Count];
        Color _tabOffColor = Color.white;                                  // an unselected tab button, read from the first one when it is made
        static readonly Color TAB_ON = new Color(0.55f, 0.80f, 1f);       // the selected tab button
        bool _tabErrLogged = false;

        void TabTake(int tab, GameObject go)
        {
            if (go == null) return;
            _tabObjects.Add(go); _tabOf.Add(tab);
            if (tab != _tab) go.SetActive(false);      // never switches a control on: VaM shows the current page's controls itself
        }
        UIDynamicToggle TabAdd(int tab, UIDynamicToggle c) { if (c != null) TabTake(tab, c.gameObject); return c; }
        UIDynamicSlider TabAdd(int tab, UIDynamicSlider c) { if (c != null) TabTake(tab, c.gameObject); return c; }
        UIDynamicButton TabAdd(int tab, UIDynamicButton c) { if (c != null) TabTake(tab, c.gameObject); return c; }
        UIDynamicTextField TabAdd(int tab, UIDynamicTextField c) { if (c != null) TabTake(tab, c.gameObject); return c; }
        UIDynamicPopup TabAdd(int tab, UIDynamicPopup c) { if (c != null) TabTake(tab, c.gameObject); return c; }
        UIDynamic TabAdd(int tab, UIDynamic c) { if (c != null) TabTake(tab, c.gameObject); return c; }

        // Shows the controls of the current page and hides all the others; colours the five tab buttons. A fault here must never stop
        // Update or VaM's own panel build: it is logged once and nothing more.
        void TabApply()
        {
            try
            {
                for (int i = 0; i < _tabObjects.Count; i++)
                {
                    GameObject go = _tabObjects[i];
                    if (go != null) go.SetActive(_tabOf[i] == _tab);
                }
                for (int i = 0; i < _tabButtons.Length; i++)
                {
                    if (_tabButtons[i] != null) _tabButtons[i].buttonColor = (i == _tab) ? TAB_ON : _tabOffColor;
                }
            }
            catch (Exception e)
            {
                if (!_tabErrLogged) { _tabErrLogged = true; SuperController.LogError("VaMRT_Face tabs: " + e.Message); }
            }
        }

        void ShowTab(int tab)
        {
            if (tab < 0) tab = 0;
            if (tab > FaceTabs.Count - 1) tab = FaceTabs.Count - 1;
            _tab = tab;
            TabApply();
        }

        // Inference, not established (the planner's knowledge of VaM plugin practice): controls made before the plugin panel exists are
        // switched on by VaM when it builds the panel, which would undo the hiding done in Init. So the pages are applied again here.
        // The owner's check 2 of plan 01-14 proves or disproves it; no polling guard is added on a guess.
        public override void InitUI()
        {
            base.InitUI();
            if (UITransform == null) return;
            TabApply();
        }

        public override void Init()
        {
            try
            {
                if (containingAtom == null || containingAtom.type != "Person") { SuperController.LogError("VaMRT_Face: put this on a Person atom"); return; }
                // 0.12: the tab row, always visible: Face | Mood Lab, Relationship Lab | Contact, Setup and tests (the right-hand spacer fills the sixth cell)
                for (int t = 0; t < FaceTabs.Count; t++)
                {
                    int tab = t;
                    UIDynamicButton tb = CreateButton(FaceTabs.Names[t], (t % 2) == 1);   // always visible
                    _tabButtons[t] = tb;
                    if (tb != null) tb.button.onClick.AddListener(() => { ShowTab(tab); });
                }
                CreateSpacer(true).height = 50f;   // always visible
                CreateSpacer().height = 15f; CreateSpacer(true).height = 15f;   // always visible
                if (_tabButtons[0] != null) _tabOffColor = _tabButtons[0].buttonColor;
                TabApply();
                _on = new JSONStorableBool("On", true); RegisterBool(_on); TabAdd(FaceTabs.Face, CreateToggle(_on));
                _driveEyes = new JSONStorableBool("Drive eyes (look at the player, glances)", true); RegisterBool(_driveEyes); TabAdd(FaceTabs.Face, CreateToggle(_driveEyes));
                _driveHead = new JSONStorableBool("Drive head (needs BVH Player: Skip Neck and Head ON)", true); RegisterBool(_driveHead); TabAdd(FaceTabs.Face, CreateToggle(_driveHead));
                _life = new JSONStorableBool("Small movements (brows, smile, saccades)", true); RegisterBool(_life); TabAdd(FaceTabs.Face, CreateToggle(_life));
                _expressionAmount = new JSONStorableFloat("Expression amount", 1.2f, 0f, 2f, true, true); RegisterFloat(_expressionAmount); TabAdd(FaceTabs.Face, CreateSlider(_expressionAmount));
                // 0.9.4: how much arousal shows on her face at rest (the Sexy/Desire/heavy-lid set), on top of Expression amount. 1 = as before.
                _arousalAmount = new JSONStorableFloat("Arousal on the face", 0.55f, 0f, 1.5f, true, true); RegisterFloat(_arousalAmount); TabAdd(FaceTabs.Face, CreateSlider(_arousalAmount));
                // 0.9.5: the small movements (brow flicks, half-smiles, squints, head tilts): how big, and how often (seconds between them at mid energy)
                _microAmount = new JSONStorableFloat("Head tilts & glances: amount", 1f, 0f, 2f, true, true); RegisterFloat(_microAmount); TabAdd(FaceTabs.Face, CreateSlider(_microAmount));
                _microEvery = new JSONStorableFloat("Head tilts & glances: every (s)", 3f, 0.5f, 15f, true, true); RegisterFloat(_microEvery); TabAdd(FaceTabs.Face, CreateSlider(_microEvery));
                // 0.9.7: facial twitches on their own clock - brows, squints, nose, lips, a flicker of a smile, a half-blink
                _twitchAmount = new JSONStorableFloat("Face twitches: amount", 1f, 0f, 3f, true, true); RegisterFloat(_twitchAmount); TabAdd(FaceTabs.Face, CreateSlider(_twitchAmount));
                _twitchEvery = new JSONStorableFloat("Face twitches: every (s)", 2.5f, 0.3f, 15f, true, true); RegisterFloat(_twitchEvery); TabAdd(FaceTabs.Face, CreateSlider(_twitchEvery));
                _headWeight = new JSONStorableFloat("Head turn amount", 0.7f, 0f, 1f, true, true); RegisterFloat(_headWeight); TabAdd(FaceTabs.Face, CreateSlider(_headWeight));
                _headSpeed = new JSONStorableFloat("Head turn speed", 3.0f, 0.5f, 10f, true, true); RegisterFloat(_headSpeed); TabAdd(FaceTabs.Face, CreateSlider(_headSpeed));
                _lookAtPlayer = new JSONStorableFloat("Looks at the player (share of the time)", 0.75f, 0f, 1f, true, true); RegisterFloat(_lookAtPlayer); TabAdd(FaceTabs.Face, CreateSlider(_lookAtPlayer));
                _glanceRate = new JSONStorableFloat("Glances away every (s)", 7f, 2f, 30f, true, true); RegisterFloat(_glanceRate); TabAdd(FaceTabs.Face, CreateSlider(_glanceRate));

                _mood = new JSONStorableString("Mood", "", OnMood); RegisterString(_mood);
                _cue = new JSONStorableString("Face Cue", "", OnCue); RegisterString(_cue);
                // 0.11: the script's relationship messages (JSON). Never saved with a scene and never restored from one: a scene must not replay an old message (T-01-19).
                _rel = new JSONStorableString("Relationship", "", OnRelationship); _rel.isStorable = false; _rel.isRestorable = false; RegisterString(_rel);
                _speaking = new JSONStorableBool("Speaking", false); RegisterBool(_speaking);
                _userSpeaking = new JSONStorableBool("User Speaking", false, OnUserSpeaking); RegisterBool(_userSpeaking);
                _status = new JSONStorableString("Status", ""); CreateTextField(_status, true).height = 260f;   // always visible
                _debug = new JSONStorableString("Now", ""); TabAdd(FaceTabs.Face, CreateTextField(_debug, true)).height = 200f;

                // test buttons (a text box in a plugin panel cannot be typed into)
                TabAdd(FaceTabs.Setup, CreateButton("Test cue: smiles warmly")).button.onClick.AddListener(() => { OnCue("smiles warmly"); });
                TabAdd(FaceTabs.Setup, CreateButton("Test cue: bites her lip, looks away", true)).button.onClick.AddListener(() => { OnCue("bites her lip | looks away"); });
                TabAdd(FaceTabs.Setup, CreateButton("Test cue: frowns")).button.onClick.AddListener(() => { OnCue("frowns"); });
                TabAdd(FaceTabs.Setup, CreateButton("Test cue: winks", true)).button.onClick.AddListener(() => { OnCue("winks"); });
                TabAdd(FaceTabs.Setup, CreateButton("Test mood: warm")).button.onClick.AddListener(() => { OnMood("w=0.8 i=0 e=0.6 c=0.9 h=0 a=0.2 st=engage"); });
                TabAdd(FaceTabs.Setup, CreateButton("Test mood: cross", true)).button.onClick.AddListener(() => { OnMood("w=-0.3 i=0.8 e=0.5 c=0.5 h=0.1 a=0 st=guarded"); });
                TabAdd(FaceTabs.Setup, CreateButton("Test mood: aroused")).button.onClick.AddListener(() => { OnMood("w=0.6 i=0 e=0.6 c=0.9 h=0 a=0.8 st=playful"); });
                TabAdd(FaceTabs.Setup, CreateButton("Test mood: reset", true)).button.onClick.AddListener(() => { OnMood("w=0.25 i=0 e=0.5 c=0.8 h=0 a=0.1 st=engage"); });
                TabAdd(FaceTabs.Setup, CreateButton("Write morph names to Saves/PluginData/vamrt_face_morphs.txt")).button.onClick.AddListener(() => { DumpMorphNames(); });
                // 0.9.7: which morph plays which face is editable: a text file "key = Morph A | Morph B | ..." (first one found wins)
                TabAdd(FaceTabs.Setup, CreateButton("Write face map to Saves/PluginData/vamrt_face_map.txt")).button.onClick.AddListener(() => { WriteFaceMap(); });
                TabAdd(FaceTabs.Setup, CreateButton("Reload face map (re-resolve morphs)")).button.onClick.AddListener(() => { ReloadFaces(); });

                // ---- Mood Lab ----
                // 0.12: each section starts its own page now, so the spacer pairs that used to separate the sections are gone
                _labInfo = new JSONStorableString("Mood Lab", ""); TabAdd(FaceTabs.Mood, CreateTextField(_labInfo)).height = 150f;
                _labStance = new JSONStorableStringChooser("Stance", new List<string>(STANCES), stance, "Stance", (string v) => { OnLabChanged(); });
                TabAdd(FaceTabs.Mood, CreateScrollablePopup(_labStance, true)).labelWidth = 200f;   // top of the right column: the list opens downward over the buttons
                _labHold = new JSONStorableBool("Mood Lab: hold (ignore Voxta mood pushes)", false, OnLabHold); TabAdd(FaceTabs.Mood, CreateToggle(_labHold, true));
                TabAdd(FaceTabs.Mood, CreateButton("Release: back to Voxta's mood", true)).button.onClick.AddListener(() => { _labHold.val = false; });
                TabAdd(FaceTabs.Mood, CreateButton("Send this mood to Voxta (mood script)", true)).button.onClick.AddListener(() => { SendMoodToVoxta(); });
                // 0.9.5: how fast the SCRIPT's mood drifts back to baseline, and a lock that stops it (both go to Voxta as flags ml_dkNN / ml_lock)
                _labDecay = new JSONStorableFloat("Mood decay speed (script, 1 = normal)", 1f, 0f, 2f, true, true); RegisterFloat(_labDecay); TabAdd(FaceTabs.Mood, CreateSlider(_labDecay, true));
                _labDecay.setCallbackFunction = (float v) => { _decayResendT = -100f; };
                _labLock = new JSONStorableBool("Mood lock (script: no decay at all)", false); RegisterBool(_labLock); TabAdd(FaceTabs.Mood, CreateToggle(_labLock, true));
                _labLock.setCallbackFunction = (bool b) => { _decayResendT = -100f; };
                _labW = LabSlider("Warmth (-1..1)", w, -1f, 1f);
                _labI = LabSlider("Irritation", irr, 0f, 1f);
                _labE = LabSlider("Energy", en, 0f, 1f);
                _labC = LabSlider("Comfort", com, 0f, 1f);
                _labH = LabSlider("Hurt", hurt, 0f, 1f);
                _labA = LabSlider("Arousal", ar, 0f, 1f);
                for (int i = 0; i < PRESET_NAMES.Length; i++) { int k = i; TabAdd(FaceTabs.Mood, CreateButton("Preset: " + PRESET_NAMES[k], true)).button.onClick.AddListener(() => { ApplyPreset(k); }); }
                UpdateLabInfo();

                // ---- 0.11: Relationship Lab (nine saved values: sliders save on release, hold, a test toggle) ----
                // Nothing here is registered: the file is the only store, so a scene save can never carry her relationship (T-01-19).
                _relInfo = new JSONStorableString("Relationship Lab", ""); TabAdd(FaceTabs.Rel, CreateTextField(_relInfo)).height = 210f;   // 0.13: 170 -> 210, two more lines (Saved events, Undo available)
                _relHold = new JSONStorableBool("Relationship Lab: hold (freeze the nine saved values)", false, OnRelHold);
                _relHold.isStorable = false; _relHold.isRestorable = false; TabAdd(FaceTabs.Rel, CreateToggle(_relHold, true));
                _relAnswer = new JSONStorableBool("Relationship Lab: answer the script (off = act as if this plugin were missing, for testing)", true, OnRelAnswer);
                _relAnswer.isStorable = false; _relAnswer.isRestorable = false; TabAdd(FaceTabs.Rel, CreateToggle(_relAnswer, true));
                // 0.13 (24 Nov, plan 01-09, D-14 D-15 D-17): the safety net, in the right column under the two toggles. The buttons only call the store
                // (RestoreSession / Reset / UndoReset); ease is this chat's, never saved with the scene and never registered (D-00a).
                TabAdd(FaceTabs.Rel, CreateButton("Restore session start", true)).button.onClick.AddListener(() => { OnRelRestore(); });
                _relResetBtn = TabAdd(FaceTabs.Rel, CreateButton(RelResetText(false), true));
                if (_relResetBtn != null) _relResetBtn.button.onClick.AddListener(() => { OnRelReset(); });
                TabAdd(FaceTabs.Rel, CreateButton("Undo the last reset", true)).button.onClick.AddListener(() => { OnRelUndo(); });
                _relEaseSl = new JSONStorableFloat("Ease (this chat only)", 0.5f, (float x) => { OnRelEase(); }, 0f, 1f, true, true);
                _relEaseSl.isStorable = false; _relEaseSl.isRestorable = false; TabAdd(FaceTabs.Rel, CreateSlider(_relEaseSl, true));
                // 0.14 (24 Nov, plan 01-10, D-17): the "Why did she do that?" box, right column under the ease slider, on this tab only
                _relWhy = new JSONStorableString("Why did she do that?", "");
                _relWhy.isStorable = false; _relWhy.isRestorable = false; TabAdd(FaceTabs.Rel, CreateTextField(_relWhy, true)).height = 420f;
                for (int i = 0; i < MindVals.Count; i++) _relSl[i] = RelLabSlider(REL_LABELS[i], i);
                UpdateRelInfo();

                // ---- 0.10: Contact and gloss (E-Motion's Auto Kissing / Auto Blowjob / Auto Sex / Arousal Effects Gloss) ----
                _contactInfo = new JSONStorableString("Contact", ""); TabAdd(FaceTabs.Contact, CreateTextField(_contactInfo)).height = 230f;
                _glossOn = new JSONStorableBool("Arousal effects gloss (skin shine rises with heat)", false); RegisterBool(_glossOn); TabAdd(FaceTabs.Contact, CreateToggle(_glossOn));
                _glossMult = new JSONStorableFloat("Arousal gloss mult", 1f, 0f, 10f, true, true); RegisterFloat(_glossMult); TabAdd(FaceTabs.Contact, CreateSlider(_glossMult));
                _kissOn = new JSONStorableBool("Auto kissing (lean in to her lips)", true); RegisterBool(_kissOn); TabAdd(FaceTabs.Contact, CreateToggle(_kissOn));
                _kissMult = new JSONStorableFloat("Kissing effect mult", 1f, 0f, 1.5f, true, true); RegisterFloat(_kissMult); TabAdd(FaceTabs.Contact, CreateSlider(_kissMult));
                _kissDist = new JSONStorableFloat("Kissing distance (m, camera to her lips)", 0.14f, 0.05f, 0.35f, true, true); RegisterFloat(_kissDist); TabAdd(FaceTabs.Contact, CreateSlider(_kissDist));
                _bjOn = new JSONStorableBool("Auto blowjob (partner's penis at her mouth)", true); RegisterBool(_bjOn); TabAdd(FaceTabs.Contact, CreateToggle(_bjOn));
                _bjMult = new JSONStorableFloat("Blowjob effect mult", 0.7f, 0f, 1.5f, true, true); RegisterFloat(_bjMult); TabAdd(FaceTabs.Contact, CreateSlider(_bjMult));
                _sexOn = new JSONStorableBool("Auto sex (penetration shows on her face)", true); RegisterBool(_sexOn); TabAdd(FaceTabs.Contact, CreateToggle(_sexOn));
                _sexMult = new JSONStorableFloat("Sex effect mult", 0.75f, 0f, 1.5f, true, true); RegisterFloat(_sexMult); TabAdd(FaceTabs.Contact, CreateSlider(_sexMult));
                _partner = new JSONStorableStringChooser("Partner (penis) atom", new List<string>(new[] { "auto" }), "auto", "Partner (penis) atom", (string v) => { _partnerScanT = -100f; _tip = null; _partnerAtom = null; });
                RegisterStringChooser(_partner);
                UIDynamicPopup pp = TabAdd(FaceTabs.Contact, CreateFilterablePopup(_partner, true)); pp.labelWidth = 220f;
                try { pp.popup.onOpenPopupHandlers += () => { RefreshPartnerChoices(); }; } catch (Exception) { }
                RefreshPartnerChoices();
                TabAdd(FaceTabs.Contact, CreateButton("Find landmarks and partner again", true)).button.onClick.AddListener(() => { _landmarkT = -100f; _partnerScanT = -100f; _tip = null; _partnerAtom = null; _glossCaptured = false; });

                DAZCharacterSelector dcs = containingAtom.GetStorableByID("geometry") as DAZCharacterSelector;
                if (dcs != null) _mc = dcs.morphsControlUI;
                if (_mc == null) { SuperController.LogError("VaMRT_Face: no morph control on this atom"); }
                else ResolveAll();

                // ---- 0.10: morph pickers (after ResolveAll, so each shows what it resolved to) ----
                TabAdd(FaceTabs.Setup, CreateSpacer()).height = 20f; TabAdd(FaceTabs.Setup, CreateSpacer(true)).height = 20f;
                JSONStorableString pickInfo = new JSONStorableString("Morph mapping", "Which morph plays each face. Pick any morph this character has (type in the box to filter; morphs from the Hub appear once they are installed and the character has them in its morph list). A pick shows for 2 s so you can see it. '" + PICK_DEFAULT + "' goes back to the built-in list / face map. Picks are saved with the scene and written to " + MAP_PATH + ".");
                TabAdd(FaceTabs.Setup, CreateTextField(pickInfo)).height = 190f;
                if (_mc != null) BuildPickers();

                _eyeTarget = containingAtom.GetStorableByID("eyeTargetControl") as FreeControllerV3;
                _head = containingAtom.GetStorableByID("headControl") as FreeControllerV3;
                _chest = containingAtom.GetStorableByID("chestControl") as FreeControllerV3;
                JSONStorable eyes = containingAtom.GetStorableByID("Eyes");
                if (eyes != null) { _lookMode = eyes.GetStringChooserJSONParam("lookMode"); if (_lookMode != null) _savedLookMode = _lookMode.val; }
                if (_head != null) { _headRot = _head.transform.rotation; _headInit = true; }
                _gazeAim = CameraPos();
                RelInit();
                UpdateStatus();
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face Init: " + e); }
        }

        readonly List<string> _resolved = new List<string>();    // "smile <- Smile Full Face", for the status box
        readonly Dictionary<string, float> _written = new Dictionary<string, float>();   // what this plugin wrote last frame
        readonly Dictionary<string, int> _fought = new Dictionary<string, int>();        // frames another writer changed it since
        float _fightReportT = 0f;
        string _fightLine = "";
        List<string> _allNames = null;

        List<string> AllNames()
        {
            if (_allNames != null) return _allNames;
            _allNames = new List<string>();
            try { var l = _mc.GetMorphDisplayNames(); if (l != null) for (int i = 0; i < l.Count; i++) _allNames.Add(l[i]); } catch (Exception) { }
            return _allNames;
        }

        void Resolve(string key, string[] names)
        {
            for (int i = 0; i < names.Length; i++)
            {
                DAZMorph m = _mc.GetMorphByDisplayName(names[i]);
                if (m != null) { Found(key, m, names[i]); return; }
            }
            // 0.2: no exact name - look for the closest display name this character has (case-insensitive, by the words of the first alternate)
            List<string> all = AllNames();
            string want = names[0].ToLower();
            string best = null; int bestScore = 0;
            for (int i = 0; i < all.Count; i++)
            {
                string n = all[i].ToLower();
                int score = 0;
                if (n.Length < 4) continue;                                           // "L", "ER", "T" are visemes, never a face
                if (n == want) score = 100;
                else if (n.Contains(want) || want.Contains(n)) score = 60 + (n.Length < want.Length ? 5 : 0);
                else
                {
                    string[] words = want.Split(' ');
                    int hit = 0; for (int w = 0; w < words.Length; w++) if (words[w].Length > 2 && n.Contains(words[w])) hit++;
                    if (hit == words.Length) score = 40; else if (hit > 0 && hit >= words.Length - 1 && words.Length > 1) score = 20;
                }
                if (n.Contains("left") || n.Contains("right")) score -= 15;          // one-sided variants only if nothing else
                if (score > bestScore) { bestScore = score; best = all[i]; }
            }
            if (best != null && bestScore >= 40)
            {
                DAZMorph m = _mc.GetMorphByDisplayName(best);
                if (m != null) { Found(key, m, best + " (closest match)"); return; }
            }
            _missing.Add(key + " (" + string.Join(" / ", names) + ")");
        }

        // ---- 0.9.7: the face map file. Lines "key = name1 | name2 | name3"; '#' starts a comment; keys not listed keep the built-in list.
        Dictionary<string, string[]> ReadFaceMap()
        {
            var map = new Dictionary<string, string[]>();
            try
            {
                if (!MVR.FileManagementSecure.FileManagerSecure.FileExists(MAP_PATH)) return map;
                string txt = MVR.FileManagementSecure.FileManagerSecure.ReadAllText(MAP_PATH);
                foreach (string raw in txt.Split('\n'))
                {
                    string line = raw.Trim();
                    if (line.Length == 0 || line.StartsWith("#")) continue;
                    int eq = line.IndexOf('=');
                    if (eq <= 0) continue;
                    string key = line.Substring(0, eq).Trim();
                    string[] names = line.Substring(eq + 1).Split('|');
                    var clean = new List<string>();
                    for (int i = 0; i < names.Length; i++) { string n = names[i].Trim(); if (n.Length > 0) clean.Add(n); }
                    if (clean.Count > 0) map[key] = clean.ToArray();
                }
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face: could not read " + MAP_PATH + ": " + e.Message); }
            return map;
        }
        void ResolveAll()
        {
            Dictionary<string, string[]> map = ReadFaceMap();
            int overrides = 0;
            for (int i = 0; i < ORDER.Length; i++)
            {
                string[] names;
                if (map.TryGetValue(ORDER[i], out names)) overrides++; else names = ALT[ORDER[i]];
                Resolve(ORDER[i], names);
            }
            if (overrides > 0) SuperController.LogMessage("VaMRT_Face: " + overrides + " face(s) taken from " + MAP_PATH);
        }
        void ReloadFaces()
        {
            try
            {
                foreach (string k in _keys) { DAZMorph m; if (_m.TryGetValue(k, out m) && m != null) m.morphValue = 0f; }
                _m.Clear(); _cur.Clear(); _target.Clear(); _keys.Clear(); _missing.Clear(); _resolved.Clear(); _written.Clear(); _fought.Clear();
                if (_mc != null) ResolveAll();
                SuperController.LogMessage("VaMRT_Face: faces reloaded, " + _keys.Count + " / " + ORDER.Length + " found");
                UpdatePickNotes();   // 0.12.1 (24 Nov): the "now:" lines follow the new resolve
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face: reload failed: " + e.Message); }
        }
        void WriteFaceMap()
        {
            try
            {
                Dictionary<string, string[]> map = ReadFaceMap();
                var sb = new System.Text.StringBuilder();
                sb.Append("# VaMRT_Face face map. One line per face: key = morph display name | second choice | third ...\n");
                sb.Append("# The first name this character actually has is used. Edit, save, then press 'Reload face map' in the plugin.\n");
                sb.Append("# Morph names: see Saves/PluginData/vamrt_face_morphs.txt (the 'Write morph names' button). Lines starting with # are ignored.\n");
                sb.Append("# What each key does: smile/smile2/smile_simple/cute/smile_open = warmth & energy; flirt/desire/pleasure_mm/eyes_closed/lips_part = arousal;\n");
                sb.Append("#   displeased/anger/squint = irritation; sad = hurt; nervous = low comfort; suspicious = guarded/withdrawn; the rest are face cues from her lines.\n\n");
                for (int i = 0; i < ORDER.Length; i++)
                {
                    string[] names; if (!map.TryGetValue(ORDER[i], out names)) names = ALT[ORDER[i]];
                    sb.Append(ORDER[i]).Append(" = ").Append(string.Join(" | ", names)).Append("\n");
                }
                MVR.FileManagementSecure.FileManagerSecure.WriteAllText(MAP_PATH, sb.ToString());
                SuperController.LogMessage("VaMRT_Face: wrote " + MAP_PATH);
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face: could not write the face map: " + e.Message); }
        }

        void Found(string key, DAZMorph m, string shown)
        {
            _m[key] = m; _cur[key] = 0f; _target[key] = 0f; if (_keys.IndexOf(key) < 0) _keys.Add(key); _resolved.Add(key + " <- " + shown);
        }
        string ResolvedName(string key)
        {
            for (int i = _resolved.Count - 1; i >= 0; i--) if (_resolved[i].StartsWith(key + " <- ")) return _resolved[i].Substring(key.Length + 4).Replace(" (closest match)", "");
            return "(not on this character)";
        }
        // 0.12.1 (24 Nov): what a key uses right now. ResolvedName alone is not enough: after a pick back to default whose list finds
        // nothing on this character, _resolved still holds the old "X (picked)" entry although _m no longer has the key (OnPick removed it).
        string PickNow(string key)
        {
            DAZMorph m;
            if (!_m.TryGetValue(key, out m) || m == null) return "(not on this character)";
            return ResolvedName(key);
        }
        string PickNote(int i)
        {
            return PICK[i] + ": " + PICK_WHAT[i] + "\n" + "now: " + PickNow(PICK[i]);
        }
        void UpdatePickNotes()
        {
            for (int i = 0; i < PICK.Length; i++)
            {
                JSONStorableString note;
                if (_pickNote.TryGetValue(PICK[i], out note) && note != null) note.val = PickNote(i);
            }
        }

        // ---- 0.10: morph pickers. One filterable list per face key; a pick binds that key to the morph at once, shows it for 2 s,
        // is saved with the scene (registered chooser) and written to the face map file (so it holds across scenes).
        // 0.12.1 (24 Nov): the description sits on its own line above each picker and is refreshed after a pick and after Reload face map;
        // the label is the key only.
        void BuildPickers()
        {
            List<string> all = AllNames();
            List<string> choices = new List<string>(all.Count + 1);
            choices.Add(PICK_DEFAULT);
            for (int i = 0; i < all.Count; i++) choices.Add(all[i]);
            Dictionary<string, string[]> map = ReadFaceMap();
            bool listHeightLogged = false;
            for (int i = 0; i < PICK.Length; i++)
            {
                string key = PICK[i];
                string[] names;
                string cur = PICK_DEFAULT;
                // a one-name line in the face map that names a morph the character has is shown as the pick
                if (map.TryGetValue(key, out names) && names.Length == 1 && _mc.GetMorphByDisplayName(names[0]) != null) cur = names[0];
                JSONStorableStringChooser c = new JSONStorableStringChooser("Morph for " + key, choices, cur, key, (string v) => { OnPick(key, v); });
                RegisterStringChooser(c);
                JSONStorableString note = new JSONStorableString("Morph note " + key, PickNote(i));   // never registered
                TabAdd(FaceTabs.Setup, CreateTextField(note, true)).height = PICK_NOTE_H;
                _pickNote[key] = note;
                UIDynamicPopup p = TabAdd(FaceTabs.Setup, CreateFilterablePopup(c, true));
                p.labelWidth = PICK_LABEL_W;
                try { p.popupPanelHeight = Mathf.Max(p.popupPanelHeight, PICK_LIST_H); }
                catch (Exception e)
                {
                    // a throw here must not end Init before RelInit and UpdateStatus (the Relationship channel would never start)
                    if (!listHeightLogged) { listHeightLogged = true; SuperController.LogError("VaMRT_Face pickers: list height: " + e.Message); }
                }
                _pick[key] = c;
            }
        }
        void OnPick(string key, string v)
        {
            if (_picking || _mc == null) return;
            try
            {
                DAZMorph old; if (_m.TryGetValue(key, out old) && old != null) old.morphValue = 0f;
                if (string.IsNullOrEmpty(v) || v == PICK_DEFAULT)
                {
                    SaveMapOverride(key, null);
                    Dictionary<string, string[]> map = ReadFaceMap();
                    string[] names; if (!map.TryGetValue(key, out names)) names = ALT[key];
                    _m.Remove(key); _keys.Remove(key); _missing.RemoveAll(x => x.StartsWith(key + " ("));
                    Resolve(key, names);
                    SuperController.LogMessage("VaMRT_Face: " + key + " back to default -> " + ResolvedName(key));
                }
                else
                {
                    DAZMorph m = _mc.GetMorphByDisplayName(v);
                    if (m == null) { SuperController.LogError("VaMRT_Face: no morph called '" + v + "' on this character"); return; }
                    _missing.RemoveAll(x => x.StartsWith(key + " ("));
                    Found(key, m, v + " (picked)");
                    SaveMapOverride(key, new[] { v });
                    SuperController.LogMessage("VaMRT_Face: " + key + " -> " + v);
                }
                // show it: a 2 s cue of that one face
                Cue q = new Cue(); q.Set(key, key.StartsWith("smile") || key == "cute" ? 0.8f : 0.9f); q.hold = 2f; q.t0 = Time.time; q.name = "pick " + key; _cues.Add(q);
                UpdatePickNotes();   // 0.12.1 (24 Nov): the "now:" lines follow the pick (and a pick back to default)
                UpdateStatus();
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face pick: " + e.Message); }
        }
        // writes the face map with one key changed (names == null removes the line, i.e. back to the built-in list)
        void SaveMapOverride(string key, string[] names)
        {
            try
            {
                Dictionary<string, string[]> map = ReadFaceMap();
                if (names == null) map.Remove(key); else map[key] = names;
                var sb = new System.Text.StringBuilder();
                sb.Append("# VaMRT_Face face map. One line per face: key = morph display name | second choice | third ...\n");
                sb.Append("# The first name this character actually has is used. Edit, save, then press 'Reload face map' in the plugin - or use the pickers in the plugin panel.\n");
                sb.Append("# Keys not listed here use the built-in list. Lines starting with # are ignored.\n\n");
                for (int i = 0; i < ORDER.Length; i++)
                {
                    string[] n; if (map.TryGetValue(ORDER[i], out n)) sb.Append(ORDER[i]).Append(" = ").Append(string.Join(" | ", n)).Append("\n");
                }
                MVR.FileManagementSecure.FileManagerSecure.WriteAllText(MAP_PATH, sb.ToString());
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face: could not write the face map: " + e.Message); }
        }

        // ---- 0.10: contact. Landmarks on her (VaM's trigger rigidbodies, the same ones VoxtaTouchElite uses) and the partner's penis tip.
        void FindLandmarks()
        {
            _landmarkT = Time.time;
            try
            {
                Rigidbody[] rbs = containingAtom.GetComponentsInChildren<Rigidbody>(true);
                for (int i = 0; i < rbs.Length; i++)
                {
                    string n = rbs[i].name;
                    if (n == "LipTrigger") _lip = rbs[i].transform;
                    else if (n == "MouthTrigger") _mouth = rbs[i].transform;
                    else if (n == "ThroatTrigger") _throat = rbs[i].transform;
                    else if (n == "VaginaTrigger") _vagina = rbs[i].transform;
                    else if (n == "DeepVaginaTrigger") _deepVagina = rbs[i].transform;
                    else if (n == "LabiaTrigger" && _vagina == null) _vagina = rbs[i].transform;
                }
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face landmarks: " + e.Message); }
        }
        void RefreshPartnerChoices()
        {
            try
            {
                List<string> c = new List<string>(); c.Add("auto");
                foreach (Atom a in SuperController.singleton.GetAtoms()) { if (a != null && a != containingAtom && a.type != "Empty" && a.type != "InvisibleLight") c.Add(a.uid); }
                _partner.choices = c;
            }
            catch (Exception) { }
        }
        void ScanPartner(Vector3 near)
        {
            _partnerScanT = Time.time;
            _tip = null; _partnerAtom = null; _partnerLine = "none";
            try
            {
                if (_partner != null && _partner.val != "auto")
                {
                    Atom a = SuperController.singleton.GetAtomByUid(_partner.val);
                    if (a == null) { _partnerLine = _partner.val + " (not in the scene)"; return; }
                    FreeControllerV3 t = a.GetStorableByID("penisTipControl") as FreeControllerV3;
                    _partnerAtom = a;
                    if (t != null) { _tip = t.transform; _partnerLine = a.uid + " (penis tip)"; }
                    else if (a.mainController != null) { _tip = a.mainController.transform; _partnerLine = a.uid + " (its control, no penis tip on it)"; }
                    return;
                }
                float best = 1e9f;
                foreach (Atom a in SuperController.singleton.GetAtoms())
                {
                    if (a == null || a == containingAtom || a.type != "Person" || !a.on) continue;
                    FreeControllerV3 t = a.GetStorableByID("penisTipControl") as FreeControllerV3;
                    if (t == null) continue;
                    float d = Vector3.Distance(t.transform.position, near);
                    if (d < best) { best = d; _tip = t.transform; _partnerAtom = a; _partnerLine = a.uid + " (auto, penis tip)"; }
                }
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face partner: " + e.Message); }
        }

        // the three contacts. Each has a smoothed 0..1 level; the face follows it, the resting smiles give way, and heat builds for the gloss.
        void Contact(float dt, float now, Vector3 headPos, ref string gazeCue, ref float tiltCue)
        {
            if (now - _landmarkT > 10f && (_lip == null || _vagina == null)) FindLandmarks();
            if (now - _partnerScanT > 3f) ScanPartner(headPos);
            Transform head = _head != null ? _head.transform : null;
            Vector3 lips = _lip != null ? _lip.position : (head != null ? headPos + head.forward * 0.09f - head.up * 0.045f : headPos);
            float pitchWant = 0f;
            // kissing: the player's head (the camera) at her lips, from the front
            float kissWant = 0f;
            if (_kissOn.val)
            {
                Vector3 player = CameraPos();
                float kd = Vector3.Distance(player, lips);
                bool front = head == null || Vector3.Dot(head.forward, (player - lips).normalized) > 0.15f;
                float d0 = _kissDist.val;
                if (front) { if (kd < d0) kissWant = 1f; else if (kd < d0 * 2.2f) kissWant = 0.45f * Mathf.Clamp01((d0 * 2.2f - kd) / (d0 * 1.2f)); }
            }
            _kiss += (kissWant - _kiss) * (1f - Mathf.Exp(-dt * (kissWant > _kiss ? 5f : 2.5f)));
            if (_kiss > 0.02f)
            {
                float m = _kissMult.val;
                float k = _kiss >= 0.5f ? (_kiss - 0.5f) / 0.5f : 0f;        // the kiss itself (the lead-in is below 0.5)
                Blend("kiss", 0.85f * k * m);
                Blend("eyes_closed", Mathf.Clamp01(0.3f * _kiss + 0.7f * k));
                if (k < 1f) Blend("lips_part", 0.3f * _kiss * (1f - k) * m);
                Damp(POS, 1f - 0.8f * _kiss); Damp(new[] { "flirt", "desire" }, 1f - 0.6f * k);
                gazeCue = "player"; tiltCue += 7f * k; pitchWant -= 4f * k;
            }
            // blowjob: the partner's penis tip at her mouth
            float bjWant = 0f, openWant = 0f;
            if (_bjOn.val && _tip != null)
            {
                Vector3 mouth = _mouth != null ? _mouth.position : lips;
                float td = Vector3.Distance(_tip.position, mouth);
                bool front = head == null || Vector3.Dot(head.forward, (_tip.position - mouth).normalized) > -0.3f || td < 0.03f;
                if (front) { if (td < 0.045f) bjWant = 1f; else if (td < 0.16f) openWant = Mathf.Clamp01((0.16f - td) / 0.1f); }
            }
            _bj += (bjWant - _bj) * (1f - Mathf.Exp(-dt * (bjWant > _bj ? 6f : 3f)));
            _bjOpen += (openWant - _bjOpen) * (1f - Mathf.Exp(-dt * 4f));
            if (_bjOpen > 0.02f) { Blend("mouth_open", 0.55f * _bjOpen * _bjMult.val); Blend("eyes_closed", 0.2f * _bjOpen); gazeCue = "down"; }
            if (_bj > 0.02f)
            {
                float m = _bjMult.val;
                bool hasLips = _m.ContainsKey("bj_lips");
                Blend("bj_lips", 0.8f * _bj * m); Blend("cheek_sink", 0.5f * _bj * m);
                Blend("mouth_open", (hasLips ? 0.12f : 0.5f) * _bj * m);
                Blend("eyes_closed", 0.55f * _bj);
                if (_throat != null && Vector3.Distance(_tip.position, _throat.position) < 0.05f) Blend("deep_throat", 0.8f * _bj * m);
                Damp(POS, 1f - 0.9f * _bj); Damp(NEG, 1f - 0.9f * _bj);
                gazeCue = ((int)(now / 2.5f)) % 3 == 0 ? "down" : "player";   // looks up at him most of the time, in stretches, not per frame
            }
            // sex: the partner's penis tip at or past her vaginal opening; the rhythm comes from how fast the tip moves
            float sexWant = 0f, depth = 0f;
            if (_sexOn.val && _tip != null && _vagina != null)
            {
                float vd = Vector3.Distance(_tip.position, _vagina.position);
                float dd = _deepVagina != null ? Vector3.Distance(_tip.position, _deepVagina.position) : vd;
                if (vd < 0.05f || dd < 0.06f) sexWant = 1f; else if (vd < 0.09f) sexWant = (0.09f - vd) / 0.04f;
                depth = _deepVagina != null ? Mathf.Clamp01(1f - dd / 0.12f) : 0.5f;
                if (_tipPrevOk) { float sp = (_tip.position - _tipPrev).magnitude / Mathf.Max(dt, 0.001f); _thrust += (Mathf.Clamp01(sp / 0.5f) - _thrust) * (1f - Mathf.Exp(-dt * 3f)); }
                _tipPrev = _tip.position; _tipPrevOk = true;
            }
            else _tipPrevOk = false;
            _sex += (sexWant - _sex) * (1f - Mathf.Exp(-dt * (sexWant > _sex ? 4f : 0.8f)));
            if (_sex > 0.02f)
            {
                float m = _sexMult.val;
                _sexPhase += dt * (1.2f + 5f * _thrust);
                float pulse = 0.5f + 0.5f * Mathf.Sin(_sexPhase);
                Blend("pleasure_ah", m * _sex * (0.3f + 0.5f * (0.4f + 0.6f * depth) * pulse));
                Blend("pleasure_mm", m * _sex * 0.3f * (1f - pulse));
                Blend("eyes_closed", _sex * (0.4f + 0.4f * depth));
                Blend("brow_up", m * _sex * 0.3f * pulse);
                Blend("desire", m * _sex * 0.3f);
                Damp(POS, 1f - 0.7f * _sex); Damp(NEG, 1f - 0.9f * _sex);
                pitchWant -= 8f * _sex * depth;
                if (gazeCue == null) gazeCue = pulse > 0.7f ? "up" : "player";
            }
            _pitchExtra += (pitchWant - _pitchExtra) * (1f - Mathf.Exp(-dt * 2f));
            // heat: builds over ~15 s of contact or peak arousal, fades over ~20 s (E-Motion's numbers)
            bool hot = _kiss > 0.5f || _bj > 0.5f || _sex > 0.5f || ar >= 0.8f;
            _heat = Mathf.Clamp01(_heat + (hot ? dt / 15f : -dt / 20f));
        }

        // E-Motion's Arousal Effects Gloss: the skin's Gloss / Specular Intensity / Specular Bumpiness rise with heat, from the values the
        // skin had when this was switched on, and go back to them when it is switched off. All skin material parts, not one named skin.
        void CaptureSkin()
        {
            _skin.Clear(); _baseGloss.Clear(); _baseSpec.Clear(); _baseBump.Clear(); _skinLine = "";
            try
            {
                MaterialOptions[] mo = null;
                DAZCharacterSelector dcs = containingAtom.GetStorableByID("geometry") as DAZCharacterSelector;
                DAZCharacter ch = dcs != null ? dcs.selectedCharacter : null;
                if (ch != null) mo = ch.GetComponentsInChildren<MaterialOptions>(true);
                bool fromAtom = false;
                if (mo == null || mo.Length == 0) { mo = containingAtom.GetComponentsInChildren<MaterialOptions>(true); fromAtom = true; }
                if (mo == null) return;
                for (int i = 0; i < mo.Length; i++)
                {
                    MaterialOptions m = mo[i];
                    if (m == null) continue;
                    JSONStorableFloat g = m.GetFloatJSONParam("Gloss"), s = m.GetFloatJSONParam("Specular Intensity"), b = m.GetFloatJSONParam("Specular Bumpiness");
                    if (g == null || s == null) continue;
                    if (fromAtom && (m.GetComponentInParent<DAZClothingItem>() != null || m.GetComponentInParent<DAZHairGroup>() != null)) continue;
                    _skin.Add(m); _baseGloss.Add(g.val); _baseSpec.Add(s.val); _baseBump.Add(b != null ? b.val : 0f);
                    _skinLine += (_skinLine == "" ? "" : ", ") + m.name;
                }
                _glossCaptured = _skin.Count > 0;
                if (!_glossCaptured) _skinLine = "no skin material with Gloss found";
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face gloss: " + e.Message); }
        }
        void RestoreSkin()
        {
            try
            {
                for (int i = 0; i < _skin.Count; i++)
                {
                    JSONStorableFloat g = _skin[i].GetFloatJSONParam("Gloss"), s = _skin[i].GetFloatJSONParam("Specular Intensity"), b = _skin[i].GetFloatJSONParam("Specular Bumpiness");
                    if (g != null) g.val = _baseGloss[i]; if (s != null) s.val = _baseSpec[i]; if (b != null) b.val = _baseBump[i];
                }
            }
            catch (Exception) { }
            _skin.Clear(); _glossCaptured = false;
        }
        float _glossNow = 0f;
        void Gloss(float now)
        {
            if (_glossOn == null) return;
            if (!_glossOn.val) { if (_glossCaptured) RestoreSkin(); _glossNow = 0f; return; }
            if (!_glossCaptured) { if (now - _glossT < 5f) return; _glossT = now; CaptureSkin(); if (!_glossCaptured) return; }
            if (now - _glossT < 0.1f) return;
            _glossT = now;
            float g0 = Mathf.Max(_heat, 0.6f * Mathf.Clamp01((ar - 0.4f) / 0.6f));   // peak arousal alone shines a little; contact shines fully
            _glossNow = g0 * _glossMult.val;
            for (int i = 0; i < _skin.Count; i++)
            {
                JSONStorableFloat g = _skin[i].GetFloatJSONParam("Gloss"), s = _skin[i].GetFloatJSONParam("Specular Intensity"), b = _skin[i].GetFloatJSONParam("Specular Bumpiness");
                if (g != null) g.val = _baseGloss[i] + 3f * _glossNow;
                if (s != null) s.val = _baseSpec[i] + 0.3f * _glossNow;
                if (b != null) b.val = _baseBump[i] + 0.1f * g0;
            }
        }
        void UpdateContactInfo()
        {
            if (_contactInfo == null) return;
            string s = "kiss " + _kiss.ToString("0.00") + "  blowjob " + _bj.ToString("0.00") + " (lead-in " + _bjOpen.ToString("0.00") + ")  sex " + _sex.ToString("0.00") + " (rhythm " + _thrust.ToString("0.00") + ")  heat " + _heat.ToString("0.00");
            s += "\npartner: " + _partnerLine;
            s += "\nlandmarks: lips " + (_lip != null ? "ok" : "approx") + ", mouth " + (_mouth != null ? "ok" : "-") + ", throat " + (_throat != null ? "ok" : "-") + ", vagina " + (_vagina != null ? "ok" : "MISSING") + ", deep " + (_deepVagina != null ? "ok" : "-");
            s += "\ngloss: " + (_glossOn != null && _glossOn.val ? (_glossCaptured ? "+" + _glossNow.ToString("0.00") + " on " + _skinLine : "looking for the skin...") : "off");
            s += "\nKissing: lean the camera (or your VR head) in to her lips. Blowjob / sex: the partner is a Person atom with a penis (auto picks the nearest), or choose an atom.";
            _contactInfo.val = s;
        }

        // writes every morph display name this character has to Saves/PluginData/vamrt_face_morphs.txt (for tuning the mapping)
        void DumpMorphNames()
        {
            try
            {
                List<string> all = AllNames();
                var sb = new System.Text.StringBuilder();
                sb.Append("VaMRT_Face morph dump: ").Append(all.Count).Append(" morphs\n");
                sb.Append("resolved:\n");
                for (int i = 0; i < _resolved.Count; i++) sb.Append("  ").Append(_resolved[i]).Append("\n");
                sb.Append("missing:\n");
                for (int i = 0; i < _missing.Count; i++) sb.Append("  ").Append(_missing[i]).Append("\n");
                sb.Append("all display names:\n");
                for (int i = 0; i < all.Count; i++) sb.Append(all[i]).Append("\n");
                string path = "Saves/PluginData/vamrt_face_morphs.txt";
                MVR.FileManagementSecure.FileManagerSecure.WriteAllText(path, sb.ToString());
                SuperController.LogMessage("VaMRT_Face: wrote " + path + " (" + all.Count + " morph names)");
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face: could not write the morph list: " + e.Message); }
        }

        void UpdateStatus()
        {
            string s = "VaMRT_Face 0.15.0 | faces found " + _keys.Count + " / " + ORDER.Length;
            if (_missing.Count > 0) s += "\nnot on this character: " + string.Join(", ", _missing.ToArray());
            int closest = 0; for (int i = 0; i < _resolved.Count; i++) if (_resolved[i].EndsWith("(closest match)")) closest++;
            if (closest > 0) s += "\n" + closest + " taken by closest name (see the morph names file)";
            s += "\neye target: " + (_eyeTarget != null ? "ok" : "MISSING") + ", head: " + (_head != null ? "ok" : "MISSING") + ", look mode: " + (_lookMode != null ? "ok" : "MISSING");
            if (_fightLine != "") s += "\nOVERWRITTEN by another plugin (Timeline morph track? Voxta expressions?): " + _fightLine;
            s += "\nmood " + (Time.time - _moodT < 600f ? _mood.val : "(none yet - the mood script sends it)") + "\nlast cue: " + (_lastCueText == "" ? "(none)" : _lastCueText);
            if (_rel != null) s += "\nrelationship: " + (_relNote == "" ? (RelWaitNow() == 1 ? REL_WAIT : "(no message from the script yet)") : _relNote);
            _status.val = s;
        }

        // ------------------------------------------------------------------ inputs
        static readonly Regex KV = new Regex(@"([a-z]+)=(-?[0-9.]+|[a-z]+)", RegexOptions.Compiled | RegexOptions.IgnoreCase);
        void OnMood(string v)
        {
            if (string.IsNullOrEmpty(v)) return;
            if (_labHold != null && _labHold.val && !_labSetting) { _parkedMood = v; UpdateLabInfo(); return; }   // Mood Lab holds the face
            foreach (Match m in KV.Matches(v))
            {
                string k = m.Groups[1].Value.ToLower(); string val = m.Groups[2].Value; float f;
                bool num = float.TryParse(val, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out f);
                if (k == "w" && num) w = Mathf.Clamp(f, -1f, 1f);
                else if (k == "i" && num) irr = Mathf.Clamp01(f);
                else if (k == "e" && num) en = Mathf.Clamp01(f);
                else if (k == "c" && num) com = Mathf.Clamp01(f);
                else if (k == "h" && num) hurt = Mathf.Clamp01(f);
                else if (k == "a" && num) ar = Mathf.Clamp01(f);
                else if (k == "st") stance = val.ToLower();
            }
            _moodT = Time.time;
            if (_mood.val != v) _mood.valNoCallback = v;
            if (!_labSetting) SlidersFromState();
            UpdateStatus();
        }

        // ------------------------------------------------------------------ Mood Lab
        JSONStorableFloat LabSlider(string name, float v, float lo, float hi)
        {
            JSONStorableFloat f = new JSONStorableFloat(name, v, (float x) => { OnLabChanged(); }, lo, hi, true, true);
            f.isStorable = false; f.isRestorable = false;     // a lab setting, never saved with the scene
            TabAdd(FaceTabs.Mood, CreateSlider(f));
            return f;
        }

        void SlidersFromState()
        {
            if (_labW == null) return;
            _labSetting = true;
            try
            {
                _labW.valNoCallback = w; _labI.valNoCallback = irr; _labE.valNoCallback = en; _labC.valNoCallback = com; _labH.valNoCallback = hurt; _labA.valNoCallback = ar;
                if (Array.IndexOf(STANCES, stance) >= 0) _labStance.valNoCallback = stance;
            }
            finally { _labSetting = false; }
            UpdateLabInfo();
        }

        // a slider or the stance moved: take over (Hold on) and apply at once
        void OnLabChanged()
        {
            if (_labSetting || _labW == null) return;
            if (!_labHold.val) { _labSetting = true; _labHold.valNoCallback = true; _labSetting = false; }
            _labSetting = true;
            try { OnMood(LabMoodString()); }
            finally { _labSetting = false; }
            UpdateLabInfo();
        }

        void OnLabHold(bool on)
        {
            if (on) { _labSetting = true; try { OnMood(LabMoodString()); } finally { _labSetting = false; } }
            else if (_parkedMood != "") { string p = _parkedMood; _parkedMood = ""; OnMood(p); }
            UpdateLabInfo();
        }

        void ApplyPreset(int k)
        {
            _labSetting = true;
            try
            {
                float[] p = PRESETS[k];
                _labW.valNoCallback = p[0]; _labI.valNoCallback = p[1]; _labE.valNoCallback = p[2]; _labC.valNoCallback = p[3]; _labH.valNoCallback = p[4]; _labA.valNoCallback = p[5];
                _labStance.valNoCallback = PRESET_STANCE[k];
                _labHold.valNoCallback = true;
            }
            finally { _labSetting = false; }
            OnLabChanged();
        }

        static string F2(float v) { return v.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture); }
        string LabMoodString()
        {
            return "w=" + F2(_labW.val) + " i=" + F2(_labI.val) + " e=" + F2(_labE.val) + " c=" + F2(_labC.val) + " h=" + F2(_labH.val) + " a=" + F2(_labA.val) + " st=" + _labStance.val;
        }

        void UpdateLabInfo()
        {
            if (_labInfo == null) return;
            string t = (_labHold != null && _labHold.val)
                ? "HOLDING: the face follows the sliders; Voxta's mood pushes are parked." + (_parkedMood != "" ? "\nparked from Voxta: " + _parkedMood : "")
                : "Following Voxta: the sliders show the mood the script sends. Move one (or a preset) to take over.";
            t += "\n'Send this mood to Voxta' puts these numbers into the mood script too (dialogue and voice), as Voxta flags (nothing in the chat history). The script reads them with your NEXT message, so: press Send, then talk to her - her reply is in that mood.\n'Mood decay speed' and 'Mood lock' go to the script the same way, on their own, and are re-sent when a new chat starts.";
            _labInfo.val = t;
        }

        // the Voxta plugin on this atom (same lookup as VaMRT_Senses: a plugin that has TriggerMessage and State)
        // 0.9.5: decay speed and lock -> Voxta flags. Sent when they change, and again when Voxta's State changes (a new chat starts with no flags).
        void SyncDecayFlags()
        {
            float now = Time.time;
            MVRScript v = FindVoxta();
            if (v == null) return;
            JSONStorableString state = v.GetStringJSONParam("State");
            string st = state != null ? state.val : null;
            if (st != _voxtaStateSeen) { _voxtaStateSeen = st; _decayResendT = -100f; }
            if (now - _decayResendT < 1f) return;
            if (_decayResendT > 0f && (int)Mathf.Round(_labDecay.val * 10f) == _decaySentCode && _labLock.val == _lockSent) return;
            JSONStorableString flags = v.GetStringJSONParam("SetFlags");
            if (flags == null) return;
            int code = (int)Mathf.Round(Mathf.Clamp(_labDecay.val, 0f, 2f) * 10f);
            string line = "ml_dk" + (code < 10 ? "0" + code : code.ToString()) + "," + (_labLock.val ? "ml_lock" : "!ml_lock");
            flags.valNoCallback = ""; flags.val = line;
            _decaySentCode = code; _lockSent = _labLock.val; _decayResendT = now;
        }

        MVRScript FindVoxta()
        {
            if (_voxta != null) return _voxta;
            if (Time.time - _voxtaCheckT < 2f) return null;
            _voxtaCheckT = Time.time;
            try
            {
                MVRPluginManager mgr = containingAtom.GetStorableByID("PluginManager") as MVRPluginManager;
                if (mgr == null) return null;
                Transform plugins = mgr.gameObject.transform.Find("Plugins");
                if (plugins == null) return null;
                foreach (Transform t in plugins)
                {
                    MVRScript p = t.gameObject.GetComponent<MVRScript>();
                    if (p != null && p.GetStringJSONParam("TriggerMessage") != null && p.GetStringChooserJSONParam("State") != null) { _voxta = p; return p; }
                }
            }
            catch (Exception) { }
            return null;
        }

        // Voxta FLAGS carry the mood to the script (v48+): ml_set plus one code per axis in tenths (ml_w06, ml_wm3 for -0.3, ml_i00 ...).
        // Flags are not chat messages: the model never sees them and Voxta's memory writer cannot turn them into "Alex gives orders"
        // (19 Nov: the earlier "/noreply mood test ..." lines did exactly that). Fallback for an older script: the /noreply line.
        static string Code(string ax, float v)
        {
            int k = Mathf.RoundToInt(Mathf.Clamp(v, -1f, 1f) * 10f);
            if (k < 0) return "ml_" + ax + "m" + (-k);
            return "ml_" + ax + (k < 10 ? "0" + k : "10");
        }
        string LabFlags()
        {
            return "ml_set," + Code("w", _labW.val) + "," + Code("i", _labI.val) + "," + Code("e", _labE.val) + "," + Code("c", _labC.val) + "," + Code("h", _labH.val) + "," + Code("a", _labA.val);
        }
        void SendMoodToVoxta()
        {
            MVRScript v = FindVoxta();
            if (v == null) { _labInfo.val = "No Voxta plugin found on this atom."; return; }
            JSONStorableString flags = v.GetStringJSONParam("SetFlags");
            string line;
            if (flags != null)
            {
                line = LabFlags();
                flags.valNoCallback = ""; flags.val = line;
            }
            else
            {
                JSONStorableString trig = v.GetStringJSONParam("TriggerMessage");
                if (trig == null) { _labInfo.val = "Voxta plugin found, but it has neither SetFlags nor TriggerMessage."; return; }
                line = "/noreply mood test " + LabMoodString();
                trig.valNoCallback = ""; trig.val = line;
            }
            UpdateLabInfo();
            _labInfo.val += "\nsent: " + line + "  (" + DateTime.Now.ToString("HH:mm:ss") + ")";
        }

        void OnUserSpeaking(bool b) { if (b) _userSpokeT = Time.time; }

        // ------------------------------------------------------------------ 0.11: Relationship (MIND PROTOCOL v1)
        // Design: the project working notes (SKELETON.md) and 01-RESEARCH.md "Pattern 3". The rules, so a bad moment
        // can never cost her saved self (D-00c): a hello is always answered with her saved values; a set is applied only against the rev
        // the script last saw and (with hold on) only when it changes nothing; a failed or refused set is answered with a fresh block, never
        // silently dropped; nothing is written while the save is unread or unreadable; a load never creates the file. The twin of these
        // rules in JS is voxta/test/fake-face.mjs; voxta/test/contract.test.mjs keeps the codes and names in step.
        static readonly System.Globalization.CultureInfo Inv = System.Globalization.CultureInfo.InvariantCulture;
        JSONStorableBool _relAnswer;           // the Lab's test toggle; off = act as if this plugin were missing
        bool _relNoVoxta = false;
        // 0.12 (24 Nov, D-18): the mood script says hello at the user's FIRST MESSAGE of a chat, not when the chat opens (chat started
        // 20:37:16, hello 20:41:28 on 23 Nov), so until then Face knows no pair and the Lab used to say "No chat yet". It now says it is
        // waiting when the Voxta plugin on this atom reports a chat (State not "off") and no hello or set has come yet. Read-only: nothing
        // is sent and nothing is written because of this.
        const string REL_WAIT = "Waiting for your first message in this chat";
        const string REL_SAY_FIRST = "Say something to her first: the Lab loads her values with your first message in this chat";
        bool _relChatOpen = false;             // the last answer of RelChatOpen (looked at once a second while no chat has named the pair)
        float _relChatLookT = -100f;           // when RelTick last looked
        // the Relationship Lab (not registered: the file is the only store)
        static readonly string[] REL_LABELS = { "Trust", "Affection", "Respect", "Familiarity", "Pride", "Boldness", "Trustfulness", "Agreeableness", "Forgiveness" };
        JSONStorableString _relInfo;
        // 0.14 (plan 01-10): the "Why did she do that?" box. The session list holds what happened in this chat run; the saved events come
        // from the file. Neither is registered: the file is the only store of the log, a scene never carries it.
        JSONStorableString _relWhy;
        readonly List<MindShown> _whySession = new List<MindShown>();
        const int WHY_SESSION_MAX = 40;        // a long chat of plain yeses must not grow without end; the oldest go first
        const int WHY_SHOWN = 5;               // D-10: the last 5
        JSONStorableBool _relHold;
        readonly JSONStorableFloat[] _relSl = new JSONStorableFloat[MindVals.Count];
        readonly bool[] _relTouched = new bool[MindVals.Count];                   // which sliders the user moved since the last flush
        readonly float[] _relShown = { 0.5f, 0.5f, 0.5f, 0.5f, 0.5f, 0.5f, 0.5f, 0.5f, 0.5f };   // what the sliders last showed from the store
        bool _relSetting = false;              // true while the sliders are written from code (a pushed value is never a set, D-08)
        float _relDirtyAt = -1f;               // when a slider last moved; the save happens 0.5 s later (a VaM kill mid-drag writes nothing)
        // 0.13 (plan 01-09): the safety net
        const float REL_RESET_WINDOW = 4f;     // D-15: the second press of Reset counts within this many seconds of the first
        UIDynamicButton _relResetBtn;          // kept: its text says "Press again ..." between the two presses
        float _relResetArmedAt = -1f;          // Time.realtimeSinceStartup of the first press; -1 = not armed (real time: a paused scene must not keep it armed)
        JSONStorableFloat _relEaseSl;          // this chat's ease (never saved, never registered; starts from the script's value in every chat)
        bool _relEaseTouched = false;          // the user moved the ease slider and has not let go yet
        float _relEaseDirtyAt = -1f;           // when the ease slider last moved; it is sent 0.5 s later, like the nine sliders

        static string Clean(string s, int max)
        {
            if (s == null) return "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            for (int i = 0; i < s.Length && sb.Length < max; i++) sb.Append(s[i] < ' ' ? ' ' : s[i]);
            return sb.ToString();
        }

        static string Two(int n) { return n < 10 ? "0" + n.ToString(Inv) : n.ToString(Inv); }

        // hundredths 0..100: two digits below 10, '100' for 1.0. Rounded half up in double, as the script does (Math.round(v * 100)).
        static string RelCode(string prefix, float v)
        {
            double d = Math.Floor((double)Mathf.Clamp01(v) * 100.0 + 0.5);
            return prefix + Two((int)d);
        }

        MindStore RelNewStore()
        {
            MindIO io = new MindIO();
            io.Exists = (string p) => MVR.FileManagementSecure.FileManagerSecure.FileExists(p);
            io.Read = (string p) => MVR.FileManagementSecure.FileManagerSecure.ReadAllText(p);
            io.Write = (string p, string t) => { MVR.FileManagementSecure.FileManagerSecure.WriteAllText(p, t); };
            io.Parse = MindJson.Parse;
            io.Format = MindJson.Format;
            io.Now = () => DateTime.Now;
            return new MindStore(io);
        }

        // a number 0..1 (InvariantCulture: a decimal-comma Windows must not change what the script meant)
        static bool RelNum(JSONNode n, out float f)
        {
            f = 0f;
            if (n == null) return false;
            string s = n.Value;
            if (string.IsNullOrEmpty(s)) return false;
            if (!float.TryParse(s, System.Globalization.NumberStyles.Float, Inv, out f)) return false;
            return !(float.IsNaN(f) || float.IsInfinity(f)) && f >= 0f && f <= 1f;
        }

        // the nine values from { trust, affection, respect, familiarity } and { pride, boldness, trustfulness, agreeableness, forgiveness }
        static MindVals RelReadVals(JSONClass rel, JSONClass per)
        {
            if (rel == null || per == null) return null;
            float[] v = new float[MindVals.Count];
            for (int i = 0; i < MindVals.Count; i++)
            {
                JSONClass src = (i < 4) ? rel : per;
                string k = MindVals.Names[i];
                float f;
                if (!src.HasKey(k) || !RelNum(src[k], out f)) return null;
                v[i] = f;
            }
            return new MindVals(v);
        }

        // a holder with "rel" and "per" objects (the message itself for a set, its "seed" for a hello)
        static MindVals RelValsOf(JSONClass holder)
        {
            if (holder == null || !holder.HasKey("rel") || !holder.HasKey("per")) return null;
            return RelReadVals(holder["rel"].AsObject, holder["per"].AsObject);
        }

        void RelBadMsg(string why)
        {
            _relNote = "a message was ignored: " + why;
            SuperController.LogError("VaMRT_Face Relationship: " + why + " (message ignored, nothing changed)");
            RelRefreshLab();
        }

        // the Lab follows the store (sliders, hold toggle, info text), then the status box
        void RelRefreshLab() { RelSlidersFromStore(); UpdateStatus(); }

        // At VaM start: show the last chat's pair (vamrt_mind_last.json) read only, so the Lab has her values before any chat. A load never
        // writes. This pair is NOT named yet (_relNamed false): moving a slider before a chat names the pair writes nothing.
        void RelInit()
        {
            try
            {
                if (!MVR.FileManagementSecure.FileManagerSecure.FileExists(REL_LAST)) return;
                JSONNode n = JSON.Parse(MVR.FileManagementSecure.FileManagerSecure.ReadAllText(REL_LAST));
                JSONClass o = (n != null) ? n.AsObject : null;
                if (o == null || !o.HasKey("c") || !o.HasKey("u")) return;
                string c = o["c"].Value, u = o["u"].Value;
                if (c.Length == 0 || u.Length == 0 || c.Length > 200 || u.Length > 200) return;
                MindStore s = RelNewStore();
                s.Load(REL_DIR, c, u, null);
                if (s.State == StoreState.Loaded || s.State == StoreState.Unreadable) { _store = s; _relC = c; _relU = u; }
                RelSlidersFromStore();
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face Relationship: could not read " + REL_LAST + ": " + Clean(e.Message, 120)); }
        }

        void RelWriteLast(string c, string u)
        {
            try
            {
                JSONClass o = new JSONClass();
                o["c"] = new JSONData(c);
                o["u"] = new JSONData(u);
                MVR.FileManagementSecure.FileManagerSecure.WriteAllText(REL_LAST, o.ToString());
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face Relationship: could not write " + REL_LAST + ": " + Clean(e.Message, 120)); }
        }

        void RelReadEase(JSONClass m)
        {
            float z;
            if (m.HasKey("ease") && RelNum(m["ease"], out z)) _relEase = z;
        }

        // The script's message (JSON text). Ignored when empty, over REL_MAX_CHARS, not JSON, not v 1, without c and u, or with an
        // unknown op (T-01-18). The storable is cleared at the end (the OnCue idiom) so the next message fires even if it were identical.
        void OnRelationship(string text)
        {
            try
            {
                if (string.IsNullOrEmpty(text)) return;
                if (text.Length > REL_MAX_CHARS)
                {
                    _relNote = "a message of " + text.Length + " characters was ignored (limit " + REL_MAX_CHARS + ")";
                    if (!_relBigLogged) { _relBigLogged = true; SuperController.LogError("VaMRT_Face Relationship: a message of " + text.Length + " characters was ignored (limit " + REL_MAX_CHARS + ")"); }
                    return;
                }
                if (_relAnswer != null && !_relAnswer.val) { _relNote = "ignored a message: answering the script is OFF (testing)"; RelRefreshLab(); return; }

                JSONClass m = null;
                try { JSONNode n = JSON.Parse(text); if (n != null) m = n.AsObject; }
                catch (Exception e) { RelBadMsg("not JSON: " + Clean(e.Message, 100)); return; }
                if (m == null) { RelBadMsg("not a JSON object"); return; }
                int ver = 0;
                if (!m.HasKey("v") || !int.TryParse(m["v"].Value, System.Globalization.NumberStyles.Integer, Inv, out ver) || ver != 1) { RelBadMsg("protocol version is not 1"); return; }
                string op = m.HasKey("op") ? m["op"].Value : "";
                string c = m.HasKey("c") ? m["c"].Value : "";
                string u = m.HasKey("u") ? m["u"].Value : "";
                string run = m.HasKey("run") ? Clean(m["run"].Value, 64) : "";
                if (c.Length == 0 || c.Length > 200 || u.Length == 0 || u.Length > 200) { RelBadMsg("character or user name missing or over 200 characters"); return; }
                if (op != "hello" && op != "set" && op != "decision" && op != "event") { RelBadMsg("unknown op '" + Clean(op, 20) + "'"); return; }

                bool pairChanged = (c != _relC || u != _relU);
                if (op == "hello") RelHello(m, c, u, run, pairChanged);
                else if (op == "set") RelSet(m, c, u, pairChanged);
                else if (op == "decision") RelDecision(m, c, u, run, pairChanged);
                else if (op == "event") RelEvent(m, c, u, run, pairChanged);
                else
                {
                    _relNote = "Relationship op " + op + " not handled yet";    // 0.14: only an op that is on the list above and has no handler (none today)
                    if (!_relOpLogged) { _relOpLogged = true; SuperController.LogMessage("VaMRT_Face Relationship: op " + op + " not handled yet (ignored)"); }
                    RelRefreshLab();
                }
            }
            catch (Exception e) { SuperController.LogError("VaMRT_Face Relationship: " + e); }     // never let a message take the plugin down
            finally { if (_rel != null) _rel.valNoCallback = ""; }
        }

        // hello: who we are plus the card's seed values. Always answered with a block. Loads (read only) when the pair, the run or the
        // state says the store may not hold the file's truth; a load never writes, so a chat that changes nothing leaves the file alone.
        void RelHello(JSONClass m, string c, string u, string run, bool pairChanged)
        {
            MindVals seed = RelValsOf(m.HasKey("seed") ? m["seed"].AsObject : null);
            if (seed == null) { RelBadMsg("hello without usable seed values"); return; }
            RelReadEase(m);
            if (_store == null) _store = RelNewStore();
            // Beyond "NotRequested or pair changed": a new run (a new chat or a resume) and any state but Loaded also reload, so a save the owner
            // repaired is seen at the next chat and a card seed that changed is the one a new pair gets.
            bool reload = !_relNamed || pairChanged || run != _relRun || _store.State != StoreState.Loaded;
            if (pairChanged || run != _relRun) _whySession.Clear();     // 0.14 (D-12): a new chat or another pair opens the box with the saved events only
            _relC = c; _relU = u; _relRun = run; _relSeed = seed; _relNamed = true;
            if (reload) _store.Load(REL_DIR, c, u, seed);
            if (pairChanged) RelWriteLast(c, u);
            // 0.13 (D-14): the copy of her values at the moment this chat run starts, taken once per run, beside the save and not in it (the
            // store writes nothing when there is no save yet or it cannot be read, and nothing when this run already has its copy)
            _store.TakeSession(run);
            _relNote = "hello from the script: " + _store.State + (_store.FromBak ? " (from the .bak)" : "") + (_store.Hold ? ", hold ON" : "");
            RelPushBlock("hello", false);
            RelRefreshLab();
        }

        // set: the nine values and the rev the script last saw. Applied only through the store (ApplySet); every refusal is answered
        // with a fresh block so the script re-syncs from the file.
        void RelSet(JSONClass m, string c, string u, bool pairChanged)
        {
            MindVals v = RelValsOf(m);
            int rev = -1;
            if (v == null || !m.HasKey("rev") || !int.TryParse(m["rev"].Value, System.Globalization.NumberStyles.Integer, Inv, out rev) || rev < 0 || rev > 99)
            { RelBadMsg("set without nine usable values and a rev 0..99"); return; }
            RelReadEase(m);
            if (_store == null) _store = RelNewStore();
            if (!_relNamed || pairChanged || _store.State == StoreState.NotRequested)
            {
                if (pairChanged) _relSeed = null;                 // the seed we hold belongs to another pair
                _relC = c; _relU = u; _relNamed = true;
                _store.Load(REL_DIR, c, u, _relSeed);
                if (_store.State == StoreState.Absent && _relSeed == null)
                {
                    // no save and no seed: her values are unknown here, so nothing may be answered or written from a guess
                    _store = null; _relNamed = false; _relC = ""; _relU = "";
                    _relNote = "a set arrived before any hello and there is no save for this pair: ignored, nothing written";
                    RelRefreshLab();
                    return;
                }
                if (pairChanged) RelWriteLast(c, u);
            }
            string why = "";
            bool ok = _store.ApplySet(rev, v, out why);
            string label = m.HasKey("why") ? Clean(m["why"].Value, 60) : "";
            if (ok) _relNote = (why == "ok" ? "set applied (rev now " + _store.Rev + ")" : "set accepted, nothing changed") + (label != "" ? ": " + label : "");
            else
            {
                _relNote = "set refused (" + why + "): the script is sent her saved values";
                RelPushBlock("set refused: " + why, false);
            }
            RelRefreshLab();
        }

        // ------------------------------------------------------------------ 0.14 (24 Nov, plan 01-10): decision and event
        // Design: 01-CONTEXT.md D-09 to D-12 and D-19. The script sends these only after the load. The record in a decision is formatted HERE
        // (MindText.Decision) from the script's own numbers and reasons; the box never composes reasons of its own. What D-11 lists is saved
        // through MindStore.Record, which keeps the file's rev (a moved rev would get the script's next set refused); everything else is
        // shown from the session list until the chat ends. Neither op pushes a block: nothing the script holds has changed.

        static bool RelFloat(JSONClass o, string k, out float f)
        {
            f = 0f;
            if (o == null || !o.HasKey(k)) return false;
            string s = o[k].Value;
            if (string.IsNullOrEmpty(s)) return false;
            if (!float.TryParse(s, System.Globalization.NumberStyles.Float, Inv, out f)) return false;
            return !(float.IsNaN(f) || float.IsInfinity(f)) && f >= -10f && f <= 10f;
        }

        static bool RelBool(JSONClass o, string k)
        {
            if (o == null || !o.HasKey(k)) return false;
            string s = o[k].Value;
            return s != null && s.ToLower() == "true";
        }

        // The store must be for this pair (the same rules as a set: a hello normally came first). False when nothing true can be said.
        bool RelPairReady(string c, string u, bool pairChanged)
        {
            if (_store == null) _store = RelNewStore();
            if (!_relNamed || pairChanged || _store.State == StoreState.NotRequested)
            {
                if (pairChanged) { _relSeed = null; _whySession.Clear(); }
                _relC = c; _relU = u; _relNamed = true;
                _store.Load(REL_DIR, c, u, _relSeed);
                if (_store.State == StoreState.Absent && _relSeed == null)
                {
                    // no save and no card values: nothing may be saved from a guess
                    _store = null; _relNamed = false; _relC = ""; _relU = "";
                    _relNote = "a decision or event arrived before any hello and there is no save for this pair: ignored, nothing written";
                    RelRefreshLab();
                    return false;
                }
                if (pairChanged) RelWriteLast(c, u);
            }
            return true;
        }

        void WhyAdd(MindShown s)
        {
            _whySession.Add(s);
            while (_whySession.Count > WHY_SESSION_MAX) _whySession.RemoveAt(0);
        }

        // op 'decision' { rec, save }: rec is the script's record of one consent decision (SKELETON / plan 01-04: req, manner, gear, out,
        // will, asks, score, why, pushed, always)
        void RelDecision(JSONClass m, string c, string u, string run, bool pairChanged)
        {
            JSONClass rec = m.HasKey("rec") ? m["rec"].AsObject : null;
            if (rec == null) { RelBadMsg("decision without a record"); return; }
            string outc = rec.HasKey("out") ? rec["out"].Value : "";
            if (outc != "yes" && outc != "reluctant" && outc != "conditional" && outc != "no") { RelBadMsg("decision with an unknown outcome '" + Clean(outc, 20) + "'"); return; }
            string req = rec.HasKey("req") ? rec["req"].Value : "";
            string manner = rec.HasKey("manner") ? rec["manner"].Value : "request";
            string gear = rec.HasKey("gear") ? rec["gear"].Value : "";
            bool always = RelBool(rec, "always");
            bool pushed = RelBool(rec, "pushed");
            // 0.15.0 (plan 02-11, AGN-08, todo 2): a refusal made because she has disengaged or withdrawn is never weighed, so the script sends
            // it without willing, asks and score and with the stance word. Only a no with a stance takes this branch; every other record
            // still needs the three numbers (the old guard below), so a new script meeting an old Face fails with a line in VaM's log.
            string stance = rec.HasKey("stance") ? rec["stance"].Value : "";
            bool stanceNo = outc == "no" && !string.IsNullOrEmpty(stance);
            float will = 0f, asks = 0f, score = 0f;
            if (!stanceNo && !always && !(RelFloat(rec, "will", out will) && RelFloat(rec, "asks", out asks) && RelFloat(rec, "score", out score)))
            { RelBadMsg("decision without willing, asks and score"); return; }
            List<string> reasons = new List<string>();
            if (rec.HasKey("why"))
            {
                JSONArray wa = rec["why"].AsArray;
                if (wa != null) { for (int i = 0; i < wa.Count && reasons.Count < 6; i++) reasons.Add(wa[i].Value); }
            }
            bool save = RelBool(m, "save");
            if (!RelPairReady(c, u, pairChanged)) return;

            string body = stanceNo ? MindText.Refusal(req, manner, stance, reasons.ToArray())
                : MindText.Decision(req, manner, gear, outc, will, asks, score, reasons.ToArray(), pushed, always);
            MindShown sh = new MindShown();
            sh.At = DateTime.Now; sh.Body = body;
            string note = "";
            if (save && !always)
            {
                MindEvent ev = new MindEvent();
                ev.By = "her"; ev.Kind = pushed ? "pushed" : outc; ev.Text = body;
                sh.Saved = _store.Record(ev);
                note = sh.Saved ? ", saved in the event log" : ", NOT saved: " + Clean(_store.LastError, 100);
            }
            WhyAdd(sh);
            _relNote = "decision: \"" + MindText.CleanReq(req) + "\" -> " + outc + note;
            RelRefreshLab();
        }

        // op 'event' { kind: 'offence', text, save }: an offence that cost trust or respect (D-11)
        void RelEvent(JSONClass m, string c, string u, string run, bool pairChanged)
        {
            string kind = m.HasKey("kind") ? Clean(m["kind"].Value, 20) : "";
            if (kind != "offence") { RelBadMsg("event of an unknown kind '" + kind + "'"); return; }
            string text = m.HasKey("text") ? Clean(m["text"].Value, 200).Trim() : "";
            if (text.Length == 0) { RelBadMsg("event without text"); return; }
            bool save = RelBool(m, "save");
            if (!RelPairReady(c, u, pairChanged)) return;

            MindEvent ev = new MindEvent();
            ev.By = "her"; ev.Kind = "offence"; ev.Text = text;
            MindShown sh = new MindShown();
            sh.At = DateTime.Now; sh.Body = MindText.EventBody(ev);
            string note = "";
            if (save)
            {
                sh.Saved = _store.Record(ev);
                note = sh.Saved ? ", saved in the event log" : ", NOT saved: " + Clean(_store.LastError, 100);
            }
            WhyAdd(sh);
            _relNote = "offence: " + Clean(text, 80) + note;
            RelRefreshLab();
        }

        // The "Why did she do that?" box (D-10, D-12): the last 5 entries, newest first. The saved events come from the file (so a restart or
        // a new chat opens with them, dated) and the session entries the file does not hold (a plain yes, an event it could not take) are
        // added by time; each saved event shows once.
        void UpdateWhy()
        {
            if (_relWhy == null) return;
            List<MindShown> fromFile = (_store != null && _store.Doc != null) ? MindText.FromEvents(_store.Doc.Events) : new List<MindShown>();
            List<MindShown> loose = new List<MindShown>();
            for (int i = 0; i < _whySession.Count; i++) { if (!_whySession[i].Saved) loose.Add(_whySession[i]); }
            string box = MindText.Box(MindText.Merge(fromFile, loose), DateTime.Now, WHY_SHOWN);
            string head = "Why did she do that? (her last " + WHY_SHOWN + ", newest first; refusals, offences and what you did in the Lab are saved, a plain yes is not)";
            string t = head + "\n\n" + (box.Length > 0 ? box : "Nothing yet. Each request she decides on appears here, with the numbers and, for a refusal, the biggest reasons.");
            if (_relWhy.val != t) _relWhy.val = t;
        }

        // One full snapshot as Voxta flags, in protocol order: rl_set; the nine value codes (unless the save is unreadable); rl_vNN;
        // rl_hold (only when hold is on); rl_zNN (only when withEase); rl_new (no save yet: the values are the seeds); rl_bad (unreadable:
        // no values); rl_ok LAST. Before a code that differs from the one last sent for that axis, '!<previous>' goes in the same line.
        // Nothing is sent while the plugin is "answering the script: off" (the Lab's test toggle).
        void RelPushBlock(string why, bool withEase)
        {
            if (_relAnswer != null && !_relAnswer.val) { _relNote = "block not sent (answering the script is OFF): " + why; return; }
            if (_store == null || _store.State == StoreState.NotRequested) return;
            bool bad = (_store.State == StoreState.Unreadable);
            Dictionary<string, string> want = new Dictionary<string, string>();
            if (!bad)
            {
                MindVals cur = _store.Current;
                if (cur == null) return;
                if (_store.State == StoreState.Absent && _relSeed == null) return;     // no save and no seed: nothing true to say
                for (int i = 0; i < RL_CODES.Length; i++) want[RL_CODES[i]] = RelCode(RL_CODES[i], cur.V[i]);
                want["rl_v"] = "rl_v" + Two(_store.Rev % 100);
                if (_store.Hold) want["rl_hold"] = "rl_hold";
                if (withEase) want["rl_z"] = RelCode("rl_z", _relEaseOut);
                if (_store.State == StoreState.Absent) want["rl_new"] = "rl_new";
            }
            else want["rl_bad"] = "rl_bad";

            List<string> cats = new List<string>(RL_CODES);
            cats.Add("rl_v"); cats.Add("rl_hold"); cats.Add("rl_z"); cats.Add("rl_new"); cats.Add("rl_bad");
            List<string> tokens = new List<string>();
            for (int i = 0; i < cats.Count; i++)
            {
                string prev, next;
                _relSent.TryGetValue(cats[i], out prev);
                want.TryGetValue(cats[i], out next);
                if (prev != null && prev != next) tokens.Add("!" + prev);
                if (next == null) _relSent.Remove(cats[i]); else _relSent[cats[i]] = next;
            }
            tokens.Add("rl_set");
            if (!bad) for (int i = 0; i < RL_CODES.Length; i++) tokens.Add(want[RL_CODES[i]]);
            string[] tail = { "rl_v", "rl_hold", "rl_z", "rl_new", "rl_bad" };
            for (int i = 0; i < tail.Length; i++) { string t; if (want.TryGetValue(tail[i], out t)) tokens.Add(t); }
            tokens.Add("rl_ok");

            _relQueue.Clear();                     // a block that was never sent is stale now: the newest snapshot replaces it
            int per = (RL_BATCH > 0) ? RL_BATCH : tokens.Count;
            for (int i = 0; i < tokens.Count; i += per)
            {
                int n = Math.Min(per, tokens.Count - i);
                _relQueue.Enqueue(string.Join(",", tokens.GetRange(i, n).ToArray()));
            }
        }

        // Called first in Update(): sends at most one queued flag line per call and at most every 0.1 s through the Voxta plugin's
        // SetFlags (the SyncDecayFlags idiom). It runs even when the face is off. The queue waits when no Voxta plugin is found.
        void RelTick()
        {
            if (_rel == null) return;
            try
            {
                float now = Time.time;
                // a slider that has not moved for 0.5 s was released: save it now (D-05). A VaM kill mid-drag has written nothing.
                if (_relDirtyAt >= 0f && now - _relDirtyAt > 0.5f) { _relDirtyAt = -1f; RelFlushLab(); }
                // 0.13: the ease slider is sent on release the same way (nothing is written to the file), and the reset button's
                // "Press again ..." goes back to its own text when the 4 s are up (also while another tab is showing: controls are hidden, not destroyed)
                if (_relEaseDirtyAt >= 0f && now - _relEaseDirtyAt > 0.5f) { _relEaseDirtyAt = -1f; RelEaseFlush(); }
                if (_relResetArmedAt >= 0f && Time.realtimeSinceStartup - _relResetArmedAt > REL_RESET_WINDOW)
                {
                    _relResetArmedAt = -1f; RelSetResetText(); _relNote = "Reset was not confirmed: nothing changed"; UpdateRelInfo(); UpdateStatus();
                }
                // 0.12 (D-18): before the script has named the pair, look once a second whether a chat is open (reads the Voxta plugin's
                // State, sends nothing, writes nothing) so the Lab can say it is waiting. Before the early return below: the flag queue is
                // empty exactly in this situation.
                if (!_relNamed && now - _relChatLookT >= 1f)
                {
                    _relChatLookT = now;
                    bool open = RelChatOpen();
                    if (open != _relChatOpen) { _relChatOpen = open; UpdateRelInfo(); UpdateStatus(); }
                }
                if (_relQueue.Count == 0 || now - _relSendT < 0.1f) return;
                MVRScript v = FindVoxta();
                JSONStorableString flags = (v != null) ? v.GetStringJSONParam("SetFlags") : null;
                if (flags == null)
                {
                    if (!_relNoVoxta) { _relNoVoxta = true; _relNote = "waiting for the Voxta plugin on this atom (SetFlags): " + _relQueue.Count + " flag line(s) queued"; UpdateStatus(); }
                    return;
                }
                if (_relNoVoxta) { _relNoVoxta = false; _relNote = "Voxta plugin found: sending"; }
                string line = _relQueue.Dequeue();
                flags.valNoCallback = ""; flags.val = line;
                _relSendT = now;
            }
            catch (Exception e)
            {
                if (!_relTickLogged) { _relTickLogged = true; SuperController.LogError("VaMRT_Face Relationship tick: " + e); }
            }
        }

        // True while the Voxta plugin on this atom reports a State other than "off": the same reading as VaMRT_Senses.VoxtaReady ("off" is
        // not connected; "idle", "listening", "thinking" and "speaking" are). Reads only.
        bool RelChatOpen()
        {
            MVRScript v = FindVoxta();
            if (v == null) return false;
            JSONStorableStringChooser st = v.GetStringChooserJSONParam("State");
            return st != null && st.val != "off";
        }

        // What the Lab says about "no chat has named the pair yet": 0 = the pair is named (her values, as before); 1 = not named, the test
        // toggle is answering and a chat is open: waiting for the first message; 2 = otherwise (no chat open, or "answer the script" is off
        // for testing): today's wording stays.
        static int RelWaitKind(bool named, bool answering, bool chatOpen)
        {
            if (named) return 0;
            if (answering && chatOpen) return 1;
            return 2;
        }
        int RelWaitNow() { return RelWaitKind(_relNamed, _relAnswer == null || _relAnswer.val, _relChatOpen); }

        // ------------------------------------------------------------------ 0.11: Relationship Lab
        JSONStorableFloat RelLabSlider(string name, int k)
        {
            JSONStorableFloat f = new JSONStorableFloat(name, 0.5f, (float x) => { OnRelSlider(k); }, 0f, 1f, true, true);
            f.isStorable = false; f.isRestorable = false;     // a lab setting, never saved with the scene and never registered
            TabAdd(FaceTabs.Rel, CreateSlider(f));
            return f;
        }

        // Called on every movement while a slider is dragged: only note it. The save is RelTick's, 0.5 s after the last movement.
        void OnRelSlider(int k)
        {
            if (_relSetting) return;
            _relTouched[k] = true;
            _relDirtyAt = Time.time;
        }

        // Her live values onto the sliders and the hold toggle (D-08: shown, never counted as a set). A slider the user is holding keeps
        // the user's value; the others follow the store.
        void RelSlidersFromStore()
        {
            if (_relSl[0] == null) return;
            MindVals cur = (_store != null) ? _store.Current : null;
            _relSetting = true;
            try
            {
                if (cur != null)
                {
                    for (int i = 0; i < MindVals.Count; i++)
                    {
                        _relShown[i] = cur.V[i];
                        if (!_relTouched[i]) _relSl[i].valNoCallback = cur.V[i];
                    }
                }
                if (_relHold != null) _relHold.valNoCallback = (_store != null && _store.Hold);
                // 0.13: ease is this chat's: it shows what the script last said (hello or set), so every chat starts from the script's value
                if (_relEaseSl != null && _relEase >= 0f && !_relEaseTouched) _relEaseSl.valNoCallback = _relEase;
            }
            finally { _relSetting = false; }
            UpdateRelInfo();
        }

        // a refused move: the sliders go back to what they last showed
        void RelSnapBack()
        {
            _relSetting = true;
            try
            {
                for (int i = 0; i < MindVals.Count; i++) { _relTouched[i] = false; if (_relSl[i] != null) _relSl[i].valNoCallback = _relShown[i]; }
                if (_relHold != null) _relHold.valNoCallback = (_store != null && _store.Hold);
            }
            finally { _relSetting = false; }
            UpdateRelInfo();
        }

        // The save on release (D-05, D-13). Only the sliders the user moved by more than 0.005 count (an unmoved slider keeps the exact
        // saved value, so a stale slider can never write an old number back over a value the script just changed). Nothing moved: nothing
        // written, nothing sent (D-08). No chat has named the pair, or the save is unreadable: nothing written, sliders snap back.
        void RelFlushLab()
        {
            if (_relSl[0] == null) return;
            int st = (_store != null) ? _store.State : StoreState.NotRequested;
            MindVals cur = (_store != null) ? _store.Current : null;
            if (!_relNamed || st == StoreState.NotRequested)
            {
                _relNote = (RelWaitNow() == 1) ? REL_SAY_FIRST : "Start a chat first: the Lab needs to know whose relationship to show";
                RelSnapBack(); UpdateStatus(); return;
            }
            if (st == StoreState.Unreadable || cur == null)
            {
                _relNote = "The save is UNREADABLE: nothing was written";
                RelSnapBack(); UpdateStatus(); return;
            }
            float[] nv = (float[])cur.V.Clone();
            float[] sv = (float[])cur.V.Clone();
            for (int i = 0; i < MindVals.Count; i++)
            {
                float x = _relSl[i].val;
                if (_relTouched[i] && !float.IsNaN(x) && !float.IsInfinity(x)) sv[i] = Mathf.Clamp01(x);
            }
            List<int> ch = MindVals.Changed(cur, new MindVals(sv), 0.005f);
            for (int i = 0; i < MindVals.Count; i++) _relTouched[i] = false;
            if (ch.Count == 0) { RelSlidersFromStore(); UpdateStatus(); return; }
            System.Text.StringBuilder text = new System.Text.StringBuilder("you set ");
            for (int j = 0; j < ch.Count; j++)
            {
                int i = ch[j];
                nv[i] = sv[i];
                if (j > 0) text.Append(", ");
                text.Append(MindVals.Names[i]).Append(" to ").Append(F2(sv[i])).Append(" (was ").Append(F2(cur.V[i])).Append(")");
            }
            if (_store.LabSet(new MindVals(nv), text.ToString()))
            {
                _relNote = "Lab: " + text;
                RelPushBlock("lab", false);        // her next decision starts from the new value (D-06, the script takes it as the new baseline)
            }
            else _relNote = "the Lab change could not be saved: " + Clean(_store.LastError, 120);
            RelSlidersFromStore(); UpdateStatus();
        }

        // hold: saved in the pair's file, refuses chat changes to the nine values; the sliders keep working (D-07)
        void OnRelHold(bool on)
        {
            if (_relSetting) return;
            int st = (_store != null) ? _store.State : StoreState.NotRequested;
            if (!_relNamed || st == StoreState.NotRequested) { _relNote = (RelWaitNow() == 1) ? REL_SAY_FIRST : "Start a chat first: hold is saved per chat partner"; RelSlidersFromStore(); UpdateStatus(); return; }
            if (st == StoreState.Unreadable) { _relNote = "The save is UNREADABLE: hold was not changed"; RelSlidersFromStore(); UpdateStatus(); return; }
            if (!_store.SetHold(on)) { _relNote = "hold could not be saved: " + Clean(_store.LastError, 120); RelSlidersFromStore(); UpdateStatus(); return; }
            _relNote = on ? "Hold ON: chat changes to the nine saved values are refused" : "Hold off";
            RelPushBlock("hold", false);
            RelSlidersFromStore(); UpdateStatus();
        }

        // off = act as if this plugin were missing: messages are ignored and no block is sent (for testing the script's "no Face" path)
        void OnRelAnswer(bool on)
        {
            if (_relSetting) return;
            if (!on) _relQueue.Clear();
            _relNote = on ? "answering the script again" : "answering the script is OFF: messages are ignored and nothing is sent";
            UpdateRelInfo(); UpdateStatus();
        }

        // ------------------------------------------------------------------ 0.13 (24 Nov, plan 01-09): the safety net
        // Design: the project working notes (01-CONTEXT.md) D-14, D-15, D-16, D-20. Each action goes through the
        // store (the only writer), is logged there as the user's, and is then pushed to the script as one block so her next decision uses it.

        // her name for the button texts: the character of the pair, never a fixed one ("her" until a chat or the last chat names it)
        string RelCardName() { return _relC != "" ? Clean(_relC, 30) : "her"; }

        string RelResetText(bool armed)
        {
            return armed ? "Press again to reset " + RelCardName() + " to her card" : "Reset " + RelCardName() + " to her card";
        }

        // the button shows "Press again ..." from the first press until the second press or the end of the window
        void RelSetResetText()
        {
            if (_relResetBtn != null && _relResetBtn.buttonText != null)
            {
                string want = RelResetText(_relResetArmedAt >= 0f);
                if (_relResetBtn.buttonText.text != want) _relResetBtn.buttonText.text = want;
            }
        }

        // Every safety action needs a chat partner the script has named (the same rule as the sliders and hold): until then nothing is written.
        bool RelLabReady(string what)
        {
            int st = (_store != null) ? _store.State : StoreState.NotRequested;
            if (_relNamed && st != StoreState.NotRequested) return true;
            _relNote = (RelWaitNow() == 1) ? REL_SAY_FIRST : "Start a chat first: " + what + " works on the save of the person she is chatting with";
            RelSlidersFromStore(); UpdateStatus();
            return false;
        }

        // after a change from the Lab: a slider being dragged must not write over what was just done; the script gets the new values
        void RelAfterChange(string why)
        {
            _relDirtyAt = -1f;
            for (int i = 0; i < MindVals.Count; i++) _relTouched[i] = false;
            RelPushBlock(why, false);
            RelSlidersFromStore(); UpdateStatus();
        }

        // why from the store -> a sentence for the Lab text ("what" is the action in her words)
        string RelWhyText(string what, string why)
        {
            if (why == "state")
            {
                int st = (_store != null) ? _store.State : StoreState.NotRequested;
                return st == StoreState.Unreadable ? "The save is UNREADABLE: " + what + " was not done. Only Reset can leave it; the broken files are kept"
                                                   : what + " was not done: no chat has named whose save this is";
            }
            if (why == "io") return what + " could not be saved: " + Clean(_store.LastError, 120);
            return what + " was refused (" + why + ")";
        }

        // D-14: her nine values back to how they were when this chat began
        void OnRelRestore()
        {
            if (!RelLabReady("restore")) return;
            string why = "";
            if (_store.RestoreSession(out why))
            {
                if (why == "same") { _relNote = "Restore session start: she is already as she was at the start of this chat"; RelSlidersFromStore(); UpdateStatus(); return; }
                _relNote = "you restored the start of this session";
                RelAfterChange("restore");
                return;
            }
            if (why == "no session copy")
            {
                // the first-ever chat (the owner, 22 Nov): no save existed at its start, so there is no start to go back to; only Reset writes the card values
                _relNote = "This chat started before there was a save, or its start copy is missing: use Reset to go back to her card values";
            }
            else _relNote = RelWhyText("Restore session start", why);
            RelSlidersFromStore(); UpdateStatus();
        }

        // D-15: two presses within 4 s. The first only changes the button's text; the second resets.
        void OnRelReset()
        {
            float now = Time.realtimeSinceStartup;
            bool armed = _relResetArmedAt >= 0f && now - _relResetArmedAt <= REL_RESET_WINDOW;
            if (!armed)
            {
                if (!RelLabReady("reset")) { _relResetArmedAt = -1f; RelSetResetText(); return; }
                _relResetArmedAt = now;
                RelSetResetText();
                _relNote = "Press the reset button again within 4 seconds to reset " + RelCardName() + " to her card (her values from before are kept: Undo the last reset)";
                UpdateRelInfo(); UpdateStatus();
                return;
            }
            _relResetArmedAt = -1f;
            RelSetResetText();
            if (!RelLabReady("reset")) return;
            string why = "";
            if (_store.Reset(out why))
            {
                _relNote = "you reset " + RelCardName() + " to her card (Undo the last reset brings the values back)";
                RelAfterChange("reset");
                return;
            }
            if (why == "no seed") _relNote = "Reset needs the card values, which the script sends with the first message of a chat: say something to her first";
            else _relNote = RelWhyText("Reset", why);
            RelSlidersFromStore(); UpdateStatus();
        }

        // brings back the values from before the last reset
        void OnRelUndo()
        {
            if (!RelLabReady("undo")) return;
            string why = "";
            if (_store.UndoReset(out why))
            {
                _relNote = "you undid the reset";
                RelAfterChange("undo");
                return;
            }
            if (why == "no reset copy") _relNote = "Nothing to undo: there is no copy from before a reset";
            else _relNote = RelWhyText("Undo the last reset", why);
            RelSlidersFromStore(); UpdateStatus();
        }

        // the ease slider: only note the movement; RelTick sends it 0.5 s after the last one
        void OnRelEase()
        {
            if (_relSetting) return;
            _relEaseTouched = true;
            _relEaseDirtyAt = Time.time;
        }

        // The ease slider was let go. Ease is this chat's: it goes to the script in a block and NOTHING is written to the file.
        void RelEaseFlush()
        {
            if (_relEaseSl == null) return;
            _relEaseTouched = false;
            float x = _relEaseSl.val;
            int st = (_store != null) ? _store.State : StoreState.NotRequested;
            if (float.IsNaN(x) || float.IsInfinity(x) || !_relNamed || st == StoreState.NotRequested || st == StoreState.Unreadable)
            {
                _relNote = (st == StoreState.Unreadable) ? "The save is UNREADABLE: ease was not sent" : ((RelWaitNow() == 1) ? REL_SAY_FIRST : "Start a chat first: ease goes to the chat that is running");
                _relSetting = true;
                try { if (_relEase >= 0f) _relEaseSl.valNoCallback = _relEase; } finally { _relSetting = false; }
                UpdateRelInfo(); UpdateStatus();
                return;
            }
            _relEaseOut = Mathf.Clamp01(x);
            _relEase = _relEaseOut;
            _relNote = "ease for this chat set to " + F2(_relEaseOut) + " (not saved)";
            RelPushBlock("ease", true);
            UpdateRelInfo(); UpdateStatus();
        }

        void UpdateRelInfo()
        {
            UpdateWhy();       // 0.14: the box follows every refresh of the Lab (a change, a load, a chat that starts)
            if (_relInfo == null) return;
            RelSetResetText();     // 0.13: the button names the character; it follows the pair
            int st = (_store != null) ? _store.State : StoreState.NotRequested;
            string who = Clean(_relC, 40) + " with " + Clean(_relU, 40);
            int kind = RelWaitNow();     // 0.12 (D-18): 1 = a chat is open and the script has not said hello yet (see REL_WAIT)
            string t;
            if (st == StoreState.Loaded)
                t = who + " - saved in " + MindNames.FileName(_relC, _relU) + " (rev " + _store.Rev + ")" + (_store.FromBak ? ", read from the .bak" : "")
                  + (_relNamed ? "" : (kind == 1 ? "\n(the last chat's values. " + REL_WAIT + ": they load fresh when you say something to her)"
                                                 : "\n(the last chat's values; no chat has started in this VaM session yet)"));
            else if (st == StoreState.Absent) t = "No save yet for " + who + ": card values; the file is created at the first change";
            else if (st == StoreState.Unreadable) t = "The save for " + who + " is UNREADABLE: nothing will be written over it";
            else if (kind == 1) t = REL_WAIT + ": her values load here when you say something to her (the mood script tells this plugin who is chatting with your first message, not when the chat opens)";
            else t = "No chat yet: start a chat and the Lab shows her values";
            if (kind == 1 && (st == StoreState.Absent || st == StoreState.Unreadable)) t += "\n" + REL_WAIT;
            if (st == StoreState.Loaded && _store.Hold) t += "\nHold: ON - chat changes to these nine values are refused";
            // 0.13: what the safety net has to work with. Below the waiting text on purpose: this only adds lines.
            if (st == StoreState.Loaded && _store.Doc != null && _store.Doc.Events != null) t += "\nSaved events: " + _store.Doc.Events.Count;
            if ((st == StoreState.Loaded || st == StoreState.Absent) && _store.UndoAvailable) t += "\nUndo the last reset is available";
            if (_relAnswer != null && !_relAnswer.val) t += "\nAnswering the script: OFF (testing)";
            if (_relEase >= 0f) t += "\nEase this chat: " + F2(_relEase) + " (not saved)";
            if (_relNote != "") t += "\nlast: " + _relNote;
            t += "\nMoving a slider saves at once and is used for her next decision; there is no Send button.";
            _relInfo.val = t;
        }

        // cue text -> passing expressions. Several clauses may come at once ("smiles | bites her lip"); at most two are taken.
        void OnCue(string text)
        {
            if (string.IsNullOrEmpty(text)) return;
            string low = text.ToLower();
            if (low == _lastCueText.ToLower() && Time.time - _lastCueT < 2f) return;
            _lastCueText = text; _lastCueT = Time.time;
            int n = 0;
            foreach (string raw in low.Split('|'))
            {
                string c = raw.Trim();
                if (c.Length == 0) continue;
                Cue cue = CueFor(c);
                if (cue == null) continue;
                cue.t0 = Time.time; cue.name = c;
                _cues.Add(cue);
                if (++n >= 2) break;
            }
            if (_cues.Count > 4) _cues.RemoveRange(0, _cues.Count - 4);
            _cue.valNoCallback = "";
            UpdateStatus();
        }

        static bool Has(string c, string rx) { return Regex.IsMatch(c, rx); }
        Cue CueFor(string c)
        {
            Cue q = new Cue(); q.hold = 2.5f;
            bool any = false;
            Action<string, float> set = (k, v) => { q.Set(k, v); any = true; };
            if (Has(c, @"\b(?:laugh|giggl|chuckl|bursts? out)")) { set("laugh", 0.8f); set("smile_open", 0.3f); q.hold = 2.5f; q.tilt = -6f; }
            else if (Has(c, @"\b(?:grin|beam)")) { set("smile_open", 0.7f); q.hold = 3f; }
            else if (Has(c, @"\bsmirk")) { set("smirk", 0.7f); q.hold = 3f; }
            else if (Has(c, @"\bsmil")) { bool soft = Has(c, @"\b(?:soft|faint|small|slight|shy|gentl|warm)"); set(soft ? "smile" : "smile_simple", soft ? 0.7f : 0.65f); if (!soft) set("smile", 0.3f); q.hold = 3f; }
            if (Has(c, @"\bwink")) { set("eyes_closed_l", 1f); set("smirk", 0.35f); q.hold = 0.45f; q.inT = 0.1f; q.outT = 0.25f; }
            if (Has(c, @"\b(?:bit(?:e|es|ing)|nibbl\w*|chew\w*) (?:on )?(?:her )?(?:lower |bottom )?lip")) { if (Has(c, @"\b(?:hard|excit|hungr|needy)")) set("lip_bite_hot", 0.6f); else { set("lip_bite", 0.5f); set("flirting_g2", 0.25f); } set("smile_simple", 0.45f); set("smile", 0.2f); q.hold = 2.5f; }   // tuned at Expression amount 1.2 (19 Nov): any more lip bite shows teeth
            if (Has(c, @"\blick\w* (?:her )?lips")) { set("tongue", 0.6f); q.hold = 1.2f; }
            if (Has(c, @"\b(?:frown|scowl|glare|glower|narrow\w* (?:her )?eyes|scrunch)")) { set(Has(c, @"glare|glower") ? "anger" : "displeased", 0.65f); if (Has(c, @"narrow")) set("squint", 0.5f); q.hold = 2.5f; }
            if (Has(c, @"\bpout")) { set("pout", 0.75f); q.hold = 2.5f; }
            if (Has(c, @"\b(?:rais|arch|cock|lift)\w* (?:an |a |her |one )?(?:eye)?brow")) { set("brow_up_l", 0.9f); set("suspicious", 0.25f); q.hold = 2f; q.tilt = 4f; }
            if (Has(c, @"\broll\w* (?:her )?eyes")) { q.gaze = "up"; set("annoyed", 0.4f); q.hold = 0.8f; }
            if (Has(c, @"\b(?:look|glanc|gaz|turn|avert)\w* (?:away|aside|down|off|elsewhere|at the (?:floor|ground))|avoids? (?:his|your) (?:eyes|gaze)|casts? (?:her )?eyes down")) { q.gaze = Has(c, @"down|floor|ground") ? "down" : "away"; q.hold = 2.2f; }
            if (Has(c, @"\b(?:gasp|catch\w* (?:her )?breath|breath catches)")) { set("gasp", 0.75f); q.hold = 1.4f; q.inT = 0.1f; }
            else if (Has(c, @"\b(?:surpris|startl|eyes (?:go |grow |open )?wide|widen)")) { set(w > 0.2f ? "happy_surprise" : "surprise", 0.75f); q.hold = 1.8f; q.inT = 0.12f; }
            if (Has(c, @"\b(?:shock|stunn|jaw drop)")) { set("shock", 0.75f); q.hold = 2f; }
            if (Has(c, @"\b(?:blush|flush|shy|bashful|sheepish|cheeks (?:go|turn|burn))")) { set("cute", 0.6f); if (q.gaze == null) q.gaze = "down"; q.hold = 2f; }
            if (Has(c, @"\bsigh")) { set("exhale", 0.6f); set("eyes_closed", 0.4f); q.hold = 1.1f; }
            if (Has(c, @"\b(?:clos|shut)\w* (?:her )?eyes|eyes (?:flutter|drift) (?:closed|shut)")) { set("eyes_closed", 1f); q.hold = 3f; }
            if (Has(c, @"\b(?:moan|whimper|mewl|shudder|trembl|gasps? softly|cries? out)")) { set("pleasure_ah", 0.6f); set("eyes_closed", 0.5f); q.hold = 2f; }
            if (Has(c, @"\b(?:hum|purr|mm+)\b")) { set("pleasure_mm", 0.6f); set("eyes_closed", 0.3f); q.hold = 1.8f; }
            if (Has(c, @"\b(?:pleased|content|satisf|smug)")) { set(Has(c, @"smug") ? "smirk" : "pleased", 0.6f); q.hold = 3f; }
            if (Has(c, @"\b(?:sad|tear|cry|cries|sniff|lip (?:trembl|quiver)|crestfallen|hurt)")) { set("sad", 0.75f); q.hold = 3f; }
            if (Has(c, @"\b(?:disgust|wrinkl\w* (?:her )?nose|grimac|revuls)")) { set("disgust", 0.7f); q.hold = 2f; }
            if (Has(c, @"\b(?:confus|puzzl|perplex|quizzical|incredul|tilt\w* (?:her )?head)")) { set("confused", 0.6f); q.hold = 2.5f; q.tilt = 10f; }
            if (Has(c, @"\b(?:concentrat|focus|thought|ponder|consider|hesitat|chew\w* (?:on )?(?:that|it)|studies|scrutin)")) { set("concentrate", 0.5f); if (q.gaze == null && Has(c, @"thought|ponder")) q.gaze = "up"; q.hold = 2.5f; }
            if (Has(c, @"\b(?:suspic|wary|mistrust|eyes? (?:him|you) warily|sceptic|skeptic|doubt)")) { set("suspicious", 0.65f); q.hold = 2.5f; }
            if (Has(c, @"\b(?:desire|hungr|lust|sultry|smolder|heat in her|wanting|needy|eyes (?:dark|heavy|hooded))")) { set("desire", 0.5f); set("eyes_closed", 0.3f); q.hold = 3f; }
            if (Has(c, @"\b(?:flirt|coy|coquett|teas|mischie|playful|wicked (?:smile|grin|look)|brat)")) { set(Has(c, @"brat|mischie|wicked") ? "smirk" : "flirt", 0.6f); q.hold = 3f; }
            if (Has(c, @"\b(?:silly|goof|tongue out|sticks? (?:out )?(?:her )?tongue|crosses? (?:her )?eyes)")) { set("silly", 0.7f); q.hold = 2f; }
            if (Has(c, @"\b(?:excit|thrill|delight|lights? up|eager)")) { set("excitement", 0.6f); q.hold = 2.5f; }
            if (Has(c, @"\b(?:angr|anger|fur(?:y|ious)|rage|snap|snarl|seeth|clench\w* (?:her )?jaw|grit\w* (?:her )?teeth)")) { set("anger", 0.75f); q.hold = 3f; }
            if (Has(c, @"\b(?:annoy|irritat|huff|exasperat|tut)")) { set("annoyed", 0.65f); q.hold = 2.5f; }
            if (Has(c, @"\b(?:fear|afraid|scared|terrif|frighten)")) { set("fear", 0.6f); q.hold = 2.5f; }
            if (Has(c, @"\b(?:nervous|anxious|worr|uneas|fidget|swallow\w* hard)")) { set("nervous", 0.6f); q.hold = 2.5f; }
            if (Has(c, @"\b(?:pain|winc|flinch|ouch|hiss\w* (?:in|through))")) { set("pain", 0.6f); q.hold = 1.5f; q.inT = 0.1f; }
            if (Has(c, @"\b(?:kiss|pucker|blows? (?:him |you )?a kiss)") && !Has(c, @"\bkiss(?:es|ed|ing)? (?:him|you|his)")) { set("kiss", 0.75f); q.hold = 1.3f; }
            if (Has(c, @"\b(?:nod)")) { q.tilt = 0f; any = true; q.hold = 1.2f; q.gaze = "player"; }
            if (Has(c, @"\b(?:lock\w* eyes|meets? (?:his|your) (?:eyes|gaze)|stares? (?:at|into)|looks? (?:him|you) (?:in the eye|up and down|over)|holds? (?:his|your) gaze)")) { q.gaze = "player"; any = true; q.hold = 3f; }
            return any || q.gaze != null ? q : null;
        }

        // ------------------------------------------------------------------ per frame
        public void Update()
        {
            try
            {
                RelTick();   // 0.11: before the face gate below, so her saved relationship works with the face switched off
                if (_on == null || !_on.val || _mc == null) return;
                float dt = Time.deltaTime, now = Time.time;
                if (_labDecay != null && (int)(now * 2f) != (int)((now - dt) * 2f)) { try { SyncDecayFlags(); } catch (Exception) {} }
                // 1. the resting expression from the mood (AshAuryn expressions are whole faces: small weights, and they cross-fade)
                for (int i = 0; i < _keys.Count; i++) _target[_keys[i]] = 0f;
                float amp = _expressionAmount.val;
                float wp = Mathf.Max(0f, w), live = 0.6f + 0.8f * en;
                float warm = Mathf.Max(0f, 0.15f + 0.6f * wp - 0.6f * irr - 0.5f * hurt);
                // 0.9.6: arousal REPLACES the warmth/energy smiles instead of stacking on them (a maxed aroused face was smile + open smile +
                // cute + sexy + desire all at once). The smile family fades out as the arousal set comes in.
                float arz = Mathf.Max(0f, ar - 0.3f) / 0.7f, ak = _arousalAmount.val;
                float smileK = 1f - 0.7f * Mathf.Clamp01(arz * Mathf.Min(1f, ak));
                Add("smile", warm * 0.7f * live * smileK);                            // Smile Subtle
                Add("smile_simple", (warm - 0.35f) * 0.5f * live * smileK);           // Smile Confident once she is really warm
                Add("cute", 0.25f * wp * com * smileK);
                Add("smile_open", 0.3f * wp * Mathf.Max(0f, en - 0.6f) / 0.4f * smileK);
                // arousal: Sexy 1 first, heavy lids, a closed-mouth "mm" - never the open-mouth faces at rest
                Add("flirt", ak * 0.45f * arz * (w > -0.2f ? 1f : 0.4f));
                Add("pleasure_mm", ak * 0.3f * Mathf.Max(0f, ar - 0.55f) / 0.45f);
                Add("desire", ak * 0.25f * Mathf.Max(0f, ar - 0.7f) / 0.3f);
                Add("eyes_closed", ak * 0.25f * arz);
                Add("lips_part", ak * 0.15f * Mathf.Max(0f, ar - 0.5f) / 0.5f);
                // irritation, hurt, unease
                Add("displeased", 0.55f * irr - 0.2f * wp);
                Add("anger", irr > 0.65f ? 0.5f * (irr - 0.65f) / 0.35f : 0f);
                Add("sad", 0.55f * hurt - 0.3f * wp);
                Add("nervous", 0.35f * (1f - com) + 0.15f * hurt);
                Add("suspicious", stance == "guarded" ? 0.25f : (stance == "withdrawn" ? 0.12f : 0f));
                Add("squint", 0.1f * irr);
                // 2. small movements
                if (_life.val)
                {
                    if (now > _microT)
                    {
                        _microKey = null; _microVal = 0f;
                        // 0.9.7: this clock is head only (tilts); the facial flickers moved to the face-twitch clock below
                        _tiltTarget = (float)(_rng.NextDouble() * 8.0 - 4.0) * Mathf.Min(1.5f, _microAmount.val);
                        _microUntil = now + 0.6f + (float)_rng.NextDouble() * 1.2f;
                        float every = _microEvery.val;
                        _microT = now + every + (float)_rng.NextDouble() * 2f * every / Mathf.Max(0.3f, live);
                    }
                    if (now < _microUntil && _microKey != null) Add(_microKey, _microVal);
                    // 0.9.7: face twitches (own clock and sliders): brows, squint, nose, lips, a flicker of a smile, a half-blink
                    if (now > _twitchT)
                    {
                        _twitchKey = null; _twitchVal = 0f;
                        int tp = _rng.Next(9);
                        float ta = (0.6f + 0.6f * en) * _twitchAmount.val;
                        if (tp == 0) { _twitchKey = "brow_up"; _twitchVal = 0.35f * ta; }
                        else if (tp == 1) { _twitchKey = "brow_up_l"; _twitchVal = 0.4f * ta; }
                        else if (tp == 2) { _twitchKey = "brow_up_r"; _twitchVal = 0.4f * ta; }
                        else if (tp == 3) { _twitchKey = "brow_down"; _twitchVal = 0.25f * ta * (irr > 0.2f || w < 0f ? 1f : 0.5f); }
                        else if (tp == 4) { _twitchKey = "squint"; _twitchVal = 0.25f * ta; }
                        else if (tp == 5) { _twitchKey = "lips_part"; _twitchVal = 0.2f * ta; }
                        else if (tp == 6) { _twitchKey = "smile"; _twitchVal = 0.25f * ta * (w > -0.2f ? 1f : 0f); }
                        else if (tp == 7) { _twitchKey = "nose"; _twitchVal = 0.2f * ta; }
                        else { _twitchKey = "eyes_closed"; _twitchVal = 0.35f * ta; }
                        float tlen = _twitchKey == "eyes_closed" ? 0.25f : 0.5f + (float)_rng.NextDouble() * 1.0f;
                        _twitchUntil = now + tlen;
                        float tev = _twitchEvery.val;
                        _twitchT = now + tev * 0.5f + (float)_rng.NextDouble() * tev * 1.5f / Mathf.Max(0.3f, live);
                    }
                    if (now < _twitchUntil && _twitchKey != null) Add(_twitchKey, _twitchVal);
                    if (_speaking.val) { _nodPhase += dt * 2.2f; Add("brow_up", 0.12f + 0.1f * Mathf.Sin(_nodPhase * 1.7f)); }
                }
                // 3. cues over the top
                string gazeCue = null; float tiltCue = 0f;
                for (int i = _cues.Count - 1; i >= 0; i--)
                {
                    Cue q = _cues[i];
                    float t = now - q.t0, env;
                    if (t < q.inT) env = t / q.inT;
                    else if (t < q.inT + q.hold) env = 1f;
                    else if (t < q.inT + q.hold + q.outT) env = 1f - (t - q.inT - q.hold) / q.outT;
                    else { _cues.RemoveAt(i); continue; }
                    env = env * env * (3f - 2f * env);
                    // a cross cue takes the resting smile away while it lasts, and a smile takes the resting frown away
                    bool neg = false, pos = false;
                    for (int j = 0; j < q.mk.Count; j++) { if (Array.IndexOf(NEG, q.mk[j]) >= 0) neg = true; if (Array.IndexOf(POS, q.mk[j]) >= 0) pos = true; }
                    if (neg) Damp(POS, 1f - 0.9f * env);
                    if (pos && !neg) Damp(NEG, 1f - 0.9f * env);
                    for (int j = 0; j < q.mk.Count; j++) Blend(q.mk[j], q.mv[j] * env);
                    if (q.gaze != null && env > 0.5f) gazeCue = q.gaze;
                    if (q.tilt != 0f) tiltCue += q.tilt * env;
                }
                // 3b. 0.10: contact (kiss / blowjob / sex) over everything else
                Vector3 headPosC = _head != null ? _head.transform.position : containingAtom.transform.position + Vector3.up * 1.6f;
                try { Contact(dt, now, headPosC, ref gazeCue, ref tiltCue); } catch (Exception ce) { if (Time.frameCount % 300 == 0) SuperController.LogError("VaMRT_Face contact: " + ce.Message); }
                // the second half of the smile pair
                if (_target.ContainsKey("smile2") && _target.ContainsKey("smile")) _target["smile2"] = Mathf.Max(_target["smile2"], 0.5f * _target["smile"]);
                // 4. write the morphs, smoothed
                float k1 = 1f - Mathf.Exp(-dt * 7f);
                for (int i = 0; i < _keys.Count; i++)
                {
                    string key = _keys[i];
                    // did something else (Timeline, Voxta's own expressions, another face plugin) move this morph since we set it?
                    float wrote;
                    if (_written.TryGetValue(key, out wrote) && Mathf.Abs(_m[key].morphValue - wrote) > 0.03f && Mathf.Abs(wrote) > 0.05f)
                        _fought[key] = (_fought.ContainsKey(key) ? _fought[key] : 0) + 1;
                    float tgt = Mathf.Clamp(_target[key] * amp, -0.2f, 1.5f);     // a few looks want a morph past 1 (the lip-bite smile at 1.25)
                    float c = _cur[key] + (tgt - _cur[key]) * k1;
                    _cur[key] = c;
                    _m[key].morphValue = c;
                    _written[key] = c;
                }
                if (now > _fightReportT)
                {
                    _fightReportT = now + 2f;
                    string f = "";
                    for (int i = 0; i < _keys.Count; i++) if (_fought.ContainsKey(_keys[i]) && _fought[_keys[i]] > 20) f += (f == "" ? "" : ", ") + _keys[i];
                    if (f != _fightLine) { _fightLine = f; UpdateStatus(); }
                }
                // 5. eyes and head
                Gaze(dt, now, gazeCue, tiltCue);
                // 6. 0.10: skin gloss with heat
                try { Gloss(now); } catch (Exception ge) { if (Time.frameCount % 300 == 0) SuperController.LogError("VaMRT_Face gloss: " + ge.Message); }
                if (Time.frameCount % 15 == 0) _debug.val = DebugLine(gazeCue);
                if (Time.frameCount % 20 == 0) UpdateContactInfo();
            }
            catch (Exception e) { if (Time.frameCount % 300 == 0) SuperController.LogError("VaMRT_Face Update: " + e); }
        }

        void Add(string key, float v) { if (!_target.ContainsKey(key) || v <= 0f) return; _target[key] = _target[key] + v; }
        void Blend(string key, float v) { if (!_target.ContainsKey(key)) return; if (v > _target[key]) _target[key] = v; }
        static readonly string[] NEG = { "frown", "displeased", "annoyed", "anger", "sad", "disgust", "fear", "nervous", "worry", "shock", "suspicious", "concentrate", "brow_down", "pain" };
        static readonly string[] POS = { "smile", "smile2", "smile_open", "smile_simple", "smirk", "laugh", "cute", "silly", "pleased", "flirt", "excitement" };
        void Damp(string[] keys, float f) { for (int i = 0; i < keys.Length; i++) if (_target.ContainsKey(keys[i])) _target[keys[i]] = _target[keys[i]] * f; }

        Vector3 CameraPos()
        {
            var ct = SuperController.singleton.centerCameraTarget;
            Camera cam = ct != null ? ct.targetCamera : null;
            if (cam != null) return cam.transform.position;
            return _head != null ? _head.transform.position + _head.transform.forward * 2f : Vector3.forward * 2f;
        }

        void Gaze(float dt, float now, string gazeCue, float tiltCue)
        {
            Vector3 headPos = _head != null ? _head.transform.position : containingAtom.transform.position + Vector3.up * 1.6f;
            Vector3 player = CameraPos();
            Vector3 toPlayer = player - headPos;
            // the mood decides how much eye contact there is; a cue overrides for its duration
            bool avoid = com < 0.45f || irr > 0.6f || hurt > 0.5f;
            float share = _lookAtPlayer.val * (avoid ? 0.4f : 1f);
            if (_speaking.val || now - _userSpokeT < 4f) share = Mathf.Max(share, avoid ? 0.6f : 0.95f);
            if (now > _nextGlance && gazeCue == null)
            {
                bool away = (float)_rng.NextDouble() > share;
                if (away)
                {
                    _glanceKind = _rng.Next(3) == 0 ? "down" : "away";
                    _glanceSide = _rng.Next(2) == 0 ? 1f : -1f;
                    _glanceUntil = now + 0.6f + (float)_rng.NextDouble() * (avoid ? 2.5f : 1.4f);
                }
                _nextGlance = now + _glanceRate.val * (0.5f + (float)_rng.NextDouble()) * (avoid ? 0.6f : 1f);
            }
            string kind = gazeCue ?? (now < _glanceUntil ? _glanceKind : "player");
            Vector3 aim;
            Vector3 side = Vector3.Cross(Vector3.up, toPlayer.normalized);
            if (kind == "down") aim = headPos + toPlayer.normalized * 1.2f + Vector3.down * 0.9f + side * 0.3f;
            else if (kind == "up") aim = headPos + toPlayer.normalized * 1.0f + Vector3.up * 0.9f + side * 0.4f;
            else if (kind == "away") aim = headPos + toPlayer.normalized * 1.5f + side * 1.2f * _glanceSide + Vector3.up * 0.1f;
            else aim = player;
            if (now > _saccadeT) { _saccade = new Vector3((float)_rng.NextDouble() - 0.5f, (float)_rng.NextDouble() - 0.5f, 0f) * 0.06f; _saccadeT = now + 0.25f + (float)_rng.NextDouble() * 1.2f; }
            float ke = 1f - Mathf.Exp(-dt * 12f);
            _gazeAim += (aim + _saccade * Mathf.Max(0.5f, toPlayer.magnitude) - _gazeAim) * ke;
            if (_driveEyes.val && _eyeTarget != null)
            {
                if (_lookMode != null && _lookMode.val != "Target") _lookMode.val = "Target";
                _eyeTarget.transform.position = _gazeAim;
            }
            // the head follows the eyes part of the way, within what a neck can do, measured against the chest
            if (_driveHead.val && _head != null && _headInit)
            {
                Transform chest = _chest != null ? _chest.transform : containingAtom.transform;
                Vector3 dir = (_gazeAim - headPos).normalized;
                Vector3 local = Quaternion.Inverse(chest.rotation) * dir;
                float yaw = Mathf.Atan2(local.x, local.z) * Mathf.Rad2Deg;
                float pitch = -Mathf.Asin(Mathf.Clamp(local.y, -1f, 1f)) * Mathf.Rad2Deg;
                float wgt = _headWeight.val * (kind == "player" ? 1f : 0.5f);
                yaw = Mathf.Clamp(yaw * wgt, -60f, 60f);
                pitch = Mathf.Clamp(pitch * wgt, -25f, 30f);
                _tiltNow += (_tiltTarget + tiltCue - _tiltNow) * (1f - Mathf.Exp(-dt * 2f));
                if (_rng.Next(600) == 0) _tiltTarget = 0f;
                float nod = _speaking.val && _life.val ? 2.5f * Mathf.Sin(_nodPhase) : 0f;
                Quaternion want = chest.rotation * Quaternion.Euler(pitch + nod + _pitchExtra, yaw, _tiltNow);
                float ks = 1f - Mathf.Exp(-dt * _headSpeed.val);
                _headRot = Quaternion.Slerp(_headRot, want, ks);
                if (_head.currentRotationState != FreeControllerV3.RotationState.On) _head.currentRotationState = FreeControllerV3.RotationState.On;
                _head.transform.rotation = _headRot;
            }
        }

        string DebugLine(string gazeCue)
        {
            string top = "";
            float best = 0.05f;
            for (int i = 0; i < _keys.Count; i++) if (_cur[_keys[i]] > best) { best = _cur[_keys[i]]; top = _keys[i]; }
            string all = "";
            for (int i = 0; i < _keys.Count; i++) if (_cur[_keys[i]] > 0.05f) all += _keys[i] + " " + _cur[_keys[i]].ToString("0.00") + "  ";
            return "stance " + stance + "  w " + w.ToString("0.00") + " i " + irr.ToString("0.00") + " e " + en.ToString("0.00") + " c " + com.ToString("0.00") + " h " + hurt.ToString("0.00") + " a " + ar.ToString("0.00")
                 + "\nstrongest: " + (top == "" ? "neutral" : top) + "\n" + all
                 + "\ncues active: " + _cues.Count + (gazeCue != null ? ", gaze cue " + gazeCue : "") + "  speaking " + (_speaking.val ? "yes" : "no");
        }

        public void OnDisable() { Release(); }
        public void OnDestroy() { Release(); }
        void Release()
        {
            try
            {
                for (int i = 0; i < _keys.Count; i++) _m[_keys[i]].morphValue = 0f;
                if (_lookMode != null && _savedLookMode != null) _lookMode.val = _savedLookMode;
                if (_glossCaptured) RestoreSkin();
            }
            catch (Exception) { }
        }
    }

    // ---- BEGIN MindStore (Unity-free: cut out and compiled alone by vam/test/store_test.sh) ----
    // Her saved relationship and personality: one file per character + user pair (plan 01-13; wired into the plugin by plan 01-06).
    // Design: the project working notes (SKELETON.md) (file schema v1), 01-RESEARCH.md "Pattern 3".
    //
    // Everything outside this file goes through MindIO (the VaM file calls, the JSON codec and the clock are bound by the plugin; the
    // test binds an in-memory disk), so this region needs only System and System.Collections.Generic and is tested headless.
    //
    // The rules, each one there so a bad moment (a torn file, a late load, a stale set) can never cost her saved self (D-00c):
    //   - Load never writes. No file and no .bak means "no save yet" (Absent): nothing is created until the first genuine change (24 Nov,
    //     D-19: a first saved event, a no or an offence, counts as one: Record).
    //   - A main file that does not validate falls back to the .bak; when neither validates the store is Unreadable and never writes.
    //   - Every write puts the last good text into the .bak first, then writes the main file, so a crash between the two leaves one
    //     valid copy.
    //   - A set from the script is accepted only against the rev it last saw, and not against a held value (ApplySet).
    // Value order everywhere: trust affection respect familiarity pride boldness trustfulness agreeableness forgiveness.

    // 23 Nov: int constants in a static class, NOT an enum. A top-level `public enum StoreState { ... }` in this file crashed
    // VaM inside its own compiler when the plugin was added (TypeBuilder:CreateType -> mono_class_from_typeref; Face 0.11.0 at
    // 20:02 and 20:05, 0.11.1 at 20:19). Proven by bisect: probe 02 held that enum and nothing else and crashed, probe 03 (the
    // three data classes) loaded (logs/vam_output_log_20261123_202846.txt). vam/test/csharp6_lint.sh rejects enums.
    public static class StoreState
    {
        public const int NotRequested = 0;
        public const int Absent = 1;
        public const int Loaded = 2;
        public const int Unreadable = 3;
    }

    // The nine saved values, 0..1, in protocol order.
    public sealed class MindVals
    {
        public const int Count = 9;
        public static readonly string[] Names = new string[] { "trust", "affection", "respect", "familiarity", "pride", "boldness", "trustfulness", "agreeableness", "forgiveness" };
        public float[] V;

        public MindVals() { V = new float[Count]; }
        public MindVals(float[] v) { V = (v == null) ? new float[Count] : (float[])v.Clone(); }   // length kept as given: Valid() refuses a wrong one

        public MindVals Clone() { return new MindVals(V); }

        // The indexes whose value differs by more than eps (a NaN counts as changed). A missing or wrong-length side changes all.
        public static List<int> Changed(MindVals a, MindVals b, float eps)
        {
            List<int> r = new List<int>();
            bool ok = a != null && b != null && a.V != null && b.V != null && a.V.Length == Count && b.V.Length == Count;
            for (int i = 0; i < Count; i++)
            {
                if (!ok || !(Math.Abs(a.V[i] - b.V[i]) <= eps)) r.Add(i);
            }
            return r;
        }

        public static bool Same(MindVals a, MindVals b, float eps) { return Changed(a, b, eps).Count == 0; }
    }

    // One entry of the saved event log. By is "her" or "you" (D-11: what the owner did in the Lab is marked as hers, never as Eva's).
    public sealed class MindEvent
    {
        public string At = "";
        public string By = "her";
        public string Kind = "";
        public string Text = "";
    }

    // The saved document (schema v1, SKELETON.md). Vals are her values now, Seed the card's values when the file was made.
    public sealed class MindDoc
    {
        public int V = 1;
        public string C = "";
        public string U = "";
        public int Rev = 0;
        public MindVals Vals = new MindVals();
        public bool Hold = false;
        public MindVals Seed = null;
        public string SeedHash = "";
        public List<MindEvent> Events = new List<MindEvent>();
        public string Saved = "";
        public string Run = "";           // 24 Nov (plan 01-09): only the session sidecar fills it (the chat run it was taken for); the main save leaves it empty
    }

    // Everything the store needs from the outside. The plugin binds Exists / Read / Write to the VaM file calls (all in try/catch
    // here), Parse / Format to its JSON codec (Parse returns null for text it cannot read), Now to the clock.
    // 23 Nov: plain delegate types rather than System.Func / System.Action fields. They were changed while hunting the VaM
    // compiler crash of that evening; the bisect then showed the enum was the cause, not these (see StoreState above). Either
    // form should work; these stay because they are the form that has now been loaded in VaM.
    public delegate bool MindExistsFn(string path);
    public delegate string MindReadFn(string path);
    public delegate void MindWriteFn(string path, string text);
    public delegate MindDoc MindParseFn(string text);
    public delegate string MindFormatFn(MindDoc doc);
    public delegate DateTime MindNowFn();

    public sealed class MindIO
    {
        public MindExistsFn Exists;
        public MindReadFn Read;
        public MindWriteFn Write;
        public MindParseFn Parse;
        public MindFormatFn Format;
        public MindNowFn Now;
    }

    // File names and the seed hash. Sanitising can make two different names alike ("Eva?" and "Eva_"), so the name also carries an
    // 8-hex FNV-1a hash of the RAW pair; the raw names are stored inside the file and checked on load (D-01).
    public static class MindNames
    {
        static string F2(float v) { return v.ToString("0.00", System.Globalization.CultureInfo.InvariantCulture); }

        // Only [A-Za-z0-9_-] survives, every other character becomes '_', runs of '_' collapse, cut to 24 characters, empty becomes "x".
        public static string Sanitize(string s)
        {
            if (s == null) return "x";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            for (int i = 0; i < s.Length && sb.Length < 24; i++)
            {
                char ch = s[i];
                bool ok = (ch >= 'a' && ch <= 'z') || (ch >= 'A' && ch <= 'Z') || (ch >= '0' && ch <= '9') || ch == '_' || ch == '-';
                char o = ok ? ch : '_';
                if (o == '_' && sb.Length > 0 && sb[sb.Length - 1] == '_') continue;
                sb.Append(o);
            }
            return sb.Length == 0 ? "x" : sb.ToString();
        }

        // FNV-1a, 32 bit, over the UTF-16 characters (offset 2166136261, prime 16777619).
        public static uint Fnv32(string s)
        {
            uint h = 2166136261u;
            if (s != null)
            {
                for (int i = 0; i < s.Length; i++)
                {
                    h ^= (uint)s[i];
                    h = unchecked(h * 16777619u);
                }
            }
            return h;
        }

        public static string Hex8(uint h) { return h.ToString("x8", System.Globalization.CultureInfo.InvariantCulture); }

        // vamrt_mind_<char>_<user>_<h8>.json - safe to join to a folder whatever the chat sends.
        public static string FileName(string c, string u)
        {
            string raw = (c == null ? "" : c) + "|" + (u == null ? "" : u);
            return "vamrt_mind_" + Sanitize(c) + "_" + Sanitize(u) + "_" + Hex8(Fnv32(raw)) + ".json";
        }

        // 'trust=0.75,affection=0.70,...' with 2-decimal invariant numbers: the text the seed hash is taken over.
        public static string SeedText(MindVals v)
        {
            if (v == null || v.V == null) return "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            for (int i = 0; i < MindVals.Count && i < v.V.Length; i++)
            {
                if (i > 0) sb.Append(",");
                sb.Append(MindVals.Names[i]).Append("=").Append(F2(v.V[i]));
            }
            return sb.ToString();
        }

        public static string SeedHash(MindVals v) { return Hex8(Fnv32(SeedText(v))); }
    }

    // One entry of the "Why did she do that?" box: when it happened, what it says, and whether the save file already holds it (a saved
    // event is shown from the file; a plain yes, or an event the file could not take, is shown from the session list until the chat ends).
    public sealed class MindShown
    {
        public DateTime At = DateTime.MinValue;
        public string Body = "";
        public bool Saved = false;
    }

    // 24 Nov (plan 01-10, AGN-08, D-09 to D-12): the words of the box, in the layout the owner chose. Pure text: no Unity, no clock of its own (the
    // caller passes the times), numbers always InvariantCulture. The box prints the reasons the script computed with the decision (the
    // record's why list) and never composes reasons of its own. A Lab action is the user's and is never worded as something she did or felt.
    public static class MindText
    {
        static readonly System.Globalization.CultureInfo Inv = System.Globalization.CultureInfo.InvariantCulture;
        public const int ReqMax = 60;           // the request is cut to this many characters (T-01-28), as the script cuts it
        public const int ReasonMax = 80;        // one reason
        public const int BodyMax = 700;         // one saved event as shown (a decision is about 250)
        const string Indent = "       ";       // 7 spaces: under the text after the stamp and two spaces ("19:42" + 2)

        static string F2(float v) { return v.ToString("0.00", Inv); }

        // +0.22 / -0.17; a score that rounds to nothing is +0.00 (never "-0.00")
        public static string Signed(float v)
        {
            if (float.IsNaN(v) || float.IsInfinity(v)) v = 0f;
            float r = (float)Math.Round((double)v, 2);
            if (r == 0f) r = 0f;
            return (r >= 0f ? "+" : "") + F2(r);
        }

        // control characters become spaces, runs of spaces collapse, the ends are trimmed, then the text is cut to max
        static string CleanText(string s, int max)
        {
            if (s == null) return "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            bool lastSpace = true;
            for (int i = 0; i < s.Length; i++)
            {
                char ch = s[i];
                if (ch < ' ' || ch == (char)127) ch = ' ';
                if (ch == ' ') { if (lastSpace) continue; lastSpace = true; }
                else lastSpace = false;
                sb.Append(ch);
            }
            string t = sb.ToString().Trim();
            if (t.Length > max) t = t.Substring(0, max).TrimEnd();
            return t;
        }

        public static string CleanReq(string s) { return CleanText(s, ReqMax); }

        static string MannerWords(string manner)
        {
            if (manner == "order") return "an order";
            if (manner == "shouted order") return "a shouted order";
            if (manner == "invitation") return "an invitation";
            if (manner == "request" || string.IsNullOrEmpty(manner)) return "a request";
            return "a " + CleanText(manner, 20);
        }

        // The body of one decision, lines joined by '\n': '"req" (manner[, shy gear])', then the outcome line, then the numbers and the
        // biggest reasons for a no or a not yet. The record's own words: out yes | reluctant | conditional | no; pushed; always (tier 0).
        public static string Decision(string req, string manner, string gear, string outcome, float will, float asks, float score, string[] why, bool pushed, bool always)
        {
            bool ordered = (manner == "order" || manner == "shouted order");
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            sb.Append("\"").Append(CleanReq(req)).Append("\" (").Append(MannerWords(manner));
            if (gear == "shy") sb.Append(", shy gear");
            sb.Append(")");
            string sum = F2(will) + " - " + F2(asks) + " = " + Signed(score);
            if (always) { sb.Append("\n-> YES  (always fine)"); return sb.ToString(); }
            if (outcome == "yes") { sb.Append("\n-> YES  (").Append(sum).Append(")"); return sb.ToString(); }
            if (outcome == "reluctant") { sb.Append("\n-> YES, reluctantly  (").Append(sum).Append(")"); return sb.ToString(); }
            if (outcome == "conditional") sb.Append(ordered ? "\n-> NOT YET. She wants to be asked properly:" : "\n-> NOT YET. She was not ready:");
            else sb.Append(pushed ? "\n-> NO. He pushed after a no:" : "\n-> NO. She was not willing enough:");
            sb.Append("\nwilling ").Append(F2(will)).Append(" - asks ").Append(F2(asks)).Append(" = ").Append(Signed(score));
            if (why != null)
            {
                List<string> rs = new List<string>();
                for (int i = 0; i < why.Length; i++)
                {
                    string r = CleanText(why[i], ReasonMax);
                    if (r.Length > 0) rs.Add(r);
                }
                for (int i = 0; i < rs.Count; i++)
                {
                    sb.Append(i == 0 ? "\nBiggest reasons: " : "\n").Append(rs[i]);
                    if (i < rs.Count - 1) sb.Append(",");
                }
            }
            return sb.ToString();
        }

        // 0.15.0 (plan 02-11, AGN-08, todo 2): the body of a refusal that came BEFORE the consent decision, because she has disengaged or
        // withdrawn from him: no willing, asks or score (nothing was weighed), and never worded as something he did. Lines joined by '\n':
        // '"req" (manner)', '-> NO. She has disengaged from him, so this was never weighed:', then 'Why: ' and the script's reasons in the
        // layout Decision uses. The wording is a draft for the owner (assumption A16): it lives here alone, so a change is one edit.
        public static string Refusal(string req, string manner, string stance, string[] why)
        {
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            sb.Append("\"").Append(CleanReq(req)).Append("\" (").Append(MannerWords(manner)).Append(")");
            string who;
            if (stance == "disengage") who = "She has disengaged from him";
            else if (stance == "withdrawn") who = "She has withdrawn from him";
            else who = "She is " + CleanText(stance, 20);
            sb.Append("\n-> NO. ").Append(who).Append(", so this was never weighed:");
            if (why != null)
            {
                List<string> rs = new List<string>();
                for (int i = 0; i < why.Length; i++)
                {
                    string r = CleanText(why[i], ReasonMax);
                    if (r.Length > 0) rs.Add(r);
                }
                for (int i = 0; i < rs.Count; i++)
                {
                    sb.Append(i == 0 ? "\nWhy: " : "\n").Append(rs[i]);
                    if (i < rs.Count - 1) sb.Append(",");
                }
            }
            return sb.ToString();
        }

        // the stamp and two spaces, then the body with 7 spaces before every following line
        public static string Entry(string stamp, string body)
        {
            string b = (body == null) ? "" : body.Replace("\r", "");
            return (stamp == null ? "" : stamp) + "  " + b.Replace("\n", "\n" + Indent);
        }

        // 'HH:mm' for today, 'd MMM HH:mm' for another day (InvariantCulture: a German machine must not turn Dec into Dez); a time that
        // could not be read (MinValue) shows --:--
        public static string Stamp(DateTime at, DateTime now)
        {
            if (at == DateTime.MinValue) return "--:--";
            if (at.Date == now.Date) return at.ToString("HH:mm", Inv);
            return at.ToString("d MMM HH:mm", Inv);
        }

        // the store's saved time "2026-11-23T10:00:05", or MinValue when it does not read
        public static DateTime ParseAt(string saved)
        {
            DateTime dt;
            if (string.IsNullOrEmpty(saved)) return DateTime.MinValue;
            if (DateTime.TryParseExact(saved, "yyyy-MM-dd'T'HH:mm:ss", Inv, System.Globalization.DateTimeStyles.None, out dt)) return dt;
            return DateTime.MinValue;
        }

        // How a saved event reads in the box. The user's entries (Lab actions, hold) read as the user's, whatever their text: it starts with
        // "you", or gets "you: " in front (T-01-29: never shown as something she did or felt). Her saved decision is its stored text; her
        // offence says what it is. An entry whose 'by' is neither is marked with "?" and shown as it is.
        public static string EventBody(MindEvent e)
        {
            if (e == null) return "";
            string t = CleanBody(e.Text);
            if (e.By == "you") return t.StartsWith("you ") ? t : "you: " + t;
            if (e.By == "her") return (e.Kind == "offence") ? "offence - " + t : t;
            return "? " + t;
        }

        // newlines stay (a decision has five lines); every other control character becomes a space; cut to BodyMax
        static string CleanBody(string s)
        {
            if (s == null) return "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            for (int i = 0; i < s.Length && sb.Length < BodyMax; i++)
            {
                char ch = s[i];
                if (ch == '\r') continue;
                if ((ch < ' ' && ch != '\n') || ch == (char)127) ch = ' ';
                sb.Append(ch);
            }
            return sb.ToString().Trim();
        }

        // the saved events as box entries, in the order they were saved, each marked Saved
        public static List<MindShown> FromEvents(List<MindEvent> events)
        {
            List<MindShown> r = new List<MindShown>();
            if (events == null) return r;
            for (int i = 0; i < events.Count; i++)
            {
                MindShown s = new MindShown();
                s.At = ParseAt(events[i].At); s.Body = EventBody(events[i]); s.Saved = true;
                r.Add(s);
            }
            return r;
        }

        // Two lists that are each oldest first become one, oldest first. On the same time the first list goes first (stable), so entries
        // that arrive together keep their order of arrival. Either may be null.
        public static List<MindShown> Merge(List<MindShown> older, List<MindShown> newer)
        {
            List<MindShown> r = new List<MindShown>();
            int a = 0, b = 0;
            int na = (older == null) ? 0 : older.Count, nb = (newer == null) ? 0 : newer.Count;
            while (a < na || b < nb)
            {
                if (b >= nb || (a < na && older[a].At <= newer[b].At)) r.Add(older[a++]);
                else r.Add(newer[b++]);
            }
            return r;
        }

        // D-10: the last max entries of a list that is oldest first, newest on top, a line of dashes between them (0.14.1, the owner 24 Nov)
        public const string BOX_LINE = "------------------------------";
        public static string Box(List<MindShown> items, DateTime now, int max)
        {
            if (items == null || max <= 0) return "";
            System.Text.StringBuilder sb = new System.Text.StringBuilder();
            int shown = 0;
            for (int i = items.Count - 1; i >= 0 && shown < max; i--)
            {
                if (shown > 0) sb.Append("\n").Append(BOX_LINE).Append("\n");
                sb.Append(Entry(Stamp(items[i].At, now), items[i].Body));
                shown++;
            }
            return sb.ToString();
        }
    }

    // The store: one per plugin. State says what a caller may do; only Loaded and Absent accept changes.
    public sealed class MindStore
    {
        public int State = StoreState.NotRequested;        // one of the StoreState constants
        public MindDoc Doc = null;            // the last valid document (null while Absent, NotRequested or Unreadable)
        public string Path = "";              // the main file; the second slot is Path + ".bak"
        public MindVals Seed = new MindVals();
        public string LastError = "";
        public bool FromBak = false;          // true when the document came from the .bak because the main file did not validate
        public string C = "";
        public string U = "";
        public bool SeedKnown = false;        // the last Load was given nine usable card values (a hello's seed); Reset also falls back on the file's own seed block

        readonly MindIO _io;
        string _lastGood = null;              // the text of the last document known to be valid on disk: goes into the .bak on the next write
        // plan 01-09: the session copy is taken once per chat run, and remembered across Load calls (a hello of the same run may Load again)
        bool _seenAny = false;                // TakeSession has been told a run
        string _seenRun = "";                 // the latest run it was told
        bool _sessionHave = false;            // a copy exists for that run
        int _undo = -1;                       // the pre-reset copy is usable: -1 not looked at yet, 0 no, 1 yes (read once per Load, kept current by Reset / UndoReset)

        public MindStore(MindIO io) { _io = io; }

        // Her values now: the document's when Loaded, the card's seed when Absent (no save yet). Null when NotRequested or
        // Unreadable: the values are unknown, and the seed there would pass for hers.
        public MindVals Current
        {
            get
            {
                if (State == StoreState.Loaded && Doc != null) return Doc.Vals;
                if (State == StoreState.Absent) return Seed;
                return null;
            }
        }

        public int Rev { get { return Doc != null ? Doc.Rev : 0; } }

        static string Join(string dir, string name)
        {
            if (string.IsNullOrEmpty(dir)) return name;
            char last = dir[dir.Length - 1];
            return (last == '/' || last == '\\') ? dir + name : dir + "/" + name;
        }

        // A document is trusted only if: version 1, the key inside is the pair asked for, rev >= 0, nine finite values in 0..1.
        public static bool Valid(MindDoc d, string c, string u)
        {
            if (d == null || d.V != 1 || d.Rev < 0) return false;
            if (d.C != c || d.U != u) return false;
            return ValuesOk(d.Vals);
        }

        // Nine finite values in 0..1 (used for a loaded document and for every set the store is asked to take).
        static bool ValuesOk(MindVals v)
        {
            if (v == null || v.V == null || v.V.Length != MindVals.Count) return false;
            for (int i = 0; i < MindVals.Count; i++)
            {
                float x = v.V[i];
                if (float.IsNaN(x) || float.IsInfinity(x) || x < 0f || x > 1f) return false;
            }
            return true;
        }

        // null = there is no file; "" = there is one that could not be read (it must never look like "no save yet")
        string ReadOne(string path)
        {
            try
            {
                if (!_io.Exists(path)) return null;
                string t = _io.Read(path);
                return t == null ? "" : t;
            }
            catch (Exception e)    // VaM may be reading the file right now: unknown is not absent, so it can never lead to a write
            {
                LastError = "cannot read " + path + ": " + e.Message;
                return "";
            }
        }

        MindDoc ParseValid(string text, string c, string u)
        {
            if (string.IsNullOrEmpty(text)) return null;
            MindDoc d = null;
            try { d = _io.Parse(text); }
            catch (Exception e) { LastError = "cannot parse: " + e.Message; d = null; }     // a torn file is expected, not an error to raise
            if (!Valid(d, c, u)) return null;
            if (d.Events == null) d.Events = new List<MindEvent>();
            return d;
        }

        // Reads the save for this pair. Never writes, however it goes. True when the store can take changes (Loaded or Absent).
        public bool Load(string dir, string c, string u, MindVals seed)
        {
            if (c != C || u != U) { _seenAny = false; _seenRun = ""; _sessionHave = false; }   // another pair: the run it remembered is not this one's
            C = c; U = u;
            Seed = (seed != null) ? seed.Clone() : new MindVals();
            SeedKnown = ValuesOk(seed);
            Path = Join(dir, MindNames.FileName(c, u));
            Doc = null; _lastGood = null; FromBak = false; LastError = ""; _undo = -1;
            State = StoreState.Unreadable;           // until proven otherwise: nothing below may leave a state that writes

            string main = ReadOne(Path);
            string bak = ReadOne(Path + ".bak");
            if (main == null && bak == null) { State = StoreState.Absent; return true; }   // nothing to lose; the file is made on the first real change

            MindDoc d = ParseValid(main, c, u);
            if (d != null)
            {
                Doc = d; _lastGood = main; State = StoreState.Loaded;
                return true;
            }
            string mainNote = (main == null) ? "no main file" : "main file not valid";
            d = ParseValid(bak, c, u);
            if (d != null)
            {
                Doc = d; _lastGood = bak; FromBak = true; State = StoreState.Loaded;
                LastError = mainNote + ", loaded from the .bak";
                return true;
            }
            LastError = "neither the main file nor the .bak is a valid save for this pair (" + mainNote + ")";
            return false;                            // Unreadable: never written over
        }

        // ---------------------------------------------------------------------------------------------- the write side (task 2)
        // Every change below works on a copy (Draft) and replaces Doc only after both files were written, so a failed write leaves
        // the store and the disk as they were. Only Loaded and Absent accept changes; nothing here ever writes while NotRequested
        // or Unreadable. This region only returns false and the reason: pushing a fresh block after a refusal is the plugin's job.

        public const int EventCap = 200;      // past this the oldest of HER entries go first; the user's are never dropped (D-11)
        public const float Eps = 0.0005f;     // a value counts as changed only when it moves by more than this

        public bool Hold { get { return Doc != null && Doc.Hold; } }

        bool CanChange() { return State == StoreState.Loaded || State == StoreState.Absent; }

        string Stamp()
        {
            DateTime t = (_io.Now != null) ? _io.Now() : DateTime.Now;
            return t.ToString("yyyy-MM-dd'T'HH:mm:ss", System.Globalization.CultureInfo.InvariantCulture);
        }

        static MindDoc CopyDoc(MindDoc d)
        {
            MindDoc n = new MindDoc();
            n.V = d.V; n.C = d.C; n.U = d.U; n.Rev = d.Rev;
            n.Vals = d.Vals.Clone();
            n.Hold = d.Hold;
            n.Seed = (d.Seed != null) ? d.Seed.Clone() : null;
            n.SeedHash = d.SeedHash;
            n.Saved = d.Saved;
            n.Run = d.Run;
            n.Events = new List<MindEvent>();
            if (d.Events != null)
            {
                for (int i = 0; i < d.Events.Count; i++) n.Events.Add(CopyEvent(d.Events[i]));
            }
            return n;
        }

        static MindEvent CopyEvent(MindEvent e)
        {
            MindEvent n = new MindEvent();
            n.At = e.At; n.By = e.By; n.Kind = e.Kind; n.Text = e.Text;
            return n;
        }

        // A copy to change. With no document yet (Absent) it is a new one made from the card's seed: the file is born carrying the
        // seed and its hash, and the values are the seed's until the change puts hers in (D-00c).
        MindDoc Draft()
        {
            if (Doc != null) return CopyDoc(Doc);
            MindDoc d = new MindDoc();
            d.V = 1; d.C = C; d.U = U; d.Rev = 0;
            d.Vals = Seed.Clone();
            d.Hold = false;
            d.Seed = Seed.Clone();
            d.SeedHash = MindNames.SeedHash(Seed);
            d.Events = new List<MindEvent>();
            return d;
        }

        static void AddTo(List<MindEvent> events, MindEvent e)
        {
            events.Add(e);
            while (events.Count > EventCap)
            {
                int drop = -1;
                for (int i = 0; i < events.Count; i++)
                {
                    if (events[i].By != "you") { drop = i; break; }
                }
                if (drop < 0) break;           // nothing but the user's entries is left: keep them all
                events.RemoveAt(drop);
            }
        }

        // The two-slot write: the last good text into the .bak first, then the new text into the main file, so a crash between the
        // two leaves one valid copy. The first write of a new save has no .bak to make. True when both writes went through.
        bool Save(MindDoc next) { return SaveCore(next, true); }

        // bumpRev false is for Record only (24 Nov, plan 01-10): a saved event keeps the file's rev, see Record.
        bool SaveCore(MindDoc next, bool bumpRev)
        {
            if (!CanChange()) return false;
            try
            {
                if (bumpRev) next.Rev = next.Rev + 1;
                next.Saved = Stamp();
                string text = _io.Format(next);
                if (string.IsNullOrEmpty(text)) { LastError = "the codec produced no text; nothing written"; return false; }
                if (_lastGood != null) _io.Write(Path + ".bak", _lastGood);
                _io.Write(Path, text);
                _lastGood = text;
            }
            catch (Exception e)    // a full disk or a file VaM holds open: the old save stays as it was, the caller is told
            {
                LastError = "write failed: " + e.Message;
                return false;
            }
            Doc = next; State = StoreState.Loaded; FromBak = false; LastError = "";
            return true;
        }

        // The store part of the script's set: accepted only when Loaded or Absent ("state"), the rev it carries is the file's rev
        // % 100 ("rev"), the nine values are valid ("values"), and hold is off or nothing would change ("hold"). A set that moves no
        // value by more than Eps is accepted and writes nothing ("same"). Otherwise it is applied and saved ("ok", or "io" when the
        // write failed and nothing changed).
        public bool ApplySet(int rev100, MindVals v, out string why)
        {
            why = "state";
            if (!CanChange()) return false;
            if (rev100 != Rev % 100) { why = "rev"; return false; }
            if (!ValuesOk(v)) { why = "values"; return false; }
            if (MindVals.Same(Current, v, Eps)) { why = "same"; return true; }
            if (Hold) { why = "hold"; return false; }
            MindDoc next = Draft();
            next.Vals = v.Clone();
            if (!Save(next)) { why = "io"; return false; }
            why = "ok";
            return true;
        }

        // The user's slider set in the Lab. Applied even with hold on (D-07: hold freezes the nine values against the chat, the
        // sliders still work), logged as an event BY THE USER, never as something she did or felt (D-11), and it bumps the rev so a
        // script set made before it is refused. A set that changes nothing writes nothing and adds no event.
        public bool LabSet(MindVals v, string text)
        {
            if (!CanChange() || !ValuesOk(v)) return false;
            if (MindVals.Same(Current, v, Eps)) return true;
            MindDoc next = Draft();
            next.Vals = v.Clone();
            MindEvent e = new MindEvent();
            e.At = Stamp(); e.By = "you"; e.Kind = "lab_set"; e.Text = (text == null) ? "" : text;
            AddTo(next.Events, e);
            return Save(next);
        }

        // Hold on or off. A change saves once; turning it to the value it already has changes and writes nothing.
        // 24 Nov (D-20, the owner): the switch is the user's event, written in the SAME save as the hold, like the other Lab actions: by "you",
        // kind hold_on or hold_off (the kind names are this plan's choice; logging OFF as well is for symmetry, so the log always shows
        // when a hold ended). It goes through the same capped add as LabSet's, so none of the user's entries is ever dropped.
        public bool SetHold(bool on)
        {
            if (!CanChange()) return false;
            if (Hold == on) return true;
            MindDoc next = Draft();
            next.Hold = on;
            MindEvent e = new MindEvent();
            e.At = Stamp(); e.By = "you"; e.Kind = on ? "hold_on" : "hold_off";
            e.Text = on ? "you turned hold on: chat changes to her nine saved values are refused"
                        : "you turned hold off: the chat can change her nine saved values again";
            AddTo(next.Events, e);
            return Save(next);
        }

        // Adds one entry to the saved event log (with the cap above) and saves. The entry is copied; an empty At gets the time.
        public bool AddEvent(MindEvent e)
        {
            if (e == null || !CanChange()) return false;
            MindDoc next = Draft();
            MindEvent n = CopyEvent(e);
            if (string.IsNullOrEmpty(n.At)) n.At = Stamp();
            AddTo(next.Events, n);
            return Save(next);
        }

        // 24 Nov (plan 01-10, D-11, D-19, the owner): the one door for what the script reports (a no, a not yet, a pushed order, an offence).
        // The entry is added and saved AT ONCE, with the same capped add and the same two-slot write as AddEvent, and with two differences:
        //  * It may make the file. With no save yet (Absent) the file is born carrying the card's values as hers plus this event, rev 0. This
        //    narrows D-00c by the owner's decision of 24 Nov (D-19): besides Reset, the first value change and the first hold, the first saved
        //    event may now write the card's values as hers. A load, a late load and a failed load still never write, and an Unreadable or
        //    NotRequested store is never written (false, nothing changed). It also needs the card's values (the hello's seed): with none
        //    known it would write zeros as hers, so it is refused.
        //  * It does NOT move the rev. The script counts only its own accepted sets (relCommit in mood62.js: "a set the Face accepts moves
        //    its rev by one"); an event that moved the rev would get the script's next set, often in the same turn, refused ("rev"), and the
        //    answer block would make the script take back the file's values and lose her change of that turn. AddEvent, ApplySet, LabSet
        //    and SetHold keep moving it: they are the Lab's and the script's own writes, and the other side is told (a block) when they happen.
        // A plain yes or a reluctant yes is never saved (D-11): it is shown in the box and no more.
        public bool Record(MindEvent e)
        {
            if (e == null || !CanChange()) return false;
            if (e.Kind == "yes" || e.Kind == "reluctant") { LastError = "a plain yes is shown but never saved"; return false; }
            if (State == StoreState.Absent && !SeedKnown) { LastError = "the card values are not known yet: an event cannot make the file"; return false; }
            MindDoc next = Draft();
            MindEvent n = CopyEvent(e);
            if (string.IsNullOrEmpty(n.At)) n.At = Stamp();
            AddTo(next.Events, n);
            return SaveCore(next, false);
        }

        // ------------------------------------------------------------------------------ the safety net (plan 01-09, 24 Nov)
        // D-14: a copy of her nine values from the moment a chat run began; D-15, D-16: reset to the card with a copy of what was there;
        // MIND-03: a save that cannot be read is left only through Reset, and the broken files are kept. The copies are sidecars beside the
        // save, never inside it: <save>.session.json, <save>.prereset.json, <save>.broken-<stamp> and <save>.bak.broken-<stamp>. They are
        // MindDoc texts written with io.Format and read with io.Parse plus Valid() for the same pair, so a sidecar of another pair, a torn
        // one or one with a value out of range is simply "no copy". No move or delete call is used (only Exists / Read / Write are proven):
        // a copy that is no longer wanted is overwritten with the one line below, which no Parse accepts.
        // D-00c stays literal: nothing here writes the card's values as hers except Reset. Every write goes through Save() (the two-slot
        // write) except the sidecars, and a failed write returns false and changes nothing.
        const string NoCopy = "no copy: this file was used up or could not be made";

        public string SessionPath { get { return Path + ".session.json"; } }
        public string PreResetPath { get { return Path + ".prereset.json"; } }

        // A sidecar for THIS pair, or null: no file, a torn or unreadable one, another pair's, values out of range. Reads only.
        MindDoc ReadSidecar(string path)
        {
            string t = ReadOne(path);
            if (string.IsNullOrEmpty(t)) return null;
            return ParseValid(t, C, U);
        }

        // The card's values for a reset: today's card (the hello's seed) when there is one, else the seed block the file was made with.
        MindVals CardSeed()
        {
            if (SeedKnown) return Seed.Clone();
            if (Doc != null && Doc.Seed != null && ValuesOk(Doc.Seed)) return Doc.Seed.Clone();
            return null;
        }

        // "(10:42)" from a saved time "2026-11-23T10:42:07", or "" when it does not look like one
        static string ClockOf(string saved)
        {
            if (saved == null || saved.Length < 16 || saved[10] != 'T') return "";
            return " (" + saved.Substring(11, 5) + ")";
        }

        // D-14: the copy of her nine values taken once per chat run (the mood script's run token), Loaded only. Writes exactly one file,
        // the session sidecar, and never the main save: starting a chat must not rewrite her save. A save that does not exist yet (Absent)
        // or cannot be read (Unreadable) at the start of a run means this run has no copy for good: a copy taken later would hold values
        // the chat already changed. True when a copy exists for this run (new or already there); a failed write returns false and the next
        // call tries again.
        public bool TakeSession(string run)
        {
            if (run == null) run = "";
            if (State == StoreState.NotRequested) return false;
            if (_seenAny && _seenRun == run) return _sessionHave;
            if (State != StoreState.Loaded || Doc == null)
            {
                _seenAny = true; _seenRun = run; _sessionHave = false;
                return false;
            }
            MindDoc old = ReadSidecar(SessionPath);
            if (old != null && old.Run == run)           // a plugin that was reloaded in the middle of this chat
            {
                _seenAny = true; _seenRun = run; _sessionHave = true;
                return true;
            }
            try
            {
                MindDoc copy = new MindDoc();
                copy.V = 1; copy.C = C; copy.U = U; copy.Rev = Doc.Rev;
                copy.Vals = Doc.Vals.Clone();
                copy.Hold = Doc.Hold;
                copy.Run = run;
                copy.Saved = Stamp();
                string text = _io.Format(copy);
                if (string.IsNullOrEmpty(text)) { LastError = "the codec produced no text; no session copy made"; return false; }
                _io.Write(SessionPath, text);
            }
            catch (Exception e)
            {
                LastError = "session copy failed: " + e.Message;
                return false;
            }
            _seenAny = true; _seenRun = run; _sessionHave = true;
            return true;
        }

        // D-14: puts her nine values back to the session copy, saved at once, logged as the user's (kind "restore"). why: "state"
        // (NotRequested or Unreadable), "no session copy" (none for this pair, a torn one, or one of an earlier run: this chat began
        // without a save, the owner 2026-11-22: only Reset writes the card values), "same" (already as at the start: true, nothing written),
        // "io", "ok". Hold stays as it is.
        public bool RestoreSession(out string why)
        {
            why = "state";
            if (!CanChange()) return false;
            MindDoc side = ReadSidecar(SessionPath);
            if (side == null || (_seenAny && side.Run != _seenRun)) { why = "no session copy"; return false; }
            if (MindVals.Same(Current, side.Vals, Eps)) { why = "same"; return true; }
            MindDoc next = Draft();
            next.Vals = side.Vals.Clone();
            MindEvent e = new MindEvent();
            e.At = Stamp(); e.By = "you"; e.Kind = "restore";
            e.Text = "you restored the start of this session" + ClockOf(side.Saved);
            AddTo(next.Events, e);
            if (!Save(next)) { why = "io"; return false; }
            why = "ok";
            return true;
        }

        // True while a usable pre-reset copy exists for this pair. Read once per Load, then kept current by Reset and UndoReset.
        public bool UndoAvailable
        {
            get
            {
                if (State == StoreState.NotRequested) return false;
                if (_undo < 0) _undo = (ReadSidecar(PreResetPath) != null) ? 1 : 0;
                return _undo == 1;
            }
        }

        string StampFile()
        {
            DateTime t = (_io.Now != null) ? _io.Now() : DateTime.Now;
            return t.ToString("yyyyMMdd-HHmmss", System.Globalization.CultureInfo.InvariantCulture);
        }

        // null = there is no such file; an exception = it exists and cannot be read (it then cannot be kept aside either)
        string ReadAside(string path)
        {
            if (!_io.Exists(path)) return null;
            string t = _io.Read(path);
            return t == null ? "" : t;
        }

        // a name that does not exist yet: the wanted one, else with -2, -3 ... (a broken file is never written over)
        string FreeName(string wanted)
        {
            if (!_io.Exists(wanted)) return wanted;
            for (int n = 2; n < 100; n++)
            {
                string c = wanted + "-" + n;
                if (!_io.Exists(c)) return c;
            }
            throw new Exception("no free name for " + wanted);
        }

        MindEvent ResetEvent()
        {
            MindEvent e = new MindEvent();
            e.At = Stamp(); e.By = "you"; e.Kind = "reset";
            e.Text = "you reset " + C + " to her card";
            return e;
        }

        // D-15, D-16, MIND-03: reset to the card. The ONLY thing that writes the card's values as hers (D-00c). First the values from
        // before go into the pre-reset copy (the whole document, events included, so Undo can bring everything back), then the nine values
        // become the card's, hold is kept as it was, the event log is cleared to one entry (by "you", kind "reset"), and the two-slot
        // write saves it. Unreadable is left only here: both broken files are put aside first, then a fresh document is made from the card.
        // why: "state" (NotRequested), "no seed" (no card values known: start a chat first), "io", "ok".
        public bool Reset(out string why)
        {
            why = "state";
            if (State == StoreState.NotRequested) return false;
            MindVals card = CardSeed();
            if (card == null) { why = "no seed"; return false; }
            if (State == StoreState.Unreadable) return ResetUnreadable(card, out why);

            MindDoc cur = Draft();
            try
            {
                MindDoc pre = CopyDoc(cur);
                pre.Run = "";
                pre.Saved = Stamp();
                string text = _io.Format(pre);
                if (string.IsNullOrEmpty(text)) { LastError = "the codec produced no text; nothing reset"; why = "io"; return false; }
                _io.Write(PreResetPath, text);
            }
            catch (Exception e)
            {
                LastError = "the copy before the reset could not be written: " + e.Message;
                why = "io";
                return false;
            }
            MindDoc next = CopyDoc(cur);
            next.Vals = card.Clone();
            next.Seed = card.Clone();
            next.SeedHash = MindNames.SeedHash(card);
            next.Events = new List<MindEvent>();
            AddTo(next.Events, ResetEvent());
            if (!Save(next)) { why = "io"; _undo = -1; return false; }
            _undo = 1;
            why = "ok";
            return true;
        }

        bool ResetUnreadable(MindVals card, out string why)
        {
            why = "io";
            string mainText, bakText;
            try
            {
                mainText = ReadAside(Path);
                bakText = ReadAside(Path + ".bak");
            }
            catch (Exception e)
            {
                LastError = "the broken save cannot be read, so it cannot be kept aside: " + e.Message;
                return false;
            }
            try
            {
                string stamp = StampFile();
                if (mainText != null) _io.Write(FreeName(Path + ".broken-" + stamp), mainText);
                if (bakText != null) _io.Write(FreeName(Path + ".bak.broken-" + stamp), bakText);
                // her values from before are unknown, so there is nothing to copy; an older copy must not be undoable onto this new save
                if (_io.Exists(PreResetPath)) _io.Write(PreResetPath, NoCopy);
            }
            catch (Exception e)
            {
                LastError = "the broken save could not be kept aside: " + e.Message;
                return false;
            }
            _undo = 0;
            MindDoc d = new MindDoc();
            d.V = 1; d.C = C; d.U = U; d.Rev = 0;
            d.Vals = card.Clone();
            d.Hold = false;
            d.Seed = card.Clone();
            d.SeedHash = MindNames.SeedHash(card);
            d.Events = new List<MindEvent>();
            AddTo(d.Events, ResetEvent());
            int was = State;
            State = StoreState.Absent;        // Save() writes only from Loaded or Absent; a failed write puts it back
            _lastGood = null;                 // nothing valid to keep as the .bak
            if (!Save(d)) { State = was; Doc = null; return false; }
            why = "ok";
            return true;
        }

        // Brings back the values from before the last reset (and the event log with them: the reset entry and anything since stay, in
        // order), saved at once, logged as the user's (kind "undo_reset"). The copy is then used up. Hold stays as it is.
        // why: "state", "no reset copy", "io", "ok".
        public bool UndoReset(out string why)
        {
            why = "state";
            if (!CanChange()) return false;
            MindDoc pre = ReadSidecar(PreResetPath);
            if (pre == null) { why = "no reset copy"; _undo = 0; return false; }
            MindDoc next = Draft();
            List<MindEvent> merged = new List<MindEvent>();
            if (pre.Events != null) { for (int i = 0; i < pre.Events.Count; i++) AddTo(merged, CopyEvent(pre.Events[i])); }
            for (int i = 0; i < next.Events.Count; i++) AddTo(merged, CopyEvent(next.Events[i]));
            MindEvent e = new MindEvent();
            e.At = Stamp(); e.By = "you"; e.Kind = "undo_reset"; e.Text = "you undid the reset";
            AddTo(merged, e);
            next.Vals = pre.Vals.Clone();
            next.Events = merged;
            if (!Save(next)) { why = "io"; return false; }
            try { _io.Write(PreResetPath, NoCopy); _undo = 0; }
            catch (Exception ex) { LastError = "the copy could not be marked used up: " + ex.Message; _undo = -1; }   // the undo itself is done
            why = "ok";
            return true;
        }
    }
    // ---- END MindStore ----

    // The five pages of the plugin panel (0.12, D-17). Int constants in a static class, never an enum: an enum declaration crashed VaM's
    // own compiler on 23 Nov (probe 02, vam/test/csharp6_lint.sh rule "enum"). Names are the labels of the five tab buttons, in order.
    // It sits outside the MindStore region on purpose: the region is the Unity-free code that vam/test/store_test.sh compiles alone.
    public static class FaceTabs
    {
        public const int Face = 0;
        public const int Mood = 1;
        public const int Rel = 2;
        public const int Contact = 3;
        public const int Setup = 4;
        public const int Count = 5;
        public static readonly string[] Names = { "Face", "Mood Lab", "Relationship Lab", "Contact", "Setup and tests" };
    }

    // The codec the plugin binds to MindIO (plan 01-06). It needs SimpleJSON, so it sits outside the Unity-free region above and
    // outside what store_test.sh compiles. Numbers are written as InvariantCulture strings with 4 decimals and read back with
    // float.TryParse(..., InvariantCulture): a decimal-comma Windows must not corrupt her values (Pitfall 11).
    // Parse returns null for anything it cannot trust (not JSON, no closing brace, a missing key, a bad number); the store then falls
    // back to the .bak or calls the save Unreadable. Format refuses to hand back text that does not read back to the same values.
    public static class MindJson
    {
        static readonly System.Globalization.CultureInfo Inv = System.Globalization.CultureInfo.InvariantCulture;
        static string N4(float v) { return v.ToString("0.0000", Inv); }

        static bool Has(JSONClass o, string k) { return o != null && o.HasKey(k); }

        static bool ReadInt(JSONClass o, string k, out int i)
        {
            i = 0;
            return Has(o, k) && int.TryParse(o[k].Value, System.Globalization.NumberStyles.Integer, Inv, out i);
        }

        static bool ReadVals(JSONClass o, int from, int count, float[] into)
        {
            if (o == null) return false;
            for (int i = 0; i < count; i++)
            {
                float f;
                string k = MindVals.Names[from + i];
                if (!Has(o, k) || !float.TryParse(o[k].Value, System.Globalization.NumberStyles.Float, Inv, out f)) return false;
                if (float.IsNaN(f) || float.IsInfinity(f)) return false;
                into[from + i] = f;
            }
            return true;
        }

        static JSONClass ObjOf(JSONClass o, string k) { return Has(o, k) ? o[k].AsObject : null; }

        static string StrOf(JSONClass o, string k) { return Has(o, k) ? o[k].Value : ""; }

        static JSONClass ValsToJson(MindVals v, int from, int count)
        {
            JSONClass o = new JSONClass();
            for (int i = 0; i < count; i++) o[MindVals.Names[from + i]] = new JSONData(N4(v.V[from + i]));
            return o;
        }

        // text -> document, or null
        public static MindDoc Parse(string text)
        {
            try
            {
                if (string.IsNullOrEmpty(text)) return null;
                if (!text.TrimEnd().EndsWith("}")) return null;          // a torn write: SimpleJSON would still hand back half an object
                JSONNode root = JSON.Parse(text);
                JSONClass o = (root != null) ? root.AsObject : null;
                if (o == null) return null;
                MindDoc d = new MindDoc();
                int v, rev;
                if (!ReadInt(o, "v", out v) || !ReadInt(o, "rev", out rev)) return null;
                if (!Has(o, "c") || !Has(o, "u") || !Has(o, "hold") || !Has(o, "saved")) return null;
                d.V = v; d.Rev = rev;
                d.C = o["c"].Value; d.U = o["u"].Value;
                string h = o["hold"].Value.ToLower();
                d.Hold = (h == "true" || h == "1");
                d.Saved = o["saved"].Value;
                float[] vals = new float[MindVals.Count];
                if (!ReadVals(ObjOf(o, "rel"), 0, 4, vals) || !ReadVals(ObjOf(o, "per"), 4, 5, vals)) return null;
                d.Vals = new MindVals(vals);
                JSONClass seed = ObjOf(o, "seed");
                if (seed != null)
                {
                    float[] sv = new float[MindVals.Count];
                    if (ReadVals(ObjOf(seed, "rel"), 0, 4, sv) && ReadVals(ObjOf(seed, "per"), 4, 5, sv)) d.Seed = new MindVals(sv);
                }
                d.SeedHash = StrOf(o, "seedHash");
                d.Run = StrOf(o, "run");          // 24 Nov (plan 01-09): only the session sidecar has one
                d.Events = new List<MindEvent>();
                if (Has(o, "events"))
                {
                    JSONArray a = o["events"].AsArray;
                    if (a != null)
                    {
                        for (int i = 0; i < a.Count; i++)
                        {
                            JSONClass e = a[i].AsObject;
                            if (e == null) continue;
                            MindEvent ev = new MindEvent();
                            ev.At = StrOf(e, "at"); ev.By = StrOf(e, "by"); ev.Kind = StrOf(e, "kind"); ev.Text = StrOf(e, "text");
                            d.Events.Add(ev);
                        }
                    }
                }
                return d;
            }
            catch (Exception) { return null; }       // anything unreadable is "not a save": the store tries the .bak
        }

        // document -> text (readable, one key per line), or null when the text would not read back to the same values
        public static string Format(MindDoc d)
        {
            try
            {
                if (d == null || d.Vals == null || d.Vals.V == null || d.Vals.V.Length != MindVals.Count) return null;
                JSONClass o = new JSONClass();
                o["v"] = new JSONData(d.V.ToString(Inv));
                o["c"] = new JSONData(d.C);
                o["u"] = new JSONData(d.U);
                o["rev"] = new JSONData(d.Rev.ToString(Inv));
                o["rel"] = ValsToJson(d.Vals, 0, 4);
                o["per"] = ValsToJson(d.Vals, 4, 5);
                o["hold"] = new JSONData(d.Hold ? "true" : "false");
                if (d.Seed != null && d.Seed.V != null && d.Seed.V.Length == MindVals.Count)
                {
                    JSONClass s = new JSONClass();
                    s["rel"] = ValsToJson(d.Seed, 0, 4);
                    s["per"] = ValsToJson(d.Seed, 4, 5);
                    o["seed"] = s;
                }
                o["seedHash"] = new JSONData(d.SeedHash == null ? "" : d.SeedHash);
                if (!string.IsNullOrEmpty(d.Run)) o["run"] = new JSONData(d.Run);   // the main save never has one, so its text is as it was before 0.13
                JSONArray ev = new JSONArray();
                if (d.Events != null)
                {
                    for (int i = 0; i < d.Events.Count; i++)
                    {
                        JSONClass e = new JSONClass();
                        e["at"] = new JSONData(d.Events[i].At == null ? "" : d.Events[i].At);
                        e["by"] = new JSONData(d.Events[i].By == null ? "" : d.Events[i].By);
                        e["kind"] = new JSONData(d.Events[i].Kind == null ? "" : d.Events[i].Kind);
                        e["text"] = new JSONData(d.Events[i].Text == null ? "" : d.Events[i].Text);
                        ev.Add(e);
                    }
                }
                o["events"] = ev;
                o["saved"] = new JSONData(d.Saved == null ? "" : d.Saved);
                string text = o.ToString("  ");
                // the guard: a codec bug must never put an unreadable file on disk (the store treats null as "nothing written")
                MindDoc back = Parse(text);
                if (back == null || back.C != d.C || back.U != d.U || back.Rev != d.Rev || back.Hold != d.Hold || back.Run != (d.Run == null ? "" : d.Run)) return null;
                if (back.Events.Count != (d.Events == null ? 0 : d.Events.Count)) return null;
                for (int i = 0; i < MindVals.Count; i++) if (Math.Abs(back.Vals.V[i] - d.Vals.V[i]) > 0.00006f) return null;
                return text;
            }
            catch (Exception) { return null; }
        }
    }
}
