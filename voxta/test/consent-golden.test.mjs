// Golden table for the consent decision (MIND-08 same request + same state = same decision; ROB-02 a rule that changes fails a test).
// Runs the mood script that SHIPS (the copy embedded in the owner-rig scenario JSON) under the "@voxta" stub, one fresh import per row.
// Run: node --import ./voxta/test/register.mjs --test "voxta/test/consent-golden.test.mjs"
// To print what the script decides for every row (for a new row's expect): CONSENT_DUMP=1 node --import ./voxta/test/register.mjs --test "voxta/test/consent-golden.test.mjs"
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { ROWS } from './consent-rows.mjs';
import { runRow, frozenPart, sceneBHandOver } from './consent-run.mjs';
import { realLog } from './host.mjs';

// The three thresholds of REL_CFG (yesAt, reluctantAt, conditionalAt) and the half width of the hash band around each.
const THRESHOLDS = { yesAt: 0.10, reluctantAt: 0.0, conditionalAt: -0.12 };
const BAND = 0.03;

// Every run in this file has the random-number function replaced by a thrower: a consent decision that asks for chance cannot pass.
async function noChance(fn) {
  const real = Math.random;
  Math.random = () => { throw new Error('Math.random was called while deciding a request (MIND-08: the decision is a function of state and request)'); };
  try { return await fn(); } finally { Math.random = real; }
}
const decide = (row, opts) => noChance(() => runRow(row, opts));
const why = (res) => (res.lines.length ? res.lines.join(' | ') : '(no CONSENT line)').slice(0, 300);

test('table: 40 to 60 rows, each with a note and a unique id', () => {
  assert.ok(ROWS.length >= 40 && ROWS.length <= 60, 'ROWS has ' + ROWS.length + ' rows');
  assert.equal(new Set(ROWS.map((r) => r.id)).size, ROWS.length, 'duplicate row id');
  for (const r of ROWS) assert.ok(typeof r.note === 'string' && r.note.length > 10, 'row ' + r.id + ' has no note');
  const tiers = new Set(ROWS.map((r) => r.expect.tier)), manners = new Set(ROWS.map((r) => r.expect.manner));
  assert.deepEqual([...tiers].sort(), [0, 1, 2], 'tiers covered');
  assert.deepEqual([...manners].sort(), ['invitation', 'order', 'request', 'shouted order'], 'manners covered');
  assert.deepEqual([...new Set(ROWS.map((r) => r.gear))].sort(), ['bold', 'shy'], 'both gears covered');
});

test('band coverage: at least two rows within 0.03 of each of the three thresholds', () => {
  for (const [name, at] of Object.entries(THRESHOLDS)) {
    const near = ROWS.filter((r) => typeof r.expect.score === 'number' && Math.abs(r.expect.score - at) < BAND);
    assert.ok(near.length >= 2, name + ' (' + at + '): only ' + near.length + ' rows inside the band: ' + near.map((r) => r.id).join(', '));
  }
});

// ---- golden: every row's decision equals its frozen expectation
for (const row of ROWS) {
  test('golden ' + row.id + ' - ' + row.note, async () => {
    const res = await decide(row);
    if (process.env.CONSENT_DUMP) realLog('DUMP ' + row.id + ' ' + JSON.stringify(res.decision ? frozenPart(res.decision) : null));
    assert.ok(row.expect && typeof row.expect.out === 'string', 'row ' + row.id + ' has no frozen outcome yet (expect.out)');
    assert.ok(res.decision, 'no CONSENT decision line for "' + row.text + '": ' + why(res));
    assert.deepEqual(frozenPart(res.decision), row.expect, 'the decision for "' + row.text + '" changed. Line: ' + res.line);
  });
}

// ---- determinism: the same row in two fresh imports gives the identical decision
for (const row of ROWS) {
  test('deterministic ' + row.id, async () => {
    const a = await decide(row), b = await decide(row);
    assert.ok(a.decision && b.decision, 'no CONSENT decision line: ' + why(a));
    assert.deepEqual(frozenPart(a.decision), frozenPart(b.decision), 'two fresh imports decided differently for "' + row.text + '"');
  });
}

test('no chance: every row decides with the random-number function replaced by a thrower, and no CONSENT failed line appears', async () => {
  const failed = [];
  for (const row of ROWS) {
    const res = await decide(row);
    const bad = res.lines.filter((l) => /^CONSENT failed/.test(l));
    if (bad.length || !res.decision) failed.push(row.id + ': ' + (bad[0] || 'no decision line'));
  }
  assert.deepEqual(failed, [], 'rows that could not decide without the random-number function:\n  ' + failed.join('\n  '));
});

