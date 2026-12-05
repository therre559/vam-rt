// Plan 01-14: the panel of VaMRT_Face (0.12.0: five tabs) and the Lab's waiting text. VaM's UI code cannot run outside VaM, so this
// test reads the plugin source as text and pins what must not change and what must be true of the tabs. It is "text-tested", not "run
// in VaM": the owner's check of the throwaway copy is the proof of how the panel looks.
//   - the 32 Register calls, in file order, and the name each storable is made with (a saved scene restores values by NAME and the mood
//     script addresses Mood, Face Cue, Relationship, Speaking and User Speaking by name: a renamed or reordered storable breaks both)
//   - FaceTabs (int constants, never an enum: an enum crashed VaM's own compiler on 23 Nov) and the five tab names
//   - every control is made inside TabAdd(FaceTabs.X, ...) unless its line is marked "// always visible"
//   - the mechanism: controls are hidden and shown, never destroyed; the InitUI override calls the base method
//   - the waiting sentence of the Relationship Lab (D-18)
//   - 0.12.1: the morph pickers - a description line above each, a short label, a taller list
// Run: node --import ./voxta/test/register.mjs --test "voxta/test/face_ui.test.mjs"
// FACE_UI_SRC=<path> reads another copy of the plugin (used to show that this test has teeth: scratch copies with a swapped
// Register line or an unwrapped control must fail).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const FACE_REL = 'vam/Gingersnap559.VaMRT.1/Custom/Scripts/VaMRT/VaMRT_Face.cs';
const FACE_PATH = process.env.FACE_UI_SRC || path.join(REPO, FACE_REL);
// core.autocrlf=true on this machine: normalise before comparing text
const SRC = fs.readFileSync(FACE_PATH, 'utf8').replace(/\r\n/g, '\n');
const RAW = SRC.split('\n');

