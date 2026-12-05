// Plan 02-11 (AGN-08, todo 2): a movement request she turns away because she has disengaged or withdrawn leaves one honest entry for the
// "Why did she do that?" box. Today (v63) fastOnUser refuses it before the consent decision and sends nothing (Voxta log 24 Nov 19:52:00
// and 19:52:21: 'MOVE she is disengage, so she does not do this for him', no CONSENT line, an empty box).
// SIMULATED: the shipped script (the copy embedded in the owner-rig scenario JSON) runs under the @voxta stub in node against the twin
// Face (fake-face.mjs). Nothing here ran in Voxta or VaM.
// Run: node --import ./voxta/test/register.mjs --test "voxta/test/refusal-stance.test.mjs"
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { makeHost } from './host.mjs';
import { loadScript, SCENARIOS } from './load.mjs';
import { makeFakeFace, makeFile } from './fake-face.mjs';
import { loadMood } from './consent-run.mjs';

// the same fixture values as persistence.test.mjs (the card's seeds and one saved file), copied on purpose
const SEED_REL = { trust: 0.75, affection: 0.70, respect: 0.50, familiarity: 0.80 };
const SEED_PER = { pride: 0.60, boldness: 0.65, trustfulness: 0.35, agreeableness: 0.45, forgiveness: 0.40 };
const SAVED_REL = { trust: 0.62, affection: 0.55, respect: 0.48, familiarity: 0.71 };
const SAVED_PER = { pride: 0.52, boldness: 0.58, trustfulness: 0.41, agreeableness: 0.47, forgiveness: 0.36 };
function savedFile() { return makeFile(SAVED_REL, SAVED_PER, { rev: 3, seed: { rel: SEED_REL, per: SEED_PER } }); }

// One chat: a host, a twin Face on it, the shipped mood script. say() moves the chat clock by dt seconds, then fires a message.
async function session(o) {
  o = o || {};
  const host = makeHost({ time: 1000 });
  const files = new Map([['Eva|Alex', savedFile()]]);
  const face = makeFakeFace(host, { files, mode: o.mode });
  await loadScript({ source: 'embedded', scenario: SCENARIOS[0], entry: 'mood', host });
  const say = (text, dt) => { host.setTime(host.chat.time + (dt === undefined ? 20 : dt)); host.fire('userMessageReceived', { message: { role: 'User', text } }); };
  return { host, face, files, say };
}
const rel = (host) => host.sent.filter((a) => a[3] === 'Relationship').map((a) => JSON.parse(a[4]));
const ops = (host, op) => rel(host).filter((m) => m.op === op);
const consent = (host) => (host.store.consent_last ? JSON.parse(host.store.consent_last) : null);
const moveLines = (host) => host.logs.filter((l) => l.startsWith('MOVE '));
const consentLines = (host) => host.logs.filter((l) => l.startsWith('CONSENT '));
// a chat that has loaded: two neutral messages (hello, then the block)
async function loaded() { const s = await session(); s.say('hi'); s.say('hi'); assert.equal(ops(s.host, 'hello').length, 1); return s; }
// puts her into a state the way the mood lab and consent-run.mjs do (the chat variable mood_state), at the current chat time (no decay)
function force(host, vals) {
  const s = JSON.parse(host.store.mood_state);
  Object.assign(s, vals);
  s.t = host.chat.time;
  host.store.mood_state = JSON.stringify(s);
}

