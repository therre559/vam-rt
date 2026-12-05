// Plan 01-05: the mood script keeps her relationship in VaMRT_Face (MIND PROTOCOL v1), tested against fake-face.mjs, a JS twin of the
// Face's protocol side. Everything here is SIMULATED: the shipped script (the copy embedded in the owner-rig scenario JSON) runs under
// the @voxta stub in node. It has not run in Voxta; live proof is plan 01-08.
// Run: node --import ./voxta/test/register.mjs --test "voxta/test/persistence.test.mjs"
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { makeHost } from './host.mjs';
import { loadScript, extractEmbedded, SCENARIOS } from './load.mjs';
import { makeFakeFace, makeFile, blockTokens, AXES } from './fake-face.mjs';

// the card's seeds (REL_CFG in mood62.js), copied on purpose: a seed that moves must fail a test, not follow the script
const SEED_REL = { trust: 0.75, affection: 0.70, respect: 0.50, familiarity: 0.80 };
const SEED_PER = { pride: 0.60, boldness: 0.65, trustfulness: 0.35, agreeableness: 0.45, forgiveness: 0.40 };
const SAVED_REL = { trust: 0.62, affection: 0.55, respect: 0.48, familiarity: 0.71 };
const SAVED_PER = { pride: 0.52, boldness: 0.58, trustfulness: 0.41, agreeableness: 0.47, forgiveness: 0.36 };
const OFFENCE = 'you are boring';          // a mild offence (rude): it moves her values without making her walk away from a request

function savedFile(extra) { return makeFile(SAVED_REL, SAVED_PER, Object.assign({ rev: 3, seed: { rel: SEED_REL, per: SEED_PER } }, extra || {})); }

// One chat: a host, a twin Face on it, and the shipped mood script. say() moves the chat clock by dt seconds, then fires a message.
async function session(o) {
  o = o || {};
  const host = makeHost(Object.assign({ time: 1000 }, o.host || {}));
  const files = o.files || new Map([['Eva|Alex', savedFile(o.file)]]);
  const face = makeFakeFace(host, { files, mode: o.mode, lateFrom: o.lateFrom, batch: o.batch });
  if (o.beforeLoad) o.beforeLoad(host, face);
  await loadScript({ source: 'embedded', scenario: SCENARIOS[0], entry: 'mood', host });
  const say = (text, dt) => { host.setTime(host.chat.time + (dt === undefined ? 20 : dt)); host.fire('userMessageReceived', { message: { role: 'User', text } }); };
  return { host, face, files, say };
}
const mind = (host) => host.logs.filter((l) => l.startsWith('MIND '));
const rel = (host) => host.sent.filter((a) => a[3] === 'Relationship').map((a) => JSON.parse(a[4]));
const ops = (host, op) => rel(host).filter((m) => m.op === op);
const consent = (host) => (host.store.consent_last ? JSON.parse(host.store.consent_last) : null);
const relState = (host) => JSON.parse(host.store.rel_state);

// ---------------------------------------------------------------------------- Task 1: the load handshake

test('hello: the first message sends exactly one hello with the raw names, a run token, a nonce and the card seeds, and no set', async () => {
  const { host, say } = await session({ mode: 'never' });
  say('hi there');
  const sent = rel(host);
  assert.equal(sent.length, 1, 'expected one Relationship message, got ' + JSON.stringify(sent).slice(0, 300));
  const m = sent[0];
  assert.equal(m.op, 'hello'); assert.equal(m.v, 1); assert.equal(m.c, 'Eva'); assert.equal(m.u, 'Alex');
  assert.ok(typeof m.run === 'string' && m.run.length > 0, 'no run token');
  assert.equal(m.n, 1);
  assert.deepEqual(m.seed.rel, SEED_REL); assert.deepEqual(m.seed.per, SEED_PER);
  assert.ok(typeof m.ease === 'number' && m.ease >= 0 && m.ease <= 1, 'ease: ' + m.ease);
  assert.equal(ops(host, 'set').length, 0);
  // the exact trigger form of the other Face messages: String, atom, plugin, parameter name, value
  const call = host.sent.find((a) => a[3] === 'Relationship');
  assert.equal(call[0], 'String'); assert.equal(call[1], 'Person'); assert.match(call[2], /VaMRT_Face/);
  assert.ok(host.logs.includes('MIND hello to VaMRT_Face (Eva+Alex)'), 'no hello line: ' + mind(host).join(' | '));
});

test('loaded: when the Face answers, one MIND loaded line carries the saved values and the next CONSENT record uses them', async () => {
  const { host, say } = await session();
  say('hi there');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 0, 'loaded before the Face could answer');
  say('come here');
  const loaded = mind(host).filter((l) => l.startsWith('MIND loaded'));
  assert.equal(loaded.length, 1, mind(host).join(' | '));
  assert.match(loaded[0], /^MIND loaded Eva\+Alex /);
  assert.match(loaded[0], /trust 0\.62/); assert.match(loaded[0], /pride 0\.52/); assert.match(loaded[0], /hold off/);
  assert.equal(consent(host).rel.t, 0.62, 'the decision did not use the saved trust');
  assert.equal(consent(host).per.pride, 0.52);
  say('please stand up'); say('walk to me');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 1, 'a second loaded line');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND hello')).length, 1, 'hello logged again');
  assert.equal(ops(host, 'hello').length, 1, 'hello re-sent after the load');
  assert.ok(!mind(host).some((l) => /late/.test(l)), 'a timely answer must not be marked late');
});

