import sys, json, glob, os

REL_BLOCK = r'''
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
  band: 0.03,                                            // chance decides only within this much of a threshold
  yesAt: 0.10, reluctantAt: 0.0, conditionalAt: -0.12,   // score >= yesAt: yes; >= 0: reluctant yes; >= -0.12: conditional; below: no
  capPerChat: 0.15                                       // one chat cannot move a relationship value further than this
};
function relLog(m) { if (REL_CFG.log) console.log('CONSENT ' + m); }
function relRead(chat) {
  let R = null;
  try { const raw = chat.get('rel_state', ''); if (raw) R = JSON.parse(raw); } catch (err) { R = null; }
  if (!R || typeof R.t !== 'number') {
    const a = REL_CFG.rel;
    R = { t: a.trust, a: a.affection, r: a.respect, f: a.familiarity, t0: a.trust, a0: a.affection, r0: a.respect, f0: a.familiarity, p: Object.assign({}, REL_CFG.per) };
  }
  if (!R.p) R.p = Object.assign({}, REL_CFG.per);
  return R;
}
function relWrite(chat, R) { try { chat.set('rel_state', JSON.stringify(R)); } catch (err) {} }
function relMove(R, key, d) {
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
  const R = relRead(chat);
  if (typeof s.z !== 'number') s.z = REL_CFG.easeStart;
  const k = (0.5 + R.t) * (0.6 + 0.8 * R.p.trustfulness);       // she settles faster with someone she trusts
  let dz = 0, why = 'an ordinary turn';
  const t = String(text || '');
  if (MOOD_OFFENSES.indexOf(label) >= 0) { dz = -REL_CFG.easeOffence; why = label; relMove(R, 'a', -0.02); relMove(R, 'r', -0.03); relMove(R, 't', -0.02); }
  else if (REL_PLEASANT.indexOf(label) >= 0) { dz = REL_CFG.easePleasant * k; why = label; relMove(R, 'a', 0.01); if (label === 'polite' || label === 'thankful' || label === 'apologetic') relMove(R, 'r', 0.01); }
  else { dz = REL_CFG.easeNeutral * k; }
  if (MOOD_ORDER.test(t) && !MOOD_SOFT.test(t)) { dz -= REL_CFG.easeOrder; why += ' + a bare order'; relMove(R, 'r', -0.01); }
  relMove(R, 'f', 0.002);
  s.z = moodClamp(s.z + dz, 0, 1);
  s.zwhy = (dz >= 0 ? '+' : '') + (Math.round(dz * 100) / 100) + ' ' + why;
  relWrite(chat, R);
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
  return { will: will, demand: demand, score: will - demand };
}
function consentOutcome(score) {
  const b = REL_CFG.band, pick = (lo, hi, at) => (score >= at + b ? hi : (score <= at - b ? lo : (Math.random() < (score - (at - b)) / (2 * b) ? hi : lo)));
  if (score >= REL_CFG.yesAt - b) return pick('reluctant', 'yes', REL_CFG.yesAt);
  if (score >= REL_CFG.reluctantAt - b) return pick('conditional', 'reluctant', REL_CFG.reluctantAt);
  if (score >= REL_CFG.conditionalAt - b) return pick('no', 'conditional', REL_CFG.conditionalAt);
  return 'no';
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
  const s = moodRead(chat, now), R = relRead(chat);
  if (typeof s.z !== 'number') s.z = REL_CFG.easeStart;
  const gear = s.gear || 'shy';
  const tier = consentTier(req), manner = consentManner(text);
  if (tier === 0) { chat.set('fast_n', n); relLog(req + ' (tier 0, ' + manner + '): always fine -> yes'); fastSend(chat, req, 'at once'); return true; }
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
  let outcome = pushed ? 'no' : consentOutcome(sc.score);
  const f = (x) => (Math.round(x * 100) / 100);
  relLog(req + ' (tier ' + tier + ', ' + manner + ', ' + (gear === 'bold' ? 'confident' : 'shy') + ' gear' + extra + '): willing ' + f(sc.will) + ' - asks ' + f(sc.demand) + ' = ' + f(sc.score) + ' -> ' + outcome.toUpperCase()
    + ' | ' + relSummary(R) + ' | mood w ' + f(s.w) + ' c ' + f(s.c) + ' i ' + f(s.i) + ' h ' + f(s.h) + ' a ' + f(s.a) + ' ease ' + f(s.z));
  chat.set('consent_pending', outcome === 'conditional' && ordered ? JSON.stringify({ n: n, tier: tier }) : 'null');
  chat.set('consent_no', (outcome === 'no' || outcome === 'conditional') ? JSON.stringify({ n: n, tier: tier }) : 'null');
  if (!ordered) relMove(R, 'r', 0.01);
  relWrite(chat, R);
  if (pushed) { moodWrite(chat, s); }
  chat.set('fast_n', n);
  moodNote(chat, consentNote(chat, outcome, req, manner, gear));
  if (outcome === 'yes' || outcome === 'reluctant') fastSend(chat, req, outcome === 'yes' ? 'she agrees' : 'she agrees, reluctantly');
  return true;
}
// =================== END RELATIONSHIP, GEAR AND CONSENT ===================

'''