test('plan 02-11: disengaged, "come here" sends exactly one op decision: out no, the stance, no numbers, the reasons with the irritation, saved', async () => {
  const { host, face, say } = await loaded();
  force(host, { i: 0.78, st: 'disengage' });
  host.store.mood_stance = 'disengage';
  const before = ops(host, 'decision').length, sentBefore = host.sent.length;
  host.logs.length = 0;
  say('come here', 0);
  assert.equal(host.store.mood_stance, 'disengage', 'fixture: she must still be disengaged after his words');
  const d = ops(host, 'decision').slice(before);
  assert.equal(d.length, 1, 'expected one decision, got ' + JSON.stringify(rel(host).map((m) => m.op)));
  const rec = d[0].rec;
  assert.equal(rec.v, 1); assert.equal(rec.out, 'no'); assert.equal(rec.stance, 'disengage');
  assert.equal(rec.will, null); assert.equal(rec.asks, null); assert.equal(rec.score, null);
  assert.ok(Array.isArray(rec.why) && rec.why.length > 0 && rec.why.length <= 2, 'reasons: ' + JSON.stringify(rec.why));
  assert.ok(rec.why.some((w) => w.includes('0.78')), 'the irritation must be in the reasons: ' + JSON.stringify(rec.why));
  assert.ok(rec.why.every((w) => w.length <= 80));
  assert.equal(rec.save, true); assert.equal(d[0].save, true); assert.equal(rec.pushed, false);
  assert.equal(rec.req, 'come here'); assert.equal(rec.manner, 'order');
  assert.deepEqual(consent(host), rec, 'consent_last is the exact record that was sent');
  assert.equal(host.sent.slice(sentBefore).filter((a) => a[3] === 'Motion Request' && /come here/.test(a[4])).length, 0, 'a refused request must not move her');
  const mv = moveLines(host).filter((l) => l.includes('does not do this for him'));
  assert.equal(mv.length, 1, moveLines(host).join(' | '));
  assert.ok(mv[0].includes(' | why: ') && mv[0].includes('0.78'), mv[0]);
  assert.equal(consentLines(host).length, 0, 'no CONSENT-format line for a refusal that was never weighed: ' + consentLines(host).join(' | '));
  assert.equal(face.decisions.length, d.length + before);
});