test('every message to the Face has a new nonce, so an identical text never goes out twice', async () => {
  const { host, say } = await session({ mode: 'never' });
  for (let i = 0; i < 4; i++) say('hi');
  const ns = rel(host).map((m) => m.n);
  assert.ok(ns.length >= 2, 'expected hellos');
  assert.equal(new Set(ns).size, ns.length, 'nonce repeated: ' + ns.join(','));
  assert.deepEqual(ns, ns.slice().sort((a, b) => a - b), 'nonce must climb');
});

test('never answers: 10 messages send zero sets, hello is re-sent (not closer than 5 s), and one MIND waiting line', async () => {
  const { host, face, say } = await session({ mode: 'never' });
  for (let i = 0; i < 10; i++) say(i % 2 ? OFFENCE : 'come here', 20);      // offences move the values: a script that saved would send sets
  assert.equal(ops(host, 'set').length, 0, 'sets sent before any load');
  assert.equal(face.writes, 0);
  const hellos = face.hellos;
  assert.ok(hellos.length >= 2, 'hello sent ' + hellos.length + ' times');
  for (let i = 1; i < hellos.length; i++) assert.ok(hellos[i].at - hellos[i - 1].at >= 5, 'hellos ' + (hellos[i].at - hellos[i - 1].at) + ' s apart');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND waiting')).length, 1, mind(host).join(' | '));
  assert.match(mind(host).find((l) => l.startsWith('MIND waiting')), /deciding on card values, saving nothing/);
  assert.ok(consent(host), 'she must still decide');
});

test('a hello is not re-sent more often than every 5 chat-seconds, even when several handlers run close together', async () => {
  const { host, say } = await session({ mode: 'never' });
  say('hi', 1); say('hi', 1); say('hi', 1); say('hi', 1);       // four messages inside 4 s: one hello only
  assert.equal(ops(host, 'hello').length, 1);
  say('hi', 3);                                                   // now 7 s after the first hello
  assert.equal(ops(host, 'hello').length, 2);
});

test('late answer: from message 4, exactly one MIND loaded line (marked late) and zero sets before it', async () => {
  const { host, say } = await session({ mode: 'late', lateFrom: 4 });
  say(OFFENCE); say('hi'); say(OFFENCE);
  assert.equal(ops(host, 'set').length, 0, 'set sent before the load');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 0);
  say('hi');
  const loaded = mind(host).filter((l) => l.startsWith('MIND loaded'));
  assert.equal(loaded.length, 1, mind(host).join(' | '));
  assert.match(loaded[0], /late after \d+ s/);
  assert.equal(relState(host).t, 0.62, 'the working copy after a late load must be the saved values, not the three offences');
  say('come here');
  assert.equal(consent(host).rel.t, 0.62, 'the decision after a late load must use the saved values');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND waiting')).length, 1);
});

test('unreadable save (rl_bad): one MIND not loaded line naming the save as unreadable, zero sets afterwards', async () => {
  const { host, face, say } = await session({ mode: 'bad' });
  say('hi'); say(OFFENCE); say(OFFENCE); say('come here'); say(OFFENCE);
  const lines = mind(host).filter((l) => l.startsWith('MIND not loaded'));
  assert.equal(lines.length, 1, mind(host).join(' | '));
  assert.match(lines[0], /unreadable/); assert.match(lines[0], /Eva\+Alex/);
  assert.equal(ops(host, 'set').length, 0);
  assert.equal(face.writes, 0);
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 0);
  assert.equal(ops(host, 'hello').length, 1, 'an unreadable save is answered; do not keep asking');
});

test('partial block (rl_set and eight codes, no rl_ok) is not applied; once completed it is applied', async () => {
  const { host, say } = await session({ mode: 'never' });
  say('hi');
  const toks = blockTokens(savedFile());
  const partial = toks.filter((t) => t !== 'rl_ok' && t !== 'rl_v03' && t !== toks[9]);      // drop the ninth value, rev and rl_ok
  partial.forEach((t) => host.flags.add(t));
  say('come here');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 0, 'applied a partial block');
  assert.ok(host.flags.has('rl_set'), 'a block that is still arriving must be left alone');
  assert.equal(ops(host, 'set').length, 0);
  toks.forEach((t) => host.flags.add(t));
  say('come here');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 1, mind(host).join(' | '));
  assert.equal(consent(host).rel.t, 0.62);
});

test('two codes for trust: not applied, a MIND block not applied line, a new hello', async () => {
  const { host, say } = await session({ mode: 'never' });
  say('hi');
  const before = ops(host, 'hello').length;
  blockTokens(savedFile()).forEach((t) => host.flags.add(t));
  host.flags.add('rl_t70');
  say('come here', 1);                                                  // 1 s later: a doubled axis re-asks at once, not on the timer
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 0, 'applied a block with two codes for one axis');
  const l = mind(host).filter((x) => x.startsWith('MIND block not applied'));
  assert.equal(l.length, 1, mind(host).join(' | '));
  assert.match(l[0], /two codes for trust/);
  assert.equal(ops(host, 'hello').length, before + 1, 'no fresh hello');
  assert.ok(!host.flags.has('rl_t62') && !host.flags.has('rl_t70') && !host.flags.has('rl_set'), 'the unusable block must be cleared');
});

test('a block with rl_ok but a missing axis is not applied either (cleared, logged, hello)', async () => {
  const { host, say } = await session({ mode: 'never' });
  say('hi');
  const before = ops(host, 'hello').length;
  blockTokens(savedFile()).filter((t) => !t.startsWith('ps_f')).forEach((t) => host.flags.add(t));
  say('come here', 1);
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 0);
  assert.match(mind(host).find((l) => l.startsWith('MIND block not applied')) || '', /missing forgiveness/);
  assert.equal(ops(host, 'hello').length, before + 1);
});