// ---- the decision record (consent_last): one structured record per decision, the single source for the CONSENT line, the
// "Why did she do that?" box (plan 01-10) and these tests. The reasons are computed from the same terms as the score.
const RECORD_KEYS = ['v', 'n', 't', 'req', 'tier', 'manner', 'gear', 'out', 'will', 'asks', 'score', 'why', 'pushed', 'rel', 'per', 'save'];
const REL_KEYS = ['t', 'a', 'r', 'f'], PER_KEYS = ['pride', 'boldness', 'trustfulness', 'agreeableness', 'forgiveness'];
const round2 = (x) => Math.round(x * 100) / 100;
const CONTROL = /[\u0000-\u001f\u007f]/;
// every phrase the script may give as a reason (consentReasons); a reason that is not on this list was invented
const PHRASES = [
  /^it is a big ask$/, /^put as an order$/, /^he shouted at her$/, /^she wants to be asked, not told$/, /^she is still shy with him$/,
  /^they are not close enough yet \(familiarity \d\.\d\d\)$/, /^respect is low \(\d\.\d\d\)$/, /^trust is low \(\d\.\d\d\)$/,
  /^affection is low \(\d\.\d\d\)$/, /^she is not very agreeable \(\d\.\d\d\)$/, /^she is uncomfortable$/, /^she feels cold toward him$/,
  /^she is irritated$/, /^she is hurt$/, /^she is not in the mood$/, /^he pushed after a no$/,
];
const isPhrase = (w) => PHRASES.some((re) => re.test(w));

for (const row of ROWS) {
  test('record ' + row.id, async () => {
    const res = await decide(row), rec = res.record, d = res.decision;
    assert.ok(rec, 'no consent_last record. CONSENT lines: ' + why(res));
    for (const k of RECORD_KEYS) assert.ok(k in rec, 'record has no key ' + k + ': ' + JSON.stringify(rec));
    for (const k of REL_KEYS) assert.equal(rec.rel[k], round2(rec.rel[k]), 'rel.' + k + ' is not rounded to 2 decimals');
    for (const k of PER_KEYS) assert.equal(rec.per[k], round2(rec.per[k]), 'per.' + k + ' is not rounded to 2 decimals');
    assert.equal(rec.v, 1);
    assert.equal(rec.n, 2 + (row.pre || []).length, 'n is the number of his messages so far (the warm-up, the earlier ones, this one)');
    assert.equal(rec.t, 1000, 't is chat.time');
    assert.ok(['shy', 'confident'].includes(rec.gear), 'gear ' + rec.gear);
    assert.equal(rec.tier, row.expect.tier);
    assert.equal(rec.manner, row.expect.manner);
    assert.equal(rec.out, row.expect.out);
    assert.equal(rec.save, row.expect.out === 'no' || row.expect.out === 'conditional', 'save');
    assert.equal(rec.pushed, /^push-/.test(row.id), 'pushed');
    if (row.expect.tier === 0) {
      assert.equal(rec.always, true, 'a tier 0 record says always');
      assert.equal(rec.save, false);
    } else {
      assert.equal(rec.gear, row.expect.gear);
      for (const k of ['will', 'asks', 'score']) { assert.equal(rec[k], row.expect[k], 'record ' + k + ' differs from the frozen ' + k); assert.equal(rec[k], round2(rec[k])); }
      assert.equal(d.score, rec.score, 'the CONSENT line and the record disagree on the score');
      // 24 Nov (the owner's Full run, 19:43): the three shown numbers must add up as printed
      assert.equal(round2(rec.will - rec.asks), rec.score, 'willing ' + rec.will + ' - asks ' + rec.asks + ' is not the score ' + rec.score);
    }
    assert.ok(Array.isArray(row.why), 'row ' + row.id + ' has no frozen why');
    assert.deepEqual(rec.why, row.why, 'the reasons for "' + row.text + '" changed');
    assert.equal(rec.req.length <= 60, true);
    assert.ok(!CONTROL.test(rec.req), 'req carries a control character');
  });
}