test('plan 02-11: withdrawn, "kneel": one decision, stance withdrawn, a hurt reason with its number', async () => {
  const { host, say } = await loaded();
  force(host, { i: 0.1, h: 0.5, w: 0.3, c: 0.7, st: 'withdrawn' });
  host.store.mood_stance = 'withdrawn';
  const before = ops(host, 'decision').length;
  host.logs.length = 0;
  say('kneel', 0);
  assert.equal(host.store.mood_stance, 'withdrawn', 'fixture: she must still be withdrawn after his words');
  const d = ops(host, 'decision').slice(before);
  assert.equal(d.length, 1, JSON.stringify(rel(host).map((m) => m.op)));
  const rec = d[0].rec;
  assert.equal(rec.out, 'no'); assert.equal(rec.stance, 'withdrawn');
  assert.equal(rec.will, null); assert.equal(rec.asks, null); assert.equal(rec.score, null);
  assert.ok(rec.why.some((w) => /^hurt 0\.\d\d \(/.test(w)), 'a hurt reason with its number: ' + JSON.stringify(rec.why));
  assert.ok(moveLines(host).some((l) => l.includes('she is withdrawn, so she does not do this for him | why: hurt ')), moveLines(host).join(' | '));
});

test('plan 02-11: a request the stance does not turn away takes the normal consent path (no stance record)', async () => {
  const a = await loaded();                                        // engaged: "come here" is not blocked
  const nA = ops(a.host, 'decision').length;
  a.say('come here');
  const dA = ops(a.host, 'decision').slice(nA);
  assert.equal(dA.length, 1);
  assert.equal(dA[0].rec.stance, undefined, 'an engaged request must not carry a stance');
  assert.equal(typeof dA[0].rec.will, 'number', 'the normal path weighs it');
  const b = await loaded();                                        // withdrawn: "wave" is not in her withdrawn list (only disengage turns it away)
  force(b.host, { i: 0.1, h: 0.5, w: 0.3, c: 0.7, st: 'withdrawn' });
  b.host.store.mood_stance = 'withdrawn';
  const nB = ops(b.host, 'decision').length;
  b.say('wave at me', 0);
  assert.equal(b.host.store.mood_stance, 'withdrawn');
  const dB = ops(b.host, 'decision').slice(nB);
  assert.equal(dB.length, 1, JSON.stringify(rel(b.host).map((m) => m.op)));
  assert.equal(dB[0].rec.stance, undefined);
  assert.equal(typeof dB[0].rec.score, 'number');
  assert.ok(!moveLines(b.host).some((l) => l.includes('does not do this for him')), 'she must not be refused by stance here');
});

test('plan 02-11: not loaded (the twin never answers): nothing is sent, the refusal and its reasons are still printed, consent_last is still stored', async () => {
  const { host, say } = await session({ mode: 'never' });
  say('hi'); say('hi');
  force(host, { i: 0.78, st: 'disengage' });
  host.store.mood_stance = 'disengage';
  host.logs.length = 0;
  say('come here', 0);
  assert.equal(host.store.mood_stance, 'disengage');
  assert.equal(ops(host, 'decision').length, 0, 'sent before the load: ' + JSON.stringify(ops(host, 'decision')).slice(0, 200));
  const mv = moveLines(host).filter((l) => l.includes('does not do this for him'));
  assert.equal(mv.length, 1);
  assert.ok(mv[0].includes(' | why: ') && mv[0].includes('0.78'), mv[0]);
  assert.equal(consent(host).stance, 'disengage', 'the record is kept even when it cannot be sent');
});

test('plan 02-11: control characters in his words reach neither the record nor a MOVE line', async () => {
  const { host, say } = await loaded();
  force(host, { i: 0.1, h: 0.5, w: 0.3, c: 0.7, st: 'withdrawn' });
  host.store.mood_stance = 'withdrawn';
  const before = ops(host, 'decision').length;
  host.logs.length = 0;
  say('kneel\u0001 down\u0007\nand lie\u007f back', 0);
  assert.equal(host.store.mood_stance, 'withdrawn');
  const d = ops(host, 'decision').slice(before);
  assert.equal(d.length, 1);
  assert.ok(!/[\u0000-\u001f\u007f]/.test(d[0].rec.req), 'control character in rec.req: ' + JSON.stringify(d[0].rec.req));
  assert.match(d[0].rec.req, /^kneel down/);
  const bad = moveLines(host).filter((l) => /[\u0000-\u001f\u007f]/.test(l));
  assert.equal(bad.length, 0, 'control character in a MOVE line: ' + JSON.stringify(bad));
  assert.ok(moveLines(host).some((l) => l.includes('does not do this for him')), moveLines(host).join(' | '));
});

// ---------------------------------------------------------------------------- the grid: the reasons can never drift from the stance thresholds
// The script has no exports, so the shipped (embedded) copy is loaded the way consent-run.mjs loads a mutant: one text replacement that
// adds an export line at a banner that occurs exactly once. 'more' lets the teeth test change one threshold in a copy.
const BANNER = '// =================== END MOVE FAST PATH ===================';
async function internals(more) {
  const host = makeHost({ time: 1000 });
  const { mod } = await loadMood(host, [[BANNER, BANNER + '\nexport { moodStance, stanceReasons };']].concat(more || []));
  return mod;
}
// steps of 0.05 on irritation, hurt, comfort and warmth, plus each threshold the script uses (entry and 'already in it' value) and a hair either side
function axisValues(lo, hi, specials) {
  const v = new Set();
  for (let k = Math.round(lo * 20); k <= Math.round(hi * 20); k++) v.add(Math.round(k * 5) / 100);
  for (const t of specials) for (const d of [-0.001, 0, 0.001]) v.add(Math.round((t + d) * 1000) / 1000);
  return [...v].sort((a, b) => a - b);
}
const GRID = {
  i: axisValues(0, 1, [0.65, 0.57]),
  h: axisValues(0, 1, [0.6, 0.52, 0.35, 0.27]),
  c: axisValues(0, 1, [0.35, 0.43]),
  w: axisValues(-1, 1, [-0.3, -0.22]),
};
// counts the states where 'stanceReasons is not empty' and 'moodStance says that stance' disagree (stops after 'limit' of them)
function disagreements(mod, limit) {
  const bad = [];
  let nonEmpty = 0, states = 0;
  for (const stance of ['disengage', 'withdrawn']) {
    for (const cur of ['engage', stance]) {                       // not in it yet, already in it (the margin rule)
      for (const i of GRID.i) for (const h of GRID.h) for (const c of GRID.c) for (const w of GRID.w) {
        const s = { i, h, c, w, a: 0, e: 0.5, st: cur };
        const why = mod.stanceReasons(s, stance), is = mod.moodStance(s) === stance;
        states++;
        if (why.length > 0) nonEmpty++;
        if ((why.length > 0) !== is || why.length > 2 || why.some((x) => x.length > 80 || x.length === 0)) { bad.push({ s, stance, why, is }); if (bad.length >= limit) return { bad, nonEmpty, states }; }
      }
    }
  }
  return { bad, nonEmpty, states };
}

test('plan 02-11: grid: stanceReasons explains exactly the states moodStance puts in that stance (both margin settings), at most two reasons of at most 80 characters', async () => {
  const mod = await internals();
  const r = disagreements(mod, 5);
  assert.deepEqual(r.bad, [], 'stanceReasons and moodStance disagree: ' + JSON.stringify(r.bad.slice(0, 3)));
  assert.ok(r.nonEmpty > 1000 && r.nonEmpty < r.states, 'the grid must hold both kinds of state: ' + r.nonEmpty + ' of ' + r.states);
  // other stances never get reasons, and the words name the numbers that decided
  assert.deepEqual(mod.stanceReasons({ i: 0.9, h: 0, c: 1, w: 0, a: 0, e: 0.5, st: 'disengage' }, 'guarded'), []);
  assert.deepEqual(mod.stanceReasons({ i: 0.9, h: 0, c: 1, w: 0, a: 0, e: 0.5, st: 'disengage' }, 'withdrawn'), []);   // disengage wins over withdrawn
  assert.deepEqual(mod.stanceReasons({ i: 0.78, h: 0, c: 1, w: 0, a: 0, e: 0.5, st: 'engage' }, 'disengage'), ['irritation 0.78 (she disengages at 0.65 or more)']);
  assert.deepEqual(mod.stanceReasons({ i: 0.6, h: 0, c: 1, w: 0, a: 0, e: 0.5, st: 'disengage' }, 'disengage'), ['irritation 0.60 (she stays disengaged down to 0.57)']);
  assert.deepEqual(mod.stanceReasons({ i: 0.1, h: 0.65, c: 1, w: -0.4, a: 0, e: 0.5, st: 'engage' }, 'disengage'), ['she is hurt (0.65) and cold toward him (-0.40)']);
  assert.deepEqual(mod.stanceReasons({ i: 0.1, h: 0.1, c: 0.3, w: 0.5, a: 0, e: 0.5, st: 'engage' }, 'withdrawn'), ['comfort 0.30 (she withdraws below 0.35)']);
  assert.deepEqual(mod.stanceReasons({ i: 0.1, h: 0.1, c: 1, w: -0.25, a: 0, e: 0.5, st: 'withdrawn' }, 'withdrawn'), ['warmth -0.25 (she stays withdrawn up to -0.22)']);
});

test('plan 02-11: grid teeth: one threshold moved in a copy of stanceReasons makes the grid disagree', async () => {
  const mod = await internals([["const dI = s.i >= 0.65 - k('disengage');", "const dI = s.i >= 0.66 - k('disengage');"]]);
  assert.ok(disagreements(mod, 1).bad.length > 0, 'a moved threshold went unnoticed by the grid');
});
