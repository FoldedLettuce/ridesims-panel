const assert = require('assert');
const { PanelCore } = require('./panel-core');
const prof = require('../../companion/ridesims_panel/sim_profiles/colossus.json');
let t = 0; const now = () => t;
const sent = [], keys = [], macros = [];
let macroResolve = null;
const io = { send: (l) => sent.push(l), key: (c, d) => keys.push((d ? '+' : '-') + c), log: () => {},
  macro: (n, s) => { macros.push(n); return new Promise((r) => (macroResolve = r)); }, release: () => {} };
const p = new PanelCore(io, { now }); p.setProfile(prof);
const S = (...ids) => ids.reduce((m, id) => m | (1 << ({power_key:0,restart:3,estop:4,dispatch_left:5,gates:6,restraints_unlock:2,restraints_lock:7,dispatch_right:9})[id]), 0);
const vars = { ESTOP: '1', Power: '1', SystemMode: '0', Gates: '0', Restraints: '2', StationTrain: '1', Loaded: '0', AmbianceCounter: '0', MessageStatus: '0', 'Layout@': '1' };
p.setVars(vars);
p.onLine('HELLO RSP 3 0.0.5'); assert.deepStrictEqual(sent.slice(-1), ['?']);
p.onLine('S ' + S('power_key').toString(16) + ' 1');   // baseline after the lamp test
(async () => {
  // E-stopped: Restart runs the pre steps, then holds R, and releasing early stops it
  p.onLine('S ' + S('power_key', 'restart').toString(16) + ' 1');
  assert.strictEqual(p.reset, 'pre'); macroResolve({ ok: true }); await null;
  assert.strictEqual(p.reset, 'holding'); assert.ok(keys.includes('+KeyR'));
  p.onLine('S ' + S('power_key').toString(16) + ' 1');
  assert.strictEqual(p.reset, 'idle'); assert.ok(keys.includes('-KeyR') && sent.includes('X'));
  // hold until the E-stop clears: the rest finishes by itself
  p.onLine('S ' + S('power_key', 'restart').toString(16) + ' 1'); macroResolve({ ok: true }); await null;
  p.setVars(Object.assign(vars, { ESTOP: '0' })); assert.strictEqual(p.reset, 'post'); assert.strictEqual(macros.slice(-1)[0], 'reset-post');
  p.onLine('S ' + S('power_key').toString(16) + ' 1'); assert.strictEqual(p.reset, 'post');   // letting go does not stop it
  macroResolve({ ok: true }); await null; assert.strictEqual(p.reset, 'idle');
  // dispatch needs both buttons, held as Space
  keys.length = 0;
  p.onLine('S ' + S('power_key', 'dispatch_left').toString(16) + ' 1'); assert.deepStrictEqual(keys, []);
  p.onLine('S ' + S('power_key', 'dispatch_left', 'dispatch_right').toString(16) + ' 1'); assert.deepStrictEqual(keys, ['+Space']);
  p.onLine('S ' + S('power_key').toString(16) + ' 1'); assert.deepStrictEqual(keys, ['+Space', '-Space']);
  // gates switch taps Right to open and Left to close
  keys.length = 0; p.onLine('S ' + S('power_key', 'gates').toString(16) + ' 1'); assert.strictEqual(keys[0], '+ArrowRight');
  // lamps: locked restraints -> lock solid; unlock flashes on phase A, e-stop on phase B
  Object.assign(vars, { SystemMode: '1' }); p.setVars(vars);
  t = 0; const a = p.lampMask(); t = 1000; const b = p.lampMask();
  assert.ok(a & (1 << 6) && b & (1 << 6), 'lock solid');
  assert.ok(a & (1 << 2) && !(b & (1 << 2)), 'unlock flashes');
  assert.ok(!(a & 1) && (b & 1), 'e-stop opposite');
  // heartbeat + lamp lines
  sent.length = 0; t = 5000; p.tick(); assert.ok(sent.includes('H') && sent.some((l) => l.startsWith('L ')));
  console.log('panel-core: all checks passed');
})().catch((e) => { console.error(e); process.exit(1); });
