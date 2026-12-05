// A JS twin of VaMRT_Face's PROTOCOL side (MIND PROTOCOL v1): what the mood script talks to, without VaM.
// Plans 01-13 (store rules, vam/test/StoreTest.cs) and 01-06 (channel and Lab) mirror the same rules in C#; this file is the
// executable statement of them for the script's tests. It is a protocol model only: no UI, no JSON file, no clock.
//
// Script -> Face: chat.appTrigger('String', atom, plugin, 'Relationship', JSON) with op 'hello' | 'set' | 'decision' | 'event' (the
// last two are plan 01-10: the "Why did she do that?" box and the saved event log, see onRecord below).
// Face -> script: one full snapshot ("block") as Voxta flags: rl_set first, nine value codes in hundredths (rl_tNN rl_aNN rl_rNN
// rl_fNN ps_pNN ps_bNN ps_tNN ps_aNN ps_fNN), rl_vNN (file rev % 100), rl_hold (only when hold is on), rl_zNN (only after the ease
// slider moved), rl_new (no save yet: the values are the hello's seeds), rl_bad (save unreadable: no codes), rl_ok LAST.
// Before a new code the Face sends '!<previous code>' for that axis in the same line.
// Face rules (01-13 / 01-06): answer every hello with a block; accept a set only when the store is Loaded or Absent, set.rev ==
// file.rev % 100 and (hold off, or the nine values unchanged within 0.0005); write only when a value changed by more than 0.0005
// and then rev + 1; otherwise ignore it and push a block. Never write while Unreadable or before a hello; a load never writes.
// Plan 01-10 (24 Nov, D-19): a SAVED event (a no or conditional decision, a pushed decision, an offence) is added to the file's events at
// once, also when no save exists yet (the file is then made from the hello's seed values, rev 0, and the state becomes Loaded). It NEVER
// moves the rev (the owner, 24 Nov): the script counts only its own accepted sets, so a moved rev would get its next set refused and her change
// of that turn replaced by the file's values. A plain yes or reluctant yes is never saved. Event writes are counted apart (eventWrites):
// face.writes keeps counting value and hold writes only.
//
// The letter table below is written out AGAIN here on purpose (it is not imported from the script): a wrong letter in the script
// then fails a test instead of agreeing with itself.
export const AXES = [
  { prefix: 'rl_t', group: 'rel', name: 'trust' },
  { prefix: 'rl_a', group: 'rel', name: 'affection' },
  { prefix: 'rl_r', group: 'rel', name: 'respect' },
  { prefix: 'rl_f', group: 'rel', name: 'familiarity' },
  { prefix: 'ps_p', group: 'per', name: 'pride' },
  { prefix: 'ps_b', group: 'per', name: 'boldness' },
  { prefix: 'ps_t', group: 'per', name: 'trustfulness' },
  { prefix: 'ps_a', group: 'per', name: 'agreeableness' },
  { prefix: 'ps_f', group: 'per', name: 'forgiveness' },
];
export const EPS = 0.0005;

const two = (n) => (n < 10 ? '0' + n : String(n));
export function codeOf(prefix, value) { return prefix + two(Math.max(0, Math.min(100, Math.round(value * 100)))); }

// A plain file object: { rel: {trust..}, per: {pride..}, hold, rev, seed }
export function makeFile(rel, per, extra) {
  return Object.assign({ rel: Object.assign({}, rel), per: Object.assign({}, per), hold: false, rev: 0, seed: null, events: [] }, extra || {});
}

// The tokens of one block for the given values, independent of any Face state (tests use it to hand-build partial or doubled blocks).
// opts: { rev, hold, isNew, bad, z }
export function blockTokens(file, opts) {
  opts = opts || {};
  const t = ['rl_set'];
  if (opts.bad) { t.push('rl_bad', 'rl_ok'); return t; }
  for (const ax of AXES) t.push(codeOf(ax.prefix, file[ax.group][ax.name]));
  t.push('rl_v' + two(((opts.rev !== undefined ? opts.rev : file.rev) || 0) % 100));
  if (opts.hold !== undefined ? opts.hold : file.hold) t.push('rl_hold');
  if (typeof opts.z === 'number') t.push(codeOf('rl_z', opts.z));
  if (opts.isNew) t.push('rl_new');
  t.push('rl_ok');
  return t;
}