// The same blanking as vam/test/csharp6_lint.sh: character literals, strings and // comments out, so a remark in a comment or a word
// in a string never counts as code.
function blank(line) {
  return line
    .replace(/'(\\.|[^'\\])'/g, "'x'")
    .replace(/@"[^"]*"/g, '""')
    .replace(/"([^"\\]|\\.)*"/g, '""')
    .replace(/\/\/.*$/, '')
    .replace(/^\s*(\/\*|\*).*$/, '');
}
const CODE = RAW.map(blank);
const CODE_TEXT = CODE.join('\n');
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// ---- what 0.11.2 had (commit fcb3f5f), frozen ----
const REGISTERS_0112 = [
  'RegisterBool(_on)', 'RegisterBool(_driveEyes)', 'RegisterBool(_driveHead)', 'RegisterBool(_life)',
  'RegisterFloat(_expressionAmount)', 'RegisterFloat(_arousalAmount)', 'RegisterFloat(_microAmount)', 'RegisterFloat(_microEvery)',
  'RegisterFloat(_twitchAmount)', 'RegisterFloat(_twitchEvery)', 'RegisterFloat(_headWeight)', 'RegisterFloat(_headSpeed)',
  'RegisterFloat(_lookAtPlayer)', 'RegisterFloat(_glanceRate)', 'RegisterString(_mood)', 'RegisterString(_cue)', 'RegisterString(_rel)',
  'RegisterBool(_speaking)', 'RegisterBool(_userSpeaking)', 'RegisterFloat(_labDecay)', 'RegisterBool(_labLock)',
  'RegisterBool(_glossOn)', 'RegisterFloat(_glossMult)', 'RegisterBool(_kissOn)', 'RegisterFloat(_kissMult)', 'RegisterFloat(_kissDist)',
  'RegisterBool(_bjOn)', 'RegisterFloat(_bjMult)', 'RegisterBool(_sexOn)', 'RegisterFloat(_sexMult)',
  'RegisterStringChooser(_partner)', 'RegisterStringChooser(c)',
];
// the registered storables: field -> the name it is made with
const REGISTERED_NAMES = [
  ['_on', 'On'],
  ['_driveEyes', 'Drive eyes (look at the player, glances)'],
  ['_driveHead', 'Drive head (needs BVH Player: Skip Neck and Head ON)'],
  ['_life', 'Small movements (brows, smile, saccades)'],
  ['_expressionAmount', 'Expression amount'],
  ['_arousalAmount', 'Arousal on the face'],
  ['_microAmount', 'Head tilts & glances: amount'],
  ['_microEvery', 'Head tilts & glances: every (s)'],
  ['_twitchAmount', 'Face twitches: amount'],
  ['_twitchEvery', 'Face twitches: every (s)'],
  ['_headWeight', 'Head turn amount'],
  ['_headSpeed', 'Head turn speed'],
  ['_lookAtPlayer', 'Looks at the player (share of the time)'],
  ['_glanceRate', 'Glances away every (s)'],
  ['_mood', 'Mood'],
  ['_cue', 'Face Cue'],
  ['_rel', 'Relationship'],
  ['_speaking', 'Speaking'],
  ['_userSpeaking', 'User Speaking'],
  ['_labDecay', 'Mood decay speed (script, 1 = normal)'],
  ['_labLock', 'Mood lock (script: no decay at all)'],
  ['_glossOn', 'Arousal effects gloss (skin shine rises with heat)'],
  ['_glossMult', 'Arousal gloss mult'],
  ['_kissOn', 'Auto kissing (lean in to her lips)'],
  ['_kissMult', 'Kissing effect mult'],
  ['_kissDist', 'Kissing distance (m, camera to her lips)'],
  ['_bjOn', "Auto blowjob (partner's penis at her mouth)"],
  ['_bjMult', 'Blowjob effect mult'],
  ['_sexOn', 'Auto sex (penetration shows on her face)'],
  ['_sexMult', 'Sex effect mult'],
  ['_partner', 'Partner (penis) atom'],
];
// storables that have a control but are not registered
const OTHER_NAMES = [
  'Status', 'Now', 'Mood Lab', 'Stance', 'Mood Lab: hold (ignore Voxta mood pushes)', 'Relationship Lab',
  'Relationship Lab: hold (freeze the nine saved values)', 'Ease (this chat only)', 'Why did she do that?',
  'Relationship Lab: answer the script (off = act as if this plugin were missing, for testing)', 'Contact', 'Morph mapping',
];
const MOOD_SLIDERS = ['Warmth (-1..1)', 'Irritation', 'Energy', 'Comfort', 'Hurt', 'Arousal'];
const REL_LABELS = ['Trust', 'Affection', 'Respect', 'Familiarity', 'Pride', 'Boldness', 'Trustfulness', 'Agreeableness', 'Forgiveness'];
const TABS = ['Face', 'Mood', 'Rel', 'Contact', 'Setup'];
const TAB_NAMES = ['Face', 'Mood Lab', 'Relationship Lab', 'Contact', 'Setup and tests'];

test('face ui: the 32 Register calls are the 0.11.2 ones, in the same order', () => {
  const found = [...CODE_TEXT.matchAll(/\b(Register(?:Bool|Float|String|StringChooser))\((\w+)\)/g)].map((m) => m[1] + '(' + m[2] + ')');
  assert.deepEqual(found, REGISTERS_0112);
});

