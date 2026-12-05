// Plan 01-06: the Face (C#) and the mood script (JS) must speak the same MIND PROTOCOL v1. Nothing here runs either of them: the test
// reads the two sources as text and pins the things that must agree, so a one-sided edit fails here instead of in the owner's chat.
//   - the nine value-code prefixes and their order (C# RL_CODES, JS MIND_CODES, and the twin's AXES in fake-face.mjs)
//   - the control flags, the code families rl_v and rl_z, the ops hello and set, and the storable name Relationship
//   - RL_BATCH: the C# constant equals the single decision line in docs/spikes_phase1.md (so a later edit of the spike record cannot
//     leave Face on a batch size the spike did not choose)
// Run: node --import ./voxta/test/register.mjs --test "voxta/test/contract.test.mjs"
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { REPO, SCENARIOS } from './load.mjs';
import { AXES } from './fake-face.mjs';

// core.autocrlf=true on this machine: normalise before comparing text
const read = (rel) => fs.readFileSync(path.join(REPO, rel), 'utf8').replace(/\r\n/g, '\n');
const FACE = read('vam/Gingersnap559.VaMRT.1/Custom/Scripts/VaMRT/VaMRT_Face.cs');
const SCRIPT = read('voxta/mood62.js');
// the spike record is a working document and is not in a release tree (it names private paths); the one test that reads it is skipped there
const HAS_SPIKES = fs.existsSync(path.join(REPO, 'docs/spikes_phase1.md'));
const SPIKES = HAS_SPIKES ? read('docs/spikes_phase1.md') : '';

