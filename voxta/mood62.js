import { chat } from "@voxta";
console.log("MOOD script v64 loaded: a refusal because she has disengaged or withdrawn now has its own entry in the 'Why did she do that?' box (never weighed, with its reasons); the same request in the same state always gets the same decision (no chance roll), every decision is kept as a record (chat variable consent_last) with its reasons in words, and the CONSENT line shows the five personality values and cannot be forged through his words; her relationship and personality are kept by VaMRT_Face per character + user and loaded at the start of each chat (MIND lines); nothing is saved until the load has happened; Lab values apply before the next decision and become that value's new starting point; hold freezes the nine saved values; each decision and each costly offence goes to the Relationship Lab's \"Why did she do that?\" box (and the refusals and offences are saved in a dated event log, once the save is loaded); v62: shy start and two gears decided by code (GEAR lines: ease starts at 0.35 each chat, confident from 0.60), and a request is decided BEFORE she answers from mood + her feelings about him + her personality (CONSENT lines), so she never says no and does it anyway; v61: voice style tags OFF (voiceHints false) - DeepSeek wrote <Playful>, a bare whispering or the tag alone, and Voxta spoke them or had nothing to speak; v60: the voice instruction says the tag and her first words go on one line (a reply that was only <warm> had no text to speak and the chat hung); v59: the script no longer turns Advanced Colliders off before each movement request (collidersOff flag, default false); v58: the voice line comes FIRST in the mood context and is never cut off (it was the last clause and the 1300-char cap was clipping it mid-sentence; she spoke flat at arousal 1.0), the reply is checked for the tag and the result logged (MOOD voice: ...), the action descriptions invite the model to call perform_action whenever her own words imply her body doing something; v57: \"make me yours\" is no longer read as a refusal (that slow-cooked her into guarded and \"I'm not comfortable, stop\" at 15:03), a repeated reply is caught and her next line told to move on, the peak move rotates per reply; v56: a place she names out loud becomes a move (bed / couch / chair, lies or sits), approaches are slow or seductive rather than bouncy, one voice style per reply (moaning only while touched), the peak-arousal move rotates and she is told not to repeat her stock lines; v55: initiative - when her line carries desire she steps close to him on her own, and at peak arousal she sheds a piece herself (probability climbs with arousal, one piece at a time, her next line knows); v54: her own undressing follows her arousal (a nudge from 0.7, a strong lean from 0.85; her choice, said in her own words, the wardrobe acts on them); v53: the mood line is written for a speech-only character (it comes through in what she says; no more \"show it in body language, never announce it\", which the system prompt made impossible), peaks outrank her usual reserve; v52: peak arousal and peak tiredness / energy no longer contradict each other in the context; v51: the Face plugin's mood decay slider and lock reach the script as flags (ml_dkNN, ml_lock); v50: the ends of the scales speak louder (arousal 0.85+ = she wants him now and steers toward sex; irritation 0.85+ seething; hurt 0.85+ close to tears; energy 0.85+ buzzing / 0.15- exhausted; comfort 0.15- back off; warmth 0.85+ adoring); v49: the scenario text and every script line use the names from the chat (a cloned character is no longer called Ava), the scenario text no longer describes her personality (that is the card's job); v48: the Mood Lab talks through Voxta flags (ml_set + ml_w06 ...), nothing in the chat history any more; the typed 'mood test ...' line still works; v47: no transition line for relaxed <-> flirty (only jumps into or out of guarded / withdrawn / furious get one); v46: a Mood Lab jump to another stance gives the model a transition line for her next two replies (she lets the old mood go instead of continuing the argument from the history); v45: Mood Lab presses arrive with the next real message (Voxta holds /noreply lines), the last press wins and the commands are cut out of the text before the mood weighs his words; v44: numeric mood test (mood test w=.. i=.. e=.. c=.. h=.. a=..); v43: speech in asterisks is not a stage direction (\"** Oh yes **\" and first-person lines are left alone); v42: the face channel (VaMRT_Face gets the six mood axes as \"Mood\", her *face cues* as \"Face Cue\", speech as \"Speaking\"); v41: her own *stage directions* move her (NARR: walks to scene objects or to Alex with the manner she gave, postures in the imperative; face/voice logged only); \"get on your knees\" is a request; v40: the event lines are stage directions, never spoken (a standing rule for the model); an event-driven turn counts as an unnamed touch instead of a guessed thigh touch; v39: no sample sentence in the voice hint (she was repeating it); v38: firm voice hints in strong states, per-sentence tags (Voxta voices each sentence on its own); v37: test presets (say 'mood test cold/hurt/furious/warm/aroused/tired/reset'), the 'fond of' line no longer flickers; v36: voice hints back on, mapped to the ElevenLabs voice's styles (warm, playful, whispering, cold, angry, sad, tired...); v35: the wardrobe follows her own word ('I'll remove my skirt') and 'pick another piece to remove'; v34: voice style tags off by default (Ava's voice expresses nothing, so they only leaked into her lines); v33: the mood drives E-Motion's face through its real levers (smile ceiling/offset, valence and arousal speed, mood degrade, expression chance, breathing); v32: her own anger is heard (accusations, 'not cool', 'the hell'), a heated message of his counts, a stale 'she says' expires; v31: compliments warm her but do not arouse her (desire, touch and intimacy do); arousal holds while the moment is intimate and fades fast when it is not; a lively / mellow / charged line so a good mood shows too; optional Valence/Arousal push to E-Motion (emotionMood)");
// ===================== MOOD CORE v2 =====================
// Character state kept by CODE, not by the model. The model only ever sees a tiny, rarely-changing text.
//
//  layers:   1) six mood axes with decay          (fast, minutes)
//            2) a small ledger of recent events    (slow, ~20 min half-life) - explains WHY she feels it
//            3) a stance derived from the above    (engage / playful / guarded / withdrawn / disengage)
//  outputs:  a) ONE short context line for the model (hard capped, empty when nothing is going on)
//            b) E-Motion sliders
//            c) chat 'mood_stance' for the action scripts (movement policy)
//
// TOKEN BUDGET: the injected text is built from fixed phrases, picks at most stance + one reason + one tiredness
// clause, is capped at MOOD_CFG.maxContextChars, and only changes when the stance or a flag changes (hysteresis),
// so the model's prompt cache stays valid and the context cannot grow or drift. Numbers are never shown to the model.
const MOOD_CFG = {
  // where she settles when nothing is happening (warmth -1..1, the others 0..1)
  baseline: { warmth: 0.25, irritation: 0.0, energy: 0.5, comfort: 0.8, hurt: 0.0, arousal: 0.1 },
  // how slowly each feeling fades, in seconds (bigger = lingers longer). hurt lingers longest.
  tau: { warmth: 600, irritation: 300, energy: 300, comfort: 420, hurt: 1200, arousal: 240 },
  // the moment: how intimate things are right now (touch, desire, undressing, intimate talk raise it; it fades over ~15 minutes).
  // Arousal settles toward baseline + heatLift * heat and fades slowly while the moment is intimate, fast when it is not.
  heatTau: 900, heatLift: 0.45, heatHold: 1500,
  // ledger: how many events are remembered, how fast they fade (seconds, half-life), and when one is worth mentioning
  ledgerMax: 6, ledgerHalfLife: 1200, ledgerDrop: 0.1, reasonOn: 0.35, reasonOff: 0.2,
  // stance hysteresis: once in a stance, it takes this much less to stay in it
  stanceMargin: 0.08,
  // the body (motion prompter) is told of a stance/energy change at most this often, seconds
  bodyCooldown: 15,
  // her own tone feeds back: a snap of hers while she was fine raises irritation, but never past this on its own (no spiral);
  // kind words of hers raise warmth, never past selfWarmCap
  selfIrritationCap: 0.45, selfWarmCap: 0.6,
  // rapport: a slow memory of how the two of them get on, within this chat; it moves her warmth and comfort baselines
  rapportStep: 0.015, rapportHit: 0.04, rapportWarmth: 0.3, rapportComfort: 0.1,
  // when the user has said nothing for this long (seconds) she notices, and says so once when he is back
  waitingAfter: 240, waitingLong: 900,
  // explicit, vulgar language is hers to use only when the moment is like that (arousal at least this), never as a default
  explicitAt: 0.45,
  // the model never receives more than this many characters of mood text
  maxContextChars: 1700,   // v58: 1300 was clipping the tail; the voice line now leads and the body is what gets trimmed
  // E-Motion: put the plugin's id here (as shown in VaM's plugin list, e.g. 'plugin#3_VRAdultFun.E-Motion').
  // While emotionLive is false nothing is sent; the log only says what would be sent.
  emotionPlugin: 'plugin#8_VRAdultFun.EmotionEngine',
  emotionAtom: 'Person',
  emotionLive: false,      // E-Motion is replaced by VaMRT_Face (v42); set true again only if E-Motion is back on the atom
  // VaMRT_Face (v42): the plugin id as the BVH Player's "Plugin IDs" box shows it (e.g. 'plugin#3_VaMRT.VaMRT_Face'). It receives the six
  // mood axes ("Mood"), her own face cues from her *stage directions* ("Face Cue") and whether she is speaking ("Speaking").
  facePlugin: 'plugin#3_VaMRT.VaMRT_Face',
  faceLive: true,
  // E-Motion's Valence/Arousal are OUTPUTS of its own engine (overwritten every frame: EmotionEngine.cs line 2651), so they cannot be
  // set from here. What can: the levers its engine runs on. emotionFace pushes them from the mood - how much she may smile and
  // whether the corners of her mouth sit up or down, how readily she brightens or gets excited, how fast a good mood drains,
  // how often her expression changes, how she breathes. E-Motion has no unhappy faces of its own; "cross" here means: no smile,
  // mouth corners down, brightness drains fast, fewer expression changes, no eye contact.
  emotionFace: true,
  // the "Voice: begin every reply with <whispering>" line. Only useful when the character's voice has expressions set up in
  // Voxta; the 2 Nov log says "Voice Voxta_F_Liberty.wav of Ava expresses nothing", so the tags did nothing except leak into her
  // spoken text ("[thrilled] Hm, good question"). Set true once the voice has expressions.
  voiceHints: false,   // v61: off for DeepSeek V3.2 - it wrote the tag alone, as a bare word, or capitalised (<Playful>), and each one was spoken or hung the chat
  // the styles the voice offers (from the Voxta log line "Voice ... of Ava can express: ..."); a hint names only one of these
  voiceStyles: ['happy', 'playful', 'warm', 'sad', 'nervous', 'angry', 'cold', 'tired', 'curious', 'gasp', 'sigh', 'laughs', 'whispering', 'moaning', 'painfully', 'whiny', 'resigned tone', 'timidly'],
  // when she says she is leaving ("I'm going to my room"), her body walks away too; at most once per cooldown (seconds)
  leaveSync: true,
  // v59: Advanced Colliders used to be switched OFF before every movement request (an early workaround); it was toggling the
  // setting off behind the owner's back every time she spoke a move. Off by default now; set true only if a move breaks the physics.
  collidersOff: false,
  leaveCooldown: 120,
  bvhPlugin: 'plugin#1_ElkVR.BVHPlayer',
  log: true
};

const MOOD_DEBUG = true;   // logs what each event carried (message role, whether voice markers are in the text); set false once everything works
function moodDebug(msg) { if (MOOD_DEBUG) console.log('MOOD debug ' + msg); }
function moodLog(msg) { if (MOOD_CFG.log) console.log('MOOD ' + msg); }
function moodClamp(x, lo, hi) { return Math.max(lo, Math.min(hi, x)); }

function moodDefaults(now) {
  const b = MOOD_CFG.baseline;
  return { v: 4, w: b.warmth, i: b.irritation, e: b.energy, c: b.comfort, h: b.hurt, a: b.arousal, t: now,
           feeling: '', feelingT: -1e9, st: 'engage', tired: false, lively: false, charged: false, rk: '', L: [], r: 0, cmd: 0, wait: 0, ht: 0, hf: 0 };
}

function moodRead(chat, now) {
  let s = null;
  try {
    const raw = chat.get('mood_state', '');
    if (raw) s = JSON.parse(raw);
  } catch (err) { s = null; }
  if (!s || typeof s.w !== 'number') return moodDefaults(now);
  // upgrade a v1 state (four axes) without losing it
  const d = moodDefaults(now);
  for (const k of Object.keys(d)) { if (s[k] === undefined) s[k] = d[k]; }
  if (!Array.isArray(s.L)) s.L = [];
  return s;
}

function moodWrite(chat, s) {
  try { chat.set('mood_state', JSON.stringify(s)); } catch (err) { moodLog('could not save state: ' + err); }
}

// let every feeling drift back toward its baseline, and every remembered event fade, for the time that has passed
function moodDecay(s, now, rate) {
  // v51: rate scales how fast everything drifts back to baseline (1 = as always, 0.5 = half speed, 0 = frozen / Mood Lab lock);
  // the clock still advances so a later unlock does not replay the whole pause at once
  const mult = (typeof rate === 'number' && isFinite(rate)) ? Math.max(0, rate) : 1;
  const dt = Math.max(0, now - s.t) * mult;
  const b = MOOD_CFG.baseline, k = MOOD_CFG.tau;
  const r = moodClamp(s.r || 0, 0, 1);
  const bw = moodClamp(b.warmth + MOOD_CFG.rapportWarmth * r, -1, 1), bc = moodClamp(b.comfort + MOOD_CFG.rapportComfort * r, 0, 1);
  s.w = bw + (s.w - bw) * Math.exp(-dt / k.warmth);
  s.i = b.irritation + (s.i - b.irritation) * Math.exp(-dt / k.irritation);
  s.e = b.energy + (s.e - b.energy) * Math.exp(-dt / k.energy);
  s.c = bc + (s.c - bc) * Math.exp(-dt / k.comfort);
  s.h = b.hurt + (s.h - b.hurt) * Math.exp(-dt / k.hurt);
  // the moment cools, but never below what the wardrobe says (being undressed keeps a floor under it)
  s.ht = Math.max(s.hf || 0, (s.ht || 0) * Math.exp(-dt / MOOD_CFG.heatTau));
  const ba = moodClamp(b.arousal + MOOD_CFG.heatLift * s.ht, 0, 1), ta = k.arousal + MOOD_CFG.heatHold * s.ht;
  s.a = ba + (s.a - ba) * Math.exp(-dt / ta);
  const f = Math.pow(0.5, dt / MOOD_CFG.ledgerHalfLife);
  for (const x of s.L) x.m *= f;
  s.L = s.L.filter(x => x.m >= MOOD_CFG.ledgerDrop);
  s.t = now;
  return s;
}

// ---- LEDGER: what happened recently and how much it still weighs (kept in code, never sent as a list) ----
const MOOD_OFFENSES = ['hostile', 'rude', 'cold'];
function ledgerAdd(s, kind, mag, now) {
  s.L.push({ k: kind, m: moodClamp(mag, 0, 1), t: Math.round(now) });
  if (s.L.length > MOOD_CFG.ledgerMax) {
    let wi = 0;
    for (let j = 1; j < s.L.length; j++) { if (s.L[j].m < s.L[wi].m) wi = j; }
    s.L.splice(wi, 1);
  }
}
function ledgerActive(s) { return s.L.filter(x => MOOD_OFFENSES.indexOf(x.k) >= 0 && x.m >= 0.2).length; }
function ledgerTop(s) {
  let top = null;
  for (const x of s.L) { if (MOOD_OFFENSES.indexOf(x.k) >= 0 && (!top || x.m > top.m)) top = x; }
  return top;
}
// an apology settles what it can: recent offences weigh much less afterwards
function ledgerForgive(s, factor) { for (const x of s.L) { if (MOOD_OFFENSES.indexOf(x.k) >= 0) x.m *= factor; } }

