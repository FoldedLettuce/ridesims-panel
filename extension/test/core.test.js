// node --test test/   (no browser needed)
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const zlib = require('node:zlib');
const C = require('../core.js');

test('parse vars and bounds', () => {
  assert.deepStrictEqual(C.parseVars('ESTOP=1;Power=0;Name=x=y;bad;'), { ESTOP: '1', Power: '0', Name: 'x=y' });
  const b = C.parseBounds('Panel.A#=1,2,3,4;Panel.B#=5,5,5,9;Bad#=x,1,2,3;Panel.C#=-10.04,0,20,30.06');
  assert.deepStrictEqual(b, { 'Panel.A': [1, 2, 3, 4], 'Panel.C': [-10, 0, 20, 30.1] });
});

test('conditions', () => {
  const v = { ESTOP: '0', SystemMode: '2', 'Layout@': '3', Restraints: '1', AmbianceCounter: '1' };
  const bounds = { 'Panel.Msg': [100, 100, 300, 200], 'Off': [-500, -400, -300, -200] };
  assert.ok(C.cond('ESTOP==0 && SystemMode==2', v));
  assert.ok(!C.cond('ESTOP==0 && SystemMode==1', v));
  assert.ok(C.cond('SystemMode!=0 && AmbianceCounter<=1 && Restraints>=1 && Restraints<2', v));
  assert.ok(!C.cond('Missing==0', v));
  assert.ok(C.cond('Layout@==$Layout@', v, {}, { 'Layout@': '3' }));
  assert.ok(!C.cond('Layout@==$Layout@', v, {}, { 'Layout@': '1' }));
  assert.ok(C.cond('shown:Panel.Msg && hidden:Off && hidden:Nope', v, bounds));
  assert.ok(!C.cond('hidden:Panel.Msg', v, bounds));
});

test('clip points', () => {
  const bounds = { G: [100, 100, 300, 200], Off: [-500, -400, -300, -200] };
  assert.deepStrictEqual(C.relPoint(bounds, { clip: 'G', at: [0.5, 1], offsets: [[0, -40], [0, -20]] }, 1), [200, 180]);
  assert.strictEqual(C.relPoint(bounds, { clip: 'Off' }), null);
  assert.strictEqual(C.relPoint(bounds, { clip: 'Nope' }), null);
  assert.deepStrictEqual(C.boundsCenter(bounds, 'G'), [200, 150]);
});

test('var filter skips noise and churn', () => {
  const f = C.makeVarFilter();
  let prev = {}, out;
  out = f(prev, { ESTOP: '1', AmbianceCounter: '5' }, 0);
  assert.deepStrictEqual(out, { ESTOP: '1' });
  prev = { ESTOP: '1', Fader: '0' };
  for (let i = 1; i <= 10; i++) { const cur = { ESTOP: '1', Fader: String(i) }; out = f(prev, cur, i * 100); prev = cur; }
  assert.deepStrictEqual(out, {});                       // changes 10x in a second: muted
  out = f(prev, { ESTOP: '0', Fader: '10' }, 1200);
  assert.deepStrictEqual(out, { ESTOP: '0' });
});

test('keys', () => {
  assert.strictEqual(C.normCode('r'), 'KeyR');
  assert.strictEqual(C.normCode('space'), 'Space');
  assert.strictEqual(C.normCode('KeyS'), 'KeyS');
  assert.strictEqual(C.normCode('7'), 'Digit7');
  assert.strictEqual(C.normCode(''), null);
  assert.deepStrictEqual(C.keyInfo('KeyS'), ['s', 83]);
  assert.deepStrictEqual(C.keyInfo('ArrowUp'), ['ArrowUp', 38]);
  assert.deepStrictEqual(C.keyInfo('Numpad4'), ['4', 100]);
});

test('stage mapping (letterboxed)', () => {
  // the real AF1 canvas: 1294x779 css px at devicePixelRatio 1, stage 920x550
  const mp = C.mapping(920, 550, 1294, 779, { left: 10, top: 20, width: 1294, height: 779 });
  const [x, y] = C.stageToClient(mp, 460, 275);
  assert.ok(Math.abs(x - (10 + 647)) < 0.5 && Math.abs(y - (20 + 389.5)) < 0.5);
  const hi = C.mapping(920, 550, 2588, 1558, { left: 0, top: 0, width: 1294, height: 779 });   // HiDPI canvas
  const [x2] = C.stageToClient(hi, 0, 0);
  assert.ok(Math.abs(x2) < 0.5);
});

function swfHeader(sig, ver, bodyLen) {
  const h = Buffer.alloc(8); h.write(sig, 0, 'latin1'); h[3] = ver; h.writeUInt32LE(8 + bodyLen, 4); return h;
}
// rect (nbits=5, all zero: 5+20 bits = 4 bytes), frame rate, frame count, then tags
const RECT = Buffer.from([0x28, 0, 0, 0]);   // nbits 5 -> 5+4*5=25 bits -> 4 bytes
const tag = (code, body) => { const h = Buffer.alloc(2); h.writeUInt16LE((code << 6) | body.length); return Buffer.concat([h, body]); };

test('patchSwf: AS2 file gets the reporter after FileAttributes/background', async () => {
  const body = Buffer.concat([RECT, Buffer.from([0, 30, 1, 0]), tag(69, Buffer.from([0, 0, 0, 0])), tag(9, Buffer.from([1, 2, 3])), tag(1, Buffer.alloc(0)), tag(0, Buffer.alloc(0))]);
  const swf = Buffer.concat([swfHeader('FWS', 8, body.length), body]);
  const r = await C.patchSwf(swf, null);
  assert.strictEqual(r.status, 'injected');
  const out = Buffer.from(r.buf);
  const ins = Buffer.from(C.REPORTER_TAG, 'hex');
  const at = 8 + 4 + 4 + 6 + 5;                       // header, rect, rate/count, FileAttributes, SetBackgroundColor
  assert.strictEqual(out.readUInt32LE(4), out.length);
  assert.ok(out.subarray(at, at + ins.length).equals(ins));
  assert.ok(out.subarray(at + ins.length).equals(swf.subarray(at)));
  assert.strictEqual(ins.readUInt16LE(0) >> 6, 12);    // the reporter is a DoAction tag
});

test('patchSwf: AS3 and unknown files are left alone', async () => {
  const body = Buffer.concat([RECT, Buffer.from([0, 30, 1, 0]), tag(69, Buffer.from([8, 0, 0, 0])), tag(0, Buffer.alloc(0))]);
  assert.strictEqual((await C.patchSwf(Buffer.concat([swfHeader('FWS', 10, body.length), body]))).status, 'skipped: AS3 sim');
  assert.match((await C.patchSwf(Buffer.from('ZWS\x0d....'))).status, /skipped/);
});

const AF1 = '/home/claude/rsr-test/real/af1.swf';
test('patchSwf: the real Arie Force 1 file (compressed)', { skip: !fs.existsSync(AF1) }, async () => {
  const raw = fs.readFileSync(AF1);
  const r = await C.patchSwf(raw, async (u8) => zlib.inflateSync(Buffer.from(u8)));
  assert.strictEqual(r.status, 'injected');
  const out = Buffer.from(r.buf);
  assert.strictEqual(out.subarray(0, 3).toString(), 'FWS');
  assert.strictEqual(out.readUInt32LE(4), out.length);
  const plain = zlib.inflateSync(raw.subarray(8));
  assert.strictEqual(out.length, 8 + plain.length + C.REPORTER_TAG.length / 2);
});