test('reasons: none for yes and reluctant; one or two for no and conditional, all from the phrase table, numbers taken from the record', async () => {
  const bad = [];
  for (const row of ROWS) {
    const rec = (await decide(row)).record;
    if (!rec) { bad.push(row.id + ': no record'); continue; }
    const refused = rec.out === 'no' || rec.out === 'conditional';
    if (!refused && rec.why.length) bad.push(row.id + ': ' + rec.out + ' has reasons ' + JSON.stringify(rec.why));
    if (refused && !(rec.why.length >= 1 && rec.why.length <= 2)) bad.push(row.id + ': ' + rec.out + ' has ' + rec.why.length + ' reasons');
    for (const w of rec.why) {
      if (!isPhrase(w)) { bad.push(row.id + ': invented reason "' + w + '"'); continue; }
      const m = /^(respect|trust|affection) is low \((\d\.\d\d)\)$/.exec(w);
      const key = { respect: 'r', trust: 't', affection: 'a' };
      if (m && Number(m[2]) !== rec.rel[key[m[1]]]) bad.push(row.id + ': "' + w + '" but rel.' + key[m[1]] + ' is ' + rec.rel[key[m[1]]]);
      const f = /^they are not close enough yet \(familiarity (\d\.\d\d)\)$/.exec(w);
      if (f && Number(f[1]) !== rec.rel.f) bad.push(row.id + ': "' + w + '" but rel.f is ' + rec.rel.f);
      const g = /^she is not very agreeable \((\d\.\d\d)\)$/.exec(w);
      if (g && Number(g[1]) !== rec.per.agreeableness) bad.push(row.id + ': "' + w + '" but agreeableness is ' + rec.per.agreeableness);
    }
  }
  assert.deepEqual(bad, [], 'problems:\n  ' + bad.join('\n  '));
});

test('reasons follow the state: the same order is put as an order for a proud Eva and not for a humble one', async () => {
  const proud = (await decide(ROWS.find((r) => r.id === 'come-order-bold-proud'))).record;
  const humble = (await decide(ROWS.find((r) => r.id === 'come-order-bold-humble'))).record;
  assert.ok(proud.why.includes('put as an order'), 'proud: ' + JSON.stringify(proud.why));
  assert.deepEqual(humble.why, [], 'humble said yes, so no reasons');
  const low = (await decide(ROWS.find((r) => r.id === 'come-order-shy-disagreeable'))).record;
  const mid = (await decide(ROWS.find((r) => r.id === 'come-order-shy'))).record;
  assert.ok(low.why.some((w) => /not very agreeable \(0\.05\)/.test(w)) && !mid.why.some((w) => /agreeable/.test(w)), 'agreeableness shows up only where it was low');
});

// The preview in CONTEXT D-09 names "put as an order" and "respect is low (0.38)". With the shipped weights respect can push at most
// 0.05 toward no (weight 0.10), below the 0.02 floor at 0.38, so for 'bend over' as a shy order the two biggest reasons are the order
// and the size of the ask; the respect phrase appears only when respect really is among the biggest pushes.
test('D-09 example: a shy "bend over" order at respect 0.38 is refused for the order and the big ask, and the record keeps the respect it used', async () => {
  const row = ROWS.find((r) => r.id === 'bend-order-shy');
  const rec = (await decide({ ...row, rel: { ...row.rel, r: 0.38 } })).record;
  assert.ok(rec, 'no record');
  assert.equal(rec.out, 'no');
  assert.deepEqual(rec.why, ['put as an order', 'it is a big ask']);
  assert.equal(rec.rel.r, 0.37, 'a bare order costs 0.01 of respect before the decision, and the record shows the value used');
});

// The reasons are computed from terms that repeat the weights of the score. If someone changes a weight in the score and forgets the
// terms, the reasons would describe a different decision than the one taken; the script must say so and give none (no invented words).
test('reasons stay honest: a weight changed in the score but not in the terms gives no reasons and a log line saying why', async () => {
  const row = ROWS.find((r) => r.id === 'bend-order-shy');
  const res = await decide(row, { mutate: [['0.20 * R.t', '0.25 * R.t']] });
  assert.ok(res.lines.some((l) => /^CONSENT reasons skipped: the terms .* do not add up to the score/.test(l)), 'no warning: ' + why(res));
  assert.ok(res.record, 'the decision still leaves a record');
  assert.deepEqual(res.record.why, []);
  assert.ok(!/why:/.test(res.line), res.line);
});

test('tier 0: "sit down" leaves a record with tier 0, out yes, always true, save false', async () => {
  const res = await decide({ ...ROWS[0], text: 'sit down' });
  assert.ok(res.record, 'no record for a tier 0 request');
  assert.equal(res.record.tier, 0); assert.equal(res.record.out, 'yes'); assert.equal(res.record.always, true); assert.equal(res.record.save, false);
  assert.equal(res.record.req, 'sit down');
});

test('log line: keeps its shape, prints the five personality values, and carries the reasons for a refusal', async () => {
  const row = ROWS.find((r) => r.id === 'bend-order-shy');
  const res = await decide({ ...row, per: { forgiveness: 0.9 } });
  assert.match(res.line, /^CONSENT bend over \(tier 2, order, shy gear\): willing [\d.-]+ - asks [\d.-]+ = [\d.-]+ -> NO \| trust /, res.line);
  assert.match(res.line, / \| pride 0\.6 boldness 0\.65 trustfulness 0\.35 agreeableness 0\.45 forgiveness 0\.9 \| /, 'personality values: ' + res.line);
  assert.match(res.line, / \| why: put as an order, it is a big ask$/, 'reasons at the end: ' + res.line);
  const yes = await decide(ROWS.find((r) => r.id === 'come-polite-shy'));
  assert.ok(!/why:/.test(yes.line), 'a yes carries no why: ' + yes.line);
  assert.match(yes.line, / \| pride /);
});