// ---- What the user's words do (read by code, before she answers, so her very next reply already reflects it) ----
// each list is a regex of words; hits aimed at her ("you...") count fully, general remarks count about a third
const MOOD_WORDS = {
  hostile: /\b(stupid|idiot|moron|dumb|useless|worthless|pathetic|loser|disgusting|ugly|hate you|shut up|shut the (?:f|hell)|stfu|fuck you|fuck off|bitch|slut|whore|creep|freak|trash|garbage|get lost|go away|sick of (?:you|listening|hearing)|nobody (?:likes|cares|wants)|no one (?:likes|cares|wants))\b/gi,
  rude: /\b(boring|not (?:that|very|even|at all|so) (?:interesting|funny|smart|pretty|attractive|special|clever|good)|uninteresting|you suck|nobody asked|so dull|annoying|irritating|obnoxious|lame|cringe|clueless|stuck up|full of yourself|nothing better to do|waste of (?:time|space)|whatever|don'?t care|not interested|so what|who asked|grow up|get over yourself|spare me)\b/gi,
  cold: /\b(leave me alone|i'?m busy|i'?m tired of (?:you|this)|whatever you say)\b|^\W*(?:fine then|if you say so|i guess|meh|not really|whatever)\W*$/gi,
  praise: /\b(beauti\w*|gorgeous|stunning|pretty|lovel\w*|amazing|wonderful|cute|adorable|smart|clever|funny|sweet\w*|kind\w*|talent\w*|perfect|incredible|fantastic|attractive|sexy|handsome|love\w*|adore\w*|kiss\w*|cuddl\w*|snuggl\w*|hug\w*|i like you|care (?:about|for) you|fond of you|babe|baby|darling|sweetheart|honey|good girl|exciting part of my day|seeing you|miss(?:ed)? you|can'?t (?:keep|take) my eyes off|happy to see you|glad you'?re here|enjoy (?:spending|being|my time|the time|every minute) with you|like being (?:with|around) you|you make me (?:happy|smile|laugh)|love (?:spending|being) (?:time )?with you|good company|lucky to have you|my favou?rite person)\b/gi,
  // a compliment on her looks warms her; it is not what arouses her (desire, touch and intimacy are, below)
  compliment: /\b(sexy|gorgeous|stunning|attractive|handsome|beautiful|hot|pretty|cute|good[- ]looking|nice (?:body|legs|ass|eyes|smile))\b/gi,
  desire: /\b(turn(?:s|ed|ing)? me on|i want you|want you (?:so|right|now|bad)|need you|miss(?:ed)? you|can'?t (?:keep|take) my eyes off|drives? me (?:crazy|wild)|can'?t stop (?:thinking|looking)|make me (?:hard|wet)|i'?m (?:so )?(?:hard|wet|horny|turned on)|you (?:make|get) me (?:hard|wet|horny))\b/gi,
  thanks: /\b(thanks|thank you|appreciate|grateful)\b/gi,
  apology: /\b(sorry|apolog\w*|forgive me|my bad|didn'?t mean|i was wrong|uncalled for|my fault)\b/gi
};
const MOOD_HEATED = /\?\?|\b(?:excuse me|what do you mean|are you (?:serious|kidding)|seriously|unbelievable|calm down|whatever|fine!|so what|i was (?:just |only )?trying)\b/i;
const MOOD_YOU = /\b(you|you'?re|youre|your|yours|u|ur|yourself)\b/i;

function moodHits(text, re) {
  const t = String(text || '');
  let n = 0, m;
  re.lastIndex = 0;
  while ((m = re.exec(t)) !== null) {
    const before = t.slice(Math.max(0, m.index - 14), m.index).toLowerCase();
    if (/(not|n't|never|no|isn't|aren't|wasn't|ain't)\s+(?:\w+\s+){0,1}$/.test(before)) continue; // negated: "you're not stupid"
    n++;
    if (m.index === re.lastIndex) re.lastIndex++;
  }
  return n;
}

// how the user's message lands: returns { label, mag, d:[warmth, irritation, comfort, energy, hurt, arousal] } or null
// s is read only (to know how close they are and how many offences are still fresh)
function moodReadText(text, s) {
  const t = String(text || '').trim();
  if (!t) return null;
  const you = MOOD_YOU.test(t) ? 1 : 0.3;
  const loud = (t.match(/!/g) || []).length >= 2 || (t.length > 8 && t === t.toUpperCase() && /[A-Z]/.test(t)) ? 1.25 : 1;
  const hostile = moodHits(t, MOOD_WORDS.hostile), rude = moodHits(t, MOOD_WORDS.rude), cold = moodHits(t, MOOD_WORDS.cold);
  if (hostile || rude || cold) {
    let d, label, mag;
    //            warmth irrit  comf   energy hurt   arousal
    if (hostile) { d = [-0.35, 0.45, -0.25, 0.10, 0.30, -0.20]; label = 'hostile'; mag = 0.9; }
    else if (rude) { d = [-0.25, 0.30, -0.15, 0.05, 0.15, -0.12]; label = 'rude'; mag = 0.6; }
    else { d = [-0.12, 0.08, -0.05, -0.05, 0.06, -0.05]; label = 'cold'; mag = 0.3; }
    const extra = 1 + 0.25 * Math.min(2, Math.max(0, hostile + rude - 1));
    // repeating an offence while the last one is still fresh hits harder (a grudge builds), and it hurts more when they are close
    const rep = 1 + 0.2 * Math.min(3, s ? ledgerActive(s) : 0);
    const close = s ? (0.6 + 0.6 * moodClamp((s.w + 1) / 2, 0, 1)) : 1;
    const k = you * loud * extra * rep;
    const dd = d.map(x => x * k);
    dd[4] = d[4] * k * close;
    return { label: label, mag: mag * moodClamp(you * loud, 0.3, 1), d: dd };
  }
  const apology = moodHits(t, MOOD_WORDS.apology);
  if (apology) return { label: 'apologetic', mag: 0.3, d: [0.12, -0.12, 0.08, 0, -0.12, 0] };
  // raised voice without an insult ("What do you mean?? So EXCUSE me for caring"): it lands as heat, not as an offence
  if ((loud > 1 || /\b[A-Z]{4,}\b/.test(t)) && MOOD_HEATED.test(t)) return { label: 'heated', mag: 0.15, d: [-0.05, 0.08, -0.03, 0.08, 0.03, -0.05] };
  // being ordered about: the third bare order in a row (and every one after) wears on her a little; a softened request does the opposite
  if (MOOD_ORDER.test(t) && !MOOD_SOFT.test(t)) {
    const n = s ? (s.cmd || 0) + 1 : 1;
    if (s) s.cmd = n;
    if (n >= 3) return { label: 'bossed', mag: 0.15, d: [-0.04, 0.05, -0.02, 0, 0.01, 0] };
    return null;
  }
  if (s) s.cmd = 0;
  if (MOOD_CLOSE.test(t)) return { label: 'close', mag: 0.1, d: [0.05, -0.02, 0.03, 0.02, -0.01, 0.03] };
  if (MOOD_SOFT.test(t) && /\b(?:you|your)\b/i.test(t)) return { label: 'polite', mag: 0.05, d: [0.03, -0.03, 0.02, 0, 0, 0] };
  const praise = moodHits(t, MOOD_WORDS.praise);
  if (praise) {
    const k = Math.min(2, praise);
    const fl = moodHits(t, MOOD_WORDS.desire) ? 1 : 0;
    const cp = fl ? 0 : (moodHits(t, MOOD_WORDS.compliment) ? 1 : 0);
    return { label: fl ? 'flirty' : (cp ? 'a compliment' : 'praise'), mag: 0.2, d: [0.08 * k, -0.05 * k, 0.04 * k, 0.03 * k, -0.03 * k, 0] };
  }
  if (moodHits(t, MOOD_WORDS.thanks)) return { label: 'thankful', mag: 0.1, d: [0.08, -0.05, 0.04, 0, -0.02, 0] };
  return null;
}

// how she herself sounds: her reply is the model's own reading of her state, so it feeds back into the numbers (capped, so a random snap
// cannot talk her into a rage by itself). Returns 'hostile' | 'refusing' | 'warm' | 'playful' | null.
const HER_HOSTILE = /\b(?:fuck you|fuck off|screw you|piss off|shut up|go to hell|get out|get lost|leave me alone|don'?t (?:command|order|boss|tell) me|like (?:a|some|some sort of|your) (?:dog|pet|toy|servant|slave|puppet)|not your (?:toy|pet|dog|servant|slave|puppet)|i'?m not (?:some|your) (?:toy|pet|dog)|how dare you|you (?:disgust|bore) me|i hate (?:you|this)|stop pretending|don'?t touch me|back off|i'?m (?:done|out of here|leaving))\b/i;
// upset without swearing: accusations and reproach ("you had no right", "that's not cool", "the hell, Alex?", "you invaded my trust")
const HER_UPSET = /\b(?:you had no right|had no right|that'?s not (?:cool|okay|ok|fair|funny)|not cool|the hell|what the hell|what the fuck|how could you|how dare you|i can'?t believe you|you should'?ve|you should have|invasion of (?:my )?privacy|invaded my|betray\w*|you (?:lied|cheated|used) (?:to )?me|deal with it|i'?m not (?:happy|okay|ok|fine) with|that hurts?|you hurt me|unbelievable|seriously\??|are you kidding|get out of my|don'?t (?:ever )?(?:do|say) that again|you went through my)\b/i;
const HER_REFUSE = /\b(?:no way|not a chance|not happening|forget it|dream on|in your dreams|i refuse|absolutely not|certainly not|i'?m not (?:going to|gonna|doing)|i won'?t|i will not|not (?:now|tonight|today)|earn it|you'?ll have to earn|make me(?=\s*[.!?]|\s*$))\b|^\W*no\b(?! need| problem| worries| rush| idea| one|,? not at all)/i;
const HER_WARM = /\b(?:you'?re (?:so )?(?:sweet|cute|adorable|lovely|kind|a sweetheart|the best)|i (?:like|love|adore|missed) (?:you|that|this|it when|being here)|glad you'?re here|good to see you|come (?:here|closer|sit)|i'?m (?:so )?(?:happy|glad|lucky)|sweetheart|darling|honey|babe|that'?s (?:so )?sweet|thank you|i trust you|i'?m (?:all )?yours|anything for you|of course)\b/i;
const HER_PLAYFUL = /\b(?:careful|cheeky|tease|teasing|maybe|we'?ll see|i might|if you'?re lucky|is that so|oh really|make me|you wish|nice try|show off|smooth|cute of you)\b|\bha(?:ha)+\b/i;
function moodReadHer(text) {
  const t = String(text || '');
  if (HER_HOSTILE.test(t)) return 'hostile';
  if (HER_UPSET.test(t)) return 'upset';
  if (HER_REFUSE.test(t)) return 'refusing';
  if (HER_WARM.test(t)) return 'warm';
  if (HER_PLAYFUL.test(t)) return 'playful';
  return null;
}
function moodApplyHer(s, tone) {
  const cap = MOOD_CFG.selfIrritationCap;
  if (tone === 'hostile') {
    // what she said is now how she feels: enough to turn her guarded, not enough to turn her away on its own
    if (s.i < cap) s.i = Math.min(cap, s.i + 0.3);   // one real snap is enough to make her guarded; two will not make her leave
    s.w = moodClamp(s.w - 0.05, -1, 1);
    s.c = moodClamp(s.c - 0.03, 0, 1);
    s.feeling = ''; s.feelingT = -1e9;
  } else if (tone === 'upset') {
    // reproach: cross and a little hurt; enough for guarded, and a second one weighs more (the cap still holds)
    if (s.i < cap) s.i = Math.min(cap, s.i + 0.3);
    s.h = moodClamp(s.h + 0.12, 0, 1);
    s.w = moodClamp(s.w - 0.08, -1, 1);
    s.c = moodClamp(s.c - 0.04, 0, 1);
    s.feeling = ''; s.feelingT = -1e9;     // whatever she said she felt before this, she does not now
  } else if (tone === 'refusing') {
    if (s.i < cap) s.i = Math.min(cap, s.i + 0.05);
  } else if (tone === 'warm') {
    if (s.w < MOOD_CFG.selfWarmCap) s.w = Math.min(MOOD_CFG.selfWarmCap, s.w + 0.06);
    s.c = moodClamp(s.c + 0.03, 0, 1);
    s.r = moodClamp((s.r || 0) + MOOD_CFG.rapportStep * 0.5, 0, 1);
  } else if (tone === 'playful') {
    s.e = moodClamp(s.e + 0.03, 0, 1);
    if (s.w < MOOD_CFG.selfWarmCap) s.w = Math.min(MOOD_CFG.selfWarmCap, s.w + 0.02);
  }
}

// how she herself sounds, read from what she says out loud (first-person phrases only): returns a feeling word or null
function moodReadSelf(text) {
  const t = String(text || '').toLowerCase();
  if (/\b(?:i'?m|i am|i feel) (?:so |really |very |just |a little )?(?:hurt|offended|upset)\b/.test(t)) return 'hurt';
  if (/\b(?:i'?m|i am|i feel) (?:so |really |very |just |getting )?(?:angry|furious|mad|annoyed|irritated|frustrated)\b|\b(?:tired|sick|fed up) of (?:you|your|this|it|that|being)\b|\bhad enough\b|\bhow dare you\b|\bdon'?t (?:talk|speak) to me\b/.test(t)) return 'angry';
  if (/\b(?:i'?m|i am|i feel) (?:so |really |very |a little |a bit )?(?:nervous|shy|embarrassed|uncomfortable|uneasy|scared)\b/.test(t)) return 'uneasy';
  if (/\bi forgive you\b/.test(t)) return 'forgiving';
  if (/\b(?:i'?m|i am|i feel) (?:so |really |very |a little |a bit )?(?:turned on|aroused|flushed)\b/.test(t)) return 'aroused';
  if (/\b(?:i'?m|i am|i feel) (?:so |really |very )?(?:happy|glad|delighted|excited|thrilled|flattered)\b|\bi love (?:that|when|the way|it when)\b|\byou'?re so sweet\b|\bthat'?s so sweet\b/.test(t)) return 'happy';
  return null;
}

// how she says she feels: only a small nudge, and good feelings count less while she is cross (stops "amused" echoing back)
// d = [warmth, irritation, comfort, energy, hurt, arousal]
const MOOD_FEELINGS = [
  { words: ['furious', 'angry', 'mad', 'rage', 'livid', 'annoy', 'irritat', 'frustrat', 'fed up', 'resent', 'offend'], d: [-0.05, 0.20, -0.05, 0.05, 0.05, -0.05] },
  { words: ['hurt', 'sad', 'upset', 'disappoint', 'lonely', 'cry'], d: [-0.15, 0.00, -0.15, -0.10, 0.25, -0.05] },
  { words: ['anxious', 'nervous', 'uneasy', 'uncomfortable', 'scared', 'afraid', 'worried', 'awkward', 'shy'], d: [0.00, 0.00, -0.20, -0.02, 0, -0.05] },
  { words: ['bored', 'tired', 'sleepy', 'weary', 'exhaust', 'dull'], d: [-0.05, 0.02, 0.00, -0.15, 0, -0.03] },
  { words: ['aroused', 'turned on', 'flushed'], d: [0.08, -0.03, 0.02, 0.10, 0, 0.25] },
  { words: ['excit', 'thrill', 'eager', 'giddy', 'energet'], d: [0.10, -0.03, 0.03, 0.15, 0, 0.05] },
  { words: ['happy', 'amus', 'pleas', 'delight', 'playful', 'cheer', 'glad', 'joy', 'affection', 'fond', 'warm', 'flatter', 'smug', 'confident', 'forgiv'], d: [0.10, -0.05, 0.05, 0.06, -0.06, 0] },
  { words: ['calm', 'content', 'relax', 'peace', 'fine', 'okay', 'neutral', 'comfort'], d: [0.02, -0.06, 0.06, -0.02, -0.03, -0.02] }
];

function moodMatch(table, text) {
  const t = String(text || '').toLowerCase();
  for (const row of table) {
    for (const w of row.words) { if (t.indexOf(w) >= 0) return row.d; }
  }
  return null;
}

// add changes with diminishing returns: the closer a good feeling is to its ceiling, the less it moves
function moodAdd(s, dw, di, dc, de, dh, da) {
  dh = dh || 0; da = da || 0;
  if (s.i > 0.5 && (dw > 0 || di < 0 || dh < 0)) { dw *= 0.5; di *= 0.5; dh *= 0.5; } // grudge: kindness only half works while she is angry
  if (dw > 0) dw *= moodClamp(1 - s.w, 0.15, 1);
  if (dc > 0) dc *= moodClamp(1 - s.c, 0.15, 1);
  if (de > 0) de *= moodClamp(2 * (1 - s.e), 0.15, 1);
  if (dh > 0) dh *= moodClamp(1 - s.h, 0.15, 1);
  if (da > 0) da *= moodClamp(1 - s.a, 0.15, 1);
  s.w = moodClamp(s.w + dw, -1, 1);
  s.i = moodClamp(s.i + di, 0, 1);
  s.c = moodClamp(s.c + dc, 0, 1);
  s.e = moodClamp(s.e + de, 0, 1);
  s.h = moodClamp(s.h + dh, 0, 1);
  s.a = moodClamp(s.a + da, 0, 1);
}

// 1) what the user just said (code reads their words, before she replies)
function moodAppraiseText(s, text, now) {
  arousalFromWords(s, text);
  const r = moodReadText(text, s);
  if (!r) return null;
  moodAdd(s, r.d[0], r.d[1], r.d[2], r.d[3], r.d[4], Math.min(0, r.d[5]));
  // rapport: pleasant exchanges add up slowly, offences take more away
  if (MOOD_OFFENSES.indexOf(r.label) >= 0) s.r = moodClamp((s.r || 0) - MOOD_CFG.rapportHit * r.mag, 0, 1);
  else if (r.label === 'praise' || r.label === 'a compliment' || r.label === 'flirty' || r.label === 'thankful' || r.label === 'close' || r.label === 'polite') s.r = moodClamp((s.r || 0) + MOOD_CFG.rapportStep, 0, 1);
  if (r.label === 'apologetic') { if (ledgerActive(s)) ledgerForgive(s, 0.35); }
  // only things worth remembering go in the ledger: offences (they weigh on her) and apologies (they settle them)
  if (MOOD_OFFENSES.indexOf(r.label) >= 0 || r.label === 'apologetic') ledgerAdd(s, r.label, r.mag, now);
  return r.label;
}

// 2) how she says she feels (the model's small contribution, after she replies)
function moodAppraiseFeeling(s, args, now) {
  args = args || {};
  let n = parseFloat(String(args.intensity || '3').replace(/[^0-9.]/g, ''));
  if (!(n > 0)) n = 3;
  const scale = 0.6 * moodClamp(n / 3, 0.4, 1.6);
  const feel = moodMatch(MOOD_FEELINGS, args.ava_feeling);
  if (feel) {
    let dw = feel[0] * scale, di = feel[1] * scale, dc = feel[2] * scale, de = feel[3] * scale;
    let dh = (feel[4] || 0) * scale, da = (feel[5] || 0) * scale;
    if (dw > 0 || di < 0) { const calm = 1 - s.i; dw *= calm; di *= calm; dh = dh < 0 ? dh * calm : dh; }
    moodAdd(s, dw, di, dc, de, dh, Math.min(0, da));
    if (da > 0) arousalAdd(s, 'self', da, 'she says she feels ' + String(args.ava_feeling || '').slice(0, 20));
  }
  const f = String(args.ava_feeling || '').replace(/[^A-Za-z ,'-]/g, '').trim().slice(0, 40);
  if (f) { s.feeling = f; s.feelingT = now; }
}

// ================= AROUSAL: several inputs, none of them in charge =================
// Every input raises arousal through arousalAdd(), which gives each source its OWN ceiling (the highest level that source alone can
// take her to) and slows down as the level nears that ceiling. Touch is the strongest and the only one that can take her all the way;
// her own words and voice markers stop short of that; the wardrobe is the weakest until she is already aroused (AR.wardThreshold),
// and only then does a piece coming off mean much. How comfortable and unirritated she is scales every input (ease).
const AR = {
  ceil: { touch: 1.0, words: 0.7, self: 0.6, ward: 0.35, compliment: 0.22 },   // a compliment alone never takes her past 0.22
  wardThreshold: 0.4, wardCeilAbove: 0.8, wardLow: 0.015, wardHigh: 0.05,
  touchGap: 1.2,                       // seconds between touch bumps (the touch plugin already rate-limits; this is a second guard)
  markers: { moaning: 0.05, orgasm: 0.08, grunting: 0.03, whispering: 0.015, thrilled: 0.01 }
};
function arousalEase(s) { return moodClamp(((1 - s.i) * s.c) / 0.8, 0, 1); }
function heatAdd(s, amt) { s.ht = moodClamp((s.ht || 0) + amt, 0, 1); }
function arousalAdd(s, src, amt, why) {
  let ceil = AR.ceil[src] || 0.5;
  if (src === 'touch' || src === 'words') heatAdd(s, amt * 1.2);   // what arouses her also makes the moment intimate, so it lasts
  if (src === 'ward' && s.a >= AR.wardThreshold) { ceil = AR.wardCeilAbove; amt = amt * (AR.wardHigh / AR.wardLow); }
  if (!(amt > 0) || s.a >= ceil) return 0;
  const eff = amt * arousalEase(s) * moodClamp((ceil - s.a) / ceil, 0.15, 1);
  const before = s.a;
  s.a = Math.min(ceil, moodClamp(s.a + eff, 0, 1));
  const got = s.a - before;
  if (got > 0.001) moodLog('arousal +' + (Math.round(got * 1000) / 1000) + ' (' + src + (why ? ': ' + why : '') + ') -> ' + (Math.round(s.a * 100) / 100));
  return got;
}

// 1) what Alex says
// (not "come here", "bed", "hug": those are closeness, read below, and were pushing arousal up on plain requests)
const AR_INTIMATE = /\b(?:kiss me|touch me|touch yourself|feel me|on top of me|take me|want me|need (?:you|me)|so wet|wet for me|so hard|horny|turned on|naughty|dirty|naked|nude|make love|fuck me|suck (?:me|it|on)|lick|ride me|moan|cum|orgasm|on your knees|good girl|feels? (?:so )?good|sit on my lap)\b/gi;
const MOOD_CLOSE = /\b(?:come (?:here|closer|to me|sit with me)|closer to me|hold me|hug me|cuddle|sit (?:with|next to|beside) me|stay with me)\b/i;
// a bare order (no please, no softener, not a question) - fine now and then, wearing when it is all he says
const MOOD_ORDER = /^[\s,]*(?:now |ok |okay |so |then |and |just )*(?:stand|sit|walk|dance|wave|spin|stretch|kneel|squat|crouch|bend|lean|lie|lay|pose|strut|step|move|follow|turn|come|go|hold|raise|lift|reach|point|clap|jump|kick|bow|shake|wiggle|twist|crawl|run|get (?:up|down|on)|take (?:it|that|your)|strip|undress|put|show me|look at me|be quiet|shut)\b/i;
const MOOD_SOFT = /\b(?:please|pls|would you|could you|can you|do you mind|if you (?:want|like|don'?t mind)|for me\??|thank)\b|\?\s*$/i;
const AR_UNDRESS = /\btake (?:it |that |your \w+ )?off\b|\bundress\b|\bstrip\b|\bremove your\b/i;
function arousalFromWords(s, text) {
  const t = String(text || '');
  let a = 0, why = [];
  const desire = moodHits(t, MOOD_WORDS.desire);
  if (desire) { a += 0.12; why.push('desire'); }
  const intimate = moodHits(t, AR_INTIMATE);
  if (intimate) { a += 0.08 + 0.03 * Math.min(2, intimate - 1); why.push('intimate words'); }
  if (AR_UNDRESS.test(t)) { a += 0.03; heatAdd(s, 0.08); why.push('asked her to undress'); }
  if (a > 0) arousalAdd(s, 'words', Math.min(a, 0.22), why.join(', '));
  // a compliment: a small flutter with a low ceiling of its own, and it does not heat the moment
  if (!desire && !intimate && moodHits(t, MOOD_WORDS.compliment)) arousalAdd(s, 'compliment', 0.05, 'a compliment');
}

// 2) touch (the touch plugin sends fixed phrases as /secret, /note or /event messages; every line is editable there, so this reads the
// zone and verb words, not the exact sentence)
const TOUCH_ROLES = /^(?:event|secret|note)$/i;
const TOUCH_TEXT = /^\W*(?:\{\{\s*\w+\s*\}\}|[A-Z][\w'-]*(?: [A-Z][\w'-]*)?)\s+(?:\w+ly\s+)?(?:kisses|licks|caresses|touches|slaps|rubs|squeezes|strokes|massages|sucks|grabs|spanks|fingers|pinches|bites|nibbles|tickles|has just (?:slid|entered|penetrated|pulled out)|has pulled out|is (?:inside|thrusting|penetrating))\b/;
function isSensor(e) {
  try {
    const role = e && e.message && e.message.role ? String(e.message.role) : '';
    if (TOUCH_ROLES.test(role)) return true;
    return TOUCH_TEXT.test(String(e && e.message ? e.message.text || '' : ''));
  } catch (err) { return false; }
}
const T_INTIMATE = /\b(?:vagina|labia|pussy|clit\w*|genitals?|penis|cock|anus|anal)\b/i;
const T_EROGENOUS = /\b(?:breasts?|nipples?|chest|butt\w*|ass|thighs?|lips?|mouth|tongue)\b/i;
const T_WARM = /\b(?:neck|ears?|jaw|hips?|pelvis|abdomen|stomach|waist|back)\b/i;
const T_PEN_IN = /\b(?:just penetrated|penetrates|enters|just entered|pushes? into|slides? (?:in|into)|(?:just )?slid\b[^.]*\binside)\b/i;
const T_PEN_OUT = /\b(?:pulled out|pulls out|withdraws?)\b/i;
const T_PEN_ON = /\b(?:inside|thrust\w*|penetrating|deep|deeper|moving in and out)\b/i;
function touchAmount(text) {
  const t = String(text || '');
  if (T_PEN_OUT.test(t)) return { a: 0, why: 'pulled out' };
  if (T_PEN_IN.test(t)) return { a: 0.35, why: 'penetration' };
  let base = 0.03, zone = 'body';
  if (/where is not known/.test(t)) { base = 0.08; zone = 'unnamed'; }   // the touch plugin's event never reaches the script; only that a turn was caused
  if (T_INTIMATE.test(t)) { base = 0.20; zone = 'intimate'; }
  else if (T_EROGENOUS.test(t)) { base = 0.12; zone = 'sensitive'; }
  else if (T_WARM.test(t)) { base = 0.07; zone = 'neck/waist'; }
  else if (T_PEN_ON.test(t)) { base = 0.05; zone = 'ongoing'; }
  let k = 1;
  if (/\b(?:kisses|licks|caresses|strokes|massages|sucks|nibbles|rubs)\b/i.test(t)) k = 1.3;
  else if (/\b(?:slaps|spanks)\b/i.test(t)) k = 0.8;
  return { a: base * k, why: zone + ' ' + (t.match(/\b(?:kisses|licks|caresses|strokes|massages|sucks|nibbles|rubs|slaps|spanks|touches|grabs|squeezes)\b/i) || ['touch'])[0].toLowerCase() };
}
function moodTouch(chat, s, text, now) {
  const r = touchAmount(text);
  moodLog('touch heard: ' + String(text).slice(0, 90));
  let last = -1e9, lastZone = '';
  try { last = chat.get('touch_t', -1e9); lastZone = chat.get('touch_z', ''); } catch (err) {}
  if (now - last < AR.touchGap) { moodLog('touch ignored (too soon after the last one)'); return; }
  let a = r.a;
  if (lastZone === r.why && now - last < 4) a *= 0.6;     // the same touch repeated straight away counts for less
  try { chat.set('touch_t', now); chat.set('touch_z', r.why); } catch (err) {}
  arousalAdd(s, 'touch', a, r.why);
}

// 3) her own voice: the style markers she chose for her reply, and what she says she feels (the latter goes through moodAppraiseFeeling)
const AR_MARKER = /[<\[](moaning|orgasm|grunting|whispering|thrilled)[>\]]/gi;
function moodHearMarkers(chat, text, where) {
  const t = String(text || '');
  let m, total = 0, found = [];
  AR_MARKER.lastIndex = 0;
  while ((m = AR_MARKER.exec(t))) { const k = m[1].toLowerCase(); total += AR.markers[k] || 0; found.push(k); }
  if (!found.length) return;
  moodUpdate(chat, null, null, (s) => arousalAdd(s, 'self', Math.min(total, 0.12), 'her voice: ' + found.join(',') + ' (' + where + ')'));
}


// 3b) the tags never reach scripts (Voxta applies the style and removes the tag), so her own WORDS are the signal that is left
const AR_HERWORDS = /\b(?:fuck(?:ing)?|so good|feels? (?:so )?good|keep going|don'?t stop|harder|deeper|yes yes|oh god|cum(?:ming)?|coming|so wet|moan\w*|gasp\w*|mmm+|ahh+|ooh+|inside me|thrust\w*|pussy|cock|dick|cunt|ride me|riding|orgasm|climax|fill me|take me)\b/gi;
function moodHearHerWords(chat, text, where) {
  const n = moodHits(String(text || ''), AR_HERWORDS);
  if (!n) return;
  moodUpdate(chat, null, null, (s) => { heatAdd(s, 0.04 * n); arousalAdd(s, 'self', Math.min(0.02 * n, 0.1), 'her own words x' + n + ' (' + where + ')'); });
}

// 4) the wardrobe: every piece that has come off since the last look (the wardrobe scripts record it in cloth_state)
function wardArousalSync(chat, s) {
  let st = {};
  try { st = JSON.parse(chat.get('cloth_state', '{}')) || {}; } catch (err) { st = {}; }
  const off = Object.keys(st).filter(k => k !== 'All' && st[k] === 'Undress').length;
  let seen = null;
  try { seen = chat.get('ward_seen', null); } catch (err) {}
  try { chat.set('ward_seen', off); } catch (err) {}
  if (seen === null || seen === undefined) { s.hf = Math.min(0.35, 0.12 * off); return; }      // first look: whatever she is wearing now is the starting point
  s.hf = Math.min(0.35, 0.12 * off);        // undressed: the moment stays warm for as long as the clothes stay off
  const n = Math.min(3, off - seen);
  for (let i = 0; i < n; i++) { arousalAdd(s, 'ward', AR.wardLow, 'a piece of clothing came off'); heatAdd(s, 0.1); }
}

// ---- STANCE: one word that sums up how she is toward the user right now. Decided by code, with hysteresis. ----
function moodStance(s) {
  const m = MOOD_CFG.stanceMargin, cur = s.st || 'engage';
  const k = n => (cur === n ? m : 0);   // already in that stance: it takes less to stay
  if (s.i >= 0.65 - k('disengage') || (s.h >= 0.6 - k('disengage') && s.w <= -0.3)) return 'disengage';
  if (s.h >= 0.35 - k('withdrawn') || s.c < 0.35 + k('withdrawn') || s.w <= -0.3 + k('withdrawn')) return 'withdrawn';
  if (s.i >= 0.3 - k('guarded') || s.c < 0.55 + k('guarded')) return 'guarded';
  if (s.a >= 0.4 - k('playful') || (s.i < 0.15 && s.w >= 0.5 - k('playful') && s.e >= 0.55 - k('playful'))) return 'playful';
  return 'engage';
}
// v64 (plan 02-11, AGN-08, todo 2). Design: the project working notes (02-RESEARCH.md) "Todo 2".
// WHY she is in 'disengage' or 'withdrawn', in words, for the Why box and the MOVE line: the clauses of moodStance above, with its own
// margin rule, so a reason can never name a number that is not the one that put her there. At most two reasons of at most 80 characters,
// in moodStance's order; [] for any other stance and for a state moodStance would not put in that stance (the grid test compares the
// two for every state). Text for the code only: the model never writes a reason.
function stanceReasons(s, stance) {
  try {
    const m = MOOD_CFG.stanceMargin, cur = s.st || 'engage';
    const k = n => (cur === n ? m : 0);
    const f2 = x => (Math.round(x * 100) / 100).toFixed(2);
    const out = [];
    // a reason for a value that must be at or above 'at' (or at or below, or below) to hold; 'now' is the threshold in force (margin applied)
    const high = (label, v, at, now, enters, stays) => (v >= at ? label + ' ' + f2(v) + ' (she ' + enters + ' at ' + f2(at) + ' or more)'
      : label + ' ' + f2(v) + ' (she stays ' + stays + ' down to ' + f2(now) + ')');
    if (stance !== 'disengage' && stance !== 'withdrawn') return [];
    const dI = s.i >= 0.65 - k('disengage');
    const dH = s.h >= 0.6 - k('disengage') && s.w <= -0.3;
    if (stance === 'disengage') {
      if (dI) out.push(high('irritation', s.i, 0.65, 0.65 - k('disengage'), 'disengages', 'disengaged'));
      if (dH) out.push('she is hurt (' + f2(s.h) + ') and cold toward him (' + f2(s.w) + ')');
    } else if (!(dI || dH)) {                       // moodStance tests disengage first: a state that disengages is not 'withdrawn'
      if (s.h >= 0.35 - k('withdrawn')) out.push(high('hurt', s.h, 0.35, 0.35 - k('withdrawn'), 'withdraws', 'withdrawn'));
      if (s.c < 0.35 + k('withdrawn')) {
        out.push(s.c < 0.35 ? 'comfort ' + f2(s.c) + ' (she withdraws below 0.35)'
          : 'comfort ' + f2(s.c) + ' (she stays withdrawn below ' + f2(0.35 + k('withdrawn')) + ')');
      }
      if (s.w <= -0.3 + k('withdrawn')) {
        out.push(s.w <= -0.3 ? 'warmth ' + f2(s.w) + ' (she withdraws at -0.30 or less)'
          : 'warmth ' + f2(s.w) + ' (she stays withdrawn up to ' + f2(-0.3 + k('withdrawn')) + ')');
      }
    }
    return out.slice(0, 2).map(x => x.slice(0, 80));
  } catch (err) { return []; }
}

// small flags with their own hysteresis, so the text does not flip back and forth
function moodFlags(s) {
  if (s.tired) { if (s.e >= 0.3) s.tired = false; } else if (s.e <= 0.2) s.tired = true;
  if (s.lively) { if (s.e <= 0.58) s.lively = false; } else if (s.e >= 0.68) s.lively = true;
  if (s.charged) { if (s.a <= 0.24) s.charged = false; } else if (s.a >= 0.32) s.charged = true;
  if (s.fond) { if (s.w <= 0.38) s.fond = false; } else if (s.w >= 0.47) s.fond = true;   // was a hard 0.45: the line flickered every turn
  const top = ledgerTop(s);
  const cur = s.rk ? s.L.filter(x => x.k === s.rk).reduce((a, x) => Math.max(a, x.m), 0) : 0;
  if (s.rk && cur < MOOD_CFG.reasonOff) s.rk = '';
  // pick a reason when there is none, or switch only if something clearly heavier has happened since
  if (top && top.m >= MOOD_CFG.reasonOn && (!s.rk || (top.k !== s.rk && top.m > cur * 1.3))) s.rk = top.k;
}

// ---- HER VOICE: Voxta offers style markers (<annoyed>, <whispering>, ...) and lets the model pick one before a sentence. A 12B model picks
// badly or not at all, so the mood decides which one she is nudged toward. Only markers the current voice offers may be named here.
// Every style the voice offers stays available to the model; nothing is forbidden.
function voiceHint(s) {
  const st = s.st;
  // first choice, then fallbacks, so a voice with a smaller style set still gets a sensible nudge
  let want = [], firm = true;
  if (st === 'disengage') want = ['angry', 'cold'];
  else if (st === 'withdrawn') want = s.h >= 0.5 ? ['sad', 'resigned tone', 'cold'] : ['cold', 'angry'];
  else if (st === 'guarded') want = s.h >= 0.35 ? ['resigned tone', 'sad', 'cold'] : ['cold', 'resigned tone'];
  else if (s.tired && s.a < 0.3) want = ['tired', 'sigh', 'warm'];
  else if (s.a >= 0.75) want = (s.ht || 0) >= 0.3 ? ['moaning', 'whispering'] : ['whispering', 'moaning'];   // v56: moaning only while he is touching her
  else if (s.a >= 0.3) want = ['whispering', 'warm'];
  else if (st === 'playful' || s.lively) { want = ['playful', 'happy', 'warm']; firm = false; }
  else if (s.w >= 0.35) { want = ['warm', 'happy']; firm = false; }
  else return '';      // plain and at ease: no nudge, the model picks from the voice's styles as it sees fit
  const have = MOOD_CFG.voiceStyles || [];
  const pick = want.find(x => have.indexOf(x) >= 0);
  if (!pick) return '';
  const tag = '<' + pick + '>';
  // each sentence is voiced on its own, so a tag only reaches the sentence it is in (the 6 Nov history: one tag, one sentence)
  // v56: ONE style for the whole reply. Each sentence is voiced on its own and the model was mixing tags, so her voice flipped tone
  // sentence to sentence; a single tag at the start of every sentence keeps the delivery even.
  // v58: this line now LEADS the mood context (it was the last clause and got clipped by the length cap, and the model dropped it: 20 Nov,
  // every reply at arousal 1.0 came out untagged and flat). The format is spelled out once, without a sample sentence (v39).
  if (firm) return 'Voice for this reply: her voice only changes tone where a style tag stands, so the reply text starts with ' + tag + ' (the tag, a space, then her first words on the SAME line - never a line break after the tag, and never the tag with nothing after it) and every later sentence also starts with ' + tag + '. Use ' + tag + ' only - no other style tag anywhere in this reply - exactly ' + tag + ' with nothing else inside the brackets; the tag is never spoken or written out as a word.';
  return 'Voice for this reply: start the reply text with the style tag ' + tag + ' (the tag, a space, then her first words on the SAME line - never a line break after the tag, and never the tag with nothing after it) and put ' + tag + ' at the start of later sentences that should sound that way, unless a sentence clearly calls for another of her styles; the tag is never spoken.';
}

// ---- THE ONLY TEXT THE MODEL EVER GETS: fixed phrases, at most stance + one reason + one tiredness clause ----
// v49: her name and his come from the chat everywhere (a cloned character with another name gets its own lines, not Ava's)
function moodNames(chat) {
  let name = 'Ava', user = 'Alex';
  try { if (chat.Character && chat.Character.Name) name = chat.Character.Name; } catch (err) {}
  try { if (chat.User && chat.User.Name) user = chat.User.Name; } catch (err) {}
  return { name: name, user: user };
}
function moodDescribe(s, chat) {
  const nm = moodNames(chat); const name = nm.name, user = nm.user;
  const st = s.st;
  const parts = [];
  if (st === 'disengage') parts.push(s.i >= 0.85
    ? name + ' is seething at ' + user + ': she snaps, interrupts, throws his words back at him and refuses to be charmed or soothed; only a real apology for the real thing gets anywhere, and she may walk away mid-sentence'
    : name + ' is furious with ' + user + ' and her patience is gone; her answers are short and cold, and she may end the conversation or walk away');
  else if (st === 'withdrawn') {
    if (s.h >= 0.85) parts.push(name + ' is deeply hurt by ' + user + ': quiet, wounded, close to tears, answering in fragments, and she needs him to understand what he did before anything else can happen');
    else if (s.h >= 0.35) parts.push(name + ' is hurt by ' + user + ' and keeps her distance');
    else if (s.c <= 0.15) parts.push(name + ' is deeply uncomfortable and wants ' + user + ' to back off: she keeps physical distance, gives short answers and does not go along with anything');
    else if (s.c < 0.35) parts.push(name + ' is very uncomfortable and wants space');
    else parts.push(name + ' is cold and distant toward ' + user);
  }
  else if (st === 'guarded') parts.push(name + ' is wary of ' + user + ' right now and not easily charmed, but not hostile');
  else if (st === 'playful') {
    // v50: the top of the scale is not "clearly attracted" any more. At 1.0 she WANTS him, and the model is told exactly what that looks like.
    if (s.a >= 0.85) {
      // v56: the move rotates turn by turn, so she does not say "I'm ready for you, I'm yours" four times running
      let turn = 0; try { turn = parseInt(chat.get('mood_turns', '0'), 10) || 0; } catch (err) {}   // v57: counts her replies, so touch-driven turns rotate too
      const moves = [
        'her next line tells him one specific thing to do to her, right now, in plain words',
        'her next line says what she is about to do to him, and starts doing it',
        'her next line takes the two of them somewhere (the bed, closer, down) and tells him to come',
        'her next line is about what she feels in her body this second, in frank detail, and what she wants next'
      ];
      parts.push(name + ' is intensely aroused and wants ' + user + ' right now, and she says so: ' + moves[turn % moves.length] + '; whatever he just said, she brings it back to him and her; nothing else is on her mind. She does not repeat sentences or stock phrases from her earlier lines (no second "I am ready for you", no second "I am yours"): every line adds something new');
    }
    else if (s.a >= 0.55) parts.push(name + ' is warm, playful and clearly attracted to ' + user);
    else parts.push(name + ' is relaxed, warm and playful with ' + user);
    if (s.w >= 0.85 && s.a < 0.85) parts.push('she is openly adoring of him and says so');
  }
  else {   // engage: she is fine, and the model is told so, otherwise it invents drama of its own
    if (s.fond) parts.push(name + ' is fond of ' + user + ' and at ease with him; she goes along with what he asks and teases him while she does it');
    else parts.push(name + ' is relaxed and at ease with ' + user + ' and goes along with reasonable requests; teasing is fine, hostility is not');
  }
  if (st !== 'engage' && st !== 'playful' && s.rk) {
    parts.push(s.rk === 'hostile' ? 'what ' + user + ' said earlier still stings' : 'she has not forgotten ' + user + "'s rude remark");
  }
  const peakA = st === 'playful' && s.a >= 0.85;   // v52: one coherent picture, not two peak lines that cancel out ("wants him now" + "exhausted")
  if (s.e <= 0.15) parts.push(peakA ? 'she is running on empty, so it is slow and heavy-lidded: few words, no hurry, and still she pulls him closer' : 'she is exhausted: slow, few words, yawning, barely keeping her eyes open, and she wants to lie down');
  else if (s.tired) parts.push(peakA ? 'she is tired, which only makes her less patient about getting what she wants' : 'she is tired');
  else if (s.e >= 0.85 && (st === 'engage' || st === 'playful')) parts.push(peakA ? 'she is wired with it: fast, restless, hands everywhere' : 'she is buzzing with energy: fast, animated, restless, talking with her hands and laughing easily');
  else if (s.lively && (st === 'engage' || st === 'playful')) parts.push('she is lively and quick to laugh');
  else if (s.e < 0.38 && (st === 'engage' || st === 'playful')) parts.push('she is mellow and unhurried');
  if (s.charged && (st === 'engage' || st === 'playful')) parts.push(s.a >= MOOD_CFG.explicitAt ? 'there is real heat between them' : 'there is a charge between them and she flirts back');
  if (s.a >= MOOD_CFG.explicitAt && st !== 'disengage' && st !== 'withdrawn') parts.push('she is free to be explicit and vulgar now');
  // v54: her own undressing follows her arousal, as her choice and in her own words (the wardrobe acts on lines like "I'll take my top
  // off", "this skirt is coming off"). Graded: a nudge at 0.7, a strong lean at 0.85, never a command and never out of context.
  if (st !== 'disengage' && st !== 'withdrawn' && st !== 'guarded' && s.c >= 0.5) {
    if (s.a >= 0.85) parts.push('at this heat she is more likely than not to start taking her own clothes off soon, one piece at a time, when the moment gives her an opening - and she says it in plain words as she does it ("this top is coming off", "I am losing the skirt"), so it happens; never as an answer to small talk, and never everything at once');
    else if (s.a >= 0.7) parts.push('if the moment fits, she may decide on her own to take one piece of clothing off, and she says so plainly in her line ("I am taking this off") so it happens; her choice, not his, and not out of the blue');
  }
  // v62: which of the card's two gears she is in is decided by code (ease), not left to the model
  if (REL_CFG.on && (st === 'engage' || st === 'playful' || st === 'guarded') && s.a < 0.85) {
    if ((s.gear || 'shy') === 'bold') parts.push('she is fully settled in with ' + user + ' now, so her confident gear is out: she takes the lead, says what she wants and expects to be heard, and teases him with warmth; firm, never harsh, mean, cold or contemptuous - she likes him and it shows');
    else parts.push('she has not settled in with ' + user + ' yet, so she is in her shy gear: soft-spoken, short sentences, careful words, deflecting compliments, hesitating or hedging rather than refusing outright');
  }
  const vh = MOOD_CFG.voiceHints ? voiceHint(s) : '';
  if (!parts.length && !vh) return '';
  let text = parts.length ? parts.join('; ') : '';
  // v53: she speaks only (the system prompt forbids actions and narration), so "show it in body language, never announce it" left the
  // model no legal way to show a mood - it answered blandly (20 Nov prompt dump, arousal 1.0 -> "we could watch something"). The mood has
  // to come through WHAT she says. At the peaks it outranks her usual reserve and the card's "start of a session" gear.
  const peak = (st === 'playful' && s.a >= 0.85) || (st === 'disengage' && s.i >= 0.85) || s.h >= 0.85 || s.c <= 0.15 || s.e <= 0.15 || (s.e >= 0.85 && (st === 'engage' || st === 'playful'));
  if (text) text = 'Right now: ' + text.charAt(0).toUpperCase() + text.slice(1) + '. This is her actual state for her next line and it comes through in what she says: what she brings up, what she asks for, how long and how direct her sentences are. She does not label the feeling, she acts on it in speech.'
    + (peak ? ' This outranks her usual reserve and the scenario\'s default; whatever ' + user + ' just said, her reply follows this state first.' : '');
  try {
    const n = parseInt(chat.get('mood_shift_n', '0'), 10) || 0;
    const from = chat.get('mood_shift_from', '');
    if (n > 0 && from && from !== st && text) {
      text = 'A moment ago ' + stanceWas(from, name, user) + '; that has changed completely. She does not carry her earlier tone on, does not explain or mention the change, and her very next line already sounds like the mood below. ' + text;
    }
  } catch (err) {}
  // v58: the voice line leads and is never trimmed; only the body is cut to the cap (ending on a whole clause)
  const room = MOOD_CFG.maxContextChars - (vh ? vh.length + 1 : 0);
  if (text.length > room) text = text.slice(0, Math.max(40, room) - 1).replace(/[,;]?\s*\S*$/, '') + '.';
  text = (vh ? vh + ' ' : '') + text;
  return text.trim();
}

// ---- AGREEMENTS: plans and rules the two of them settled ("drinks this afternoon", "the question game: ... deal?"). A 12B model loses
// these within a few turns even though they are in the history, so code keeps the last few and shows them in one short line.
const AGREE_CUE = /\b(?:let'?s|shall we|we (?:could|should|will|'ll)|wanna|want to|how about (?:we|going|a)|would you like to|deal\??|the rules? (?:are|is)|here'?s the (?:game|deal|plan)|i have an idea|tonight|this (?:afternoon|evening|weekend)|later|after this|first .* then)\b/i;
const AGREE_YES = /\b(?:sure|sounds? (?:fun|good|great|like a plan|interesting)|deal|alright|all right|okay|ok|fine|let'?s do (?:it|this)|i'?m in|i'?d love to|count me in|you'?re on|i'?ll bite|yes|yeah|why not|can'?t wait)\b/i;
const AGREE_NO = /\b(?:no way|not a chance|nope|nah|i'?d rather not|not tonight|maybe later|pass|forget it|i don'?t think so)\b/i;
function agreeRead(chat) { try { const a = JSON.parse(chat.get('agreed', '[]')); return Array.isArray(a) ? a : []; } catch (err) { return []; } }
function agreeWrite(chat, a) { try { chat.set('agreed', JSON.stringify(a.slice(-3))); } catch (err) {} }
function agreeOnUser(chat, text, now) {
  const t = String(text || '').trim();
  if (!AGREE_CUE.test(t) || t.length < 12 || /\?\s*$/.test(t) && !/\bdeal\?\s*$/i.test(t) && !/\b(?:would you like|wanna|want to|how about|shall we)\b/i.test(t)) { chat.set('agree_pending', ''); return; }
  chat.set('agree_pending', JSON.stringify({ text: t.slice(0, 180), t: now }));
}
function agreeOnReply(chat, reply, now) {
  let p = null; try { p = JSON.parse(chat.get('agree_pending', '') || 'null'); } catch (err) { p = null; }
  chat.set('agree_pending', '');
  if (!p || now - p.t > 120) return;
  const r = String(reply || '');
  if (AGREE_NO.test(r) || !AGREE_YES.test(r)) return;
  const a = agreeRead(chat).filter(x => x.text !== p.text);
  a.push({ text: p.text, t: Math.round(now) });
  agreeWrite(chat, a);
  moodLog('agreed: ' + p.text.slice(0, 80));
  agreeApply(chat, now);
}
function agreeApply(chat, now) {
  const a = agreeRead(chat).filter(x => now - x.t < 2400);   // 40 minutes
  agreeWrite(chat, a);
  const text = a.length ? ('Earlier ' + moodNames(chat).user + ' and ' + moodNames(chat).name + ' agreed on: ' + a.map(x => '"' + x.text + '"').join(' | ') + '. This still stands.') : '';
  let last = ''; try { last = chat.get('agreed_ctx', ''); } catch (err) {}
  if (text === last) return;
  try { if (text) chat.setContext('agreed', text); else chat.setContext('agreed'); chat.set('agreed_ctx', text); } catch (err) { moodLog('could not set agreed context: ' + err); }
}

// a note for ONE reply (cleared at the next user message): why her body did not do what he asked, or that he was gone a while
function moodNote(chat, text) {
  try {
    if (text) { chat.setContext('mood_note', text); chat.set('mood_note', text); moodLog('note -> ' + text); }
    else if (chat.get('mood_note', '')) { chat.setContext('mood_note'); chat.set('mood_note', ''); }
  } catch (err) { moodLog('could not set note: ' + err); }
}
function moodWaitingNote(chat, s, now) {
  let last = null;
  try { last = chat.get('user_t', null); } catch (err) {}
  if (last === null || last === undefined) return '';
  const gap = now - last;
  if (gap < MOOD_CFG.waitingAfter) return '';
  const mins = Math.max(1, Math.round(gap / 60));
  s.e = moodClamp(s.e - 0.1, 0, 1);   // waiting is dull
  if (gap >= MOOD_CFG.waitingLong) return moodNames(chat).user + ' said nothing for about ' + mins + ' minutes; she noticed, and whatever she was doing meanwhile, she is not going to pretend she did not';
  return moodNames(chat).user + ' was quiet for a few minutes; she noticed';
}

function moodApplyContext(chat, s) {
  const text = moodDescribe(s, chat);
  let last = '';
  try { last = chat.get('mood_context', ''); } catch (err) {}
  if (text === last) return text;
  try {
    if (text) chat.setContext('mood', text); else chat.setContext('mood');
    chat.set('mood_context', text);
    moodLog('context (' + text.length + ' chars) -> ' + (text || '(cleared)'));
  } catch (err) { moodLog('could not set context: ' + err); }
  return text;
}

// push the mood into E-Motion (only if its plugin id is filled in above and emotionLive is true)
// a value is re-sent only when it moved by at least this much (keeps the trigger traffic down)
const EMO_EPS = { 'Max Smile (Morphs)': 0.05, 'Smile Morphs Offset': 0.02, 'Valence Speed Mult': 0.15, 'Arousal Speed Mult': 0.2,
                  'Mood Degrade Speed Mult': 0.4, 'Expression Change Chance': 4, 'Breath Speed Mult': 0.1 };
function moodPushEmotion(chat, s) {
  const targets = {
    'Personality Extraversion': Math.round(moodClamp(50 + 40 * s.w - 25 * s.i - 15 * s.h, 5, 95)),
    'Personality Stableness': Math.round(moodClamp(50 - 30 * s.i - 15 * (1 - s.c) - 10 * s.h, 5, 95))
  };
  const r2 = x => Math.round(x * 100) / 100;
  if (MOOD_CFG.emotionFace) {
    const wp = Math.max(0, s.w);
    targets['Max Smile (Morphs)'] = r2(moodClamp(0.55 + 0.45 * wp - 0.6 * s.i - 0.5 * s.h, 0, 1));
    targets['Smile Morphs Offset'] = r2(moodClamp(0.06 * wp - 0.14 * s.i - 0.1 * s.h, -0.2, 0.08));
    targets['Valence Speed Mult'] = r2(moodClamp(1 + 1.5 * wp - 0.8 * s.i - 0.6 * s.h, 0.2, 3));
    targets['Arousal Speed Mult'] = r2(moodClamp(0.6 + 2.5 * s.a - 0.5 * s.i, 0.3, 4));
    targets['Mood Degrade Speed Mult'] = r2(moodClamp(1 + 6 * s.i + 4 * s.h - 0.5 * wp, 0.5, 10));
    targets['Expression Change Chance'] = Math.round(moodClamp(20 + 25 * s.e - 15 * s.i - 10 * s.h, 5, 60));
    targets['Breath Speed Mult'] = r2(moodClamp(1 + 0.5 * s.a + 0.3 * (s.e - 0.5) + 0.4 * s.i, 0.6, 2));
  }
  const avoid = (s.c < 0.45 || s.i > 0.6 || s.h > 0.5);
  let last = {};
  try { last = JSON.parse(chat.get('mood_pushed', '{}')) || {}; } catch (err) { last = {}; }
  const sent = {};
  const names = Object.keys(targets);
  for (const k of names) {
    const v = targets[k];
    const eps = EMO_EPS[k] !== undefined ? EMO_EPS[k] : 4;
    if (last[k] === undefined || Math.abs(last[k] - v) >= eps) {
      sent[k] = v;
      if (MOOD_CFG.emotionLive && MOOD_CFG.emotionPlugin) {
        try { chat.appTrigger('Float', MOOD_CFG.emotionAtom, MOOD_CFG.emotionPlugin, k, v); } catch (err) { moodLog('E-Motion send failed: ' + err); }
      }
      last[k] = v;
    }
  }
  if (last['Gaze Avoidance'] !== avoid) {
    sent['Gaze Avoidance'] = avoid;
    if (MOOD_CFG.emotionLive && MOOD_CFG.emotionPlugin) {
      try { chat.appTrigger('Bool', MOOD_CFG.emotionAtom, MOOD_CFG.emotionPlugin, 'Gaze Avoidance', avoid); } catch (err) { moodLog('E-Motion send failed: ' + err); }
    }
    last['Gaze Avoidance'] = avoid;
  }
  if (Object.keys(sent).length) {
    moodLog('E-Motion ' + (MOOD_CFG.emotionLive && MOOD_CFG.emotionPlugin ? 'sent ' : 'dry run, would send ') + JSON.stringify(sent));
    try { chat.set('mood_pushed', JSON.stringify(last)); } catch (err) {}
  }
}

function moodSummary(s) {
  const r = x => Math.round(x * 100) / 100;
  return s.st + ' | warmth ' + r(s.w) + ', irritation ' + r(s.i) + ', energy ' + r(s.e) + ', comfort ' + r(s.c) +
         ', hurt ' + r(s.h) + ', arousal ' + r(s.a) + ' (moment ' + r(s.ht || 0) + ')' + ', rapport ' + r(s.r || 0) + ', ledger ' + s.L.length + (s.feeling && s.t - s.feelingT < 600 ? ', she says: ' + s.feeling : '');
}

// her own words nudge her mood a little (at most once every 8 s), and a clear "I'm leaving" is followed by her body
function moodHearSelf(chat, text) {
  const f = moodReadSelf(text);
  if (f && chat.time - chat.get('self_t', -1e9) >= 8) {
    chat.set('self_t', chat.time);
    moodUpdate(chat, { ava_feeling: f, intensity: '3' }, null);
  }
  moodLeaveSync(chat, text);
}

// she says she is leaving: make the body agree with the words (once per cooldown)
const MOOD_LEAVE = /\b(?:i'?m|i am|i'?ll|i will|i'?m going to|i'?m gonna) (?:go(?:ing)? )?(?:to (?:my|the) (?:room|bedroom)|to bed|home|leave|leaving|walk(?:ing)? (?:out|away)|out of here)\b|\bi'?m (?:leaving|done here|done talking|out of here|outta here|storming off)\b|\bi'?m going to go (?:to (?:my|the) |now|home|upstairs|lie down|sleep|be alone)/i;
function moodLeaveSync(chat, text) {
  if (!MOOD_CFG.leaveSync || !MOOD_LEAVE.test(String(text || ''))) return;
  const now = chat.time;
  if (now - chat.get('leave_t', -1e9) < MOOD_CFG.leaveCooldown) return;
  chat.set('leave_t', now);
  moodLog('she is leaving, body follows -> ' + String(text).slice(0, 80));
  try {
    if (MOOD_CFG.collidersOff) chat.appTrigger('Bool', MOOD_CFG.emotionAtom, 'geometry', 'useAdvancedColliders', false);
    chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.bvhPlugin, 'Motion Request', 'walk away');
  } catch (err) { moodLog('leave failed: ' + err); }
}

// her body hears about her mood too: the motion prompter gets "[mood stance=... energy=...]" as a request of its own whenever the
// stance or the energy level changes (rarely, thanks to the hysteresis), and every movement request carries the same tag. The prompter
// (mood_style.py) turns it into the manner of her walks, dances and waves and into which idle motions she favours.
function moodEnergyLevel(s) { return s.e < 0.35 ? 'low' : (s.e > 0.65 ? 'high' : 'mid'); }
function moodPushBody(chat, s, now) {
  const level = moodEnergyLevel(s);
  chat.set('mood_energy', level);
  const key = s.st + '/' + level;
  if (key === String(chat.get('mood_body', '')) || now - chat.get('mood_body_t', -1e9) < MOOD_CFG.bodyCooldown) return;
  // (the prompter also learns the mood from the tag on every movement request, so a missed push only delays it)
  chat.set('mood_body', key);
  chat.set('mood_body_t', now);
  chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.bvhPlugin, 'Motion Request', '[mood stance=' + s.st + ' energy=' + level + ']');
  moodLog('body told: ' + key);
}

// v42: the six axes go to VaMRT_Face as one short string; sent when any axis moved by 0.03 or the stance changed (at most ~1/s)
function moodPushFace(chat, s) {
  if (!MOOD_CFG.faceLive || !MOOD_CFG.facePlugin) return;
  const r2 = x => Math.round(x * 100) / 100;
  const v = 'w=' + r2(s.w) + ' i=' + r2(s.i) + ' e=' + r2(s.e) + ' c=' + r2(s.c) + ' h=' + r2(s.h) + ' a=' + r2(s.a) + ' st=' + s.st;
  let last = null;
  try { last = JSON.parse(chat.get('face_pushed', 'null')); } catch (err) { last = null; }
  const moved = !last || last.st !== s.st || Math.abs(last.w - s.w) >= 0.03 || Math.abs(last.i - s.i) >= 0.03 || Math.abs(last.e - s.e) >= 0.03 ||
                Math.abs(last.c - s.c) >= 0.03 || Math.abs(last.h - s.h) >= 0.03 || Math.abs(last.a - s.a) >= 0.03;
  if (!moved) return;
  try {
    chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.facePlugin, 'Mood', v);
    chat.set('face_pushed', JSON.stringify({ w: s.w, i: s.i, e: s.e, c: s.c, h: s.h, a: s.a, st: s.st }));
    moodLog('face told: ' + v);
  } catch (err) { moodLog('face send failed: ' + err); }
}
function facePushBool(chat, name, value) {
  if (!MOOD_CFG.faceLive || !MOOD_CFG.facePlugin) return;
  try { chat.appTrigger('Bool', MOOD_CFG.emotionAtom, MOOD_CFG.facePlugin, name, value); } catch (err) { moodLog('face send failed: ' + err); }
}

// the whole update, used by both entry points (userText: the user's message, args: a feeling the model or her own speech reports)
function moodUpdate(chat, args, userText, fn, herText) {
  const now = chat.time;
  let s = moodDecay(moodRead(chat, now), now, moodDecayRate(chat));
  let heard = null, note = '';
  try { wardArousalSync(chat, s); } catch (err) { moodLog("wardrobe sync failed: " + err); }
  if (fn) fn(s, now);
  if (userText) { note = moodWaitingNote(chat, s, now); heard = moodAppraiseText(s, userText, now); try { relOnUser(chat, s, heard, userText); } catch (err) { console.log('CONSENT ease failed: ' + err); } try { agreeOnUser(chat, userText, now); agreeApply(chat, now); } catch (err) {} }
  if (herText) { const tone = moodReadHer(herText); if (tone) { moodApplyHer(s, tone); heard = 'her own tone: ' + tone; } }
  if (args) moodAppraiseFeeling(s, args, now);
  const before = s.st;
  moodFlags(s);
  s.st = moodStance(s);
  try { gearUpdate(chat, s); } catch (err) { console.log('CONSENT gear failed: ' + err); }
  moodWrite(chat, s);
  // the action scripts read this to decide what movement fits how she feels right now
  try { chat.set('mood_stance', s.st); } catch (err) {}
  try { moodPushBody(chat, s, now); } catch (err) { moodLog('body mood push failed: ' + err); }
  const what = userText ? ('heard ' + (heard || 'nothing notable') + ' -> ') : (herText ? (heard || 'her tone: plain') + ' -> ' : (args ? 'feeling ' + JSON.stringify(args) + ' -> ' : 'refresh -> '));
  moodLog(what + moodSummary(s) + (before !== s.st ? '  [stance ' + before + ' -> ' + s.st + ']' : ''));
  moodApplyContext(chat, s);
  if (userText) {                          // a new message: last turn's note is over, a waiting note (if any) replaces it
    let pend = ''; try { pend = String(chat.get('init_note', '') || ''); } catch (err) {}
    if (pend) { chat.set('init_note', ''); note = (note ? note + ' ' : '') + pend; }   // v55: what she just did on her own, for THIS reply
    moodNote(chat, note);
  }
  moodPushEmotion(chat, s);
  try { moodPushFace(chat, s); } catch (err) { moodLog('face push failed: ' + err); }
  return s;
}
// =================== END MOOD CORE ===================

// Standing rule for the model: the touch plugin's lines ("Alex kisses Ava.", "Alex touches Ava on the Breasts with His hand.") are
// stage directions. On 6 Nov the model answered one with the line itself ("Ava: Alex kisses Ava on the Mouth.") and it was spoken aloud.
try {
  const nmR = moodNames(chat);
  chat.setContext('mood_rules', 'Lines such as "' + nmR.user + ' kisses ' + nmR.name + '." or "' + nmR.user + ' touches ' + nmR.name + ' on the Breasts with His hand." describe what ' + nmR.user + ' just did. ' +
    'They are stage directions: never repeat, quote or narrate them. ' + nmR.name + ' reacts to them in her own spoken words only.');
} catch (err) { console.log('MOOD could not set the rules context: ' + err); }

// ---- v48: the Mood Lab's channel is Voxta FLAGS, not chat lines. VaMRT_Face 0.9.3 sets ml_set plus one code per axis
// (ml_w06 = warmth 0.6, ml_wm3 = warmth -0.3, ml_i00, ml_e06, ml_c09, ml_h00, ml_a06; tenths). Flags never enter the chat history,
// so the model does not see "mood test ..." lines and the memory writer cannot turn them into "Alex gives orders" (19 Nov: that
// memory made her sulk through an arousal 1.0 context). The flags are cleared once read.
// v51: the Face plugin's decay slider and lock, also as flags. ml_lock stays set while the lock is on (never cleared here);
// ml_dkNN (NN = tenths, 00..20) is read into the chat and cleared.
function moodDecayRate(chat) {
  try {
    if (typeof chat.hasFlag === 'function' && chat.hasFlag('ml_lock')) return 0;
    const v = parseFloat(chat.get('mood_decay', '1'));
    return isFinite(v) ? v : 1;
  } catch (err) { return 1; }
}
function moodLabDecayFromFlags(chat) {
  try {
    if (typeof chat.hasFlag !== 'function') return;
    for (let k = 0; k <= 20; k++) {
      const code = 'ml_dk' + (k < 10 ? '0' + k : String(k));
      if (chat.hasFlag(code)) {
        chat.set('mood_decay', String(k / 10));
        try { chat.setFlag('!' + code); } catch (err) { try { chat.setFlags(['!' + code]); } catch (err2) {} }
        console.log('MOOD lab: decay rate x' + (k / 10) + (chat.hasFlag('ml_lock') ? ' (locked)' : ''));
      }
    }
  } catch (err) {}
}
function moodLabFromFlags(chat) {
  try { moodLabDecayFromFlags(chat); } catch (err) {}
  try {
    if (typeof chat.hasFlag !== 'function' || !chat.hasFlag('ml_set')) return false;
    const vals = {}, clear = ['!ml_set'];
    for (const ax of ['w', 'i', 'e', 'c', 'h', 'a']) {
      for (let k = -10; k <= 10; k++) {
        if (k < 0 && ax !== 'w') continue;
        const code = 'ml_' + ax + (k < 0 ? 'm' + (-k) : (k < 10 ? '0' + k : '10'));
        if (chat.hasFlag(code)) { vals[ax] = k / 10; clear.push('!' + code); }
      }
    }
    try { clear.forEach(f => chat.setFlag(f)); } catch (err) { try { chat.setFlags(clear); } catch (err2) {} }
    if (!Object.keys(vals).length) return false;
    console.log('MOOD lab (flags): ' + JSON.stringify(vals));
    moodTestPreset(chat, vals);
    return true;
  } catch (err) { console.log('MOOD lab flags failed: ' + err); return false; }
}
chat.addEventListener("userMessageReceived", (e) => {
  // v63: the saved relationship comes first, so a load or a Lab value is in place before this message's decision (Pitfall 6)
  try { relSync(chat); } catch (err) {}
  try { if (!isSensor(e)) facePushBool(chat, 'User Speaking', true); } catch (err) {}
  try { moodLabFromFlags(chat); } catch (err) {}
  try { moodDebug('message role=' + (e && e.message ? e.message.role : '?') + ' sensor=' + isSensor(e) + ' text=' + String(e && e.message ? e.message.text : '').slice(0, 100)); } catch (err) {}
  if (isSensor(e)) {   // a touch / body message from the touch plugin: it moves arousal, and is never mistaken for something Alex said
    try { const tx = String(e.message.text || ''); moodUpdate(chat, null, null, (s, now) => moodTouch(chat, s, tx, now)); } catch (err) { console.log('MOOD touch failed: ' + err); }
    return;
  }
  try { chat.set('user_last', String(e && e.message ? e.message.text : '')); chat.set('user_t', chat.time); } catch (err) {}
  // testing: "mood test cold" puts her straight into a state so the voice / face / body can be checked without an evening of build-up.
  // The message still reaches the model (scripts cannot stop that), so do it in a lull. "mood test reset" clears it.
  // v45: Voxta delivers /noreply lines (the Mood Lab's Send button) only with the NEXT real message, all glued into one
  // text ("mood test w=.. mood test w=.. Great. how are you?"). Every command in the text is found and the LAST one wins;
  // the commands are then cut out so her real words are still weighed by the mood.
  let userText = String(e && e.message ? e.message.text : '');
  try {
    const cmdRe = /\/?(?:(?:secret|noreply|note)\s+)?mood\s+test\s+(?:(cold|guarded|hurt|withdrawn|furious|warm|aroused|tired|reset)\b|((?:[wiechaz]=-?\d*\.?\d+\s*)+(?:st=[a-z]+\s*)?))/gi;
    let last = null, m, n = 0;
    while ((m = cmdRe.exec(userText)) !== null) { last = m; n++; }
    if (last) {
      if (last[1]) moodTestPreset(chat, last[1].toLowerCase());
      else {
        const vals = {}; const re = /([wiechaz])=(-?\d*\.?\d+)/g; let mm;
        while ((mm = re.exec(last[2])) !== null) { const v = parseFloat(mm[2]); if (!isNaN(v)) vals[mm[1].toLowerCase()] = v; }
        moodTestPreset(chat, vals);
      }
      if (n > 1) console.log('MOOD test: ' + n + ' commands arrived together, applied the last');
      userText = userText.replace(cmdRe, ' ').replace(/\s+/g, ' ').trim();
      if (!userText) return;
    }
  } catch (err) { console.log('MOOD test failed: ' + err); }
  try { moodUpdate(chat, null, userText); } catch (err) { console.log('MOOD refresh failed: ' + err); }
  try { fastOnUser(chat, userText); } catch (err) { console.log('MOVE read failed: ' + err); }
});
function moodTestPreset(chat, which) {
  const P = {
    cold:      { i: 0.4, h: 0.1, w: 0.1, c: 0.6, e: 0.45, a: 0.05 },
    guarded:   { i: 0.4, h: 0.1, w: 0.1, c: 0.6, e: 0.45, a: 0.05 },
    hurt:      { i: 0.3, h: 0.6, w: 0.0, c: 0.4, e: 0.35, a: 0.0 },
    withdrawn: { i: 0.5, h: 0.5, w: -0.1, c: 0.3, e: 0.35, a: 0.0 },
    furious:   { i: 0.95, h: 0.3, w: -0.3, c: 0.3, e: 0.7, a: 0.0 },
    warm:      { i: 0.0, h: 0.0, w: 0.7, c: 0.9, e: 0.6, a: 0.12 },
    aroused:   { i: 0.0, h: 0.0, w: 0.6, c: 0.9, e: 0.6, a: 0.6, ht: 0.6 },
    tired:     { i: 0.0, h: 0.0, w: 0.3, c: 0.8, e: 0.12, a: 0.05 },
    reset:     null,
  };
  const preset = typeof which === 'object' ? which : P[which];
  let fromSt = ''; try { fromSt = moodRead(chat, chat.time).st || ''; } catch (err) {}
  moodUpdate(chat, null, null, (st) => {
    if (!preset) { const b = MOOD_CFG.baseline; st.i = b.irritation; st.h = b.hurt; st.w = b.warmth; st.c = b.comfort; st.e = b.energy; st.a = b.arousal; st.ht = 0; st.L = []; st.r = 0; st.z = REL_CFG.easeStart; }
    else { for (const k of Object.keys(preset)) st[k] = preset[k]; }
    st.t = chat.time;
  });
  console.log('MOOD test preset: ' + (typeof which === 'object' ? JSON.stringify(which) : which) + ' -> ' + moodSummary(moodRead(chat, chat.time)));
  // v46: a jump to another stance gets a transition line for her next two replies; without it the model keeps the argument
  // going from the history (19 Nov: furious -> playful, and she stayed furious for three turns)
  try {
    const toSt = moodRead(chat, chat.time).st || '';
    const mild = (a, b) => (a === 'engage' || a === 'playful') && (b === 'engage' || b === 'playful');   // relaxed <-> flirty: no lead-in needed
    if (fromSt && toSt && fromSt !== toSt && !mild(fromSt, toSt)) { chat.set('mood_shift_from', fromSt); chat.set('mood_shift_n', '2'); moodApplyContext(chat, moodRead(chat, chat.time)); }
    else { chat.set('mood_shift_n', '0'); }
  } catch (err) {}
}
// a few words for the stance she is leaving (the transition line)
function stanceWas(st, name, user) {
  if (st === 'disengage') return name + ' was furious with ' + user;
  if (st === 'withdrawn') return name + ' was cold and distant';
  if (st === 'guarded') return name + ' was wary and hard to charm';
  if (st === 'playful') return name + ' was warm and flirting';
  return name + ' was relaxed and at ease';
}
chat.addEventListener("speechComplete", (e) => { facePushBool(chat, 'Speaking', false); });
chat.addEventListener("speechStart", (e) => {
  facePushBool(chat, 'Speaking', true);
  try { moodDebug('she says (speechStart): ' + String(e && e.message ? e.message.text : '').slice(0, 120)); } catch (err) {}
  try { moodHearSelf(chat, e && e.message ? e.message.text : ''); } catch (err) { console.log('MOOD leave failed: ' + err); }
  try { if (!chat.get('gc_seen', false)) { const st2 = e && e.message ? e.message.text : ''; moodHearMarkers(chat, st2, 'speech'); moodHearHerWords(chat, st2, 'speech'); } } catch (err) { console.log('MOOD markers failed: ' + err); }
});
try {
  chat.addEventListener("generatingComplete", (e) => {
    try { moodDebug('reply complete: ' + String(e && e.message ? e.message.text : '').slice(0, 160)); } catch (err) {}
    try { const n = parseInt(chat.get('mood_shift_n', '0'), 10) || 0; if (n > 0) { chat.set('mood_shift_n', String(n - 1)); if (n - 1 === 0) moodApplyContext(chat, moodRead(chat, chat.time)); } } catch (err) {}
    try {
      // v57: she said (almost) the same thing twice in a row - the touch-driven turns were looping on one line. Her next reply is told.
      const cur = String(e && e.message ? e.message.text : '');
      const prev = String(chat.get('reply_last', '') || '');
      const norm = (x) => x.toLowerCase().replace(/[^a-z ]+/g, ' ').replace(/\s+/g, ' ').trim();
      const a = norm(cur), b = norm(prev);
      if (a && b && (a === b || (a.length > 30 && b.length > 30 && a.slice(0, 40) === b.slice(0, 40)))) {
        chat.set('init_note', 'Her last two lines were almost word for word the same. This time she says something new: a different sensation, a different request, a different place for his hands, or where this is going next; none of the sentences from those lines.');
        console.log('MOOD repeat: her reply repeated the previous one; next line is told to move on');
      }
      chat.set('reply_last', cur);
      chat.set('mood_turns', (parseInt(chat.get('mood_turns', '0'), 10) || 0) + 1);
      // v58: did the model put a voice style tag in? Logged every reply so the voice can be checked in the log instead of ElevenLabs History.
      // (If this always says "none" while ElevenLabs History shows the tags, Voxta strips them before the script sees the text.)
      try {
        const tags = cur.match(/<[a-z][a-z ]{1,20}>/gi) || [];
        const want = (String(chat.get('mood_context', '') || '').match(/^Voice for this reply:[^<]*(<[a-z ]+>)/i) || [])[1] || '';
        console.log('MOOD voice: tags in reply -> ' + (tags.length ? tags.join(' ') : 'none') + (want ? ' (asked for ' + want + ')' : ' (no style asked for)'));
      } catch (err) {}
    } catch (err) {}
    try { chat.set('gc_seen', true); const rt = e && e.message ? e.message.text : ''; moodHearMarkers(chat, rt, 'reply'); moodHearHerWords(chat, rt, 'reply'); } catch (err) { console.log('MOOD markers failed: ' + err); }
    try { const rt2 = e && e.message ? e.message.text : ''; if (moodReadHer(rt2)) moodUpdate(chat, null, null, null, rt2); } catch (err) { console.log('MOOD her tone failed: ' + err); }
    try { agreeOnReply(chat, e && e.message ? e.message.text : '', chat.time); } catch (err) { console.log('MOOD agreement failed: ' + err); }
    try { narrOnReply(chat, e && e.message ? e.message.text : ''); } catch (err) { console.log('NARR failed: ' + err); }
    try { initiativeOnReply(chat, e && e.message ? e.message.text : ''); } catch (err) { console.log('INIT failed: ' + err); }
  });
} catch (err) { console.log('MOOD could not listen for finished replies: ' + err); }


// ---- WHAT DO THE OTHER EVENTS CARRY? Touch lines arrive as "Event" messages and never reach userMessageReceived (seen in the logs),
// so listen on the events that do fire, log what each one holds (first 40 only), and treat any touch-like message found there as touch.
function moodShape(e) {
  const out = { keys: [], message: null };
  try { out.keys = Object.keys(e || {}); } catch (err) {}
  try { if (e && e.message) out.message = { role: String(e.message.role), text: String(e.message.text || '').slice(0, 90), keys: Object.keys(e.message) }; } catch (err) {}
  return out;
}
function moodSeenTouch(chat, text) {
  const key = String(text).slice(0, 80);
  let last = '', lastT = -1e9;
  try { last = chat.get('sensor_last', ''); lastT = chat.get('sensor_last_t', -1e9); } catch (err) {}
  if (key === last && chat.time - lastT < 2) return;       // the same line seen on two events
  try { chat.set('sensor_last', key); chat.set('sensor_last_t', chat.time); } catch (err) {}
  moodUpdate(chat, null, null, (s, now) => moodTouch(chat, s, String(text), now));
}
function moodWatch(name) {
  try {
    chat.addEventListener(name, (e) => {
      try {
        let n = 0; try { n = chat.get('probe_n', 0) | 0; } catch (err) {}
        if (n < 40) { chat.set('probe_n', n + 1); moodDebug('event ' + name + ' ' + JSON.stringify(moodShape(e))); }
      } catch (err) {}
      try { if (e && e.message && isSensor(e)) moodSeenTouch(chat, e.message.text); } catch (err) { console.log('MOOD touch failed: ' + err); }
      if (name === 'generating') {
        try {
          let ut = null; try { ut = chat.get('user_t', null); } catch (err) {}
          // no user message yet (an interaction right after the chat opened) counts as "a long time ago": the first test run
          // lost the arousal for exactly that reason
          if ((ut === null || chat.time - ut > 12) && chat.time - chat.get('evt_t', -1e9) > 4 && chat.time - chat.get('sensor_last_t', -1e9) > 4) {
            chat.set('evt_t', chat.time);   // a reply nobody asked for in words: almost always a touch event from the touch plugin
            moodDebug('event-driven turn (likely touch)');
            moodUpdate(chat, null, null, (s, now) => moodTouch(chat, s, moodNames(chat).user + ' touches ' + moodNames(chat).name + ' (where is not known).', now));
          }
          if (!chat.get('hist_probed', false)) { chat.set('hist_probed', true); moodDebug('chat keys ' + Object.keys(chat).join(',')); }
        } catch (err) {}
      }
      if (name === 'generating') { try { relSync(chat); } catch (err) {} try { moodLabFromFlags(chat); } catch (err) {} }
      if (name === 'generating') { try { moodUpdate(chat, null, null); } catch (err) { console.log('MOOD refresh failed: ' + err); } }
    });
  } catch (err) { console.log('MOOD could not listen to ' + name + ': ' + err); }
}
// Only event names this Voxta version knows: an unknown one stops the whole chat from starting (typingStart and typingEnd are NOT valid here), and
// the error cannot be caught from inside the script.
['generating', 'speechComplete'].forEach(moodWatch);

// ===================== WARDROBE =====================
// Two paths. (1) Alex's own words clearly ask her to undress or dress: code reads the request and does it once she has answered
// without refusing (a refusal in her reply cancels it). (2) She decides on her own (a game she lost, a deal, the moment): the model calls
// take_off_clothing / put_on_clothing, which have NO arguments, so a garbled argument name can no longer lose the call.
const WARD_CFG = {
  enabled: true,
  plugin: 'plugin#5_Bplus.SmartWardrobe',
  atom: 'Person',
  pendingSeconds: 120,     // a request waits this long for her answer
  skipIfIrritation: 0.65,  // too angry with him to oblige
  order: ['Top', 'Bottom', 'Bra', 'Panties', 'Shoes'],  // what "a piece of clothing" takes off next
  log: true
};
function wardLog(m) { if (WARD_CFG.log) console.log('WARDROBE ' + m); }

const WARD_PARTS = {
  top: 'Top', tops: 'Top', shirt: 'Top', blouse: 'Top', sweater: 'Top', jacket: 'Top', coat: 'Top', hoodie: 'Top',
  cardigan: 'Top', tank: 'Top', camisole: 'Top', tee: 'Top', jumper: 'Top',
  bottom: 'Bottom', bottoms: 'Bottom', skirt: 'Bottom', pants: 'Bottom', shorts: 'Bottom', jeans: 'Bottom',
  trousers: 'Bottom', leggings: 'Bottom',
  bra: 'Bra', bralette: 'Bra',
  panties: 'Panties', underwear: 'Panties', knickers: 'Panties', thong: 'Panties', undies: 'Panties', briefs: 'Panties',
  dress: 'Dress', gown: 'Dress',
  shoes: 'Shoes', boots: 'Shoes', heels: 'Shoes', sandals: 'Shoes', sneakers: 'Shoes',
  socks: 'Socks', stockings: 'Stockings', tights: 'Stockings', nylons: 'Stockings', pantyhose: 'Stockings'
};
const WARD_ALL = /\b(?:everything|all (?:of )?(?:your|the) (?:clothes|clothing)|your (?:clothes|clothing|cloths)|naked|nude)\b/;
const WARD_NEXT = /\b(?:piece|pieces|item|items|article|something|anything|one more|another|next one|it off)\b/;
// her own announcement: "I'll remove my skirt", "fine, the shirt comes off", "there goes my top" - she said it, so the wardrobe does it
const WARD_HER_OWN = /\b(?:i'?ll|i will|i'?m going to|i'?m gonna|i'?m|i am|let me|i guess i'?ll|fine,? i'?ll|i suppose i'?ll|how about i|i could|i can)\s+(?:just\s+|slowly\s+)?(?:remove|removing|take off|taking off|slip off|slipping off|slide off|lose|losing|ditch|ditching|shed|shedding|unbutton|unbuttoning|unzip|unzipping|unhook|strip off|stripping off|pull off|pulling off|kick off|kicking off|peel off|peeling off)\s+(?:my|the|this|these|that)\s+(\w+)|\b(?:there goes|off comes|off goes|say goodbye to)\s+(?:my|the|this)\s+(\w+)|\b(?:my|the|this|that)\s+(\w+)\s+(?:comes|is coming|goes|is going|can go|can come|has to come|needs to come)\s+off\b|\b(?:i'?ll|i will|i'?m going to|i'?m gonna|i'?m|i am|let me|i can|i could)\s+(?:just\s+|slowly\s+)?(?:take|taking|slip|slipping|pull|pulling|peel|peeling|kick|kicking|get|getting)\s+(?:my|the|this|these|that)\s+(\w+)\s+off\b/;
const WARD_ADDRESSED = /\b(?:you|your|you'?re|youre|ya|yourself|yours)\b/;
const WARD_SELF = /\b(?:my|mine|i'?ll|i will|i'?m|i can|let me|i have to|i must|i'?d)\b/;
const WARD_NEG = /\b(?:don'?t|do not|never|stop|won'?t|no need|without|not)\b[^.?!]{0,24}\b(?:take|remove|strip|undress|unbutton|unzip|put)\b/;
const WARD_OFF = /\b(?:take|takes|taking|pull|pulling|slip|slide|peel|kick|throw|toss|get)\b[^.?!]{0,40}?\boff\b/;
const WARD_VERB = /\b(?:remove|removing|ditch|shed|strip|undress|disrobe|unbutton|unzip|unhook|unclasp)\b/;
const WARD_LOSE = /\b(?:lose|losing|drop|dropping)\b[^.?!]{0,20}$/;
const WARD_OWE = /\bowe\b[^.?!]{0,30}\b(?:clothing|clothes|piece|item|article)\b/;
const WARD_START = /\b(?:start|begin) (?:with|by)\b/;
const WARD_DRESS = /\bget dressed\b|\bdress (?:up|yourself|again)\b|\bcover (?:up|yourself)\b|\bput (?:your |the |some |those )?(?:clothes|clothing|cloths) (?:back )?on\b|\bput (?:your |the |some )?(?:clothes|clothing|cloths) back\b/;
const WARD_PUTON = /\b(?:put|slip|pull|throw)\b[^.?!]{0,30}\bon\b/;
const WARD_MORE = /\b(?:see|show me|reveal|get) (?:a bit |a little |much |even )?more(?:[.,!?]|$| of (?:you\b(?! (?:art|work|music|story|stories|photos?|pictures?))|her\b|that|this|your (?:body|skin|figure|curves|legs|chest)))|\bsee the rest\b|\bthe rest of (?:you|it)\b/;
const WARD_REFUSE = /\b(?:no way|not a chance|nope|nah|not happening|not going to|not gonna|won'?t|will not|dream on|in your dreams|keep dreaming|forget it|forget about it|i'?d rather not|i refuse|not tonight|not yet|not so fast|not until|absolutely not|certainly not|over my dead|no,? (?:i|you|not|thanks|thank))\b|^\W*no\b(?! need| problem| worries| rush)/i;

function wardWords(t) { return String(t || '').toLowerCase().replace(/[^a-z]+/g, ' ').trim().split(' ').filter(w => w); }

// reads what Alex asked for: { state:'Undress'|'Dress', part:'Top'|...|'All'|'NEXT' } or null
function wardParse(text) {
  const parts = String(text || '').toLowerCase().replace(/[\u2018\u2019]/g, "'").split(/(?<=[.!?])\s+|\n+/);
  let found = null;
  for (const sentence of parts) {
    if (/\b(?:if|unless|whenever|suppose|would|could i|should i)\b/.test(sentence) && !/^\W*(?:now |ok |okay |please )*(?:take|remove|lose|strip|undress)\b/.test(sentence)) continue;
    const r = wardParseOne(sentence);
    if (r) found = r;
  }
  return found;
}
function wardParseOne(raw) {
  if (!raw.trim()) return null;
  const words = wardWords(raw);
  let part = null;
  for (const w of words) { if (WARD_PARTS[w]) { part = WARD_PARTS[w]; break; } }
  const addressed = WARD_ADDRESSED.test(raw) || /^\W*(?:now |ok |okay |so |then |and |please |come on |go on )*(?:take|remove|lose|drop|strip|undress|slip|pull|get|unbutton|unzip|ditch|shed|put|pick|choose)\b/.test(raw)
    || /\b(?:another|next|one more|a second) (?:piece|item|article|one)\b[^.?!]{0,30}\b(?:remove|take off|off|lose|ditch)\b/.test(raw);
  if (!addressed) return null;
  if (WARD_SELF.test(raw) && !/\b(?:you|your|yours|yourself)\b/.test(raw)) return null;
  if (WARD_NEG.test(raw)) return null;
  const all = WARD_ALL.test(raw);
  // removing
  let remove = false;
  if (WARD_OFF.test(raw) || WARD_VERB.test(raw)) remove = true;
  else if (part) {
    // "lose the top", "start with your shirt"
    for (const m of raw.matchAll(/\b(?:lose|losing|drop|dropping)\b/g)) {
      if (raw.slice(m.index, m.index + 40).split(/\s+/).some(w => WARD_PARTS[w.replace(/[^a-z]/g, '')])) remove = true;
    }
    if (WARD_START.test(raw)) remove = true;
  }
  if (!remove && WARD_OWE.test(raw) && /\byou\b/.test(raw)) remove = true;
  const dressWords = WARD_DRESS.test(raw) || (WARD_PUTON.test(raw) && (part || all));
  if (remove && !(dressWords && !WARD_OFF.test(raw) && !WARD_VERB.test(raw))) {
    // "strip poker" is a game, not an order
    if (/\bstrip (?:poker|tease|club)\b/.test(raw) && !WARD_OFF.test(raw)) return null;
    if (part) return { state: 'Undress', part: part };
    if (all) return { state: 'Undress', part: 'All' };
    if (/\b(?:undress|disrobe|strip)\b/.test(raw)) return { state: 'Undress', part: 'All' };
    return { state: 'Undress', part: 'NEXT' };
  }
  if (dressWords) return { state: 'Dress', part: part || 'All' };
  return null;
}

function wardState(chat) {
  try { const s = JSON.parse(chat.get('cloth_state', '{}')); return (s && typeof s === 'object') ? s : {}; } catch (err) { return {}; }
}
function wardSave(chat, s) { try { chat.set('cloth_state', JSON.stringify(s)); } catch (err) {} }

// do it (explicit = Alex asked, so repeat even when she is believed to be in that state already)
function wardApply(chat, state, part) {
  const s = wardState(chat);
  let p = part;
  if (p === 'NAMED') {
    let named = []; try { named = JSON.parse(chat.get('ward_named', '[]')) || []; } catch (err) { named = []; }
    const todo = named.filter(x => s[x] !== 'Undress');
    if (todo.length) {
      for (const x of todo) wardApply(chat, state, x);
      return todo.join('+');
    }
    p = 'NEXT';
  }
  if (p === 'NEXT') {
    p = WARD_CFG.order.find(x => s[x] !== 'Undress') || null;
    if (!p) { wardLog('nothing left to take off'); return null; }
  }
  try { chat.appTrigger('StringChooser', WARD_CFG.atom, WARD_CFG.plugin, p + ' Control', state); }
  catch (err) { wardLog('send failed: ' + err); return null; }
  if (p === 'All') { for (const x of WARD_CFG.order) s[x] = state; } else { s[p] = state; }
  wardSave(chat, s);
  wardLog(state + ' ' + p);
  try { moodUpdate(chat, null, null); } catch (err) {}
  return p;
}

// Why it no longer waits for the audio to finish: speechComplete can arrive 30-80 s late when the TTS is slow (or never, when playback is
// not reported). The request is now decided on her first two sentences (a refusal in either cancels it) or when she finishes, whichever is first.
function wardDecide(chat, want, reply, why) {
  chat.set('cloth_intent', '');
  chat.set('reply_acc', '');
  chat.set('reply_n', 0);
  if (chat.time - want.t > WARD_CFG.pendingSeconds) { wardLog('request expired'); return; }
  if (WARD_REFUSE.test(reply.trim())) { wardLog('she refused, nothing done: ' + reply.trim().slice(0, 80)); return; }
  let angry = 0;
  try { const m = JSON.parse(chat.get('mood_state', '{}')); if (m && typeof m.i === 'number') angry = m.i; } catch (err) {}
  if (want.state === 'Undress' && angry >= WARD_CFG.skipIfIrritation) { wardLog('too angry with him, nothing done'); moodNote(chat, moodNames(chat).user + ' asked her to undress; she is far too cross with him for that and says so'); return; }
  wardLog('deciding ' + why + ': ' + want.state + ' ' + want.part);
  wardApply(chat, want.state, want.part);
}

chat.addEventListener("userMessageReceived", (e) => {
  try {
    if (isSensor(e)) return;
    if (!WARD_CFG.enabled) return;
    const text = e && e.message ? e.message.text : '';
    chat.set('reply_acc', '');
    chat.set('reply_n', 0);
    const turn = (chat.get('ward_n', 0) | 0) + 1;
    chat.set('ward_n', turn);
    let want = wardParse(text);
    if (!want && WARD_MORE.test(String(text || '').toLowerCase())) {
      // "I'd love to see more" only means "take off more" once she has begun to undress
      const st = wardState(chat);
      if (WARD_CFG.order.some(x => st[x] === 'Undress')) want = { state: 'Undress', part: 'NEXT' };
    }
    if (want) {
      want.t = chat.time;
      // every garment named in the message, so "take them off" a moment later means those ("shirt and shoes", not the next in line)
      const named = []; for (const w of wardWords(text)) { const p = WARD_PARTS[w]; if (p && named.indexOf(p) < 0) named.push(p); }
      if (named.length) chat.set('ward_named', JSON.stringify(named));
      if (want.part === 'NEXT' && /\b(?:them|those|both)\b/i.test(String(text || ''))) want.part = 'NAMED';
      if (want.state === 'Undress' && named.length > 1 && want.part !== 'All') want.part = 'NAMED';   // "shirt and shoes": both
      chat.set('cloth_intent', JSON.stringify(want));
      chat.set('cloth_req_n', turn);     // this turn's clothing is handled here: the model's own clothing actions stand aside for it
      wardLog('heard a request: ' + want.state + ' ' + want.part + ' <- ' + String(text).slice(0, 80));
    } else {
      chat.set('cloth_intent', '');
    }
  } catch (err) { console.log('WARDROBE read failed: ' + err); }
});
chat.addEventListener("speechStart", (e) => {
  try {
    const raw = chat.get('cloth_intent', '');
    const sentence = String(e && e.message ? e.message.text : '');
    if (!raw && WARD_CFG.enabled) {
      // nothing asked this turn, but she just announced it herself (the 6 Nov game: "I'll remove my skirt. You happy now?" and nothing moved)
      const m = WARD_HER_OWN.exec(sentence.toLowerCase().replace(/[\u2018\u2019]/g, "'"));
      if (m) {
        const word = (m[1] || m[2] || m[3] || m[4] || '').replace(/[^a-z]/g, '');
        const part = WARD_PARTS[word];
        if (part && !WARD_NEG.test(sentence.toLowerCase())) {
          const st = wardState(chat);
          if (st[part] !== 'Undress') { wardLog('her own word: ' + sentence.trim().slice(0, 60)); wardApply(chat, 'Undress', part); }
        }
      }
      return;
    }
    if (!raw || !WARD_CFG.enabled) return;
    const acc = (String(chat.get('reply_acc', '')) + ' ' + sentence).slice(-600);
    const n = (chat.get('reply_n', 0) | 0) + 1;
    chat.set('reply_acc', acc);
    chat.set('reply_n', n);
    const want = JSON.parse(raw);
    if (WARD_REFUSE.test(acc.trim())) { wardDecide(chat, want, acc, 'after a refusal'); return; }
    if (n >= 2) wardDecide(chat, want, acc, 'after her second sentence');
  } catch (err) { console.log('WARDROBE failed: ' + err); }
});
chat.addEventListener("speechComplete", (e) => {
  try {
    const raw = chat.get('cloth_intent', '');
    if (!raw || !WARD_CFG.enabled) return;
    const want = JSON.parse(raw);
    const heard = String(e && e.message ? e.message.text : '') + ' ' + String(chat.get('reply_acc', ''));
    if (!heard.trim()) return;   // a cancelled or empty message: keep waiting for the real reply
    wardDecide(chat, want, heard, 'when she finished');
  } catch (err) { console.log('WARDROBE failed: ' + err); }
});
// =================== END WARDROBE ===================

// A movement agreed to over several messages ("I'd love to see you dance" ... "Yes please" ... "I'm waiting") stays
// open for the next few messages, so the dance is not thrown away because the last message holds no movement word.
const MOVE_WINDOW_MESSAGES = 4;
const MOVE_CUE_SHARED = /\b(?:stand|sit|walk|stroll|march|pace|dance|dancing|wave|spin|twirl|stretch|kneel|squat|crouch|bend|lean|toes|lie|lay|hug|pose|freeze|strut|sway|step|move|follow|show me|get up|get down|turn (?:around|away|back|to|left|right|over)|come (?:here|over|closer|to me|with me)|go (?:stand|sit|walk|over (?:there|here|to the))|back up|hold (?:it|that|still|there|the pose|position)|raise|lift|reach|point|clap|jump|hop|kick|bow|curtsy|curtsey|salute|nod|shake|wiggle|shimmy|twist|rotate|cross|fold|crawl|run|jog|skip|tiptoe|climb|rise|flex|lunge|stomp|tap|shrug|tilt|wink|spread|your (?:right |left )?(?:hand|hands|arm|arms|leg|legs|head|foot|feet|knee|knees|finger|fingers|shoulder|shoulders))\b/i;
chat.addEventListener("userMessageReceived", (e) => {
  try {
    if (isSensor(e)) return;
    const text = e && e.message ? String(e.message.text || '') : '';
    let left = chat.get('move_cue_left', 0);
    if (MOVE_CUE_SHARED.test(text)) left = MOVE_WINDOW_MESSAGES; else if (left > 0) left -= 1;
    chat.set('move_cue_left', left);
  } catch (err) {}
});

// ===================== RELATIONSHIP, GEAR AND CONSENT (v62, step 1) =====================
// Design: claude/relationship_and_consent_design.md. Code decides BEFORE she answers whether she does what he asked; her body follows
// the decision and the model is told the outcome for that one reply, so speech and body cannot disagree (22 Nov 15:12: she bent over
// and held it while saying "I don't answer to orders like that" - the refusal was read from her wording and that wording was not on
// the list).
//   relationship (her feelings about him, slow): trust, affection, respect, familiarity          0..1
//   personality  (hers, slower still):           pride, boldness, trustfulness, agreeableness, forgiveness   0..1
//   ease (this session): how settled-in she is with him right now. It starts low every chat and climbs with pleasant, patient turns;
//   pressure and rudeness knock it down. Below REL_CFG.boldAt she is in her SHY gear, above it in her CONFIDENT gear (the card's two gears).
// Step 1 keeps all of it in the chat (it resets with a new chat); step 2 moves it to a file kept by VaMRT_Face, with sliders.
const REL_CFG = {
  on: true, log: true,
  // seeded from Eva's card (22 Nov): "has known him since childhood, trusts him more than anyone, deeply attracted"; "slow to trust"
  rel: { trust: 0.75, affection: 0.70, respect: 0.50, familiarity: 0.80 },
  per: { pride: 0.60, boldness: 0.65, trustfulness: 0.35, agreeableness: 0.45, forgiveness: 0.40 },
  easeStart: 0.35, boldAt: 0.60, shyAt: 0.45,           // hysteresis: confident from 0.60 up, back to shy only below 0.45
  easePleasant: 0.07, easeNeutral: 0.025, easeOffence: 0.30, easeOrder: 0.05, easePush: 0.20,
  band: 0.03,                                            // v63: within this much of a threshold a hash of the request and the state decides (relRoll), not chance
  yesAt: 0.10, reluctantAt: 0.0, conditionalAt: -0.12,   // score >= yesAt: yes; >= 0: reluctant yes; >= -0.12: conditional; below: no
  capPerChat: 0.15,                                      // one chat cannot move a relationship value further than this
  // v63 step 2 (MIND lines): the Face keeps her values. helloEvery: ask again after this many chat-seconds while no block has come;
  // waitAfter: after this long without an answer say once that she decides on card values and saves nothing.
  mindLog: true, helloEvery: 5, waitAfter: 10
};
function relLog(m) { if (REL_CFG.log) console.log('CONSENT ' + m); }
// ===================== MIND: SAVED RELATIONSHIP (v63, step 2) =====================
// Design: the project working notes (SKELETON.md) (MIND PROTOCOL v1; the Face half is plans 01-13 and 01-06).
// Her relationship and personality are KEPT BY VaMRT_Face, one save per character + user pair. The chat variable rel_state is only the
// script's working copy: it is rebuilt from the Face's save at every load and never trusted across runs (Pitfall 9: after a resume it
// can disagree with the file the owner edited in the Lab).
//   script -> Face  the parameter 'Relationship', a JSON text: op 'hello' (who we are, the card seeds) and op 'set' (the values after a change).
//                   Every message carries a nonce n that climbs, because an identical text does not call back (Pitfall 5).
//   Face -> script  ONE block of Voxta flags: rl_set, nine value codes in hundredths (rl_tNN rl_aNN rl_rNN rl_fNN ps_pNN ps_bNN ps_tNN
//                   ps_aNN ps_fNN), rl_vNN (the file's rev % 100), then [rl_hold] [rl_zNN] [rl_new | rl_bad], rl_ok LAST.
// Rules that carry the whole design:
//  * D-00c / Pitfall 1: nothing goes to the Face as a 'set' until a COMPLETE block has been applied in this run (M.loaded), and never after
//    rl_bad. Until then she decides on the card's seeds, says so once (MIND waiting) and saves nothing, so seeds can never be written
//    over a save, however late or never the Face answers.
//  * Pitfall 2 / 3: a block is applied only with rl_set AND rl_ok and exactly one code per axis; half a block waits, a doubled axis is cleared
//    and asked for again. What was read is cleared in the same handler. Stale codes from an earlier chat (a resume keeps flags) are
//    cleared before the first hello, so a block counts only if it answers THIS run's hello.
//  * D-00b: nothing here reaches the chat history or the model's context. The code below only uses chat.get / set / hasFlag / setFlag /
//    setFlags / appTrigger and console.log, and values come from flags only: no typed command sets them (Pitfall 17).
//  * Pitfall 10: the key is the raw character + user name. moodNames() falls back to 'Ava' / 'Alex', which would save one pair's
//    values under another pair's name, so it is NOT used here; with a name missing there is no hello and no save.
// The flag names are plain letters and digits: Voxta 1.10.3 rejects dotted names and that host error is not catchable from here
// (docs/spikes_phase1.md S1d / S1f).
function mindLog(m) { if (REL_CFG.mindLog) console.log('MIND ' + m); }
// [code prefix, axis] in protocol order. t a r f live on R, the five personality values on R.p
const MIND_CODES = [['rl_t', 't'], ['rl_a', 'a'], ['rl_r', 'r'], ['rl_f', 'f'], ['ps_p', 'pride'], ['ps_b', 'boldness'], ['ps_t', 'trustfulness'], ['ps_a', 'agreeableness'], ['ps_f', 'forgiveness']];
const MIND_WORD = { t: 'trust', a: 'affection', r: 'respect', f: 'familiarity', pride: 'pride', boldness: 'boldness', trustfulness: 'trustfulness', agreeableness: 'agreeableness', forgiveness: 'forgiveness' };
const MIND_CONTROL = ['rl_set', 'rl_ok', 'rl_hold', 'rl_new', 'rl_bad'];
// One token per script run, made at module level: a resume runs the script again, so a resume is a new run and loads again. This is the
// one use of the random-number function outside the Phase 4 undress roll, and it is allowed because a run token is not a decision.
const MIND_RUN = (function () {
  try { return Math.random().toString(36).slice(2, 8) || '0'; } catch (err) { try { return String(chat.time); } catch (err2) { return '0'; } }
})();
function mindGet(R, k) { return k.length === 1 ? R[k] : R.p[k]; }
function mindValues(R) { const o = {}; MIND_CODES.forEach((c) => { o[c[1]] = Math.round(mindGet(R, c[1]) * 10000) / 10000; }); return o; }
function mindBody(v) {
  return { rel: { trust: v.t, affection: v.a, respect: v.r, familiarity: v.f },
           per: { pride: v.pride, boldness: v.boldness, trustfulness: v.trustfulness, agreeableness: v.agreeableness, forgiveness: v.forgiveness } };
}
// the script's memory of this run's handshake (chat variable mind_state). A run token that differs means a new run: start fresh.
function mindRead(chat) {
  let M = null;
  try { const raw = chat.get('mind_state', ''); if (raw) M = JSON.parse(raw); } catch (err) { M = null; }
  if (!M || typeof M !== 'object' || M.run !== MIND_RUN) {
    M = { run: MIND_RUN, loaded: false, rev: 0, hold: false, n: (M && typeof M.n === 'number') ? M.n : 0, helloAt: -1e9, firstHelloAt: null, hellos: 0,
          waitLogged: false, noNamesLogged: false, cleared: false, isNew: false, bad: false, badLogged: false, pushed: null, zPushed: null };
  }
  return M;
}
function mindWrite(chat, M) { try { chat.set('mind_state', JSON.stringify(M)); } catch (err) {} }
function mindNames(chat) {
  let c = null, u = null;
  try { if (chat.Character && typeof chat.Character.Name === 'string' && chat.Character.Name.trim().length) c = chat.Character.Name; } catch (err) {}
  try { if (chat.User && typeof chat.User.Name === 'string' && chat.User.Name.trim().length) u = chat.User.Name; } catch (err) {}
  return (c !== null && u !== null) ? { c: c, u: u } : null;
}
function mindSend(chat, M, op, extra) {
  const nm = mindNames(chat);
  if (!nm) return false;
  const msg = Object.assign({ v: 1, op: op, n: ++M.n, run: MIND_RUN, c: nm.c, u: nm.u }, extra || {});
  try { chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.facePlugin, 'Relationship', JSON.stringify(msg)); return true; }
  catch (err) { mindLog('send failed: ' + err); return false; }
}
// hundredths scan 00..100 for one prefix: null (none), the value (one code) or 'many' (two or more). 'found' collects every code seen.
function mindScan(chat, prefix, found) {
  let n = 0, val = null;
  for (let k = 0; k <= 100; k++) {
    const code = prefix + (k < 10 ? '0' + k : String(k));
    if (chat.hasFlag(code)) { n++; val = k / 100; if (found) found.push(code); }
  }
  return n === 0 ? null : (n === 1 ? val : 'many');
}
// the clear idiom of the Mood Lab: setFlag('!name') per name works on 1.10.3 (docs/spikes_phase1.md S1d), setFlags is the fallback.
// Clears show from the NEXT handler on, never in the same one (S1e).
function mindClear(chat, names) {
  if (!names.length) return;
  const clear = names.map((n) => '!' + n);
  try { clear.forEach((f) => chat.setFlag(f)); } catch (err) { try { chat.setFlags(clear); } catch (err2) {} }
}
// everything a block could have left behind: the nine codes, rl_v, rl_z and the control flags. Returns how many were cleared.
function mindClearStale(chat) {
  const found = [];
  MIND_CONTROL.forEach((f) => { if (chat.hasFlag(f)) found.push(f); });
  MIND_CODES.forEach((c) => { mindScan(chat, c[0], found); });
  mindScan(chat, 'rl_v', found); mindScan(chat, 'rl_z', found);
  mindClear(chat, found);
  return found.length;
}
function mindHello(chat, M, now, label) {
  let z = REL_CFG.easeStart;
  try { const s = moodRead(chat, now); if (typeof s.z === 'number') z = s.z; } catch (err) {}
  const ok = mindSend(chat, M, 'hello', { seed: { rel: Object.assign({}, REL_CFG.rel), per: Object.assign({}, REL_CFG.per) }, ease: z });
  const first = M.hellos === 0;
  M.hellos++; M.helloAt = now;
  if (M.firstHelloAt === null) M.firstHelloAt = now;
  if (M.zPushed === null) M.zPushed = z;
  if (ok && first) mindLog('hello to VaMRT_Face (' + label + ')');
}
// A complete block (rl_set and rl_ok are both present): read it whole, clear what was read, then apply it or give it up.
function mindApply(chat, M, label, now) {
  const found = [];
  MIND_CONTROL.forEach((f) => { if (chat.hasFlag(f)) found.push(f); });
  const isBad = chat.hasFlag('rl_bad'), isNew = chat.hasFlag('rl_new'), hold = chat.hasFlag('rl_hold');
  const vals = {}; let problem = '';
  if (!isBad) {
    for (const c of MIND_CODES) {
      const got = mindScan(chat, c[0], found);
      if (got === null) { if (!problem) problem = 'missing ' + MIND_WORD[c[1]]; }
      else if (got === 'many') { if (!problem) problem = 'two codes for ' + MIND_WORD[c[1]]; }
      else vals[c[1]] = got;
    }
  }
  const rv = mindScan(chat, 'rl_v', found);
  const rz = mindScan(chat, 'rl_z', found);             // only there when the owner moved the ease slider; two of them are ignored
  if (!isBad && !problem && typeof rv !== 'number') problem = rv === null ? 'missing revision' : 'two revisions';
  mindClear(chat, found);
  if (isBad) {
    M.bad = true; M.loaded = false;
    if (!M.badLogged) { M.badLogged = true; mindLog('not loaded: the save for ' + label + ' is unreadable - saving nothing; fix it in the Relationship Lab'); }
    return;
  }
  if (problem) { mindLog('block not applied: ' + problem); mindHello(chat, M, now, label); return; }   // asked again at once: it answers a block, not the timer
  const rev = Math.round(rv * 100);
  if (!M.loaded) {
    // the first block of this run is the load: the file wins over the chat's old rel_state, values and baselines both (Pitfall 9)
    const R = { t: vals.t, a: vals.a, r: vals.r, f: vals.f, t0: vals.t, a0: vals.a, r0: vals.r, f0: vals.f,
                p: { pride: vals.pride, boldness: vals.boldness, trustfulness: vals.trustfulness, agreeableness: vals.agreeableness, forgiveness: vals.forgiveness } };
    relStore(chat, R);
    M.loaded = true; M.bad = false; M.badLogged = false; M.rev = rev; M.hold = hold; M.isNew = isNew; M.pushed = mindValues(R);
    const f2 = (x) => (Math.round(x * 100) / 100);
    const bits = ['rev ' + rev];
    if (M.waitLogged && M.firstHelloAt !== null) bits.push('late after ' + Math.round(now - M.firstHelloAt) + ' s');
    if (isNew) bits.push('no save yet: card values');
    mindLog('loaded ' + label + ' (' + bits.join(', ') + '): trust ' + f2(R.t) + ' affection ' + f2(R.a) + ' respect ' + f2(R.r) + ' familiarity ' + f2(R.f)
      + ' | pride ' + f2(R.p.pride) + ' boldness ' + f2(R.p.boldness) + ' trustfulness ' + f2(R.p.trustfulness) + ' agreeableness ' + f2(R.p.agreeableness) + ' forgiveness ' + f2(R.p.forgiveness)
      + ' | hold ' + (hold ? 'on' : 'off'));
  } else {
    // a later block: the owner moved something in the Lab, or the Face refused a set of ours and told us what the file really holds.
    // D-06 / Pitfall 8: every axis that differs by more than 0.005 takes the block's value AND, for t a r f, becomes that axis's new
    // per-chat baseline (otherwise relMove's cap would pull a hand-set value back to the old baseline). The other axes keep theirs.
    const R = relState(chat), changed = [];
    MIND_CODES.forEach((c) => {
      const k = c[1], old = mindGet(R, k);
      if (Math.abs(vals[k] - old) <= 0.005) return;
      changed.push(MIND_WORD[k] + ' ' + old.toFixed(2) + ' -> ' + vals[k].toFixed(2));
      if (k.length === 1) { R[k] = vals[k]; R[k + '0'] = vals[k]; } else R.p[k] = vals[k];
    });
    if (changed.length) relStore(chat, R);
    const holdWas = M.hold, revWas = M.rev, pushed = {};
    MIND_CODES.forEach((c) => { pushed[c[1]] = Math.round(vals[c[1]] * 10000) / 10000; });
    // D-08: what the Face holds IS what we have pushed, so a Lab value is never echoed back as a set of ours
    M.rev = rev; M.hold = hold; M.isNew = isNew; M.pushed = pushed;
    if (changed.length) mindLog('lab set (rev ' + rev + '): ' + changed.join(', '));       // the line reads 'MIND lab set (rev N): trust 0.62 -> 0.90'
    else if (rev !== revWas) mindLog('resync (rev ' + rev + '): no change');
    if (hold !== holdWas) mindLog(hold ? 'hold on: the nine saved values are frozen' : 'hold off');
  }
  if (typeof rz === 'number') mindEase(chat, M, rz);
}
// Lab ease (rl_zNN): her ease for this chat. It is a session value, not part of the save (D-00a), so it goes into the mood state only.
// The gear follows from it at the next update (gearUpdate).
function mindEase(chat, M, z) {
  try {
    const s = moodRead(chat, chat.time);
    if (typeof s.z !== 'number' || Math.abs(s.z - z) >= 0.005) {
      s.z = moodClamp(z, 0, 1); moodWrite(chat, s);
      mindLog('ease set by the Lab: ' + z.toFixed(2));
    }
    M.zPushed = z;                                     // not echoed back to the Face as a set of ours
  } catch (err) { mindLog('ease failed: ' + err); }
}
function relSync(chat) {
  try {
    if (!REL_CFG.on || !MOOD_CFG.faceLive || !MOOD_CFG.facePlugin || typeof chat.hasFlag !== 'function') return;
    const now = chat.time, nm = mindNames(chat), M = mindRead(chat);
    if (!nm) {
      if (!M.noNamesLogged) { M.noNamesLogged = true; mindWrite(chat, M); mindLog('no names: this chat has no character or user name, so her relationship is not loaded or saved (card values)'); }
      return;
    }
    const label = consentClean(nm.c) + '+' + consentClean(nm.u);
    if (!M.cleared) {                                  // the first handler of this run
      const n = mindClearStale(chat);
      M.cleared = true;
      if (n > 0) mindLog('cleared ' + n + ' relationship codes left over from an earlier chat');
      mindHello(chat, M, now, label);
      mindWrite(chat, M);
      return;
    }
    if (chat.hasFlag('rl_set') && chat.hasFlag('rl_ok')) mindApply(chat, M, label, now);
    else if (!M.loaded && !M.bad) {
      if (now - M.helloAt >= REL_CFG.helloEvery) mindHello(chat, M, now, label);
      if (!M.waitLogged && M.firstHelloAt !== null && now - M.firstHelloAt >= REL_CFG.waitAfter) {
        M.waitLogged = true;
        mindLog('waiting for VaMRT_Face (hello ' + M.hellos + '): deciding on card values, saving nothing');
      }
    }
    mindWrite(chat, M);
  } catch (err) { console.log('MIND sync failed: ' + err); }
}
// the one reader of her values: the working copy in rel_state, or the card's seeds when there is none. R.hold says whether the Lab froze them.
function relState(chat) {
  let R = null;
  try { const raw = chat.get('rel_state', ''); if (raw) R = JSON.parse(raw); } catch (err) { R = null; }
  if (!R || typeof R.t !== 'number') {
    const a = REL_CFG.rel;
    R = { t: a.trust, a: a.affection, r: a.respect, f: a.familiarity, t0: a.trust, a0: a.affection, r0: a.respect, f0: a.familiarity, p: Object.assign({}, REL_CFG.per) };
  }
  if (!R.p) R.p = Object.assign({}, REL_CFG.per);
  R.hold = false;
  try { const M = mindRead(chat); R.hold = !!(M.loaded && !M.bad && M.hold); } catch (err) {}
  return R;
}
// the one writer: the working copy always, the Face only when something moved AND the load has happened (D-00c).
// why: a short text for the Face's log; ease: her ease now (0..1), which goes to the Face for the Lab but never into the file (D-00a).
function relStore(chat, R) { try { const W = Object.assign({}, R); delete W.hold; chat.set('rel_state', JSON.stringify(W)); } catch (err) {} }
function relCommit(chat, R, why, ease) {
  relStore(chat, R);
  try {
    const M = mindRead(chat);
    if (!M.loaded || M.bad || !M.pushed) return;
    const cur = mindValues(R);
    let moved = false;
    MIND_CODES.forEach((c) => { if (Math.abs(cur[c[1]] - M.pushed[c[1]]) >= 0.005) moved = true; });
    if (R.hold) moved = false;                       // hold: the nine values are frozen (D-07)
    const z = typeof ease === 'number' ? Math.round(ease * 100) / 100 : null;
    const easeMoved = z !== null && (M.zPushed === null || Math.abs(z - M.zPushed) >= 0.01);
    if (!moved && !easeMoved) return;
    const body = mindBody(moved ? cur : M.pushed);
    const sent = mindSend(chat, M, 'set', { rev: M.rev, rel: body.rel, per: body.per, ease: z !== null ? z : (M.zPushed !== null ? M.zPushed : REL_CFG.easeStart), why: consentClean(why) });
    if (sent) {
      if (moved) { M.rev = (M.rev + 1) % 100; M.pushed = cur; }   // a set the Face accepts moves its rev by one
      if (z !== null) M.zPushed = z;
    }
    mindWrite(chat, M);
  } catch (err) { mindLog('commit failed: ' + err); }
}
// v63 step 3 (plan 01-10, AGN-08): what the owner reads in the Relationship Lab's "Why did she do that?" box and what the Face saves in the dated event
// log. op 'decision' { rec, save }: the record of one consent decision, the same object that was stored in consent_last (never formatted
// here: the Face writes the sentence). op 'event' { kind: 'offence', text, save: true }: an offence that cost trust or respect.
// Sent only once the save is loaded (M.loaded and not M.bad), so nothing is sent before a load, after a late failure or to an unreadable save
// (D-00c). A send never changes a decision or the relationship (a failure logs one MIND line). Neither op moves the file's rev: the script's
// rev count (relCommit) only follows its own accepted sets, and the Face keeps the rev for events (24 Nov, the owner).
function mindSendRecord(chat, op, extra) {
  try {
    const M = mindRead(chat);
    if (!M.loaded || M.bad) return false;
    const ok = mindSend(chat, M, op, extra);
    mindWrite(chat, M);                                // the nonce must have climbed in the stored state too
    return ok;
  } catch (err) { mindLog('send failed: ' + err); return false; }
}
// ' | not loaded ...' for the end of a CONSENT line while the Face's values are not in
function mindNote(chat) {
  try { const M = mindRead(chat); return (M.loaded && !M.bad) ? '' : ' | not loaded: card values, not saved'; } catch (err) { return ''; }
}
// =================== END MIND ===================
function relMove(R, key, d) {
  // D-07: hold freezes the four relationship values against the chat (personality has no chat-driven change in this phase). It does not
  // touch mood or ease, and Lab values still apply (mindApply).
  if (R.hold) return;
  const cap = REL_CFG.capPerChat, base = R[key + '0'];
  R[key] = moodClamp(moodClamp(R[key] + d, base - cap, base + cap), 0, 1);
}
function relSummary(R) {
  const f = (x) => (Math.round(x * 100) / 100);
  return 'trust ' + f(R.t) + ' affection ' + f(R.a) + ' respect ' + f(R.r) + ' familiarity ' + f(R.f);
}
const REL_PLEASANT = ['praise', 'a compliment', 'flirty', 'thankful', 'close', 'polite', 'apologetic'];
// one user message: what it does to her ease and, slowly, to how she feels about him
function relOnUser(chat, s, label, text) {
  if (!REL_CFG.on) return;
  const R = relState(chat);
  if (typeof s.z !== 'number') s.z = REL_CFG.easeStart;
  const k = (0.5 + R.t) * (0.6 + 0.8 * R.p.trustfulness);       // she settles faster with someone she trusts
  let dz = 0, why = 'an ordinary turn';
  const t = String(text || '');
  if (MOOD_OFFENSES.indexOf(label) >= 0) {
    const t0 = R.t, r0 = R.r, a0 = R.a;
    dz = -REL_CFG.easeOffence; why = label; relMove(R, 'a', -0.02); relMove(R, 'r', -0.03); relMove(R, 't', -0.02);
    // v63 step 3 (plan 01-10, D-11): an offence that really cost trust or respect goes to the Face's saved event log, with the changes it made
    // (the real ones: hold, the per-chat cap and the 0..1 limits can make them smaller or nothing). Nothing is sent when nothing was lost.
    try {
      const d = (x, y) => { const v = Math.round((x - y) * 100) / 100; return v === 0 ? 0 : v; };
      const dt = d(R.t, t0), dr = d(R.r, r0), da = d(R.a, a0), parts = [];
      if (dt !== 0) parts.push('trust ' + dt.toFixed(2));
      if (dr !== 0) parts.push('respect ' + dr.toFixed(2));
      if (da !== 0) parts.push('affection ' + da.toFixed(2));
      if (dt < 0 || dr < 0) mindSendRecord(chat, 'event', { kind: 'offence', text: label + ': ' + parts.join(', '), save: true });
    } catch (err) { mindLog('offence event failed: ' + err); }
  }
  else if (REL_PLEASANT.indexOf(label) >= 0) { dz = REL_CFG.easePleasant * k; why = label; relMove(R, 'a', 0.01); if (label === 'polite' || label === 'thankful' || label === 'apologetic') relMove(R, 'r', 0.01); }
  else { dz = REL_CFG.easeNeutral * k; }
  if (MOOD_ORDER.test(t) && !MOOD_SOFT.test(t)) { dz -= REL_CFG.easeOrder; why += ' + a bare order'; relMove(R, 'r', -0.01); }
  relMove(R, 'f', 0.002);
  s.z = moodClamp(s.z + dz, 0, 1);
  s.zwhy = (dz >= 0 ? '+' : '') + (Math.round(dz * 100) / 100) + ' ' + why;
  relCommit(chat, R, why, s.z);
}
function gearUpdate(chat, s) {
  if (!REL_CFG.on) return;
  if (typeof s.z !== 'number') s.z = REL_CFG.easeStart;
  const was = s.gear || 'shy';
  s.gear = was === 'bold' ? (s.z < REL_CFG.shyAt ? 'shy' : 'bold') : (s.z >= REL_CFG.boldAt ? 'bold' : 'shy');
  const z = Math.round(s.z * 100) / 100;
  const line = 'GEAR ' + (s.gear === 'bold' ? 'confident' : 'shy') + ' (ease ' + z + (s.zwhy ? ', ' + s.zwhy : '') + '; confident from ' + REL_CFG.boldAt + ', back to shy below ' + REL_CFG.shyAt + ')'
    + (was !== s.gear ? '  [gear ' + (was === 'bold' ? 'confident' : 'shy') + ' -> ' + (s.gear === 'bold' ? 'confident' : 'shy') + ']' : '');
  if (s.zwhy || was !== s.gear) console.log(line);
  s.zwhy = '';
}
// how much the request asks of her, and how it was put
const CONSENT_T2 = /\b(?:bend|bent|kneel|knees|squat|crouch|strut|sway|twerk|lie|lay|lap|toes|all fours|crawl|spread|sexy|seductive\w*|hug|straddle|grind|touch the floor)\b/i;
const CONSENT_T0 = /\b(?:stand(?: up| still| upright)?|sit(?: down)?|turn(?: around| to me)?|look|stop|freeze|relax|wait|stay)\b/i;
const CONSENT_INVITE = /\b(?:want to|wanna|would you like|care to|feel like|let'?s|shall we|join me|with me)\b/i;
function consentTier(req) {
  if (FAST_AWAY.test(req)) return 0;
  if (CONSENT_T2.test(req)) return 2;
  if (/\b(?:come|closer|follow|wave|danc\w*|pose|spin|twirl|walk|stretch|jump|clap|lean|go to|move|raise|lift|reach|point)\b/i.test(req)) return 1;
  if (CONSENT_T0.test(req)) return 0;
  return 1;
}
function consentManner(text) {
  const t = String(text || '');
  const letters = t.replace(/[^A-Za-z]/g, ''), caps = t.replace(/[^A-Z]/g, '');
  const shout = (letters.length >= 6 && caps.length / letters.length > 0.6) || /!!/.test(t);
  if (shout) return 'shouted order';
  if (CONSENT_INVITE.test(t)) return 'invitation';
  if (MOOD_SOFT.test(t)) return 'request';
  return 'order';
}
function consentScore(s, R, tier, manner, bonus) {
  const P = R.p, gear = s.gear || 'shy';
  const will = 0.30 + 0.30 * P.agreeableness + 0.20 * R.t + 0.10 * R.a + 0.10 * R.r + 0.15 * (s.c - 0.5) + 0.10 * s.w - 0.5 * s.i - 0.5 * s.h + (bonus || 0);
  let demand = tier === 2 ? 0.75 : 0.45;
  demand -= (tier === 2 ? 0.06 : 0.12) * R.f;                                  // things that are normal between people who know each other
  if (manner === 'invitation') demand -= 0.08;
  if (manner === 'order' || manner === 'shouted order') demand += 0.10 + 0.35 * P.pride;
  if (manner === 'shouted order') demand += 0.08;
  if (gear === 'shy') demand += tier === 2 ? 0.15 : 0.05;                      // not settled in yet: she hesitates
  else if (manner === 'order' || manner === 'shouted order') demand += 0.35 * P.pride;   // confident: "you ask, you don't order"
  if (tier === 2) demand -= 0.25 * s.a + 0.10 * (P.boldness - 0.5) * (gear === 'bold' ? 1 : 0);
  const score = will - demand;
  // v63: what pushed this toward NO, term by term, measured against a neutral reference (the reasons are computed from these, never
  // written by the model). push > 0 pulls toward no. References: agreeableness, trust, affection, respect, comfort and familiarity
  // 0.5; warmth, irritation, hurt, arousal 0; a tier 1 ask put as a plain request in the confident gear. The fixed order below is
  // the tie-break. These are the same weights as above, repeated; the check at the end refuses reasons if they stop adding up.
  const ordered = manner === 'order' || manner === 'shouted order';
  const kFam = tier === 2 ? 0.06 : 0.12;
  const terms = [
    { id: 'tier', push: tier === 2 ? 0.75 - 0.45 : 0 },
    { id: 'order', push: ordered ? 0.10 + 0.35 * P.pride : 0 },
    { id: 'shouted', push: manner === 'shouted order' ? 0.08 : 0 },
    { id: 'confident_order', push: (gear !== 'shy' && ordered) ? 0.35 * P.pride : 0 },
    { id: 'shy_gear', push: gear === 'shy' ? (tier === 2 ? 0.15 : 0.05) : 0 },
    { id: 'familiarity', push: kFam * (0.5 - R.f) },
    { id: 'respect', push: 0.10 * (0.5 - R.r) },
    { id: 'trust', push: 0.20 * (0.5 - R.t) },
    { id: 'affection', push: 0.10 * (0.5 - R.a) },
    { id: 'agreeableness', push: 0.30 * (0.5 - P.agreeableness) },
    { id: 'comfort', push: 0.15 * (0.5 - s.c) },
    { id: 'warmth', push: -0.10 * s.w },
    { id: 'irritation', push: 0.5 * s.i },
    { id: 'hurt', push: 0.5 * s.h },
    { id: 'arousal', push: tier === 2 ? -(0.25 * s.a + 0.10 * (P.boldness - 0.5) * (gear === 'bold' ? 1 : 0)) : 0 },
    { id: 'invitation', push: manner === 'invitation' ? -0.08 : 0 }
  ];
  // the score at the neutral reference minus every push must give the score that was decided (the asked-properly bonus is a pull
  // toward yes, not a reason for no, so it is added back)
  let sum = 0; for (let i = 0; i < terms.length; i++) sum += terms[i].push;
  const refScore = 0.30 + 0.30 * 0.5 + 0.20 * 0.5 + 0.10 * 0.5 + 0.10 * 0.5 - (0.45 - kFam * 0.5);
  const adds = Math.abs(refScore - sum + (bonus || 0) - score) < 1e-9;
  if (!adds) console.log('CONSENT reasons skipped: the terms (' + (refScore - sum + (bonus || 0)).toFixed(4) + ') do not add up to the score (' + score.toFixed(4) + ')');
  return { will: will, demand: demand, score: score, terms: adds ? terms : null };
}
// v63: same request + same state -> same decision (MIND-08); the roll is a hash, not chance.
// FNV-1a, 32 bit, over the characters of the key -> a number in [0,1). The 32-bit multiply is done in 16-bit halves when Math.imul
// is missing, so the same key gives the same number in any script engine (the golden table pins this).
function relRoll(key) {
  const k = String(key);
  let h = 2166136261;
  for (let i = 0; i < k.length; i++) {
    h ^= k.charCodeAt(i);
    if (typeof Math.imul === 'function') h = Math.imul(h, 16777619) >>> 0;
    else h = (((h & 0xffff) * 16777619) + ((((h >>> 16) * 16777619) & 0xffff) << 16)) >>> 0;
  }
  return h / 4294967296;
}
function consentOutcome(score, key) {
  const b = REL_CFG.band, pick = (lo, hi, at) => (score >= at + b ? hi : (score <= at - b ? lo : (relRoll(key) < (score - (at - b)) / (2 * b) ? hi : lo)));
  if (score >= REL_CFG.yesAt - b) return pick('reluctant', 'yes', REL_CFG.yesAt);
  if (score >= REL_CFG.reluctantAt - b) return pick('conditional', 'reluctant', REL_CFG.reluctantAt);
  if (score >= REL_CFG.conditionalAt - b) return pick('no', 'conditional', REL_CFG.conditionalAt);
  return 'no';
}
// v63: the reasons for a refusal, in words, computed from the terms that made the score (never written by the model). At most two,
// the biggest push toward NO first, ties in the fixed term order; a push of 0.02 or less is not worth saying.
function consentReasons(terms, R, s) {
  if (!terms) return [];
  const f2 = (x) => (Math.round(x * 100) / 100).toFixed(2);
  const P = R.p;
  const say = {
    tier: () => 'it is a big ask',
    order: () => 'put as an order',
    shouted: () => 'he shouted at her',
    confident_order: () => 'she wants to be asked, not told',
    shy_gear: () => 'she is still shy with him',
    familiarity: () => 'they are not close enough yet (familiarity ' + f2(R.f) + ')',
    respect: () => 'respect is low (' + f2(R.r) + ')',
    trust: () => 'trust is low (' + f2(R.t) + ')',
    affection: () => 'affection is low (' + f2(R.a) + ')',
    agreeableness: () => 'she is not very agreeable (' + f2(P.agreeableness) + ')',
    comfort: () => 'she is uncomfortable',
    warmth: () => 'she feels cold toward him',
    irritation: () => 'she is irritated',
    hurt: () => 'she is hurt',
    arousal: () => 'she is not in the mood'
  };
  const ranked = [];
  for (let i = 0; i < terms.length; i++) { if (terms[i].push > 0.02 && say[terms[i].id]) ranked.push({ i: i, push: terms[i].push, id: terms[i].id }); }
  ranked.sort((a, b) => (b.push - a.push) || (a.i - b.i));
  return ranked.slice(0, 2).map((x) => say[x.id]());
}
// v63: his words go into the log and the record; a control character in them could forge a log line (or a MIND line), so each one
// becomes a space, runs of spaces collapse, and the request is cut to 60 characters (T-01-08).
function consentClean(text) {
  return String(text == null ? '' : text).replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/ {2,}/g, ' ').trim().slice(0, 60).replace(/ +$/, '');
}
// 24 Nov (the owner's Full run, 19:43:00: the CONSENT line and the Why box read "willing 0.8 - asks 1.14 = -0.33"; each number had been rounded
// on its own, so the shown subtraction did not add up). The numbers that are SHOWN: asks and the score rounded to hundredths (the
// score is what decides, so it is never bent), and willing as their sum, so 'willing - asks = score' always holds as printed. The
// decision itself still uses the unrounded numbers.
function consentShown(sc) {
  const r2 = (x) => Math.round(x * 100) / 100;
  const asks = r2(sc.demand), score = r2(sc.score);
  return { will: r2(asks + score), asks: asks, score: score };
}
// the record of one decision (chat variable consent_last): the single source for the CONSENT line, the Why box and the tests.
// A failure here never stops the decision (house rule: a relationship update never throws; the previous record stays).
function consentRecord(chat, n, req, tier, manner, gear, out, sc, why, pushed, R) {
  try {
    const r2 = (x) => Math.round(x * 100) / 100, P = R.p, sh = sc ? consentShown(sc) : null;
    const rec = {
      v: 1, n: n, t: r2(chat.time), req: req, tier: tier, manner: manner, gear: gear === 'bold' ? 'confident' : 'shy', out: out,
      will: sh ? sh.will : null, asks: sh ? sh.asks : null, score: sh ? sh.score : null, why: why, pushed: pushed,
      rel: { t: r2(R.t), a: r2(R.a), r: r2(R.r), f: r2(R.f) },
      per: { pride: r2(P.pride), boldness: r2(P.boldness), trustfulness: r2(P.trustfulness), agreeableness: r2(P.agreeableness), forgiveness: r2(P.forgiveness) },
      save: out === 'no' || out === 'conditional'
    };
    if (tier === 0) rec.always = true;
    chat.set('consent_last', JSON.stringify(rec));
    mindSendRecord(chat, 'decision', { rec: rec, save: rec.save });     // v63 step 3: the Why box and the saved log; the exact record, nothing re-formatted
  } catch (err) { console.log('CONSENT record failed: ' + err); }
}
// v64 (plan 02-11, AGN-08, todo 2). Design: the project working notes (02-RESEARCH.md) "Todo 2".
// The record of a refusal that happens BEFORE the consent decision: she has disengaged or withdrawn, so a movement request is turned away
// by fastOnUser and never weighed (Voxta log 24 Nov 19:52:00 and 19:52:21: 'MOVE she is disengage, so she does not do this for him', no
// CONSENT line, nothing in the Why box). Same shape as consentRecord (v: 1, so the Face needs no new version) with out 'no' and the one
// new field 'stance'; will, asks and score are null because nothing was weighed, and the reasons come from stanceReasons, never from the
// model. It does not write a CONSENT line (consent-run.mjs parses those) and does not touch consent_no / consent_pending: a refusal
// that was never weighed is not a 'no' to be pushed against. A failure never stops the refusal (house rule: never throw from an update).
function consentStanceRecord(chat, n, req, text, stance) {
  try {
    if (!REL_CFG.on) return false;
    const s = moodRead(chat, chat.time), R = relState(chat);
    const r2 = (x) => Math.round(x * 100) / 100, P = R.p;
    const rec = {
      v: 1, n: n, t: r2(chat.time), req: consentClean(req), tier: consentTier(req), manner: consentManner(text),
      gear: (s.gear || 'shy') === 'bold' ? 'confident' : 'shy', out: 'no', stance: String(stance),
      will: null, asks: null, score: null, why: stanceReasons(s, stance), pushed: false,
      rel: { t: r2(R.t), a: r2(R.a), r: r2(R.r), f: r2(R.f) },
      per: { pride: r2(P.pride), boldness: r2(P.boldness), trustfulness: r2(P.trustfulness), agreeableness: r2(P.agreeableness), forgiveness: r2(P.forgiveness) },
      save: true
    };
    chat.set('consent_last', JSON.stringify(rec));
    return mindSendRecord(chat, 'decision', { rec: rec, save: rec.save });   // sent only once the save is loaded (mindSendRecord)
  } catch (err) { console.log('CONSENT stance record failed: ' + err); return false; }
}
function consentNote(chat, outcome, req, manner, gear) {
  const nm = moodNames(chat), u = nm.user, n = nm.name;
  const ordered = manner === 'order' || manner === 'shouted order';
  const what = String(req).replace(/^(?:(?:could|would|can|will|won'?t) you(?: like to| please)?|please|i (?:want|need|would like|'?d like) you to)\s+/i, '').replace(/\s+(?:for me|please)$/i, '').toLowerCase();
  const head = u + ' just ' + (ordered ? 'told' : 'asked') + ' her to ' + what + '. ';
  if (outcome === 'yes') return head + n + ' does it - her body is already moving - so her words go along with it; she may tease or comment, but she does not refuse or stall.';
  if (outcome === 'reluctant') return head + n + ' does it - her body is already moving - but not without saying something: '
    + (gear === 'shy' ? 'a small hesitation, an "okay..." or a quiet question, and then she goes along.' : 'a pointed, playful remark that this is on her terms, and then she goes along. She does not refuse.');
  if (outcome === 'conditional') {
    if (ordered) return head + n + ' does NOT do it and her body stays as it is. '
      + (gear === 'shy' ? 'She hesitates and says quietly that she would rather be asked than told; if he asks nicely she probably will.' : 'She tells him, firm but playful and without any meanness, that he asks, he does not order; if he asks properly she will.');
    return head + n + ' does NOT do it yet and her body stays as it is. '
      + (gear === 'shy' ? 'She hedges - "maybe later", a deflecting question - without a flat no.' : 'She says not yet, and tells him what she wants from him first.');
  }
  return head + n + ' does NOT do it and her body stays as it is. '
    + (gear === 'shy' ? 'She goes quiet, shakes it off or changes the subject rather than arguing; she does not explain much.' : 'She says no plainly and calmly - firm, not cruel - and moves on to what she would rather do.');
}
// returns true when the request was handled here (sent or declined)
function consentDecide(chat, n, req, text) {
  if (!REL_CFG.on) return false;
  const now = chat.time;
  const s = moodRead(chat, now), R = relState(chat);
  if (typeof s.z !== 'number') s.z = REL_CFG.easeStart;
  const gear = s.gear || 'shy';
  const tier = consentTier(req), manner = consentManner(text);
  if (tier === 0) {
    chat.set('fast_n', n);
    relLog(consentClean(req) + ' (tier 0, ' + manner + '): always fine -> yes');
    consentRecord(chat, n, consentClean(req), 0, manner, gear, 'yes', null, [], false, R);
    fastSend(chat, req, 'at once');
    return true;
  }
  let bonus = 0, extra = '';
  let pend = null, last = null;
  try { pend = JSON.parse(chat.get('consent_pending', 'null')); } catch (err) {}
  try { last = JSON.parse(chat.get('consent_no', 'null')); } catch (err) {}
  const ordered = manner === 'order' || manner === 'shouted order';
  if (pend && n - pend.n <= 2 && !ordered) { bonus += 0.30; extra = ', asked properly after being told to ask'; relMove(R, 'r', 0.03); relMove(R, 't', 0.02); }
  let pushed = false;
  if (last && n - last.n <= 2 && ordered && tier >= last.tier) {
    pushed = true; extra = ', PUSHED after a no';
    relMove(R, 't', -0.06); relMove(R, 'r', -0.05);
    s.i = moodClamp(s.i + 0.15, 0, 1); s.z = moodClamp(s.z - REL_CFG.easePush, 0, 1);
  }
  const sc = consentScore(s, R, tier, manner, bonus);
  const key = req.toLowerCase() + '|' + manner + '|' + gear + '|' + tier + '|' + sc.score.toFixed(3);
  let outcome = pushed ? 'no' : consentOutcome(sc.score, key);
  const f = (x) => (Math.round(x * 100) / 100);
  // v63: the reasons for a refusal, from the same terms as the score; a pushed no also says so
  let why = [];
  try {
    if (outcome === 'no' || outcome === 'conditional') {
      const reasons = consentReasons(sc.terms, R, s);
      why = pushed ? ['he pushed after a no'].concat(reasons.slice(0, 1)) : reasons;
    }
  } catch (err) { why = []; console.log('CONSENT reasons failed: ' + err); }
  const reqC = consentClean(req), P = R.p, sh = consentShown(sc);
  relLog(reqC + ' (tier ' + tier + ', ' + manner + ', ' + (gear === 'bold' ? 'confident' : 'shy') + ' gear' + extra + '): willing ' + sh.will + ' - asks ' + sh.asks + ' = ' + sh.score + ' -> ' + outcome.toUpperCase()
    + ' | ' + relSummary(R) + ' | pride ' + f(P.pride) + ' boldness ' + f(P.boldness) + ' trustfulness ' + f(P.trustfulness) + ' agreeableness ' + f(P.agreeableness) + ' forgiveness ' + f(P.forgiveness)
    + ' | mood w ' + f(s.w) + ' c ' + f(s.c) + ' i ' + f(s.i) + ' h ' + f(s.h) + ' a ' + f(s.a) + ' ease ' + f(s.z)
    + mindNote(chat)                                      // v63 step 2: ' | not loaded ...' before the reasons, so 'why:' stays the end of the line
    + (why.length ? ' | why: ' + why.join(', ') : ''));
  consentRecord(chat, n, reqC, tier, manner, gear, outcome, sc, why, pushed, R);
  chat.set('consent_pending', outcome === 'conditional' && ordered ? JSON.stringify({ n: n, tier: tier }) : 'null');
  chat.set('consent_no', (outcome === 'no' || outcome === 'conditional') ? JSON.stringify({ n: n, tier: tier }) : 'null');
  if (!ordered) relMove(R, 'r', 0.01);
  relCommit(chat, R, 'consent: ' + outcome, s.z);
  if (pushed) { moodWrite(chat, s); }
  chat.set('fast_n', n);
  moodNote(chat, consentNote(chat, outcome, req, manner, gear));
  if (outcome === 'yes' || outcome === 'reluctant') fastSend(chat, req, outcome === 'yes' ? 'she agrees' : 'she agrees, reluctantly');
  return true;
}
// =================== END RELATIONSHIP, GEAR AND CONSENT ===================

// ===================== MOVE FAST PATH =====================
// Why this exists: the model's "perform_action" call is the weakest link. In the logs it came back with empty or garbled argument
// names ("", "&prompt") which made Voxta throw "Function perform_action has no argument named '&prompt'" and lose the request, and
// every action inference costs a second model call (~2-3 s) after she has already answered. The user's words are known the moment
// they are said, so code reads them directly, without the model.
//  - 'engage'/'playful': the request is sent at once (she moves while she is still answering).
//  - any other stance: it waits for the first sentence of her reply and is dropped if that sentence is a refusal.
//  - the stance policy (what she will not do for the user in that stance) still applies.
//  - the model's perform_action stays as a fallback for anything this does not recognise, and ignores a message already handled here.
const FAST_CFG = {
  enabled: true,
  instantStances: ['engage', 'playful'],
  maxAge: 30,          // seconds a waiting request stays valid
  log: true
};
// v64 (plan 02-11, T-02-26): his words and her reply are printed in these lines; a control character in them could forge a log line, so each becomes a space
function fastLog(m) { if (FAST_CFG.log) console.log('MOVE ' + String(m).replace(/[\u0000-\u001f\u007f]/g, ' ')); }

// same table as in the perform_action script; edit both
const FAST_BLOCK = {
  disengage: /\b(?:danc|bend|toes|kneel|squat|hug|pose|strut|sway|twirl|spin|lie|lay|come (?:here|over|closer|to me)|follow|wave)\w*/i,
  withdrawn: /\b(?:bend|toes|hug|strut|lie|lay|kneel|come (?:closer|to me))\w*/i
};
const FAST_AWAY = /\b(?:walk(?:s|ing)? (?:away|off|out)|leave|storm(?:s|ing)? off|turn(?:s|ing)? (?:away|(?:her|your) back)|step(?:s|ping)? (?:back|away)|back(?:s|ing)? away)\b/i;

const FAST_REPEAT = '(?:like )?i (?:just |already |clearly )?(?:said|told you to|told you|asked you to|asked)[ ,:]+(?:you )?(?:to )?';   // "I said kneel down": the user repeating a request
const FAST_LEAD = new RegExp('^[\\s,]*(?:(?:(?:ok|okay|so|now|and|then|alright|well|oh|hey|yes|yeah|sure|just)[ ,]+)|(?:' + FAST_REPEAT + '))+', 'i');
const FAST_FRAME = /\b(?:(?:like )?i (?:just |already |clearly )?(?:said|told you to|told you|asked you to)|please|pls|can you|could you|would you|will you|won'?t you|how about (?:you|we)|why don'?t you|what if you|let'?s see you|let me see you|i (?:want|wanna|would like|'?d like|'?d love|need) (?:you )?to see you|i (?:want|need|'?d like|would like) you to|show me|go ahead|you (?:should|could) (?:now )?|you(?:'ll| will| would)? (?:have|need|got) to |try to|time to|i'?m waiting|let'?s)\b/;
const FAST_VERB = /^[\s,]*(?:(?:ok|okay|so|now|and|then|alright|well|oh|hey|yes|yeah|sure|just|go ahead and)[ ,]+)*(?:please[ ,]+)?(?:stand|sit|walk|stroll|march|pace|dance|wave|spin|twirl|stretch|kneel|squat|crouch|bend|lean|lie|lay|hug|pose|freeze|strut|sway|step|move|follow|turn|come|go|back|hold|raise|lift|reach|point|clap|jump|hop|kick|bow|curtsy|curtsey|salute|nod|shake|wiggle|shimmy|twist|rotate|cross|fold|crawl|run|jog|skip|tiptoe|climb|rise|flex|lunge|stomp|tap|shrug|tilt|wink|spread|get (?:up|down|on)|put)\b/i;
const FAST_SKIP_Q = /^[\s,]*(?:what|why|where|when|who|which|how (?:much|many|long|far|come|was|is|are)|do you (?:like|love|enjoy|ever|usually|often|think|know|want to know)|did you|have you|are you (?:able|going|ok|okay)|is it|was it)\b/;

// pull the movement out of a sentence: "you will have to kneel to get them" -> "kneel", "sit down and I'll make us drinks" -> "sit down"
const FAST_HAVETO = /\byou(?:'ll| will| would)?\s+(?:have|need|got|has)\s+to\s+([^,.;!?]+)/i;
const FAST_TAIL = /\s*[,;]?\s*\b(?:and|but|so|because|while|then)\s+(?:i|i'll|i'm|i'd|we|we'll|we'd|let's|they|it|he|she|there)\b.*$/i;
const FAST_PURPOSE = /\s+(?:to get|to reach|to grab|to fetch|so that|so i|so we|in order|because)\b.*$/i;
function fastClean(s) {
  let t = s.replace(FAST_LEAD, '');
  const h = t.match(FAST_HAVETO);
  if (h) t = h[1];
  t = t.replace(FAST_TAIL, '').replace(FAST_PURPOSE, '');
  return t.replace(/\bplease\b[ ,]*/gi, '').replace(/[.!?]+\s*$/, '').replace(/\s+/g, ' ').trim();
}

// the movement the user asked for in this message ('' when there is none): only sentences that are asked of HER
function fastParse(text) {
  const out = [];
  const parts = String(text || '').replace(/[‘’]/g, "'").split(/(?<=[.!?])\s+|\n+/);
  const neg = new RegExp("\\b(?:don'?t|do not|dont|never|stop|no need to|not to|without)\\b[^.?!]{0,24}" + MOVE_CUE_SHARED.source, 'i');
  for (const raw of parts) {
    const sent = raw.trim();
    if (!sent) continue;
    const low = sent.toLowerCase();
    if (FAST_SKIP_Q.test(low)) continue;                 // a question about her, not a request
    if (!MOVE_CUE_SHARED.test(low)) continue;            // no movement word
    if (neg.test(low)) continue;                         // "don't sit"
    if (wardParse(low)) continue;                        // clothing is handled by the wardrobe code
    if (!(FAST_FRAME.test(low) || FAST_VERB.test(low))) continue;   // not phrased as a request
    if (/\b(?:i'?ll|i will|i'?m|i am|i can|i could|i would|i might|i have to|i must|i'?d)\b/.test(low) && !/\byou\b/.test(low) && !FAST_VERB.test(low)) continue; // about himself
    const c = fastClean(sent);
    if (c) out.push(c);
  }
  return out.join(', ');
}

function fastBlocked(stance, text) {
  return !!(FAST_BLOCK[stance] && FAST_BLOCK[stance].test(text) && !FAST_AWAY.test(text));
}

function fastSend(chat, text, why) {
  fastLog('-> Motion Request (' + why + '): ' + text);
  try {
    // her mood rides along (mood_style.py in the prompter): the same tag perform_action adds to the model's own movements
    let tagged = text;
    try { tagged = text + ' [mood stance=' + String(chat.get('mood_stance', 'engage')) + ' energy=' + String(chat.get('mood_energy', 'mid')) + ']'; } catch (err) {}
    if (MOOD_CFG.collidersOff) chat.appTrigger('Bool', MOOD_CFG.emotionAtom, 'geometry', 'useAdvancedColliders', false);
    chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.bvhPlugin, 'Motion Request', tagged);
    if (FAST_AWAY.test(text)) chat.set('leave_t', chat.time);   // the speech leave-sync must not repeat it
  } catch (err) { fastLog('send failed: ' + err); }
}

// called by the user-message listener AFTER the mood has been updated for this message
function fastOnUser(chat, text) {
  const n = (chat.get('user_n', 0) | 0) + 1;
  chat.set('user_n', n);
  chat.set('fast_req', '');
  if (!FAST_CFG.enabled) return;
  const req = fastParse(text);
  if (!req) return;
  const stance = String(chat.get('mood_stance', 'engage'));
  fastLog('heard a movement request while ' + stance + ': ' + req);
  if (fastBlocked(stance, req)) {
    // v64 (plan 02-11, AGN-08, todo 2): the refusal gets its own Why-box entry and its reasons on the MOVE line (printed whether or not the record was built)
    let why = [];
    try { why = stanceReasons(moodRead(chat, chat.time), stance); } catch (err) { why = []; }
    fastLog('she is ' + stance + ', so she does not do this for him | why: ' + why.join('; '));
    consentStanceRecord(chat, n, req, text, stance);
    chat.set('fast_n', n);
    moodNote(chat, moodNames(chat).user + ' just asked her to ' + req + '; she is not going to do that for him right now and says so in her own words');
    return;
  }
  let decided = false;
  try { decided = consentDecide(chat, n, req, text); } catch (err) { console.log('CONSENT failed: ' + err); }
  if (decided) return;
  if (FAST_CFG.instantStances.indexOf(stance) >= 0) {
    chat.set('fast_n', n);
    fastSend(chat, req, 'at once');
  } else {
    chat.set('fast_req', JSON.stringify({ n: n, text: req, t: chat.time }));   // wait for the first sentence of her answer
  }
}
chat.addEventListener("speechStart", (e) => {
  try {
    const raw = chat.get('fast_req', '');
    if (!raw) return;
    chat.set('fast_req', '');   // the first sentence decides
    const r = JSON.parse(raw);
    if (r.n !== chat.get('user_n', 0) || chat.time - r.t > FAST_CFG.maxAge) return;
    const reply = String(e && e.message ? e.message.text : '');
    if (WARD_REFUSE.test(reply)) { fastLog('she refused, nothing done: ' + reply.slice(0, 60)); chat.set('fast_n', r.n); return; }
    chat.set('fast_n', r.n);
    fastSend(chat, r.text, 'after her first sentence');
  } catch (err) { console.log('MOVE failed: ' + err); }
});
// =================== END MOVE FAST PATH ===================

// ---- HER OWN STAGE DIRECTIONS -> HER BODY (v41) -------------------------------------------------------------------------
// "*Ava winks playfully and saunters over to the bed, her hips swaying enticingly.*" is what she says she is doing. Until now that
// text was dropped (narrator: none) and the action model usually inferred nothing from it. Now each *...* segment of her reply is read:
//   - a walk somewhere        -> a planned walk to that scene object (Senses must report it) or to Alex, with the manner she gave it
//   - a posture / movement    -> the motion request in the imperative ("sits down and crosses her legs" -> "sit down, cross your legs")
//   - a face / voice thing    -> logged only for now ("face: wink"): there is no face channel yet
//   - clothing                -> left to the wardrobe actions;  contact with Alex (kisses him, grabs his hand) -> left out (not doable)
// One movement per reply, never within NARR_CFG.minGap seconds of the last one, and never when the user's own words already
// moved her this turn (the fast path). perform_action is told to stand down for a few seconds (narr_t) so nothing is done twice.
const NARR_CFG = { on: true, log: true, minGap: 8 };
function narrLog(m) { if (NARR_CFG.log) console.log('NARR ' + m); }
const NARR_SPOKEN = /\b(?:I|I'm|I'd|I'll|I've|me|my|mine|we|we're|us|our)\b|[?!]|["\u201c\u201d]/;
const NARR_SEG = /\*([^*]{3,300})\*/g;
const NARR_SPLIT = /\s*(?:,|;|\band\b|\bthen\b|\bwhile\b|\bas\b|\bbefore\b|\bafter\b)\s+/i;
const NARR_FACE = /\b(?:wink\w*|smil\w*|grin\w*|giggl\w*|laugh\w*|blush\w*|pout\w*|smirk\w*|bit(?:es|ing) (?:her|their|a) lip|lick\w* (?:her|their) lips|roll\w* (?:her|their) eyes|rais\w* (?:an? |her )?eyebrow\w*|eyes? \w+|frown\w*|sigh\w*|moan\w*|gasp\w*|purr\w*|hum\w*|chuckl\w*|glanc\w*|look\w*|gaz\w*|star(?:es|ing)|nod\w*|shak\w* (?:her|their) head|tilt\w* (?:her|their) head|voice|whisper\w*|breath\w*|swallow\w*|obey\w*|open\w* (?:her|their) mouth|mouth|lips|tongue|cheeks?|flush\w*|shiver\w*|trembl\w*|quiver\w*|wait\w*|pause\w*|listen\w*|watch\w*|smell\w*|taste\w*|feel\w*|think\w*|wonder\w*|consider\w*|hesitat\w*)\b/i;
const NARR_CONTACT = /\b(?:him|his|alex|you|your|the user)\b/i;
const NARR_CONTACT_VERB = /\b(?:lean\w* in|kiss\w*|touch\w*|hug\w*|hold\w*|grab\w*|caress\w*|strok\w*|embrac\w*|cuddl\w*|squeez\w*|rub\w*|lick\w*|bit\w*|nuzzl\w*|press\w*|wrap\w*|straddl\w*|mount\w*|guid\w*|pull\w*|push\w*|tak\w*|run\w*|trac\w*|brush\w*|climb\w*|sit\w* on|rid\w*|lean\w* (?:in|into|against)|plac\w*|slid\w*|cup\w*|trail\w*|plant\w*|feed\w*|hand\w*|offer\w*|giv\w*)\b/i;
const NARR_CLOTHES = /\b(?:shirt|top|blouse|skirt|pants|jeans|shorts|bra|panties|thong|underwear|shoes|boots|socks|stockings|dress|clothes|clothing|outfit|belt|heels|lingerie)\b/i;
const NARR_WALK = /\b(?:saunter|strut|sashay|stroll|walk|step|mov|head|make[s]? (?:her|their) way|cross(?:es)? (?:the room|over)|wander|pac|pad|strid|slink|stalk|march|hurr|rush|dash|skip|tiptoe|back(?:s|ing)? (?:away|up|off)|approach|com(?:es|ing))\w*\b/i;
const NARR_WALK_STYLE = [
  [/\b(?:saunter|sashay|slink|hips? sway\w*|sway\w* (?:her )?hips|seductive\w*|sensual\w*|sultr\w*|entic\w*)\w*/i, 'seductive'],
  [/\b(?:strut|confident\w*|strid\w*|purposeful\w*)\w*/i, 'confident'],
  [/\b(?:slow\w*|lazily|languid\w*|unhurried\w*)\b/i, 'slow'],
  [/\b(?:quick\w*|hurr\w*|rush\w*|brisk\w*|dash\w*|eager\w*)\b/i, 'brisk'],
  [/\b(?:skip\w*|bounc\w*|playful\w*|bound\w*)\b/i, 'playful'],
  [/\btiptoe\w*\b/i, 'tiptoe'],
  [/\b(?:nervous\w*|hesitant\w*|timid\w*|shy\w*)\b/i, 'nervous'],
];
const NARR_DEST = /\b(?:to|towards?|over to|up to|onto|into|in|by|beside|next to|near|over by)\s+(?:the|that|this|my|your|her|our)\s+([a-z][a-z ]{1,30}?)(?=\s*(?:$|[.,!?;]|\bwith\b|\bher\b|\bwhere\b))/i;
const NARR_TO_USER = /\b(?:to|towards?|over to|up to|closer to|next to|beside|in front of|against)\s+(?:him|alex|you|the user)\b|\bcloser\b/i;
const NARR_AWAY = /\b(?:away|off|out of the room|back(?:s|ing)? (?:away|up|off)|step\w* back)\b/i;
const NARR_BODY = /\b(?:sit\w*|stand\w*|kneel\w*|squat\w*|crouch\w*|bend\w*|lean\w*|li(?:e|es)|lying|la(?:y|ys|ying)|turn\w*|spin\w*|twirl\w*|danc\w*|stretch\w*|wav\w*|spread\w*|cross\w* (?:her|their) (?:arms|legs)|arch\w*|rais\w*|lift\w*|lower\w*|sway\w*|wiggl\w*|shimm\w*|bounc\w*|hop\w*|jump\w*|crawl\w*|roll\w* (?:over|onto)|straighten\w*|slump\w*|settl\w*|curl\w*|strik\w* a pose|pos(?:es|ing)|hands? on (?:her|their) hips|arms? (?:crossed|folded)|legs? (?:apart|spread|crossed|wide)|on (?:her|their) (?:knees|back|side|stomach|tiptoes)|get\w* (?:up|down|on)|drop\w* to|sink\w* (?:to|down)|lower\w* herself|climb\w* onto|perch\w*|flop\w*|collaps\w*|stand\w* up|ris(?:es|ing)|thrust\w*|grind\w*|rock\w* (?:her|their) hips)\b/i;

// third person -> the imperative the prompter understands: "sits down" -> "sit down", "crosses her legs" -> "cross your legs"
function narrImperative(clause) {
  let t = String(clause || '').trim().replace(/^(?:ava|she)\s+/i, '').replace(/^(?:slowly|quickly|gently|playfully|seductively|softly|carefully|casually|lazily|eagerly|teasingly|gracefully)\s+/i, '');
  const m = t.match(/^([a-z]+)(.*)$/i);
  if (!m) return '';
  let v = m[1].toLowerCase();
  if (/^(?:lies|lays|lying)$/.test(v)) v = 'lie';
  else if (/ing$/.test(v) && v.length > 5) { v = v.replace(/ing$/, ''); if (/([bdgklmnprst])\1$/.test(v)) v = v.slice(0, -1); }
  else if (/(?:ss|sh|ch|x|z|o)es$/.test(v)) v = v.replace(/es$/, '');
  else if (/ies$/.test(v)) v = v.replace(/ies$/, 'y');
  else if (/[^s]s$/.test(v) && v.length > 3) v = v.replace(/s$/, '');
  if (v === 'ha') v = 'have';
  return (v + m[2]).replace(/\b(?:her|their) (?:own )?/gi, 'your ').replace(/\bherself\b/gi, 'yourself').replace(/\s+/g, ' ').trim();
}

// the one movement in her stage directions, or null; also returns what was only face/voice (for the log)
function narrPlan(text) {
  const segs = [];
  let m;
  NARR_SEG.lastIndex = 0;
  // v44: 'mood test' also takes numbers (w= i= e= c= h= a=) and a '/secret' prefix, for the VaMRT_Face Mood Lab; v43: the model sometimes writes "** Oh my... don't stop. **" - empty bold marks round SPEECH (seen 9 Nov after the asterisk-wrapped
  // touch events). Double asterisks are not stage directions; and a segment that speaks in the first person, asks or exclaims is her
  // line, not a direction, however it is wrapped.
  const cleaned = String(text || '').replace(/\*\*/g, '');
  while ((m = NARR_SEG.exec(cleaned)) !== null) segs.push(m[1]);
  if (!segs.length) return null;
  const out = { walk: null, dest: null, toUser: false, away: false, style: null, body: [], face: [], skipped: [], walkAt: -1 };
  let idx = 0;
  for (const seg of segs) {
    if (NARR_SPOKEN.test(seg)) { out.skipped.push('spoken, not a stage direction: ' + seg.trim().slice(0, 60)); continue; }
    const clauses = seg.replace(/[‘’]/g, "'").split(NARR_SPLIT).map(c => c.trim().replace(/[.!?]+$/, '')).filter(c => c);
    for (const c of clauses) {
      idx++;
      const low = c.toLowerCase();
      if (/\bhips? sway\w*|sway\w* (?:her )?hips/.test(low)) { if (!out.style) out.style = 'seductive'; continue; }
      if (NARR_CLOTHES.test(low) && /\b(?:off|remov\w*|strip\w*|undress\w*|unbutton\w*|unzip\w*|slip\w*|peel\w*|unhook\w*|shed\w*|kick\w*|pull\w*|tug\w*|lift\w*|hik\w*)\b/.test(low)) { out.skipped.push('clothing: ' + c); continue; }
      const isWalk = NARR_WALK.test(low) && !/\b(?:step|steps|stepping)\s+(?:out of|into)\s+(?:her|the)\b/.test(low);
      const isBody = NARR_BODY.test(low);
      const toUser = NARR_TO_USER.test(low);
      if (NARR_CONTACT.test(low) && NARR_CONTACT_VERB.test(low) && !(isWalk && toUser)) { out.skipped.push('contact with Alex: ' + c); continue; }
      if (isWalk) {
        if (!out.walk) {
          out.walk = c;
          out.walkAt = idx;
          const d = low.match(NARR_DEST);
          if (d && !toUser) out.dest = d[1].trim();
          out.toUser = toUser;
          out.away = NARR_AWAY.test(low) && !toUser;
        }
        for (const [rx, name] of NARR_WALK_STYLE) if (rx.test(low) && !out.style) out.style = name;
        continue;
      }
      if (/^(?:ava |she )?lean\w* (?:in|closer|in close)\b/.test(low)) { out.skipped.push('contact with Alex: ' + c); continue; }
      if (isBody) { out.body.push([idx, c]); continue; }
      if (NARR_FACE.test(low)) { out.face.push(c); continue; }
      out.skipped.push('not a movement: ' + c);
    }
  }
  let req = '';
  if (out.walk) {
    if (out.dest) req = 'walk to the ' + out.dest;
    else if (out.toUser) req = 'walk over to ' + moodNames(chat).user;
    else if (out.away) req = 'walk away';
    else if (/\bpac(?:es|ing)\b/i.test(out.walk)) req = 'pace';
    else out.skipped.push('a walk with nowhere to go: ' + out.walk);
  }
  // a posture written BEFORE a walk ("turns away and walks off", "stands up and walks to the bed") is part of leaving: the walk covers it
  const body = out.body.filter(b => !(req && out.walkAt >= 0 && b[0] < out.walkAt)).map(b => narrImperative(b[1])).filter(b => b).slice(0, 2);
  if (body.length) req = req ? (req + ' and ' + body[0]) : body.join(', ');
  out.request = req;
  return out;
}

// ---- v55 INITIATIVE: her mood moves her body, not only her mouth. Voxta's action inference never fired on this rig (every turn of the
// 14:28 log: "No action inferred") and the system prompt forbids her narrating, so nothing physical ever followed "take me right here".
// Now, when her line carries desire and the mood is there, the script acts for her: she steps close (the prompter answers KEEP if she
// already is), and at peak arousal she takes one piece off herself with a probability that climbs with arousal, then her next line
// knows about it. Rate-limited, never when guarded / cross / uncomfortable, never while a request of his is in flight.
const INIT_CFG = { approachGap: 300, undressGap: 90, cueRe: /\b(?:i want you|i need you|take me|come (?:here|closer|over here)|get over here|kiss me|touch me|your hands on me|hands all over me|ready for you|have my way with you|right here,? right now|closer to me|don'?t keep me waiting|i'?m yours|make me)\b/i,
  log: true };
function initLog(m) { if (INIT_CFG.log) console.log('INIT ' + m); }
// v56: a destination she SPEAKS ("let's go to the bed", "I'll show you to the bedroom, follow me", "come sit with me on the couch")
// becomes the move: the stage-direction parser only ever saw *asterisks*, and the system prompt forbids those.
const INIT_PLACE = /\b(?:let'?s (?:go|get|move|head|take (?:this|it)) (?:over )?(?:to|into|on|onto|in) (?:the |my )?(bed|bedroom|couch|sofa|chair)|(?:come|go) (?:with me )?(?:to|into|over to) (?:the |my )?(bed|bedroom|couch|sofa|chair)|get (?:on|onto|in|into) (?:the |my )?(bed|couch|sofa|chair)|i'?ll show you (?:to )?(?:the |my )?(bedroom|bed)|(?:lie|lay) (?:down )?with me(?: on (?:the |my )?(bed|couch|sofa))?|sit (?:down )?with me(?: on (?:the |my )?(bed|couch|sofa|chair))?|join me (?:on|in) (?:the |my )?(bed|couch|sofa)|come to bed|take me to (?:the |my )?(bed|bedroom))\b/i;
function initiativePlace(chat, t, s, nm, now) {
  const m = INIT_PLACE.exec(t);
  if (!m) return false;
  let place = (m.slice(1).find(x => x) || 'bed').toLowerCase();
  if (place === 'bedroom') place = 'bed';
  if (place === 'sofa') place = 'couch';
  if (now - chat.get('init_place_t', -1e9) < 45) return true;
  let busy = false; try { busy = chat.get('fast_n', -1) === chat.get('user_n', 0) || now - chat.get('narr_t', -1e9) < 5; } catch (err) {}
  if (busy) return true;
  const lie = /\b(?:lie|lay|lying|make love|take me|bed)\b/i.test(t) && place === 'bed' && s.a >= 0.7;
  const req = 'walk to the ' + place + (lie ? ' and lie down' : ' and sit down');
  const manner = s.a >= 0.75 ? ' walk=seductive' : (s.e <= 0.35 ? ' walk=slow' : '');
  const tag = ' [mood stance=' + s.st + ' energy=' + String(chat.get('mood_energy', 'mid')) + manner + ' src=self]';
  chat.set('init_place_t', now); chat.set('init_move_t', now);
  initLog('-> Motion Request (she said where): ' + req);
  try { chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.bvhPlugin, 'Motion Request', req + tag); } catch (err) { initLog('send failed: ' + err); }
  return true;
}
function initiativeOnReply(chat, text) {
  const t = String(text || '');
  const s = moodRead(chat, chat.time);
  if (!s || s.st === 'disengage' || s.st === 'withdrawn' || s.st === 'guarded' || s.i >= 0.3 || s.c < 0.6) return;
  const nm = moodNames(chat);
  const now = chat.time;
  if (initiativePlace(chat, t, s, nm, now)) return;
  if (!INIT_CFG.cueRe.test(t)) return;
  // 1. step close: desire in her words + warmth or arousal behind it
  if ((s.a >= 0.6 || (s.st === 'playful' && s.w >= 0.6)) && now - chat.get('init_move_t', -1e9) >= INIT_CFG.approachGap) {
    let busy = false;
    try { busy = chat.get('fast_n', -1) === chat.get('user_n', 0) || now - chat.get('narr_t', -1e9) < 5; } catch (err) {}
    if (!busy) {
      chat.set('init_move_t', now);
      const manner = s.a >= 0.75 ? ' walk=seductive' : ' walk=slow';   // v56: not the bouncy playful walk - she comes to him slowly
      const tag = ' [mood stance=' + s.st + ' energy=' + String(chat.get('mood_energy', 'mid')) + manner + ' src=self]';
      initLog('-> Motion Request: steps close to ' + nm.user);
      try { chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.bvhPlugin, 'Motion Request', 'steps close to ' + nm.user + tag); } catch (err) { initLog('send failed: ' + err); }
      return;   // one thing per line: the step first (once per five minutes), the clothes on later lines
    }
  }
  // 2. at peak arousal she sheds a piece herself, with a probability that climbs from 0.4 at 0.85 to 1.0 at 1.0
  if (typeof WARD_CFG !== 'undefined' && WARD_CFG.enabled && s.a >= 0.85 && now - chat.get('init_undress_t', -1e9) >= INIT_CFG.undressGap) {
    const p = 0.4 + 0.6 * Math.min(1, (s.a - 0.85) / 0.15);
    const roll = Math.random();
    if (roll <= p) {
      chat.set('init_undress_t', now);
      const piece = wardApply(chat, 'Undress', 'NEXT');
      if (piece) {
        initLog('she takes off her ' + piece + ' herself (p=' + p.toFixed(2) + ', roll ' + roll.toFixed(2) + ')');
        try { chat.set('init_note', nm.name + ' has just taken off her ' + String(piece).toLowerCase() + ' herself, on impulse, while saying that; her next line can refer to it, but she does not narrate it.'); } catch (err) {}
      }
    } else initLog('kept her clothes on this time (p=' + p.toFixed(2) + ', roll ' + roll.toFixed(2) + ')');
  }
}

function narrOnReply(chat, text) {
  if (!NARR_CFG.on || !text || text.indexOf('*') < 0) return;
  const plan = narrPlan(text);
  if (!plan) return;
  if (plan.face.length) {
    const cue = plan.face.slice(0, 3).join(' | ');
    narrLog('face -> VaMRT_Face: ' + cue);
    if (MOOD_CFG.faceLive && MOOD_CFG.facePlugin) {
      try { chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.facePlugin, 'Face Cue', cue); } catch (err) { narrLog('face send failed: ' + err); }
    }
  }
  for (const s of plan.skipped) narrLog('left out, ' + s);
  if (!plan.request) return;
  try {
    if (chat.get('fast_n', -1) === chat.get('user_n', 0)) { narrLog('not sent, the user\'s own words already moved her this turn: ' + plan.request); return; }
    const last = chat.get('narr_t', -1e9);
    if (chat.time - last < NARR_CFG.minGap) { narrLog('not sent, too soon after her last one: ' + plan.request); return; }
    let stance = 'engage', energy = 'mid';
    try { stance = String(chat.get('mood_stance', 'engage')); energy = String(chat.get('mood_energy', 'mid')); } catch (err) {}
    const tag = ' [mood stance=' + stance + ' energy=' + energy + (plan.style ? ' walk=' + plan.style : '') + ' src=self]';
    chat.set('narr_t', chat.time);
    if (/\bwalk away\b/.test(plan.request)) chat.set('leave_t', chat.time);
    narrLog('-> Motion Request (her own words' + (plan.style ? ', ' + plan.style : '') + '): ' + plan.request);
    if (MOOD_CFG.collidersOff) chat.appTrigger('Bool', MOOD_CFG.emotionAtom, 'geometry', 'useAdvancedColliders', false);
    chat.appTrigger('String', MOOD_CFG.emotionAtom, MOOD_CFG.bvhPlugin, 'Motion Request', plan.request + tag);
  } catch (err) { narrLog('send failed: ' + err); }
}