test('face ui: every storable is still made with its 0.11.2 name', () => {
  for (const [field, name] of REGISTERED_NAMES) {
    const re = new RegExp(esc(field) + ' = new JSONStorable\\w+\\("' + esc(name) + '"');
    assert.ok(re.test(SRC), field + ' is no longer made with the name "' + name + '"');
  }
  assert.ok(/JSONStorableStringChooser c = new JSONStorableStringChooser\("Morph for "/.test(SRC), 'the pickers are no longer named "Morph for <key>"');
  for (const name of OTHER_NAMES) {
    assert.ok(new RegExp('new JSONStorable\\w+\\("' + esc(name) + '"').test(SRC), 'no storable made with the name "' + name + '"');
  }
  for (const name of MOOD_SLIDERS) assert.ok(SRC.includes('LabSlider("' + name + '"'), 'Mood Lab slider "' + name + '" is gone');
  const labels = /static readonly string\[\] REL_LABELS = \{([^}]*)\};/.exec(SRC);
  assert.ok(labels, 'REL_LABELS not found');
  assert.deepEqual([...labels[1].matchAll(/"([^"]*)"/g)].map((m) => m[1]), REL_LABELS);
});

test('face ui: FaceTabs is int constants (never an enum) with the five tab names in order', () => {
  const at = CODE_TEXT.indexOf('public static class FaceTabs');
  assert.ok(at >= 0, 'class FaceTabs not found');
  const body = CODE_TEXT.slice(at, CODE_TEXT.indexOf('\n    }\n', at));
  const consts = [...body.matchAll(/public const int (\w+) = (\d+);/g)].map((m) => m[1] + '=' + m[2]);
  assert.deepEqual(consts, ['Face=0', 'Mood=1', 'Rel=2', 'Contact=3', 'Setup=4', 'Count=5']);
  const rawAt = SRC.indexOf('public static class FaceTabs');
  const names = /public static readonly string\[\] Names = \{([^}]*)\};/.exec(SRC.slice(rawAt));
  assert.ok(names, 'FaceTabs.Names not found');
  assert.deepEqual([...names[1].matchAll(/"([^"]*)"/g)].map((m) => m[1]), TAB_NAMES);
  assert.ok(!/\benum\b/.test(CODE_TEXT), 'an enum is declared: it crashes VaM\'s own compiler (probe 02, 23 Nov)');
});

// every Create call that makes a control
const CREATE = /\bCreate(?:Toggle|Slider|Button|TextField|FilterablePopup|ScrollablePopup|Popup|Spacer|ColorPicker|UIElement)\s*\(/g;
function createCalls() {
  const out = [];
  for (let i = 0; i < CODE.length; i++) {
    for (const m of CODE[i].matchAll(CREATE)) {
      const before = CODE[i].slice(0, m.index);
      const w = /TabAdd\(\s*FaceTabs\.(Face|Mood|Rel|Contact|Setup)\s*,\s*$/.exec(before);
      out.push({ line: i + 1, tab: w ? w[1] : null, always: RAW[i].includes('// always visible'), text: RAW[i].trim() });
    }
  }
  return out;
}

test('face ui: every control is made inside TabAdd(FaceTabs.X, ...) or its line says "// always visible"', () => {
  const calls = createCalls();
  assert.ok(calls.length >= 55, 'found only ' + calls.length + ' Create calls');
  const loose = calls.filter((c) => !c.tab && !c.always);
  assert.deepEqual(loose.map((c) => 'line ' + c.line + ': ' + c.text), [], 'controls made outside a tab');
  const per = {};
  for (const t of TABS) per[t] = calls.filter((c) => c.tab === t).length;
  // "at least": Rel was 4 in 0.12; plan 01-09 (0.13) added three buttons and the ease slider; plan 01-10 (0.14) adds the Why box
  const MIN = { Face: 15, Mood: 9, Rel: 9, Contact: 12, Setup: 15 };
  for (const t of TABS) assert.ok(per[t] >= MIN[t], 'tab ' + t + ' has ' + per[t] + ' control sites, expected at least ' + MIN[t]);
});

test('face ui: nothing landed on the wrong tab (spot checks)', () => {
  const spot = (tab, needle) => {
    const lines = RAW.filter((l) => l.includes(needle));
    assert.ok(lines.length >= 1, 'no line with ' + needle);
    for (const l of lines) assert.ok(l.includes('TabAdd(FaceTabs.' + tab + ', ' + needle), needle + ' is not made inside TabAdd(FaceTabs.' + tab + ', ...)');
  };
  const inBody = (fn, tab) => {
    const at = SRC.indexOf(fn);
    assert.ok(at >= 0, fn + ' not found');
    const body = SRC.slice(at, SRC.indexOf('return f;', at));
    assert.ok(body.includes('TabAdd(FaceTabs.' + tab + ', CreateSlider(f))'), fn + ' does not make its slider inside TabAdd(FaceTabs.' + tab + ', ...)');
  };
  spot('Face', 'CreateToggle(_on)');
  spot('Face', 'CreateTextField(_debug');
  spot('Mood', 'CreateTextField(_labInfo');
  spot('Mood', 'CreateButton("Preset: "');
  inBody('JSONStorableFloat LabSlider(', 'Mood');
  spot('Rel', 'CreateTextField(_relInfo');
  spot('Rel', 'CreateToggle(_relHold');
  spot('Rel', 'CreateToggle(_relAnswer');
  spot('Rel', 'CreateButton("Restore session start"');
  spot('Rel', 'CreateButton(RelResetText(false)');
  spot('Rel', 'CreateButton("Undo the last reset"');
  spot('Rel', 'CreateSlider(_relEaseSl');
  spot('Rel', 'CreateTextField(_relWhy');
  inBody('JSONStorableFloat RelLabSlider(', 'Rel');
  spot('Contact', 'CreateTextField(_contactInfo');
  spot('Contact', 'CreateFilterablePopup(_partner');
  spot('Setup', 'CreateButton("Test cue: smiles warmly")');
  spot('Setup', 'CreateTextField(pickInfo');
  spot('Setup', 'CreateFilterablePopup(c, true)');
  // the Status box belongs to no tab: it is the version line and the relationship line, wanted on every page
  const status = RAW.filter((l) => l.includes('CreateTextField(_status'));
  assert.equal(status.length, 1);
  assert.ok(status[0].includes('// always visible') && !status[0].includes('TabAdd('), 'the Status box must be always visible');
});

test('face ui: the mechanism - hide and show, never destroy; InitUI calls the base method; six TabAdd overloads', () => {
  assert.ok(/public override void InitUI\(\)\s*\{[^}]*base\.InitUI\(\)/.test(CODE_TEXT), 'InitUI override that calls base.InitUI() not found');
  const types = [...CODE_TEXT.matchAll(/\b(?:UIDynamic\w*)\s+TabAdd\(int tab, (UIDynamic\w*) \w+\)/g)].map((m) => m[1]).sort();
  assert.deepEqual(types, ['UIDynamic', 'UIDynamicButton', 'UIDynamicPopup', 'UIDynamicSlider', 'UIDynamicTextField', 'UIDynamicToggle']);
  assert.ok(!/\bRemove(?:Button|Toggle|Slider|TextField|Popup|Spacer|ColorPicker|UIElement)\s*\(/.test(CODE_TEXT), 'a control is removed: controls are hidden, never destroyed');
  assert.ok(!/\bDestroy(?:Immediate)?\s*\(/.test(CODE_TEXT), 'something is destroyed: controls are hidden, never destroyed');
});

test('face ui: the header and the status string say 0.15.0', () => {
  assert.ok(/^\/\/ VaMRT_Face 0\.15\.0 - /m.test(SRC), 'the header does not start with "VaMRT_Face 0.15.0 - "');
  assert.ok(SRC.includes('"VaMRT_Face 0.15.0 | faces found "'), 'the status line does not say VaMRT_Face 0.15.0');
  assert.ok(!SRC.includes('"VaMRT_Face 0.14.1 | faces found "') && !/^\/\/ VaMRT_Face 0\.14\.1 - /m.test(SRC), 'a 0.14.1 header or status line is left');
  assert.ok(!SRC.includes('VaMRT_Face 0.11.2'), 'a 0.11.2 version string is left');
  assert.ok(!/VaMRT_Face 0\.1(?:2\.[01]|3\.0)\b/.test(SRC), 'a version string of the previous release (0.12.0, 0.12.1 or 0.13.0) is left');
});

// ---- Task 2 of plan 01-14 (D-18): the Lab's waiting text ----
const REL_WAIT = 'Waiting for your first message in this chat';
const bodyOf = (head) => {
  const at = SRC.indexOf(head);
  assert.ok(at >= 0, head + ' not found');
  const end = SRC.indexOf('\n        }\n', at);
  assert.ok(end > at, 'end of ' + head + ' not found');
  return SRC.slice(at, end);
};

test('face ui: the waiting sentence is typed in exactly one place, as the constant REL_WAIT', () => {
  const n = SRC.split(REL_WAIT).length - 1;
  assert.equal(n, 1, 'the sentence "' + REL_WAIT + '" is typed ' + n + ' times');
  assert.ok(SRC.includes('const string REL_WAIT = "' + REL_WAIT + '";'), 'REL_WAIT is not the constant that holds it');
  assert.ok(SRC.includes('Say something to her first: the Lab loads her values with your first message in this chat'), 'the slider note is gone');
});

test('face ui: RelChatOpen reads the Voxta plugin State as a chooser and compares with "off"; RelWaitKind has three branches', () => {
  const b = bodyOf('bool RelChatOpen()');
  assert.ok(b.includes('GetStringChooserJSONParam("State")'), 'RelChatOpen does not read State as a chooser');
  assert.ok(b.includes('!= "off"'), 'RelChatOpen does not compare the State with "off"');
  assert.ok(/static int RelWaitKind\(bool named, bool answering, bool chatOpen\)/.test(SRC), 'RelWaitKind(bool named, bool answering, bool chatOpen) not found');
});

test('face ui: the four old Lab sentences are still in the source, word for word', () => {
  for (const s of [
    'No chat yet: start a chat and the Lab shows her values',
    'no chat has started in this VaM session yet',
    'Start a chat first: the Lab needs to know whose relationship to show',
    'Start a chat first: hold is saved per chat partner',
  ]) assert.ok(SRC.includes(s), 'lost: ' + s);
});

test('face ui: RelTick looks at the Voxta State BEFORE the early return on an empty flag queue', () => {
  const b = bodyOf('void RelTick()');
  const look = b.indexOf('RelChatOpen(');
  const ret = b.indexOf('_relQueue.Count == 0');
  assert.ok(look >= 0, 'RelTick never calls RelChatOpen');
  assert.ok(ret >= 0, 'the early return on an empty queue is gone');
  assert.ok(look < ret, 'the look comes after the early return, so it would never run while the queue is empty');
});

// ---- quick 261124-p73 (0.12.1): the morph pickers (the owner, 24 Nov: the description took the row, the list was a sliver) ----
test('face ui: 0.12.1 pickers - description line above, short label, wide button, taller list, filter kept', () => {
  const b = bodyOf('void BuildPickers()');
  // (1) the storable name, the short label (the key) and the callback, in one line
  assert.ok(
    b.includes('new JSONStorableStringChooser("Morph for " + key, choices, cur, key, (string v) => { OnPick(key, v); });'),
    'the chooser is not made with the name "Morph for " + key, the key alone as its label and the OnPick callback',
  );
  // (2) the long text has left the chooser
  assert.ok(!b.includes('PICK_WHAT'), 'BuildPickers still uses PICK_WHAT (the long text must be on the description line, not in the chooser)');
  assert.ok(!b.includes('now: '), 'BuildPickers still builds a "now: " label');
  // (3) the description line is never registered: the only Register call is the chooser
  const regs = [...b.matchAll(/\b(Register(?:Bool|Float|String|StringChooser))\((\w+)\)/g)].map((m) => m[1] + '(' + m[2] + ')');
  assert.deepEqual(regs, ['RegisterStringChooser(c)']);
  // (4) the description line is made BEFORE its picker, so it sits above it (both in the right column)
  const noteCall = 'TabAdd(FaceTabs.Setup, CreateTextField(note, true)).height = PICK_NOTE_H;';
  const popupCall = 'TabAdd(FaceTabs.Setup, CreateFilterablePopup(c, true))';
  assert.ok(b.includes(noteCall), 'the description line is not made with ' + noteCall);
  assert.ok(b.includes(popupCall), 'the filterable popup is gone: its filter box and X must stay');
  assert.ok(b.indexOf(noteCall) < b.indexOf(popupCall), 'the description line is made AFTER its picker, so it would sit below it');
  // (5) the wide button and the taller list; the filterable popup (filter box and X) is kept
  assert.ok(b.includes('p.labelWidth = PICK_LABEL_W;'), 'the label width is not PICK_LABEL_W');
  assert.ok(b.includes('p.popupPanelHeight = Mathf.Max(p.popupPanelHeight, PICK_LIST_H)'), 'the list height is not set from PICK_LIST_H (only ever growing)');
  assert.ok(!/\bCreate(?:Scrollable)?Popup\s*\(/.test(b), 'a plain popup is made: the filter box and its X would be lost');
  // (6) the three numbers stay in a sensible range (the owner tunes each with a one-number change)
  const num = (name) => {
    const m = new RegExp('const float ' + name + ' = (\\d+(?:\\.\\d+)?)f;').exec(SRC);
    assert.ok(m, 'const float ' + name + ' = Nf; not found');
    return Number(m[1]);
  };
  assert.ok(num('PICK_LABEL_W') <= 200, 'PICK_LABEL_W is above 200: the button would be a sliver again');
  assert.ok(num('PICK_LIST_H') >= 500, 'PICK_LIST_H is below 500: the open list would be short');
  assert.ok(num('PICK_NOTE_H') >= 40 && num('PICK_NOTE_H') <= 150, 'PICK_NOTE_H is outside 40..150');
  // (7) the description text and what "now:" asks
  const note = bodyOf('string PickNote(int i)');
  assert.ok(note.includes('PICK_WHAT[i]') && note.includes('now: ') && note.includes('PickNow('), 'PickNote does not build "key: what" + "now: " + PickNow(...)');
  const now = bodyOf('string PickNow(string key)');
  assert.ok(now.includes('_m.TryGetValue(key, out') && now.includes('ResolvedName(key)'), 'PickNow does not ask _m first and then ResolvedName(key)');
  // (8) the descriptions are refreshed after a pick and after Reload face map
  assert.ok(bodyOf('void OnPick(string key, string v)').includes('UpdatePickNotes();'), 'OnPick does not refresh the descriptions');
  assert.ok(bodyOf('void ReloadFaces()').includes('UpdatePickNotes();'), 'ReloadFaces does not refresh the descriptions');
});

// ---- plan 01-09 (0.13.0, 24 Nov): the safety net on the Relationship Lab tab ----
test('face ui: 0.13 safety net - the four controls, their texts, and no new registered storable', () => {
  // the texts the owner sees (the plan's acceptance greps)
  for (const t of ['Press again to reset', 'Restore session start', 'Undo the last reset', 'Ease (this chat only)']) {
    assert.ok(SRC.includes(t), 'the text "' + t + '" is gone');
  }
  // the ease slider is never saved with a scene and never registered (ease lives one chat, D-00a)
  assert.ok(/_relEaseSl = new JSONStorableFloat\("Ease \(this chat only\)"/.test(SRC), 'the ease slider is not made with the name "Ease (this chat only)"');
  assert.ok(/_relEaseSl\.isStorable = false; _relEaseSl\.isRestorable = false;/.test(SRC), 'the ease slider must not be saved with a scene');
  assert.ok(!/Register\w*\(_relEaseSl\)/.test(CODE_TEXT), 'the ease slider is registered');
  // button names carry the character name, not a fixed "Eva"
  const t = bodyOf('string RelResetText(bool armed)');
  assert.ok(t.includes('"Press again to reset "') && t.includes('"Reset "') && t.includes('" to her card"'), 'RelResetText does not build both texts around the name');
  assert.ok(!/Eva/.test(t), 'RelResetText has a fixed name');
});

test('face ui: 0.13 two-press reset - the window is 4 s, RelTick puts the text back, the second press resets', () => {
  assert.ok(/const float REL_RESET_WINDOW = 4f;/.test(SRC), 'the window is not 4 seconds');
  const press = bodyOf('void OnRelReset()');
  assert.ok(press.includes('_relResetArmedAt'), 'OnRelReset does not use the armed time');
  assert.ok(press.includes('REL_RESET_WINDOW'), 'OnRelReset does not use the window');
  const store = press.indexOf('_store.Reset(');
  const arm = press.indexOf('_relResetArmedAt = ');
  assert.ok(store > 0 && arm > 0 && arm < store, 'the first press must arm (and not reset) before any call of Reset');
  assert.equal(press.split('_store.Reset(').length - 1, 1, 'Reset is called from more than one place in OnRelReset');
  const tick = bodyOf('void RelTick()');
  assert.ok(tick.includes('REL_RESET_WINDOW') && tick.includes('RelSetResetText()'), 'RelTick does not put the reset text back after the window');
  assert.ok(bodyOf('void RelSetResetText()').includes('_relResetBtn != null'), 'the reset button text is set without an explicit != null check');
});

test('face ui: 0.13 the Lab actions go through the store and push a block; ease writes no file', () => {
  const restore = bodyOf('void OnRelRestore()');
  assert.ok(restore.includes('_store.RestoreSession('), 'Restore does not call RestoreSession');
  assert.ok(restore.includes('use Reset to go back to her card values'), 'Restore does not tell her to use Reset when there is no copy');
  const undo = bodyOf('void OnRelUndo()');
  assert.ok(undo.includes('_store.UndoReset('), 'Undo does not call UndoReset');
  const after = bodyOf('void RelAfterChange(string why)');
  assert.ok(after.includes('RelPushBlock(why, false)'), 'a Lab action does not push a block');
  const ease = bodyOf('void RelEaseFlush()');
  assert.ok(ease.includes('RelPushBlock("ease", true)'), 'a released ease slider does not push a block with the ease');
  for (const bad of ['LabSet(', 'ApplySet(', 'SetHold(', 'AddEvent(', 'Reset(', 'WriteAllText']) {
    assert.ok(!ease.includes(bad), 'the ease release writes to the save through ' + bad);
  }
  // the slider callback only notes the movement; the echo guard keeps a pushed value from counting as a move
  const cb = bodyOf('void OnRelEase()');
  assert.ok(cb.includes('if (_relSetting) return;') && cb.includes('_relEaseDirtyAt'), 'OnRelEase lacks the echo guard or the release timer');
  assert.ok(bodyOf('void RelTick()').includes('RelEaseFlush()'), 'RelTick never flushes the ease slider');
  // the ease slider follows the script's value without a callback
  assert.ok(bodyOf('void RelSlidersFromStore()').includes('_relEaseSl.valNoCallback = _relEase'), "the ease slider is not shown from the script's ease");
});

test('face ui: 0.13 the hello takes the session copy once per run, after the load', () => {
  const hello = bodyOf('void RelHello(');
  const load = hello.indexOf('_store.Load(');
  const take = hello.indexOf('_store.TakeSession(run)');
  assert.ok(load > 0 && take > load, 'RelHello does not call TakeSession(run) after the load');
  // no other place takes a copy
  assert.equal(CODE_TEXT.split('.TakeSession(').length - 1, 1, 'TakeSession is called from more than one place');
});

test('face ui: 0.13 the Lab info says how many events are saved and when Undo is available', () => {
  const info = bodyOf('void UpdateRelInfo()');
  assert.ok(info.includes('"\\nSaved events: "'), 'the Lab text lacks "Saved events: N"');
  assert.ok(info.includes('Undo the last reset is available'), 'the Lab text lacks "Undo the last reset is available"');
  // the waiting text of plan 01-14 stays the first thing the text says
  assert.ok(info.indexOf('REL_WAIT') < info.indexOf('Saved events'), 'the waiting text is no longer first');
});

// ---- plan 01-10 (0.14.0, 24 Nov): the "Why did she do that?" box on the Relationship Lab tab, and the saved event log ----
test('face ui: 0.14 the Why box - made inside TabAdd(FaceTabs.Rel), tall, not registered, not saved with a scene', () => {
  assert.ok(/_relWhy = new JSONStorableString\("Why did she do that\?", /.test(SRC), 'the box is not made with the name "Why did she do that?"');
  assert.ok(/_relWhy\.isStorable = false; _relWhy\.isRestorable = false;/.test(SRC), 'the box must not be saved with a scene');
  assert.ok(!/Register\w*\(_relWhy\)/.test(CODE_TEXT), 'the box is registered');
  const m = /TabAdd\(FaceTabs\.Rel, CreateTextField\(_relWhy, true\)\)\.height = (\d+)f;/.exec(SRC);
  assert.ok(m, 'the box is not made as TabAdd(FaceTabs.Rel, CreateTextField(_relWhy, true)).height = Nf;');
  assert.ok(Number(m[1]) >= 300 && Number(m[1]) <= 600, 'the box height ' + m[1] + ' is outside 300..600 (about 420: five entries of five lines)');
});

test('face ui: 0.14 the Why box shows the last 5 (D-10) from the saved events and the session, refreshed with the Lab text', () => {
  const w = bodyOf('void UpdateWhy()');
  assert.ok(/const int WHY_SHOWN = 5;/.test(SRC), 'the box does not show 5 entries (D-10: the last 5)');
  assert.ok(w.includes('MindText.Box(') && /,\s*WHY_SHOWN\)/.test(w), 'UpdateWhy does not call MindText.Box(..., WHY_SHOWN)');
  assert.ok(w.includes('MindText.FromEvents(') && w.includes('MindText.Merge('), 'UpdateWhy does not merge the saved events with the session entries');
  assert.ok(w.includes('Why did she do that'), 'the box has no heading');
  assert.ok(bodyOf('void UpdateRelInfo()').includes('UpdateWhy();'), 'the Lab text refresh does not refresh the box');
  // only session entries that the file does not hold are added to the saved ones (each saved event shows once)
  assert.ok(/\.Saved/.test(w), 'UpdateWhy does not skip the session entries that the file already holds');
});

test('face ui: 0.14 decision and event go through MindStore.Record only, never AddEvent, and an unknown op is the only "not handled" path', () => {
  const d = bodyOf('void RelDecision(');
  const e = bodyOf('void RelEvent(');
  assert.ok(d.includes('MindText.Decision(') && d.includes('_store.Record('), 'RelDecision does not format with MindText.Decision and save with Record');
  assert.ok(e.includes('_store.Record('), 'RelEvent does not save with Record');
  for (const [name, body] of [['RelDecision', d], ['RelEvent', e]]) {
    for (const bad of ['AddEvent(', 'ApplySet(', 'LabSet(', 'SetHold(', 'Reset(']) assert.ok(!body.includes(bad), name + ' writes the save through ' + bad);
  }
  assert.equal(CODE_TEXT.split('_store.Record(').length - 1, 2, 'Record is called from other places than the two handlers');
  // a decision is saved only when the script said so, and the kind is the outcome or "pushed"
  assert.ok(/save/.test(d) && d.includes('"pushed"'), 'RelDecision does not look at the save flag or name the pushed kind');
  assert.ok(e.includes('"offence"'), 'RelEvent does not accept the kind offence');
  const o = bodyOf('void OnRelationship(');
  assert.ok(o.includes('RelDecision(') && o.includes('RelEvent('), 'OnRelationship does not hand decision and event to their handlers');
  assert.ok(o.includes('op + " not handled yet"'), 'the not-handled path for unknown ops is gone');
});

test('face ui: 0.14 a new chat run or another pair starts the session list afresh; the box opens with the saved events', () => {
  const h = bodyOf('void RelHello(');
  assert.ok(/_whySession\.Clear\(\)/.test(h), 'RelHello does not clear the session entries for a new run or pair');
  assert.ok(bodyOf('void RelInit()').includes('RelSlidersFromStore()'), 'RelInit no longer refreshes the Lab (the box opens from there with the saved events)');
});