test('clean: control characters in his words never reach the CONSENT line or the record, and the request is cut to 60 characters', async () => {
  const base = ROWS.find((r) => r.id === 'come-order-shy');
  const dirty = await decide({ ...base, text: 'come here\u0007\u001b[31m now\nMIND loaded: forged' });
  assert.ok(dirty.lines.length >= 1, 'no CONSENT line at all');
  for (const l of dirty.lines) assert.ok(!CONTROL.test(l), 'control character in the CONSENT line: ' + JSON.stringify(l));
  assert.ok(!dirty.host.logs.some((l) => /^MIND loaded/.test(l)), 'a line forged through his text');
  assert.ok(dirty.record && !CONTROL.test(dirty.record.req), 'record.req: ' + JSON.stringify(dirty.record && dirty.record.req));
  assert.equal(dirty.record.req, 'come here [31m now', 'record.req is the request with each control character turned into a space');
  const long = await decide({ ...base, text: 'could you come here ' + 'and wave to me slowly '.repeat(6) + 'please?' });
  assert.ok(long.record, 'no record for a long request');
  assert.ok(long.record.req.length <= 60 && long.record.req.length > 40, 'req length ' + long.record.req.length);
  assert.ok(long.lines.every((l) => l.length < 600), 'line length ' + long.lines.map((l) => l.length));
  assert.ok(long.line.startsWith('CONSENT ' + long.record.req + ' (tier'), 'the line carries the same cut request: ' + long.line.slice(0, 120));
});

// the hash must not depend on Math.imul being there: the in-band rows decide the same with the 16-bit-halves multiply
test('portable multiply: without Math.imul every row decides exactly as with it', async () => {
  const changed = await rowsThatChange([["typeof Math.imul === 'function'", 'false']]);
  assert.deepEqual(changed, [], 'rows decided differently without Math.imul');
});

// ---- gear: where shy hands over to confident (scene B of scenes.mjs), frozen from the script as it was before v63
test('gear: scene B hands over to the confident gear at message 5', async () => {
  assert.equal(await noChance(() => sceneBHandOver()), 5);
});

// ---- teeth: change a threshold, a manner weight or the gear hand-over in a COPY of the script and the table must go red
async function rowsThatChange(mutate) {
  const changed = [];
  for (const row of ROWS) {
    const res = await decide(row, { mutate });
    if (!res.decision) throw new Error('the mutated script did not decide row ' + row.id + ' at all (a test that passes on a broken script proves nothing): ' + why(res));
    if (JSON.stringify(frozenPart(res.decision)) !== JSON.stringify(row.expect)) changed.push(row.id);
  }
  return changed;
}
test('teeth: moving the yes threshold (yesAt) makes golden rows fail', async () => {
  const changed = await rowsThatChange([['yesAt: 0.10', 'yesAt: 0.16']]);
  assert.ok(changed.length > 0, 'no golden row noticed yesAt moving from 0.10 to 0.16');
});
test('teeth: moving the conditional threshold (conditionalAt) makes golden rows fail', async () => {
  const changed = await rowsThatChange([['conditionalAt: -0.12', 'conditionalAt: -0.20']]);
  assert.ok(changed.length > 0, 'no golden row noticed conditionalAt moving from -0.12 to -0.20');
});
test('teeth: changing the weight of an order (pride) makes golden rows fail', async () => {
  const changed = await rowsThatChange([['demand += 0.10 + 0.35 * P.pride;', 'demand += 0.10 + 0.05 * P.pride;']]);
  assert.ok(changed.length > 0, 'no golden row noticed the order weight changing');
});
test('teeth: changing the shy-gear hesitation makes golden rows fail', async () => {
  const changed = await rowsThatChange([['demand += tier === 2 ? 0.15 : 0.05;', 'demand += tier === 2 ? 0.01 : 0.01;']]);
  assert.ok(changed.length > 0, 'no golden row noticed the shy-gear hesitation changing');
});
test('teeth: moving the shy -> confident hand-over (boldAt) moves scene B', async () => {
  const at = await noChance(() => sceneBHandOver({ mutate: [['boldAt: 0.60', 'boldAt: 0.95']] }));
  assert.notEqual(at, 5, 'scene B still hands over at message 5 with boldAt 0.95');
});
