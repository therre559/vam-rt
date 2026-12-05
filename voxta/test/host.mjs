// The "@voxta" stub for tests (register.mjs maps the bare specifier '@voxta' to this file).
// Starting point: the stub at the top of the old voxta/harness62.js (lines 1-14), plus setFlag (singular), which the old stub lacked
// although the script calls it (mood62.js:875).
//
// Why a Proxy: a script does `import { chat } from "@voxta"` once, and node caches this module. A test needs a FRESH chat (own
// listeners, flags, store) per scenario, so `chat` here is a Proxy that forwards every property read to the host that is current
// right now (globalThis.__voxtaHost). The script's binding stays valid across fresh imports of the script (loadScript adds '?run=N').
export const chat = new Proxy({}, {
  get(_, key) { return globalThis.__voxtaHost.chat[key]; },
  has(_, key) { return key in globalThis.__voxtaHost.chat; },
});

// The real console.log, for harness output that must not be captured as a script log line.
export const realLog = console.log;

// console.log is replaced ONCE: every line a script prints goes to the current host's `logs` (and to the screen only when
// that host was made with echo: true). One global wrapper, not one per host, so hosts made back to back never chain.
const CAPTURE = Symbol.for('vamrt.voxta.capture');
if (!globalThis[CAPTURE]) {
  globalThis[CAPTURE] = true;
  console.log = (...a) => {
    const h = globalThis.__voxtaHost;
    const line = a.map((x) => (typeof x === 'string' ? x : String(x))).join(' ');
    if (h) { h.logs.push(line); if (h.echo) realLog(line); } else realLog(line);
  };
}

// opts: { character, user, time, echo, flags }. Pass user: undefined explicitly to test the "no user name" path.
export function makeHost(opts) {
  opts = opts || {};
  const store = {};
  const flags = new Set(opts.flags || ['default_context']);
  const sent = [];      // every appTrigger(...) call, as its argument array
  const calls = [];     // every chat method name called, in order (golden tests assert on this)
  const logs = [];
  const listeners = {};
  const ctx = {};
  const note = (name) => { calls.push(name); };
  const host = { store, flags, sent, calls, logs, listeners, ctx, echo: !!opts.echo };
  host.chat = {
    Character: { Name: 'character' in opts ? opts.character : 'Eva' },
    User: { Name: 'user' in opts ? opts.user : 'Alex' },
    time: typeof opts.time === 'number' ? opts.time : 1000,
    get: (k, dflt) => { note('get'); return (k in store ? store[k] : dflt); },
    set: (k, v) => { note('set'); store[k] = v; },
    hasFlag: (f) => { note('hasFlag'); return flags.has(f); },
    setFlag: (f) => { note('setFlag'); if (f[0] === '!') flags.delete(f.slice(1)); else flags.add(f); },
    setFlags: (...a) => { note('setFlags'); const arr = (a.length === 1 && Array.isArray(a[0])) ? a[0] : a; arr.forEach((f) => (f[0] === '!' ? flags.delete(f.slice(1)) : flags.add(f))); },
    appTrigger: (...a) => { note('appTrigger'); sent.push(a); },
    addEventListener: (n, f) => { note('addEventListener'); (listeners[n] = listeners[n] || []).push(f); },
    setContext: (k, v) => { note('setContext'); if (v === undefined) delete ctx[k]; else ctx[k] = v; },
    context: {}, setSecret: () => {}, sendSecret: () => {},
  };
  // fire() makes this host current first, so a test that built two hosts can fire on either one.
  host.fire = (name, ev) => { globalThis.__voxtaHost = host; for (const f of (listeners[name] || []).slice()) f(ev); };
  host.setTime = (t) => { host.chat.time = t; };
  globalThis.__voxtaHost = host;
  return host;
}