test('stale block from an earlier chat (trust 0.10) is cleared before the hello; the load gives the file\'s 0.62', async () => {
  const stale = blockTokens(makeFile({ trust: 0.10, affection: 0.10, respect: 0.10, familiarity: 0.10 }, SEED_PER, { rev: 9 }));
  const { host, say } = await session({ beforeLoad: (h) => stale.forEach((t) => h.flags.add(t)) });
  say('hi');
  assert.ok(!host.flags.has('rl_t10') && !host.flags.has('rl_set') && !host.flags.has('rl_ok') && !host.flags.has('rl_v09'), 'stale codes still there: ' + [...host.flags].join(','));
  assert.match(mind(host).find((l) => /cleared/.test(l)) || '', /cleared \d+ relationship codes/);
  say('come here');
  const loaded = mind(host).find((l) => l.startsWith('MIND loaded'));
  assert.match(loaded, /trust 0\.62/);
  assert.equal(consent(host).rel.t, 0.62);
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 1);
});

test('resume: a rel_state from an earlier run (trust 0.30) with a new run token loads the file\'s 0.62', async () => {
  const { host, say } = await session({
    beforeLoad: (h) => {
      h.store.rel_state = JSON.stringify({ t: 0.30, a: 0.3, r: 0.3, f: 0.3, t0: 0.3, a0: 0.3, r0: 0.3, f0: 0.3, p: Object.assign({}, SEED_PER) });
      h.store.mind_state = JSON.stringify({ run: 'an-older-run', loaded: true, rev: 2, hold: false, n: 7, pushed: { t: 0.3 } });
    },
  });
  say('hi');
  assert.equal(ops(host, 'hello').length, 1, 'a new run must say hello again');
  assert.ok(ops(host, 'hello')[0].n > 7, 'the nonce must keep climbing across runs');
  say('come here');
  assert.match(mind(host).find((l) => l.startsWith('MIND loaded')) || '', /trust 0\.62/);
  assert.equal(consent(host).rel.t, 0.62);
  assert.equal(relState(host).t, 0.62); assert.equal(relState(host).t0, 0.62);
});

test('missing user name: no hello, one MIND no names line, decisions still work', async () => {
  const { host, say } = await session({ host: { user: undefined } });
  say('hi'); say('come here'); say('come here');
  assert.equal(rel(host).length, 0, 'a hello without a user name');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND no names')).length, 1, mind(host).join(' | '));
  assert.ok(host.logs.some((l) => l.startsWith('CONSENT come here')), 'no decision without names');
});

test('different user: values saved for Eva + Alex load for Eva + Alex and never for Eva + Ann, who starts from the card seeds', async () => {
  const files = new Map([['Eva|Alex', savedFile()]]);
  const a = await session({ files });
  a.say('hi'); a.say('come here');
  assert.match(mind(a.host).find((l) => l.startsWith('MIND loaded')), /^MIND loaded Eva\+Alex .*trust 0\.62/);
  const b = await session({ files, host: { user: 'Ann' } });
  b.say('hi'); b.say('hi');
  assert.equal(b.face.writes, 0, 'loading a pair without a save must not create one');
  b.say('come here');
  const l = mind(b.host).find((x) => x.startsWith('MIND loaded'));
  assert.match(l, /^MIND loaded Eva\+Ann /); assert.match(l, /no save yet: card values/); assert.match(l, /trust 0\.75/);
  assert.equal(consent(b.host).rel.t, 0.75);
});

test('a save for a new pair is only written after a real change (card values load, then an offence saves)', async () => {
  const { host, face, say } = await session({ files: new Map() });
  say('hi'); say('hi'); say('hi');
  assert.match(mind(host).find((l) => l.startsWith('MIND loaded')), /no save yet: card values/);
  assert.equal(face.writes, 0, 'a chat that changes nothing must leave no file');
  assert.equal(face.file('Eva|Alex'), undefined);
  say(OFFENCE);
  assert.equal(ops(host, 'set').filter((m) => Math.abs(m.rel.trust - 0.75) >= 0.005).length >= 1, true, 'an offence must reach the Face as a set');
  assert.equal(face.writes >= 1, true);
});

test('the store code only uses chat.get / set / hasFlag / setFlag / setFlags / appTrigger, and nothing of it reaches the model context', async () => {
  const { dir } = extractEmbedded(SCENARIOS[0]);
  const src = fs.readFileSync(path.join(dir, 'mood.mjs'), 'utf8');
  const a = src.indexOf('// ===================== MIND: SAVED RELATIONSHIP'), b = src.indexOf('// =================== END MIND');
  assert.ok(a > 0 && b > a, 'MIND section markers not found');
  const region = src.slice(a, b);
  const used = new Set([...region.matchAll(/\bchat\.([A-Za-z_]+)/g)].map((m) => m[1]));
  const allowed = new Set(['get', 'set', 'hasFlag', 'setFlag', 'setFlags', 'appTrigger', 'time', 'Character', 'User']);
  for (const u of used) assert.ok(allowed.has(u), 'the MIND section calls chat.' + u);
  assert.ok(!/setContext|setSecret|sendSecret|addEventListener|infer\(/.test(region), 'the MIND section must not touch the context or listeners');
  // and at run time: no context line mentions a code or a MIND line, in any state
  const { host, say } = await session();
  say('hi'); say('come here'); say(OFFENCE); say('please sit down');
  for (const [k, v] of Object.entries(host.ctx)) assert.ok(!/rl_|ps_[pbtaf]\d|MIND/.test(String(v)), 'context ' + k + ' holds store text: ' + v);
});

test('a user typing "rl_t99 rl_set rl_ok" as a message changes no value', async () => {
  const { host, say } = await session();
  say('hi'); say('come here');
  const before = relState(host).t;
  say('rl_t99 rl_a99 rl_set rl_ok ps_p99');
  say('come here');
  assert.equal(relState(host).t, before);
  assert.equal(consent(host).rel.t, 0.62);
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 1);
  assert.ok(!mind(host).some((l) => /lab set/.test(l)));
});