function csharpCodes(src) {
  const m = /static readonly string\[\] RL_CODES = \{([^}]*)\};/.exec(src);
  assert.ok(m, 'RL_CODES array not found in VaMRT_Face.cs');
  return [...m[1].matchAll(/"([a-z_]+)"/g)].map((x) => x[1]);
}
function scriptCodes(src) {
  const m = /const MIND_CODES = \[(.*)\];/.exec(src);
  assert.ok(m, 'MIND_CODES not found in the script');
  return [...m[1].matchAll(/\['([a-z_]+)'/g)].map((x) => x[1]);
}

test('contract: the nine value-code prefixes are the same, in the same order, in Face, script and twin', () => {
  const face = csharpCodes(FACE);
  const js = scriptCodes(SCRIPT);
  assert.equal(face.length, 9, 'Face has nine codes');
  assert.deepEqual(face, js);
  assert.deepEqual(face, AXES.map((a) => a.prefix));
});

test('contract: the copy of the script embedded in each scenario JSON has the same prefixes', () => {
  for (const name of SCENARIOS) {
    const d = JSON.parse(fs.readFileSync(path.join(REPO, 'voxta', name), 'utf8'));
    const mood = d.SharedScripts.find((s) => /MIND_CODES/.test(s.Content));
    assert.ok(mood, name + ': no shared script carries MIND_CODES');
    assert.deepEqual(scriptCodes(mood.Content.replace(/\r\n/g, '\n')), csharpCodes(FACE), name);
  }
});

test('contract: Face and script both carry the control flags, the rl_v and rl_z families, the ops and the storable name', () => {
  for (const word of ['rl_set', 'rl_ok', 'rl_hold', 'rl_new', 'rl_bad', 'rl_v', 'rl_z']) {
    assert.ok(FACE.includes('"' + word), 'Face lacks ' + word);
    assert.ok(SCRIPT.includes("'" + word), 'script lacks ' + word);
  }
  // plan 01-10: the ops decision and event too (the script sends them, Face saves and shows them)
  for (const op of ['hello', 'set', 'decision', 'event']) {
    assert.ok(FACE.includes('"' + op + '"'), 'Face lacks op ' + op);
    assert.ok(SCRIPT.includes("'" + op + "'"), 'script lacks op ' + op);
  }
  for (const name of SCENARIOS) {
    const d = JSON.parse(fs.readFileSync(path.join(REPO, 'voxta', name), 'utf8'));
    const mood = d.SharedScripts.find((x) => /MIND_CODES/.test(x.Content));
    for (const op of ['decision', 'event']) assert.ok(mood.Content.includes("'" + op + "'"), name + ': the embedded script lacks op ' + op);
  }
  assert.ok(FACE.includes('JSONStorableString("Relationship"'), 'Face lacks the Relationship storable');
  assert.ok(SCRIPT.includes("'Relationship'"), 'script does not address Relationship');
});

test('contract: the control flags the script lists are exactly the ones Face can send', () => {
  const m = /const MIND_CONTROL = \[(.*)\];/.exec(SCRIPT);
  assert.ok(m, 'MIND_CONTROL not found');
  const control = [...m[1].matchAll(/'([a-z_]+)'/g)].map((x) => x[1]);
  assert.deepEqual(control, ['rl_set', 'rl_ok', 'rl_hold', 'rl_new', 'rl_bad']);
  for (const f of control) assert.ok(FACE.includes('"' + f + '"'), 'Face never sends ' + f);
});

test('contract: RL_BATCH in Face equals the one decision line of docs/spikes_phase1.md', { skip: HAS_SPIKES ? false : 'docs/spikes_phase1.md is not in this tree' }, () => {
  const lines = SPIKES.split('\n').filter((l) => l.startsWith('RL_BATCH = '));
  assert.equal(lines.length, 1, 'exactly one line starts with "RL_BATCH = "');
  assert.ok(lines[0] === 'RL_BATCH = 0' || lines[0] === 'RL_BATCH = 9', 'the decision line is "RL_BATCH = 0" or "RL_BATCH = 9", got: ' + lines[0]);
  const spike = Number(lines[0].slice('RL_BATCH = '.length));
  const m = /const int RL_BATCH = (\d+);/.exec(FACE);
  assert.ok(m, 'RL_BATCH constant not found in VaMRT_Face.cs');
  assert.equal(Number(m[1]), spike);
});

test('contract: the Face limits that the protocol relies on are still in the source', () => {
  // a set, a Lab edit and hold go only through the plan 01-13 store; the storable is never saved with a scene (T-01-19)
  assert.ok(/_store\.ApplySet\(/.test(FACE), 'a set must go through MindStore.ApplySet');
  assert.ok(/_store\.LabSet\(/.test(FACE), 'a Lab edit must go through MindStore.LabSet');
  assert.ok(/_store\.SetHold\(/.test(FACE), 'hold must go through MindStore.SetHold');
  // plan 01-10: a decision or an offence is saved through Record, which keeps the rev; AddEvent moves it and would get the script's next set refused
  assert.ok(/_store\.Record\(/.test(FACE), 'a decision or an offence must go through MindStore.Record (it keeps the rev)');
  const at = FACE.indexOf('void RelDecision(');
  assert.ok(at > 0, 'RelDecision not found');
  assert.ok(!FACE.slice(at, at + 3000).includes('_store.AddEvent('), 'a decision must not be saved with AddEvent (it moves the rev)');
  assert.ok(/_rel\.isStorable = false; _rel\.isRestorable = false/.test(FACE), 'the Relationship storable must not be saved with a scene');
  assert.ok(/_relHold\.isStorable = false; _relHold\.isRestorable = false/.test(FACE), 'the hold toggle must not be saved with a scene');
  assert.ok(/_relAnswer\.isStorable = false; _relAnswer\.isRestorable = false/.test(FACE), 'the answer toggle must not be saved with a scene');
  assert.ok(/f\.isStorable = false; f\.isRestorable = false;[^\n]*never registered/.test(FACE), 'the Lab sliders must not be saved with a scene');
});

// plan 01-10: the field names Face reads from a decision and an event are the ones the script writes (a renamed field on either side
// would make the box show nothing, with no error anywhere)
test('contract: every field Face reads from op decision and op event is written by the script', () => {
  const decStart = FACE.indexOf('void RelDecision('), evStart = FACE.indexOf('void RelEvent('), whyStart = FACE.indexOf('void UpdateWhy()');
  assert.ok(decStart > 0 && evStart > decStart && whyStart > evStart, 'RelDecision / RelEvent / UpdateWhy not found in order');
  const keysOf = (body) => new Set([...body.matchAll(/(?:HasKey\(|Rel(?:Bool|Float)\((?:rec|m), )"([a-z]+)"/g)].map((x) => x[1]));
  const decBody = FACE.slice(decStart, evStart), evBody = FACE.slice(evStart, whyStart);
  const decKeys = keysOf(decBody), evKeys = keysOf(evBody);
  assert.ok(decKeys.size >= 10, 'RelDecision reads only ' + [...decKeys].join(','));
  // plan 02-11 (AGN-08, todo 2): the Face reads rec.stance for a refusal that was never weighed; the loop below then requires the script's
  // record builder (consentStanceRecord, inside the consentRecord..consentNote slice) to write "stance:", so a rename on either side fails here
  assert.ok(decKeys.has('stance'), 'RelDecision no longer reads rec.stance (plan 02-11); it reads ' + [...decKeys].join(','));
  const recAt = SCRIPT.indexOf('function consentRecord('), recEnd = SCRIPT.indexOf('function consentNote(');
  assert.ok(recAt > 0 && recEnd > recAt, 'consentRecord not found in the script');
  const recSrc = SCRIPT.slice(recAt, recEnd);
  for (const k of decKeys) {
    if (k === 'rec' || k === 'save') continue;                                    // the message's own fields, checked below
    assert.ok(new RegExp('\\b' + k + ':|rec\\.' + k + '\\b').test(recSrc), 'Face reads rec.' + k + ' but the script\'s decision record has no such field');
  }
  assert.ok(/mindSendRecord\(chat, 'decision', \{ rec: rec, save: rec\.save \}\)/.test(recSrc), 'the script does not send { rec, save } as op decision');
  assert.ok(decBody.includes('m.HasKey("rec")') && decBody.includes('RelBool(m, "save")'), 'Face does not read rec and save from the message');
  const sendAt = SCRIPT.indexOf("mindSendRecord(chat, 'event'");
  assert.ok(sendAt > 0, 'the script does not send op event');
  const sendSrc = SCRIPT.slice(sendAt, sendAt + 200);
  for (const k of evKeys) assert.ok(new RegExp('\\b' + k + ':').test(sendSrc), 'Face reads event.' + k + ' but the script\'s event has no such field');
  assert.ok(evKeys.has('kind') && evKeys.has('text') && evBody.includes('RelBool(m, "save")'), 'Face reads only ' + [...evKeys].join(','));
});
