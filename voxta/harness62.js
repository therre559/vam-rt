// node voxta/harness62.js
// Scripted chats A-F through the REAL mood script (the copy embedded in "scenario mood v62 (owner rig).json", i.e. what the owner
// imports into Voxta), then every node test in voxta/test/. Exit status is the test suite's: non-zero when anything fails.
//
// This file no longer holds a copy of the script. It used to be a pasted copy that had drifted (1791 lines against the script's
// 1741) and it asserted nothing, so it always exited 0 whatever the script did (ROB-02). The stub, the extraction and the scenes
// now live in voxta/test/ (host.mjs, load.mjs, scenes.mjs); register.mjs maps '@voxta' and extensionless imports (needs Node 22.15+).
const path = require('path');
const { pathToFileURL } = require('url');
const { spawnSync } = require('child_process');

const REPO = path.resolve(__dirname, '..');
const url = (f) => pathToFileURL(path.join(__dirname, 'test', f)).href;
const SHOW = /^(CONSENT|GEAR|MOVE ->|MOVE she|MOOD note|MIND)/;   // the old show() filter plus MIND (persistence lines)

async function scenes() {
  await import(url('register.mjs'));                       // registers the resolve hook for the imports below
  const { realLog: out } = await import(url('host.mjs')); // console.log is captured by the stub; print through the real one
  const { loadScript, SCENARIOS } = await import(url('load.mjs'));
  const { makeHost } = await import(url('host.mjs'));
  const { SCENES } = await import(url('scenes.mjs'));
  let host = null, t = 0;
  for (const sc of SCENES) {
    if (!host || sc.reset) {                               // a new chat: fresh script, fresh store (C and E carry on from the scene before)
      host = makeHost();
      Math.random = () => 0.5;                             // the old harness pinned the roll to 0.5; later plans make decisions deterministic
      await loadScript({ source: 'embedded', scenario: SCENARIOS[0], entry: 'mood', host });
    }
    if (typeof sc.t0 === 'number') t = sc.t0;
    out('\n=== ' + sc.title + ' ===');
    for (const st of sc.steps) {
      t += st.dt; host.setTime(t); host.logs.length = 0;
      const before = host.sent.length;
      host.fire('userMessageReceived', { message: { role: 'User', text: st.text } });
      out('\n> ' + st.text);
      host.logs.filter((l) => SHOW.test(l)).forEach((l) => out('   ' + l.slice(0, 330)));
      const mv = host.sent.slice(before).filter((a) => a[3] === 'Motion Request' && !/^\[mood/.test(a[4]));
      out('   body: ' + (mv.length ? mv.map((a) => a[4]).join(' | ') : '(nothing sent)'));
    }
    if (sc.showContext) out('\nCONTEXT (mood): ' + host.ctx.mood);
  }
}

scenes().then(() => {
  process.stdout.write('\n=== node tests (voxta/test/*.test.mjs) ===\n');   // console.log is the stub's capture by now
  const r = spawnSync(process.execPath, ['--import', './voxta/test/register.mjs', '--test', 'voxta/test/*.test.mjs'], { stdio: 'inherit', cwd: REPO });
  process.exit(r.status === null ? 1 : r.status);
}).catch((e) => { process.stderr.write('harness62: ' + (e && e.stack || e) + '\n'); process.exit(1); });