def patch(s):
    def rep(old, new, count=1):
        nonlocal s
        assert s.count(old) >= 1, old[:80]
        s = s.replace(old, new, count)
    # 1. block: after the request regexes it uses (MOOD_ORDER/MOOD_SOFT are defined later than moodAppraiseText, but functions run later) -
    #    insert just before the MOVE FAST PATH so every const it names exists when the functions RUN
    rep("// ===================== MOVE FAST PATH =====================", REL_BLOCK.strip('\n') + "\n\n// ===================== MOVE FAST PATH =====================")
    # 2. user message -> ease / relationship; gear before the context is written
    rep("if (userText) { note = moodWaitingNote(chat, s, now); heard = moodAppraiseText(s, userText, now);",
        "if (userText) { note = moodWaitingNote(chat, s, now); heard = moodAppraiseText(s, userText, now); try { relOnUser(chat, s, heard, userText); } catch (err) { console.log('CONSENT ease failed: ' + err); }")
    rep("  const before = s.st;\n  moodFlags(s);\n  s.st = moodStance(s);",
        "  const before = s.st;\n  moodFlags(s);\n  s.st = moodStance(s);\n  try { gearUpdate(chat, s); } catch (err) { console.log('CONSENT gear failed: ' + err); }")
    # 3. the gear reaches the model as one fixed clause
    rep("  const vh = MOOD_CFG.voiceHints ? voiceHint(s) : '';\n  if (!parts.length && !vh) return '';",
        "  // v62: which of the card's two gears she is in is decided by code (ease), not left to the model\n"
        "  if (REL_CFG.on && (st === 'engage' || st === 'playful' || st === 'guarded') && s.a < 0.85) {\n"
        "    if ((s.gear || 'shy') === 'bold') parts.push('she is fully settled in with ' + user + ' now, so her confident gear is out: she takes the lead, says what she wants and expects to be heard, and teases him with warmth; firm, never harsh, mean, cold or contemptuous - she likes him and it shows');\n"
        "    else parts.push('she has not settled in with ' + user + ' yet, so she is in her shy gear: soft-spoken, short sentences, careful words, deflecting compliments, hesitating or hedging rather than refusing outright');\n"
        "  }\n"
        "  const vh = MOOD_CFG.voiceHints ? voiceHint(s) : '';\n  if (!parts.length && !vh) return '';")
    # 4. the decision replaces "send at once / wait for her first sentence"
    rep("  if (FAST_CFG.instantStances.indexOf(stance) >= 0) {\n    chat.set('fast_n', n);\n    fastSend(chat, req, 'at once');",
        "  let decided = false;\n  try { decided = consentDecide(chat, n, req, text); } catch (err) { console.log('CONSENT failed: ' + err); }\n  if (decided) return;\n"
        "  if (FAST_CFG.instantStances.indexOf(stance) >= 0) {\n    chat.set('fast_n', n);\n    fastSend(chat, req, 'at once');")
    rep('a bare "whispering" or the tag alone', 'a bare whispering or the tag alone')   # v61 shipped with these quotes unescaped: a syntax error
    rep("((?:[wiecha]=-?\\d*\\.?\\d+\\s*)+(?:st=[a-z]+\\s*)?))/gi;", "((?:[wiechaz]=-?\\d*\\.?\\d+\\s*)+(?:st=[a-z]+\\s*)?))/gi;")
    rep("const vals = {}; const re = /([wiecha])=(-?\\d*\\.?\\d+)/g; let mm;", "const vals = {}; const re = /([wiechaz])=(-?\\d*\\.?\\d+)/g; let mm;")
    rep("st.ht = 0; st.L = []; st.r = 0; }", "st.ht = 0; st.L = []; st.r = 0; st.z = REL_CFG.easeStart; }")
    rep("MOOD script v61 loaded: ",
        "MOOD script v62 loaded: shy start and two gears decided by code (GEAR lines: ease starts at 0.35 each chat, confident from 0.60), "
        "and a request is decided BEFORE she answers from mood + her feelings about him + her personality (CONSENT lines), so she never says no and does it anyway; v61: ")
    return s

if __name__ == '__main__':
    src = open('mood61.js').read()
    out = patch(src)
    open('mood62.js', 'w').write(out)
    open('hub/VaMRT/voxta/mood62.js', 'w').write(out)
    os.makedirs('v62', exist_ok=True)
    for f in glob.glob('v61/scenario mood v61*.json'):
        d = json.load(open(f, encoding='utf-8'))
        c = d['SharedScripts'][3]['Content']
        crlf = '\r\n' in c
        c2 = patch(c.replace('\r\n', '\n'))
        d['SharedScripts'][3]['Content'] = c2.replace('\n', '\r\n') if crlf else c2
        o = 'v62/' + os.path.basename(f).replace('v61', 'v62')
        json.dump(d, open(o, 'w', encoding='utf-8'), indent=2, ensure_ascii=False)
        print(o, 'crlf' if crlf else 'lf', len(c2))