test('batch 9: the block arrives in two lines on two events and is applied once, after rl_ok', async () => {
  const { host, say } = await session({ batch: 9 });
  say('hi');                       // hello
  say('come here');                // first line of the block arrives (no rl_ok yet)
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 0, 'applied half a block');
  say('come here');                // second line (rl_ok)
  assert.equal(mind(host).filter((l) => l.startsWith('MIND loaded')).length, 1, mind(host).join(' | '));
  assert.equal(consent(host).rel.t, 0.62);
});

test('CONSENT line: a decision made before the load says so, one made after does not', async () => {
  const a = await session({ mode: 'never' });
  a.say('come here');
  const l1 = a.host.logs.find((l) => l.startsWith('CONSENT come here') && /willing/.test(l));
  assert.match(l1, /\| not loaded: card values, not saved/);
  const b = await session();
  b.say('hi'); b.say('come here');
  const l2 = b.host.logs.find((l) => l.startsWith('CONSENT come here') && /willing/.test(l));
  assert.ok(l2 && !/not loaded/.test(l2), l2);
});

test('the twin itself follows the protocol: stale rev and hold refuse a set and push a block, an unchanged set is accepted without a write', async () => {
  const { host, face, files } = await session({ file: { hold: false } });
  const key = 'Eva|Alex';
  host.chat.appTrigger('String', 'Person', 'p', 'Relationship', JSON.stringify({ v: 1, op: 'hello', n: 1, run: 'x', c: 'Eva', u: 'Alex', seed: { rel: SEED_REL, per: SEED_PER }, ease: 0.35 }));
  const set = (rev, trust) => host.chat.appTrigger('String', 'Person', 'p', 'Relationship', JSON.stringify({ v: 1, op: 'set', n: 2, run: 'x', c: 'Eva', u: 'Alex', rev, rel: Object.assign({}, SAVED_REL, { trust }), per: SAVED_PER, ease: 0.3, why: 't' }));
  set(9, 0.5);                                                    // wrong rev
  assert.equal(face.refusals.at(-1).reason, 'rev'); assert.equal(face.writes, 0); assert.ok(face.queued > 0, 'a refusal pushes a block');
  set(3, 0.62);                                                   // unchanged values: accepted, nothing written
  assert.equal(face.accepts.at(-1).reason, 'same'); assert.equal(face.writes, 0);
  set(3, 0.5);                                                    // a real change: written, rev + 1
  assert.equal(face.accepts.at(-1).reason, 'ok'); assert.equal(face.writes, 1); assert.equal(files.get(key).rev, 4);
  face.labHold(true);                                             // hold bumps the rev (the store saves it)
  set(5, 0.4);
  assert.equal(face.refusals.at(-1).reason, 'hold'); assert.equal(files.get(key).rel.trust, 0.5);
});

// ---------------------------------------------------------------------------- Task 2: Lab values, baselines, hold, ease, the rev guard

const MIXED = ['come here', 'please sit down', 'thank you so much', 'you look lovely', 'walk over to me', 'stand up', 'you are wonderful', 'turn around', 'sit down now', 'smile for me'];
const nine = (file) => AXES.map((a) => file[a.group][a.name]);
const nineOf = (m) => AXES.map((a) => m[a.group][a.name]);
const near = (a, b) => a.every((x, i) => Math.abs(x - b[i]) <= 0.0005);
const recRel = (host) => { const r = consent(host).rel; return [r.t, r.a, r.r, r.f]; };
// a chat that has loaded: two neutral messages (hello, then the block)
async function loaded(o) { const s = await session(o); s.say('hi'); s.say('hi'); assert.equal(mind(s.host).filter((l) => l.startsWith('MIND loaded')).length, 1); return s; }

test('Lab value mid-chat: the next decision uses it, one MIND lab set line says what changed', async () => {
  const { host, face, say } = await loaded();
  face.labSet('trust', 0.9);
  say('come here');
  assert.equal(consent(host).rel.t, 0.9, 'the decision did not use the Lab value');
  const l = mind(host).filter((x) => x.startsWith('MIND lab set'));
  assert.equal(l.length, 1, mind(host).join(' | '));
  assert.match(l[0], /^MIND lab set \(rev 4\): trust 0\.62 -> 0\.90$/);
});

test('baseline (D-06): after a Lab set the chat can move that value at most 0.15 from it, and the other baselines are not reset', async () => {
  const { host, face, say } = await loaded();
  face.labSet('trust', 0.9);
  say(OFFENCE);
  assert.ok(relState(host).t >= 0.85, 'one offence pulled the Lab value back to the old baseline: ' + relState(host).t);
  for (let i = 0; i < 11; i++) say(OFFENCE);
  const R = relState(host);
  assert.ok(R.t >= 0.9 - 0.15 - 1e-9, 'trust ' + R.t + ' moved further than 0.15 from the Lab value 0.9');
  assert.ok(R.t <= 0.9 - 0.15 + 0.011, 'trust ' + R.t + ' did not get down to the 0.15 floor after twelve offences');
  assert.equal(R.t0, 0.9, 'the Lab value must be the new baseline');
  assert.equal(R.f0, 0.71, 'familiarity was not touched by the Lab: its baseline must stay');
  assert.equal(R.a0, 0.55);
  assert.ok(R.f > 0.71, 'familiarity should have drifted up with the messages');
});

