// Every script inside both scenario files is checked the way CLAUDE.md demands: as a .mjs copy (node --check on a .js that has an
// `import` line passes even when the file is broken - that shipped a dead script once), then imported under the @voxta stub.
// Also: the embedded mood script is exactly voxta/mood62.js plus the three rig lines, and each check demonstrably fails when it should.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { spawnSync } from 'node:child_process';
import { SCENARIOS, IS_RELEASE, SCRIPT_SRC, REPO, extractEmbedded, loadScript } from './load.mjs';

const SYNC = path.join(REPO, 'voxta', 'sync_scenarios.py');
const nodeCheck = (file) => spawnSync(process.execPath, ['--check', file], { encoding: 'utf8' });
const py = (args) => spawnSync('python', [SYNC, ...args], { encoding: 'utf8' });

for (const scenario of SCENARIOS) {
  test('node --check passes on every script of "' + scenario + '" (as .mjs copies)', () => {
    const { dir, names } = extractEmbedded(scenario);
    assert.deepEqual(names.slice().sort(), ['InitScript', 'index', 'mood', 'speech', 'vam']);
    for (const n of names) {
      const r = nodeCheck(path.join(dir, n + '.mjs'));
      assert.equal(r.status, 0, n + '.mjs failed node --check: ' + r.stderr.slice(0, 400));
    }
  });

  test('index, speech, vam and mood each import under the stub without throwing: "' + scenario + '"', async () => {
    for (const entry of ['index', 'speech', 'vam', 'mood']) {
      const { host } = await loadScript({ source: 'embedded', scenario, entry });
      assert.ok(host, entry + ' did not load');
    }
  });

  test('the embedded mood script is voxta/mood62.js plus exactly the three rig lines: "' + scenario + '"', () => {
    const r = py(['--check']);
    const { dir } = extractEmbedded(scenario);
    const have = fs.readFileSync(path.join(dir, 'mood.mjs'), 'utf8').split('\n');
    const want = fs.readFileSync(path.join(REPO, SCRIPT_SRC), 'utf8').replace(/\r\n/g, '\n').split('\n');
    const diffs = [];
    for (let i = 0; i < Math.max(have.length, want.length); i++) if (have[i] !== want[i]) diffs.push(i + 1);
    // the line numbers make a failure readable (sync_scenarios.py says the same thing in its own words)
    assert.equal(r.status, 0, 'sync_scenarios.py --check: ' + r.stdout + r.stderr + ' | JS sees differing lines ' + diffs.join(','));
    // 30 Nov: the release scenario embeds mood62.js unchanged (the demo scene's plugin ids are the script's own); a rig differs in three lines
    if (IS_RELEASE) assert.deepEqual(diffs, [], 'the release scenario must embed mood62.js exactly');
    else assert.deepEqual(diffs, [46, 48, 68], 'only the Face comment, facePlugin and bvhPlugin lines may differ from mood62.js');
    for (const n of diffs) assert.match(have[n - 1], /plugin#6_VaMRT\.VaMRT_Face|plugin#2_ElkVR\.BVHPlayer/, 'line ' + n);
  });
}

test('node --check FAILS on a copy of mood.mjs with its last closing brace removed (the check has teeth)', () => {
  const { dir } = extractEmbedded(SCENARIOS[0]);
  const good = fs.readFileSync(path.join(dir, 'mood.mjs'), 'utf8');
  const at = good.lastIndexOf('}');
  assert.ok(at > 0);
  const broken = path.join(dir, 'broken.mjs');
  fs.writeFileSync(broken, good.slice(0, at) + good.slice(at + 1), 'utf8');
  assert.notEqual(nodeCheck(broken).status, 0, 'a script with a missing brace passed node --check');
  assert.equal(nodeCheck(path.join(dir, 'mood.mjs')).status, 0, 'the unbroken copy must still pass');
});

test('sync_scenarios.py --check exits 1 when one character of the embedded mood script changes', () => {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'vamrt-sync-'));
  try {
    for (const s of SCENARIOS) fs.copyFileSync(path.join(REPO, 'voxta', s), path.join(tmp, s));
    assert.equal(py(['--check', '--dir', tmp]).status, 0, 'an untouched temp copy must be "same"');
    const f = path.join(tmp, SCENARIOS[SCENARIOS.length - 1]);
    const d = JSON.parse(fs.readFileSync(f, 'utf8'));
    const m = d.SharedScripts.find((s) => s.Name === 'mood');
    m.Content = m.Content.replace('const REL_CFG', 'const REL_CFh');       // one character
    fs.writeFileSync(f, JSON.stringify(d, null, 2));
    const r = py(['--check', '--dir', tmp]);
    assert.equal(r.status, 1, 'expected exit 1, got ' + r.status + ': ' + r.stdout + r.stderr);
    assert.match(r.stdout, /DIFFERS at line \d+/);
    if (SCENARIOS.length > 1) assert.ok(r.stdout.includes(SCENARIOS[0] + ': same'), 'the untouched scenario must still read same');
  } finally { fs.rmSync(tmp, { recursive: true, force: true }); }
});

test('scenes.mjs exports scenes A-F from the old harness as data (title, reset, steps of {dt, text})', async () => {
  const mod = await import('./scenes.mjs').catch(() => null);
  assert.ok(mod && Array.isArray(mod.SCENES), 'voxta/test/scenes.mjs must export SCENES');
  const { SCENES } = mod;
  assert.deepEqual(SCENES.map((s) => s.title[0]), ['A', 'B', 'C', 'D', 'E', 'F']);
  assert.deepEqual(SCENES.map((s) => s.steps.length), [3, 7, 5, 4, 2, 6]);
  assert.equal(SCENES[0].steps[0].text, 'Hey. How are you doing today?');
  assert.equal(SCENES[0].steps[1].text, 'BEND OVER touch the floor and stay');
  assert.ok(SCENES.every((s) => typeof s.reset === 'boolean' && s.steps.every((x) => typeof x.dt === 'number' && typeof x.text === 'string')));
});
