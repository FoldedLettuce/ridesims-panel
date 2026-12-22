// Smoke test of the page-world script in jsdom (skipped when jsdom is not installed: npm i jsdom).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
let JSDOM = null;
for (const p of ['jsdom', '/tmp/jsd/node_modules/jsdom']) { try { ({ JSDOM } = require(p)); break; } catch (e) { /* try next */ } }

function page() {
  const dom = new JSDOM('<!doctype html><body></body>', { url: 'https://www.ridesims.com/ride-simulators/Colossus', runScripts: 'outside-only', pretendToBeVisual: true });
  const w = dom.window;
  w.PointerEvent = class extends w.MouseEvent { constructor(t, o = {}) { super(t, o); this.pointerId = o.pointerId; } };
  w.fetch = async () => new w.Response('');
  w.eval(fs.readFileSync(__dirname + '/../core.js', 'utf8'));
  w.eval(fs.readFileSync(__dirname + '/../bridge.js', 'utf8'));
  const ups = [];
  w.addEventListener('message', (e) => { if (e.data && e.data.__rspl === 'up') ups.push(e.data.m); });
  // a fake Ruffle player: shadow root with a container and a 1294x779 canvas
  const el = w.document.createElement('ruffle-embed');
  const sh = el.attachShadow({ mode: 'closed' });
  const cont = w.document.createElement('div'); cont.id = 'container'; cont.tabIndex = -1;
  const canvas = w.document.createElement('canvas'); canvas.width = 1294; canvas.height = 779;
  canvas.getBoundingClientRect = () => ({ left: 0, top: 0, width: 1294, height: 779 });
  cont.appendChild(canvas); sh.appendChild(cont);
  let fs_ = null;
  el.ruffle = () => ({ addFSCommandHandler: (f) => (fs_ = f), metadata: { width: 920, height: 550 } });
  w.document.body.appendChild(el);
  const events = [];
  for (const t of ['keydown', 'keyup']) cont.addEventListener(t, (e) => events.push(`${t}:${e.code}:${e.keyCode}`));
  for (const t of ['pointerdown', 'mousedown', 'click']) canvas.addEventListener(t, (e) => events.push(`${t}:${Math.round(e.clientX)},${Math.round(e.clientY)}`));
  // jsdom leaves event.source empty for postMessage, the browser sets it to window: send it the browser's way
  const post = (data) => w.dispatchEvent(new w.MessageEvent('message', { data, source: w }));
  const down = (m) => post({ __rspl: 'down', m });
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  return { w, el, sh, ups, events, down, post, wait, fsc: (c, a) => fs_(c, a) };
}

test('bridge: hello, vars, keys, clicks and a macro', { skip: !JSDOM, timeout: 20000 }, async (t) => {
  const p = page();
  t.after(() => p.w.close());
  await p.wait(1100);                                     // MutationObserver / poll finds the player
  assert.ok(p.el.shadowRoot, 'shadow root forced open');
  assert.ok(p.ups.some((m) => m.t === 'hello'));
  p.fsc('rsr', 'ESTOP=1;Power=1;SystemMode=0;MessageStatus=0');
  await p.wait(10);
  const v = p.ups.filter((m) => m.t === 'vars').at(-1);
  assert.strictEqual(v.all.ESTOP, '1');
  p.fsc('rsrb', 'Panel.SystemModeButton#=297,485,425,586;Panel.Off#=-500,-400,-300,-200');
  await p.wait(10);
  assert.ok(p.ups.some((m) => m.t === 'bounds' && m.bounds['Panel.SystemModeButton']));
  p.down({ t: 'key', code: 'KeyS', action: 'down' }); p.down({ t: 'key', code: 'KeyS', action: 'up' });
  await p.wait(10);
  assert.deepStrictEqual(p.events.slice(0, 2), ['keydown:KeyS:83', 'keyup:KeyS:83']);
  p.down({ t: 'click', x: 460, y: 275 });
  await p.wait(300);
  assert.ok(p.events.includes('pointerdown:647,389') || p.events.includes('pointerdown:647,390'), p.events.join(' '));
  // macro: hold R until ESTOP==0 (the sim clears it while held), then click the mode switch until SystemMode==2
  p.down({ t: 'macro', name: 'reset', steps: [
    { label: 'reset hold', key: 'R', hold: 5000, until: 'ESTOP==0', timeout: 5000 },
    { label: 'maint', click: [340, 523], until: 'SystemMode==2', tries: 3, timeout: 800 },
    { label: 'skip me', click: 'Panel.Off', skipIf: 'SystemMode==2' } ] });
  await p.wait(200);
  assert.ok(p.events.includes('keydown:KeyR:82'));
  p.fsc('rsr', 'ESTOP=0;Power=1;SystemMode=0');
  await p.wait(400);
  assert.ok(p.events.includes('keyup:KeyR:82'));
  p.fsc('rsr', 'ESTOP=0;Power=1;SystemMode=2');
  await p.wait(900);
  const mac = p.ups.filter((m) => m.t === 'macro').at(-1);
  assert.ok(mac && mac.ok, JSON.stringify(mac));
  // link up from the app: hello + full state again
  const n = p.ups.length;
  p.post({ __rspl: 'link', linked: true });
  await p.wait(10);
  assert.ok(p.ups.slice(n).some((m) => m.t === 'vars') && p.ups.slice(n).some((m) => m.t === 'bounds'));
});