test('the same block delivered twice changes nothing the second time: one lab set line, no value change, no echo', async () => {
  const { host, face, say } = await loaded();
  face.labSet('trust', 0.9);
  say('hi');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND lab set')).length, 1);
  const writesBefore = face.writes, setsBefore = ops(host, 'set').length;
  face.push();
  say('hi');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND lab set')).length, 1, 'a second lab set line');
  assert.equal(mind(host).filter((l) => l.startsWith('MIND resync')).length, 0);
  assert.equal(relState(host).t, 0.9);
  for (const m of ops(host, 'set').slice(setsBefore - 1)) assert.equal(m.rel.trust, 0.9, 'the script sent a trust that is not the Lab value');
  // familiarity creeps up 0.002 per message and may legitimately cross the 0.005 threshold; nothing else may be written
  assert.ok(face.writes - writesBefore <= 1, 'the script wrote more than familiarity\'s drift: ' + (face.writes - writesBefore));
  assert.equal(face.file().rel.trust, 0.9); assert.equal(face.file().rel.respect, 0.48); assert.equal(face.file().rel.affection, 0.55);
});

test('a block with the same values but another rev is a resync with no change', async () => {
  const { host, face, say } = await loaded();
  face.file().rev += 1;                        // e.g. the Lab saved something the script does not track
  face.push();
  say('hi');
  assert.equal(mind(host).filter((l) => /^MIND resync \(rev 4\): no change$/.test(l)).length, 1, mind(host).join(' | '));
  assert.equal(mind(host).filter((l) => l.startsWith('MIND lab set')).length, 0);
  say(OFFENCE);
  assert.equal(ops(host, 'set').at(-1).rev, 4, 'the next set must carry the rev the Face just reported');
});

test('hold (D-07): ten orders and kindnesses change none of the nine values; Lab values still apply; hold off thaws', async () => {
  const { host, face, say } = await loaded();
  face.labHold(true);
  say('hi');
  assert.equal(mind(host).filter((l) => l === 'MIND hold on: the nine saved values are frozen').length, 1, mind(host).join(' | '));
  const fileBefore = nine(face.file()), writes = face.writes, setsBefore = ops(host, 'set').length;
  for (const t of MIXED) { say(t); assert.deepEqual(recRel(host), [0.62, 0.55, 0.48, 0.71], 'a value moved under hold at "' + t + '"'); }
  assert.deepEqual(nine(face.file()), fileBefore, 'the twin file changed under hold');
  assert.equal(face.writes, writes);
  const sets = ops(host, 'set').slice(setsBefore);
  assert.ok(sets.length > 0, 'ease-only sets are still expected under hold');
  for (const m of sets) assert.ok(near(nineOf(m), fileBefore), 'a set carried values that differ from the file: ' + JSON.stringify(m.rel));
  assert.equal(face.refused, 0, 'the Face had to refuse something');
  // the Lab still works under hold, and becomes the value of the next decision
  face.labSet('trust', 0.8);
  say('come here');
  assert.equal(consent(host).rel.t, 0.8);
  face.labHold(false);
  say('hi');
  assert.equal(mind(host).filter((l) => l === 'MIND hold off').length, 1);
  say(OFFENCE);
  assert.ok(relState(host).t < 0.8, 'after hold off the chat moves values again');
});

test('hold has teeth: without hold the same ten messages do move her values', async () => {
  const { host, say } = await loaded();
  for (const t of MIXED) say(t);
  const R = relState(host);
  assert.ok(Math.abs(R.r - 0.48) > 0.005 || Math.abs(R.a - 0.55) > 0.005, 'the mixed run changed nothing, so the hold test proves nothing: ' + JSON.stringify(R));
});

test('hold on at load: the load line says so and the values are frozen from the first message', async () => {
  const { host, face, say } = await session({ file: { hold: true } });
  say('hi'); say('come here'); say('thank you'); say(OFFENCE);
  assert.match(mind(host).find((l) => l.startsWith('MIND loaded')), /hold on$/);
  assert.equal(consent(host).rel.t, 0.62); assert.equal(relState(host).t, 0.62);
  assert.equal(face.writes, 0);
});

