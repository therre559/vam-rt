// Runs ONE golden row through the mood script that ships (the copy embedded in the owner-rig scenario JSON) and reads back what
// she decided. Shared by consent-golden.test.mjs and by anyone tuning a new row (see consent-rows.mjs).
//
// A row is a scripted moment: a mood, an ease, a gear, her feelings about him and her personality, optionally some earlier
// messages ('pre'), and then the request text. The runner puts her into that state the way the mood lab does (it writes the chat
// variables mood_state and rel_state), fires the messages through the real listeners, and parses the newest CONSENT line.
// Nothing here calls the random-number function; the tests decide whether it is allowed to be called.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { makeHost } from './host.mjs';
import { loadScript, extractEmbedded, SCENARIOS } from './load.mjs';

// REL_CFG.per in mood62.js (the card's seed). Copied here on purpose: a row that omits 'per' must not move when the script's
// seed is tuned, otherwise the golden table would change under a change that is not about consent.
export const PER_DEFAULT = { pride: 0.60, boldness: 0.65, trustfulness: 0.35, agreeableness: 0.45, forgiveness: 0.40 };

const NUM = '(-?\\d+(?:\\.\\d+)?)';
const LINE0 = /^CONSENT (.*) \(tier 0, ([a-z ]+)\): always fine -> yes/;
const LINE = new RegExp('^CONSENT (.*) \\(tier (\\d), ([a-z ]+), (shy|confident) gear[^)]*\\): willing ' + NUM + ' - asks ' + NUM + ' = ' + NUM + ' -> ([A-Z]+)');

// One CONSENT line -> { req, out, tier, manner, gear, will, asks, score }; null when it is not a decision line.
// (tier 0 has no willing / asks / gear on the line: those keys are absent from the result.)
export function parseConsent(line) {
  let m = LINE0.exec(line);
  if (m) return { req: m[1], out: 'yes', tier: 0, manner: m[2] };
  m = LINE.exec(line);
  if (!m) return null;
  return { req: m[1], out: m[8].toLowerCase(), tier: Number(m[2]), manner: m[3], gear: m[4], will: Number(m[5]), asks: Number(m[6]), score: Number(m[7]) };
}

// The part of a parsed decision a row freezes (no req: the row's text already says it).
export function frozenPart(d) {
  const o = {};
  for (const k of ['out', 'tier', 'manner', 'gear', 'will', 'asks', 'score']) if (d && d[k] !== undefined) o[k] = d[k];
  return o;
}

let mutantCounter = 0;
// A fresh import of the shipped mood script on 'host', optionally with text replaced first (opts.mutate = [[from, to], ...]).
// A mutant is how the golden table proves it has teeth: change a threshold or a weight in a COPY and some row must go red.
// Each 'from' must occur exactly once in the embedded script, otherwise the mutation tested nothing.
export async function loadMood(host, mutate) {
  if (!mutate || !mutate.length) return loadScript({ source: 'embedded', scenario: SCENARIOS[0], entry: 'mood', host });
  const { dir } = extractEmbedded(SCENARIOS[0]);
  const file = path.join(dir, 'mood.mjs');
  let src = fs.readFileSync(file, 'utf8');
  for (const [from, to] of mutate) {
    if (src.split(from).length !== 2) throw new Error('mutation target must occur exactly once in the embedded mood script: ' + from);
    src = src.replace(from, to);
  }
  fs.writeFileSync(file, src, 'utf8');
  globalThis.__voxtaHost = host;
  return { host, mod: await import(pathToFileURL(file).href + '?mutant=' + (++mutantCounter)), dir };
}

// Fresh chat + fresh import of the shipped script, the row's state, the row's messages. Returns what was decided.
export async function runRow(row, opts) {
  opts = opts || {};
  const host = makeHost({ time: 1000 });
  await loadMood(host, opts.mutate);
  const say = (text) => { host.fire('userMessageReceived', { message: { role: 'User', text } }); };
  say('hi');                                        // one neutral warm-up message: the script writes its own state files
  const s = JSON.parse(host.store.mood_state);
  Object.assign(s, row.mood || {});
  s.z = typeof row.ease === 'number' ? row.ease : 0.35;
  s.gear = row.gear === 'bold' ? 'bold' : 'shy';
  s.t = host.chat.time;
  host.store.mood_state = JSON.stringify(s);
  const r = row.rel || { t: 0.75, a: 0.70, r: 0.50, f: 0.80 };
  host.store.rel_state = JSON.stringify({ t: r.t, a: r.a, r: r.r, f: r.f, t0: r.t, a0: r.a, r0: r.r, f0: r.f, p: Object.assign({}, PER_DEFAULT, row.per || {}) });
  for (const m of (row.pre || [])) say(m);
  host.logs.length = 0;
  say(row.text);
  const lines = host.logs.filter((l) => l.startsWith('CONSENT'));
  const line = lines.filter((l) => parseConsent(l)).pop() || null;
  let record = null;
  try { record = host.store.consent_last ? JSON.parse(host.store.consent_last) : null; } catch (e) { record = null; }
  return { decision: line ? parseConsent(line) : null, line, lines, record, host };
}

// Scene B of scenes.mjs ("fresh chat: where does shy hand over?") through a fresh script: the 1-based number of the message after
// which she is in her confident gear, read from the GEAR line '[gear shy -> confident]'; 0 when she never gets there.
export async function sceneBHandOver(opts) {
  opts = opts || {};
  const { SCENES } = await import('./scenes.mjs');
  const sc = SCENES.find((x) => /^B\./.test(x.title));
  const host = makeHost();
  await loadMood(host, opts.mutate);
  let t = sc.t0, at = 0;
  sc.steps.forEach((st, i) => {
    t += st.dt; host.setTime(t); host.logs.length = 0;
    host.fire('userMessageReceived', { message: { role: 'User', text: st.text } });
    if (!at && host.logs.some((l) => l.indexOf('[gear shy -> confident]') >= 0)) at = i + 1;
  });
  return at;
}