// opts: { files: Map 'char|user' -> file, mode: 'answer' | 'never' | 'late' | 'bad', lateFrom: message count, batch: 0 | 9 }
export function makeFakeFace(host, opts) {
  opts = opts || {};
  const files = opts.files || new Map();
  const face = {
    files, mode: opts.mode || 'answer', lateFrom: opts.lateFrom || 4, batch: opts.batch === 9 ? 9 : 0,
    msgs: [],          // every Relationship message the script sent, parsed, with the chat time it was sent at (msg.at)
    hellos: [], sets: [],
    decisions: [], events: [],       // plan 01-10: every op 'decision' / op 'event' message, parsed
    recordRefusals: [],              // [{ reason, msg }]: a decision or event the twin did not save ('state' | 'yes' | 'kind'); kept apart from refusals (those are sets)
    eventWrites: 0,                  // how many saved events were written (each is one file write)
    recordSnaps: [],                 // [{ op, rev, vals, events, state }] the file right after each saved event
    refusals: [],      // [{ reason, msg }]
    accepts: [],       // [{ reason, msg }]: 'ok' (written) or 'same' (accepted, nothing written)
    writeCount: 0,
    key: null, msgCount: 0, paused: false, unanswered: null, easePending: null,
  };
  const pending = [];               // flag lines waiting to be delivered into host.flags
  const sentCode = {};              // category -> the code last sent, to emit '!previous' when it changes
  const state = new Map();          // key -> { state: 'Absent' | 'Loaded' | 'Unreadable', seed }

  const keyOf = (c, u) => c + '|' + u;
  const cur = (key) => {
    const f = files.get(key);
    if (f) return f;
    const st = state.get(key);
    return st && st.seed ? makeFile(st.seed.rel, st.seed.per) : null;
  };

  function tokensFor(key) {
    const st = state.get(key);
    const want = {};
    if (st.state === 'Unreadable') want.bad = 'rl_bad';
    else {
      const f = cur(key);
      for (const ax of AXES) want[ax.prefix] = codeOf(ax.prefix, f[ax.group][ax.name]);
      want.v = 'rl_v' + two((f.rev || 0) % 100);
      if (f.hold) want.hold = 'rl_hold';
      if (st.state === 'Absent') want.new = 'rl_new';
      if (face.easePending !== null) { want.z = codeOf('rl_z', face.easePending); face.easePending = null; }   // one-shot
    }
    const cats = AXES.map((a) => a.prefix).concat(['v', 'hold', 'z', 'new', 'bad']);
    const clears = [];
    for (const c of cats) {
      const prev = sentCode[c], next = want[c];
      if (prev && prev !== next) clears.push('!' + prev);
      sentCode[c] = next;
    }
    const body = ['rl_set'];
    for (const ax of AXES) if (want[ax.prefix]) body.push(want[ax.prefix]);
    for (const c of ['v', 'hold', 'z', 'new', 'bad']) if (want[c]) body.push(want[c]);
    body.push('rl_ok');
    return clears.concat(body);
  }
  function pushBlock(key) {
    const toks = tokensFor(key);
    if (face.batch === 9) for (let i = 0; i < toks.length; i += 9) pending.push(toks.slice(i, i + 9));
    else pending.push(toks);
  }
  function applyLine(line) { for (const t of line) { if (t[0] === '!') host.flags.delete(t.slice(1)); else host.flags.add(t); } }
  function deliver() {
    if (face.paused) return;
    if (face.batch === 9) { const l = pending.shift(); if (l) applyLine(l); }
    else while (pending.length) applyLine(pending.shift());
  }

  function answer(msg) {
    const key = keyOf(msg.c, msg.u);
    if (face.mode === 'bad') state.set(key, { state: 'Unreadable' });
    else if (files.has(key)) state.set(key, { state: 'Loaded', seed: msg.seed });
    else state.set(key, { state: 'Absent', seed: msg.seed });
    pushBlock(key);
  }
  function refuse(reason, msg, push) { face.refusals.push({ reason, msg }); if (push) pushBlock(keyOf(msg.c, msg.u)); return false; }

  function onSet(msg) {
    const key = keyOf(msg.c, msg.u), st = state.get(key);
    if (!st || st.state === 'Unreadable') return refuse('state', msg, false);
    const f = cur(key), rev = files.has(key) ? (files.get(key).rev || 0) : 0;
    if (msg.rev !== rev % 100) return refuse('rev', msg, true);
    const bad = AXES.some((ax) => !msg[ax.group] || typeof msg[ax.group][ax.name] !== 'number' || !isFinite(msg[ax.group][ax.name]) || msg[ax.group][ax.name] < 0 || msg[ax.group][ax.name] > 1);
    if (bad) return refuse('values', msg, false);
    const same = AXES.every((ax) => Math.abs(msg[ax.group][ax.name] - f[ax.group][ax.name]) <= EPS);
    if (same) { face.accepts.push({ reason: 'same', msg }); return true; }
    if (f.hold) return refuse('hold', msg, true);
    const next = makeFile(msg.rel, msg.per, { hold: false, rev: rev + 1, seed: (st.seed || f.seed || null), events: (f.events || []).slice() });
    files.set(key, next);
    st.state = 'Loaded';
    face.writeCount++;
    face.accepts.push({ reason: 'ok', msg });
    return true;
  }

  // op 'decision' { rec, save } and op 'event' { kind, text, save } (plan 01-10). Only a saved no / conditional / pushed decision and an
  // offence are written; the C# side does the same through MindStore.Record. The twin keeps no text of its own: the entry's text is the
  // request (decision) or the script's text (event), which is all the tests need to see.
  const EVENT_CAP = 200;
  function onRecord(msg) {
    const key = keyOf(msg.c, msg.u), st = state.get(key);
    let entry = null;
    if (msg.op === 'decision') {
      const rec = msg.rec;
      if (!msg.save || !rec) return true;                                   // shown in the box, not saved
      if (rec.out === 'yes' || rec.out === 'reluctant') { face.recordRefusals.push({ reason: 'yes', msg }); return false; }
      entry = { by: 'her', kind: rec.pushed ? 'pushed' : rec.out, text: String(rec.req) };
    } else {
      if (!msg.save) return true;
      if (msg.kind !== 'offence') { face.recordRefusals.push({ reason: 'kind', msg }); return false; }
      entry = { by: 'her', kind: msg.kind, text: String(msg.text) };
    }
    if (!st || st.state === 'Unreadable') { face.recordRefusals.push({ reason: 'state', msg }); return false; }
    let f = files.get(key);
    if (!f) {                                                                // D-19: an event may create the file, from the seed values
      f = makeFile(st.seed.rel, st.seed.per, { seed: st.seed, rev: 0 });
      files.set(key, f); st.state = 'Loaded';
    }
    f.events.push(entry);
    while (f.events.length > EVENT_CAP) { const i = f.events.findIndex((e) => e.by !== 'you'); if (i < 0) break; f.events.splice(i, 1); }
    face.eventWrites++;                                                      // the rev is NOT moved
    // what the file looked like right after this event (before anything else of the same turn): the tests read the order of a turn from it
    face.recordSnaps.push({ op: msg.op, rev: f.rev, vals: AXES.map((ax) => f[ax.group][ax.name]), events: f.events.length, state: st.state });
    return true;
  }

  function receive(msg) {
    if (!msg || msg.v !== 1) return;
    msg.at = host.chat.time;
    face.msgs.push(msg);
    face.key = keyOf(msg.c, msg.u);
    if (msg.op === 'hello') {
      face.hellos.push(msg);
      if (face.mode === 'never') return;
      if (face.mode === 'late' && face.msgCount < face.lateFrom) { face.unanswered = msg; return; }
      answer(msg);
    } else if (msg.op === 'set') {
      face.sets.push(msg);
      onSet(msg);
    } else if (msg.op === 'decision') {
      face.decisions.push(msg);
      onRecord(msg);
    } else if (msg.op === 'event') {
      face.events.push(msg);
      onRecord(msg);
    }
  }

  // the script's appTrigger is still recorded by the host (host.sent); the twin only listens
  const realTrigger = host.chat.appTrigger;
  host.chat.appTrigger = (...a) => {
    realTrigger(...a);
    if (a[3] === 'Relationship') { let m = null; try { m = JSON.parse(a[4]); } catch (e) { m = null; } receive(m); }
  };
  // pending flag lines are delivered just before each fired event (Voxta shows script- and plugin-set flags at the NEXT handler)
  const realFire = host.fire;
  host.fire = (name, ev) => {
    if (name === 'userMessageReceived') face.msgCount++;
    if (face.mode === 'late' && face.unanswered && face.msgCount >= face.lateFrom && !face.paused) { const m = face.unanswered; face.unanswered = null; answer(m); }
    deliver();
    return realFire(name, ev);
  };

  // ---- what the owner does in the Lab (each writes like the Face would and pushes a block) ----
  function labFile(key) {
    const st = state.get(key);
    if (!st || st.state === 'Unreadable') throw new Error('fake face: no store to edit for ' + key);
    let f = files.get(key);
    if (!f) { f = makeFile(st.seed.rel, st.seed.per, { seed: st.seed }); files.set(key, f); st.state = 'Loaded'; }
    return f;
  }
  face.labSet = (axis, value, key) => {
    key = key || face.key;
    const ax = AXES.find((a) => a.name === axis);
    if (!ax) throw new Error('unknown axis ' + axis);
    const f = labFile(key);
    if (Math.abs(f[ax.group][ax.name] - value) <= EPS) return;
    f[ax.group][ax.name] = value; f.rev = (f.rev || 0) + 1; face.writeCount++;
    pushBlock(key);
  };
  face.labHold = (on, key) => {
    key = key || face.key;
    const f = labFile(key);
    if (f.hold === !!on) return;
    f.hold = !!on; f.rev = (f.rev || 0) + 1; face.writeCount++;   // SetHold saves, so the rev moves
    pushBlock(key);
  };
  face.labEase = (value, key) => { key = key || face.key; face.easePending = value; pushBlock(key); };
  face.push = (key) => { pushBlock(key || face.key); };           // the same block again (for the "delivered twice" case)
  face.pause = () => { face.paused = true; };                      // blocks queue up but are not delivered (an in-flight race)
  face.resume = () => { face.paused = false; };
  face.file = (key) => files.get(key || face.key);
  face.stateOf = (key) => (state.get(key || face.key) || {}).state;
  Object.defineProperty(face, 'writes', { get: () => face.writeCount });
  Object.defineProperty(face, 'refused', { get: () => face.refusals.length });
  Object.defineProperty(face, 'queued', { get: () => pending.length });
  return face;
}
