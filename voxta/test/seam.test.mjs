// Tracer for ROB-02: the scripts that SHIP (embedded in the scenario JSON) run under node with a stubbed "@voxta".
// Run: node --import ./voxta/test/register.mjs --test "voxta/test/*.test.mjs"
// (a directory argument fails on Node 24, hence the quoted glob; register.mjs maps '@voxta' and extensionless './mood').
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { loadScript, SCENARIOS } from './load.mjs';   // the rig scenarios in the repo, the one release scenario in a release tree

const RIG = SCENARIOS[0];   // 'scenario mood v62 (owner rig).json'

test('seam: the embedded index script loads the embedded mood script and registers its listeners', async () => {
  const { host } = await loadScript({ source: 'embedded', scenario: RIG, entry: 'index' });
  assert.ok(host.logs.some((l) => /^MOOD script v\d+ loaded/.test(l)), 'no "MOOD script vNN loaded" line in: ' + host.logs.join(' | ').slice(0, 300));
  assert.ok((host.listeners.userMessageReceived || []).length >= 2, 'index (subtitles) and mood should both listen to userMessageReceived');
});

test('tracer: one "come here" through index + mood produces a CONSENT line, end to end', async () => {
  const { host } = await loadScript({ source: 'embedded', scenario: RIG, entry: 'index' });
  host.fire('userMessageReceived', { message: { role: 'User', text: 'come here' } });
  const consent = host.logs.filter((l) => l.startsWith('CONSENT'));
  assert.ok(consent.some((l) => l.startsWith('CONSENT come here')), 'no "CONSENT come here" line; got: ' + consent.join(' | ').slice(0, 400));
  assert.ok(!consent.some((l) => l.startsWith('CONSENT failed')), 'CONSENT failed: ' + consent.join(' | ').slice(0, 400));
});

test('fresh import: a second loadScript gets its own module, listeners and store', async () => {
  const a = await loadScript({ source: 'embedded', scenario: RIG, entry: 'index' });
  const b = await loadScript({ source: 'embedded', scenario: RIG, entry: 'index' });
  assert.notEqual(a.host, b.host);
  const aLogs = a.host.logs.length, aStore = JSON.stringify(a.host.store);
  b.host.fire('userMessageReceived', { message: { role: 'User', text: 'come here' } });
  assert.ok(b.host.logs.some((l) => l.startsWith('CONSENT come here')), 'the second host did not run its own listeners');
  assert.equal(a.host.logs.length, aLogs, 'the first host heard a message that was fired on the second');
  assert.equal(JSON.stringify(a.host.store), aStore, 'the first host store changed');
});

test('sync: voxta/sync_scenarios.py --check exits 0 on the files as committed', () => {
  const r = spawnSync('python', ['voxta/sync_scenarios.py', '--check'], { encoding: 'utf8' });
  assert.equal(r.status, 0, 'sync_scenarios.py --check exited ' + r.status + ': ' + (r.stdout || '') + (r.stderr || ''));
  assert.equal((r.stdout.match(/: same/g) || []).length, SCENARIOS.length, 'expected "same" for every scenario, got: ' + r.stdout);
});
