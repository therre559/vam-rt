// Loads the scripts that SHIP, not a pasted copy: extracts them from the scenario JSON and imports them under the "@voxta" stub.
// Why: voxta/harness62.js had drifted from the script (1791 vs 1741 lines, no asserts), so a green harness said nothing about the
// copy the owner imports into Voxta (ROB-02). Needs register.mjs preloaded (node --import ./voxta/test/register.mjs ...).
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL, fileURLToPath } from 'node:url';
import { makeHost } from './host.mjs';

export const SCRIPT_SRC = 'voxta/mood62.js';

export const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const VOXTA_DIR = path.join(REPO, 'voxta');

// one place to rename if the scenario files or the source script are renamed
const RIG_SCENARIOS = ['scenario mood v62 (owner rig).json', 'scenario mood v62 (owner rig, Eva).json'];
// 30 Nov (release 1.1): the public release tree holds no rig scenario, only the release scenario "scenario mood vNN.json" (made by the
// release build: the demo scene's plugin ids, mood62.js embedded unchanged). The tests then run against that one. IS_RELEASE says which.
export const IS_RELEASE = !RIG_SCENARIOS.some((s) => fs.existsSync(path.join(VOXTA_DIR, s)));
export const SCENARIOS = IS_RELEASE
  ? fs.readdirSync(VOXTA_DIR).filter((n) => /^scenario mood v\d+\.json$/.test(n)).sort()
  : RIG_SCENARIOS;
if (!SCENARIOS.length) throw new Error('no scenario file in ' + VOXTA_DIR + ': neither a rig scenario nor "scenario mood vNN.json"');

// Temp dirs live under os.tmpdir(), never inside the repo (a stray file there would block the orchestrator's merge); removed on exit.
const made = [];
process.on('exit', () => { for (const d of made) { try { fs.rmSync(d, { recursive: true, force: true }); } catch (e) { /* best effort */ } } });
function tmpDir() { const d = fs.mkdtempSync(path.join(os.tmpdir(), 'vamrt-voxta-')); made.push(d); return d; }

// Writes every SharedScripts[i] as '<Name>.mjs' and InitScript as 'InitScript.mjs'. outDir defaults to a new temp dir
// (a NEW dir per call matters: node caches modules by path, so reusing one would hand back the first module instead of a fresh one).
export function extractEmbedded(scenarioFile, outDir) {
  const file = path.isAbsolute(scenarioFile) ? scenarioFile : path.join(VOXTA_DIR, scenarioFile);
  const d = JSON.parse(fs.readFileSync(file, 'utf8'));
  const dir = outDir || tmpDir();
  fs.mkdirSync(dir, { recursive: true });
  const names = [];
  for (const s of d.SharedScripts) { fs.writeFileSync(path.join(dir, s.Name + '.mjs'), s.Content, 'utf8'); names.push(s.Name); }
  if (typeof d.InitScript === 'string') { fs.writeFileSync(path.join(dir, 'InitScript.mjs'), d.InitScript, 'utf8'); names.push('InitScript'); }
  return { dir, names };
}

let runCounter = 0;
// source 'embedded': scripts from the scenario JSON, entry 'index' (loads speech, vam, mood like Voxta does) or 'mood'.
// source 'mood62':   voxta/mood62.js copied to a temp 'mood.mjs' (for comparing the source with the embedded copy).
// Every call is a fresh module set on a fresh host; the returned host holds logs, store, flags, sent, listeners, fire().
export async function loadScript(opts) {
  opts = opts || {};
  const host = opts.host || makeHost();
  globalThis.__voxtaHost = host;      // the script's "@voxta" import reads this at call time, so make it current before the script runs
  let dir, entry = opts.entry || 'index';
  if (opts.source === 'mood62') {
    dir = tmpDir();
    fs.writeFileSync(path.join(dir, 'mood.mjs'), fs.readFileSync(path.join(REPO, SCRIPT_SRC), 'utf8'), 'utf8');
    entry = 'mood';
  } else {
    dir = extractEmbedded(opts.scenario || SCENARIOS[0]).dir;
  }
  const url = pathToFileURL(path.join(dir, entry + '.mjs')).href + '?run=' + (++runCounter);
  const mod = await import(url);
  return { host, mod, dir };
}