test('ease: a Lab ease value is used at once, logged once, and the gear follows it', async () => {
  const { host, face, say } = await loaded();
  host.logs.length = 0;
  face.labEase(0.8);
  say('hi');
  assert.equal(mind(host).filter((l) => l === 'MIND ease set by the Lab: 0.80').length, 1, mind(host).join(' | '));
  assert.ok(JSON.parse(host.store.mood_state).z >= 0.8, 'ease in the mood state: ' + JSON.parse(host.store.mood_state).z);
  assert.ok(host.logs.some((l) => /^GEAR confident \(ease 0\.8/.test(l)), 'the GEAR line does not say confident: ' + host.logs.filter((l) => l.startsWith('GEAR')).join(' | '));
  assert.equal(face.file().ease, undefined, 'ease must never go into the file (D-00a)');
});

test('sets: an offence sends exactly one set with the current rev and all nine values; a turn that changes nothing sends nothing', async () => {
  const { host, face, say } = await loaded();
  const before = ops(host, 'set').length;
  say(OFFENCE);
  const sets = ops(host, 'set').slice(before);
  assert.equal(sets.length, 1, JSON.stringify(sets).slice(0, 400));
  const m = sets[0];
  assert.equal(m.rev, 3); assert.equal(m.op, 'set'); assert.equal(m.c, 'Eva'); assert.equal(m.u, 'Alex');
  assert.equal(AXES.every((a) => typeof m[a.group][a.name] === 'number'), true, 'all nine values');
  assert.equal(m.rel.trust, 0.6); assert.equal(m.rel.respect, 0.45); assert.equal(m.rel.affection, 0.53);
  assert.deepEqual(m.per, SAVED_PER);
  assert.ok(typeof m.why === 'string' && m.why.length > 0 && m.why.length <= 60);
  assert.equal(face.file().rev, 4); assert.equal(face.file().rel.trust, 0.6);
  say(OFFENCE);
  assert.equal(ops(host, 'set').at(-1).rev, 4, 'the next set must carry the next rev');
  assert.equal(face.file().rev, 5);
  const n = ops(host, 'set').length;
  host.fire('generating', {});                     // a turn with no words: nothing moves
  assert.equal(ops(host, 'set').length, n, 'a turn that changed nothing sent a set');
});

test('rev race: a Lab change after the script\'s last block makes the Face refuse the script\'s stale set; the script ends with the Lab value', async () => {
  const { host, face, say } = await loaded();
  face.pause();
  face.labSet('trust', 0.9);                       // the Lab edit lands first (file rev 4) ...
  say(OFFENCE);                                    // ... the script's set still carries rev 3
  assert.equal(face.refused, 1); assert.equal(face.refusals[0].reason, 'rev');
  assert.equal(face.file().rel.trust, 0.9, 'the stale set overwrote the Lab value');
  face.resume();
  say('hi');
  assert.equal(relState(host).t, 0.9, 'the script did not take the Lab value');
  assert.equal(relState(host).t0, 0.9);
  assert.equal(face.file().rel.trust, 0.9);
  say('hi');
  assert.equal(face.file().rel.trust, 0.9, 'the Lab value was lost afterwards');
  assert.equal(mind(host).filter((l) => /^MIND lab set \(rev 4\): trust 0\.60 -> 0\.90/.test(l)).length, 1, mind(host).join(' | '));
});

test('hold arriving while a value change is in flight: the Face refuses the change, pushes a block with hold, and the script ends holding the file\'s values', async () => {
  const { host, face, say } = await loaded();
  const fileBefore = nine(face.file());
  face.pause();
  face.labHold(true);
  say(OFFENCE);                                    // the script's set races the hold
  assert.equal(face.refused, 1);
  assert.deepEqual(nine(face.file()), fileBefore, 'the change got through');
  face.resume();
  say('hi');
  const R = relState(host);
  assert.equal(R.t, 0.62, 'the script kept its own moved value'); assert.equal(R.r, 0.48);
  assert.equal(JSON.parse(host.store.mind_state).hold, true);
  assert.equal(mind(host).filter((l) => l === 'MIND hold on: the nine saved values are frozen').length, 1);
  for (const t of MIXED.slice(0, 4)) say(t);
  assert.deepEqual(nine(face.file()), fileBefore);
});

// ---------------------------------------------------------------------------- Plan 01-10 Task 1: decisions and costly offences go to the Face
// The Why box and the saved event log (AGN-08, D-09..D-12). SIMULATED against the twin: nothing here ran in VaM or Voxta.
// Fixture wording is invented. REFUSED is an order for a tier-2 request in the shy gear: the script refuses it (checked in each test, so
// a change of the decision rules shows up here as a broken fixture and not as a silent pass).
const REFUSED = 'bend over';
const evOps = (host) => rel(host).filter((m) => m.op === 'decision' || m.op === 'event');

test('plan 01-10: loaded, a refused request sends exactly one op decision whose rec is the stored consent_last, save true, why not empty', async () => {
  const { host, face, say } = await loaded();
  say(REFUSED);
  const rec = consent(host);
  assert.ok(rec.out === 'no' || rec.out === 'conditional', 'fixture: the request must be refused, got ' + rec.out);
  const d = ops(host, 'decision');
  assert.equal(d.length, 1, JSON.stringify(rel(host).map((m) => m.op)));
  assert.deepEqual(d[0].rec, rec, 'the decision carries the exact record that was stored');
  assert.equal(d[0].save, true); assert.equal(rec.save, true);
  assert.ok(Array.isArray(d[0].rec.why) && d[0].rec.why.length > 0, 'a refusal carries its reasons');
  assert.equal(d[0].v, 1); assert.equal(d[0].c, 'Eva'); assert.equal(d[0].u, 'Alex');
  assert.equal(face.decisions.length, 1);
});

test('plan 01-10: loaded, a plain yes sends one op decision with save false, and the twin saves nothing', async () => {
  const { host, face, say } = await loaded();
  say('come here');
  const rec = consent(host);
  assert.ok(rec.out === 'yes' || rec.out === 'reluctant', 'fixture: the request must be agreed to, got ' + rec.out);
  const d = ops(host, 'decision');
  assert.equal(d.length, 1);
  assert.deepEqual(d[0].rec, rec); assert.equal(d[0].save, false);
  assert.equal(face.file().events.length, 0, 'a yes must not be saved');
  assert.equal(face.eventWrites, 0);
});

test('plan 01-10: loaded, a tier 0 request sends one op decision with tier 0 and always true', async () => {
  const { host, say } = await loaded();
  say('please sit down');
  const d = ops(host, 'decision');
  assert.equal(d.length, 1, JSON.stringify(rel(host).map((m) => m.op)));
  assert.equal(d[0].rec.tier, 0); assert.equal(d[0].rec.always, true); assert.equal(d[0].save, false);
  assert.deepEqual(d[0].rec, consent(host));
});

test('plan 01-10: loaded, an insult that lowers trust and respect sends exactly one op event, kind offence, save true, with the changes in the text', async () => {
  const { host, face, say } = await loaded();
  say(OFFENCE);
  const e = ops(host, 'event');
  assert.equal(e.length, 1, JSON.stringify(rel(host).map((m) => m.op)));
  assert.equal(e[0].kind, 'offence'); assert.equal(e[0].save, true);
  assert.equal(e[0].text, 'rude: trust -0.02, respect -0.03, affection -0.02');
  assert.ok(e[0].text.length <= 60);
  assert.equal(face.file().events.length, 1);
  assert.deepEqual(face.file().events[0], { by: 'her', kind: 'offence', text: e[0].text });
});

test('plan 01-10: hold on, the same insult sends no op event (nothing was lost), and decisions are still sent', async () => {
  const { host, face, say } = await loaded();
  face.labHold(true);
  say('hi');
  say(OFFENCE);
  assert.equal(ops(host, 'event').length, 0, 'an offence event while hold froze her values');
  say(REFUSED);
  assert.equal(ops(host, 'decision').length, 1, 'a decision under hold must still be sent');
  assert.equal(ops(host, 'event').length, 0);
});

test('plan 01-10: an offence that moves nothing sends no event (the per-chat cap is used up)', async () => {
  const { host, say } = await loaded();
  for (let i = 0; i < 12; i++) say(OFFENCE);                          // trust 0.62 can fall 0.15 and no further
  const n = ops(host, 'event').length;
  assert.ok(n >= 1 && n < 12, 'events: ' + n);
  const last = ops(host, 'event').at(-1);
  assert.ok(!/-0\.00/.test(last.text), 'an event with a zero change: ' + last.text);
  for (const e of ops(host, 'event')) assert.ok(/trust -0\.0\d|respect -0\.0\d/.test(e.text), 'an event that names no loss of trust or respect: ' + e.text);
});

test('plan 01-10: not loaded (the twin never answers), 10 messages with refusals and insults send zero decision and zero event messages', async () => {
  const { host, face, say } = await session({ mode: 'never' });
  for (let i = 0; i < 10; i++) say(i % 2 ? OFFENCE : REFUSED, 20);
  assert.equal(evOps(host).length, 0, 'sent before the load: ' + JSON.stringify(evOps(host)).slice(0, 200));
  assert.ok(consent(host), 'she must still decide');
  assert.equal(face.eventWrites, 0);
});

test('plan 01-10: an unreadable save (rl_bad) gets no decision and no event', async () => {
  const { host } = await session({ mode: 'bad' });
  const s = host; const say = (t) => { s.setTime(s.chat.time + 20); s.fire('userMessageReceived', { message: { role: 'User', text: t } }); };
  say('hi'); say(REFUSED); say(OFFENCE); say(REFUSED);
  assert.equal(evOps(host).length, 0);
});

test('plan 01-10: a late load sends nothing before the load, and decisions after it', async () => {
  const { host, say } = await session({ mode: 'late', lateFrom: 4 });
  say(REFUSED); say(OFFENCE); say(REFUSED);
  assert.equal(evOps(host).length, 0, 'sent before the late load');
  say('hi'); say(REFUSED);
  assert.ok(ops(host, 'decision').length >= 1, 'no decision after the load');
});

test('plan 01-10: the twin appends saved decisions and events, by her, in the order they happened', async () => {
  const { host, face, say } = await loaded();
  say(REFUSED);
  say(OFFENCE);
  say('please sit down');                                                  // a tier 0 yes: shown, never saved
  const ev = face.file().events;
  assert.deepEqual(ev.map((e) => e.by), ['her', 'her']);
  assert.ok(['no', 'conditional', 'pushed'].includes(ev[0].kind), ev[0].kind);
  assert.equal(ev[1].kind, 'offence');
  assert.deepEqual(face.recordRefusals, [], 'the script sent something the Face would not save');
});

test('plan 01-10 (D-19): no save yet, a plain yes creates no file and saves no event (a tier 0 request: it moves no value either)', async () => {
  const { host, face, say } = await session({ files: new Map() });
  say('hi'); say('hi');
  assert.match(mind(host).find((l) => l.startsWith('MIND loaded')), /no save yet: card values/);
  say('please sit down');
  assert.equal(ops(host, 'decision').length, 1, 'fixture: the yes must reach the Face as a decision');
  assert.equal(ops(host, 'decision')[0].save, false);
  assert.equal(face.file('Eva|Alex'), undefined, 'a yes created the file');
  assert.equal(face.eventWrites, 0);
  assert.equal(face.stateOf(), 'Absent');
});

test('plan 01-10 (D-19): no save yet, a refused request makes the file at once: the hello\'s seed values as hers, that one event, rev 0', async () => {
  const { host, face, say } = await session({ files: new Map() });
  say('hi'); say('hi');
  assert.match(mind(host).find((l) => l.startsWith('MIND loaded')), /no save yet: card values/);
  assert.equal(face.file('Eva|Alex'), undefined);
  // A refused order such as 'bend over' is also a bare order (it costs respect), so its turn moves a value BEFORE the decision is sent and
  // that set would make the file first. 'will you bend over' is put as a question: it moves nothing before the decision, so here the
  // EVENT is what makes the file (D-19) and no value is written at all.
  say('will you bend over');
  assert.ok(consent(host) && (consent(host).out === 'no' || consent(host).out === 'conditional'), 'fixture: the request must be refused, got ' + JSON.stringify(consent(host)));
  const f = face.file('Eva|Alex');
  assert.ok(f, 'the refused request did not create the file');
  assert.equal(face.stateOf(), 'Loaded');
  assert.ok(f.events.length >= 1 && f.events[0].by === 'her', 'the event is not in the new file');
  // What matters for D-19 is the file at the moment of the event: the hello's seed values as hers, that one event, rev 0 (the twin
  // snapshots it before anything else of the turn arrives).
  const snap = face.recordSnaps[0];
  assert.ok(snap, 'no snapshot of the new file');
  assert.deepEqual(snap.vals, AXES.map((a) => ({ rel: SEED_REL, per: SEED_PER })[a.group][a.name]), 'the nine values must be the hello\'s seed values');
  assert.equal(snap.events, 1); assert.equal(snap.rev, 0, 'the new file starts at rev 0'); assert.equal(snap.state, 'Loaded');
  // the turn's own set carries rev 0 and is accepted: the event save did not move the rev
  assert.equal(face.refused, 0, JSON.stringify(face.refusals.map((r) => r.reason)));
  assert.equal(ops(host, 'set').at(-1).rev, 0);
  say(OFFENCE);
  assert.equal(face.refused, 0, JSON.stringify(face.refusals.map((r) => r.reason)));
  assert.equal(face.file('Eva|Alex').rel.trust, 0.73);
  assert.equal(face.file('Eva|Alex').rev, face.accepts.filter((a) => a.reason === 'ok').length, 'the rev is the number of accepted value sets, no more');
});

test('plan 01-10 (D-19): a save that cannot be read is never written by an event', async () => {
  const { face, host, say } = await session({ mode: 'bad' });
  say('hi'); say(REFUSED); say(OFFENCE); say(REFUSED);
  assert.equal(face.eventWrites, 0);
  assert.equal(face.file().events.length, 0, 'an event was written into an unreadable save');
  assert.equal(face.file().rev, 3);
  assert.equal(evOps(host).length, 0, 'the script sent a decision or event to an unreadable save');
});

test('plan 01-10 (amended 24 Nov): loaded, a refused request in a turn that also moves a value: the set of that turn is accepted, the value is kept, the rev is not moved by the events', async () => {
  const { host, face, say } = await loaded();
  assert.equal(face.file().rev, 3);
  say('bend over, you are boring');                                        // one message: an insult (rude) and a refused order
  assert.ok(consent(host) && (consent(host).out === 'no' || consent(host).out === 'conditional'), 'fixture: the request must be refused, got ' + JSON.stringify(consent(host)));
  assert.equal(ops(host, 'event').length, 1, 'fixture: the insult must cost trust or respect: ' + JSON.stringify(rel(host).map((m) => m.op)));
  assert.equal(ops(host, 'decision').length, 1);
  const order = rel(host).map((m) => m.op).filter((o) => o !== 'hello');
  assert.deepEqual(order.slice(-3).sort(), ['decision', 'event', 'set'], 'the turn must carry a decision, an event and a set: ' + order.join(','));
  assert.ok(order.lastIndexOf('event') < order.lastIndexOf('set'), 'fixture: the event must come before the set, the order that a moved rev would break: ' + order.join(','));
  assert.equal(face.refusals.filter((r) => r.reason === 'rev').length, 0, 'the set of that turn was refused ("rev")');
  assert.equal(face.refused, 0);
  assert.equal(face.file().events.length, 2, 'the decision and the offence are saved');
  assert.equal(face.file().rel.trust, 0.6, 'her change of that turn was lost');
  assert.equal(face.file().rev, 4, 'only the set moved the rev: 3 -> 4');
  assert.equal(face.recordSnaps[0].rev, 3, 'the event moved the rev');
  assert.equal(relState(host).t, 0.6);
  say('hi');                                                                // nothing is pulled back by a block afterwards
  assert.equal(relState(host).t, 0.6);
  assert.equal(mind(host).filter((l) => l.startsWith('MIND lab set')).length, 0, mind(host).join(' | '));
  assert.equal(mind(host).filter((l) => l.startsWith('MIND resync')).length, 0, mind(host).join(' | '));
});

test('plan 01-10 (amended 24 Nov): a saved event alone (hold on: no value can move) leaves the twin\'s rev as it was, and the next set carries that rev', async () => {
  const { host, face, say } = await loaded();
  face.labHold(true);                                                      // the Lab bumps the rev (4); under hold the turn moves no value
  say('hi');
  const before = face.file().rev;
  assert.equal(before, 4);
  const writes = face.writes;
  say(REFUSED);
  assert.equal(face.file().events.length, 1);
  assert.equal(face.eventWrites, 1);
  assert.equal(face.writes, writes, 'a value was written under hold');
  assert.equal(face.file().rev, before, 'a saved event moved the rev');
  face.labHold(false);
  say(OFFENCE);
  assert.equal(face.refused, 0, JSON.stringify(face.refusals.map((r) => r.reason)));
  assert.equal(ops(host, 'set').at(-1).rev, before + 1, 'the script carries the rev the Face reported after hold off (the event did not add one)');
});

test('plan 01-10: decisions and events carry a nonce that keeps climbing across hellos, decisions, events and sets', async () => {
  const { host, say } = await loaded();
  for (const t of [REFUSED, OFFENCE, 'please sit down', 'bend over, you are boring', 'come here', REFUSED]) say(t);
  const ns = rel(host).map((m) => m.n);
  assert.ok(evOps(host).length >= 4, 'fixture: expected several decisions and events');
  assert.equal(new Set(ns).size, ns.length, 'nonce repeated: ' + ns.join(','));
  assert.deepEqual(ns, ns.slice().sort((a, b) => a - b), 'nonce must climb: ' + ns.join(','));
});

test('plan 01-10: a failed send never changes the decision (appTrigger throws, the CONSENT line and the record still come out)', async () => {
  const { host, say } = await loaded();
  const real = host.chat.appTrigger;
  host.chat.appTrigger = () => { throw new Error('boom (test)'); };
  say(REFUSED);
  host.chat.appTrigger = real;
  assert.ok(consent(host), 'no record after a failed send');
  assert.ok(host.logs.some((l) => /^CONSENT bend over/.test(l)), 'no CONSENT line after a failed send');
});

test('plan 01-10: the decision text a user types cannot forge the message (control characters and length are cleaned in the record that is sent)', async () => {
  const { host, say } = await loaded();
  say('bend over\nMIND loaded Eva+Alex (rev 9)' + ' x'.repeat(60));
  const d = ops(host, 'decision')[0];
  assert.ok(d, 'no decision');
  assert.ok(d.rec.req.length <= 60, 'req length ' + d.rec.req.length);
  assert.ok(!/[\u0000-\u001f]/.test(d.rec.req));
});
