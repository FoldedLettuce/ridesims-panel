// The background's link logic against a fake extension API.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const vm = require('node:vm');
const eq = (a, b) => assert.deepStrictEqual(JSON.parse(JSON.stringify(a)), b);   // objects from the vm realm

function load() {
  const listeners = {}, natives = [], timers = [];
  const ev = () => { const fns = []; return { addListener: (f) => fns.push(f), fire: (...a) => fns.forEach((f) => f(...a)) }; };
  const badge = {};
  const chrome = {
    runtime: {
      lastError: null,
      onConnect: ev(),
      connectNative(host) {
        const p = { host, sent: [], onMessage: ev(), onDisconnect: ev(), postMessage(m) { this.sent.push(m); }, disconnect() { this.closed = true; } };
        natives.push(p); return p;
      },
    },
    action: { setBadgeText: (o) => (badge.text = o.text), setBadgeBackgroundColor: () => {}, setTitle: (o) => (badge.title = o.title) },
  };
  const ctx = { chrome, setTimeout: (f, ms) => { timers.push({ f, ms }); return timers.length; }, clearTimeout: () => {}, console };
  vm.runInNewContext(fs.readFileSync(__dirname + '/../background.js', 'utf8'), ctx);
  const tab = () => {
    const p = { name: 'rspl-tab', got: [], onMessage: ev(), onDisconnect: ev(), postMessage(m) { this.got.push(m); } };
    chrome.runtime.onConnect.fire(p); return p;
  };
  return { chrome, natives, timers, badge, tab };
}

test('connects when a sim tab shows up, relays both ways, drops when the last tab goes', () => {
  const t = load();
  assert.strictEqual(t.natives.length, 0);
  const tab = t.tab();
  assert.strictEqual(t.natives.length, 1);
  assert.strictEqual(t.natives[0].host, 'com.foldedlettuce.ridesims_panel');
  t.natives[0].onMessage.fire({ t: 'native-hello', relay: true });
  eq(tab.got.at(-1), { kind: 'link', linked: true });
  assert.strictEqual(t.badge.text, 'ON');
  tab.onMessage.fire({ kind: 'up', m: { t: 'vars', all: {} } });
  eq(t.natives[0].sent.at(-1), { t: 'vars', all: {} });
  t.natives[0].onMessage.fire({ t: 'key', code: 'KeyS', action: 'down' });
  eq(tab.got.at(-1), { kind: 'down', m: { t: 'key', code: 'KeyS', action: 'down' } });
  t.natives[0].onMessage.fire({ t: 'native-hello', relay: false, note: 'companion app closed' });
  eq(tab.got.at(-1), { kind: 'link', linked: false });
  assert.strictEqual(t.badge.text, 'OFF');
  tab.onDisconnect.fire();
  assert.ok(t.natives[0].closed);
  assert.strictEqual(t.badge.text, '');
});

test('host missing: red badge, retries every 3 s while a tab is open', () => {
  const t = load();
  t.tab();
  t.chrome.runtime.lastError = { message: 'Specified native messaging host not found.' };
  t.natives[0].onDisconnect.fire();
  t.chrome.runtime.lastError = null;
  assert.strictEqual(t.badge.text, '!');
  const retry = t.timers.at(-1);
  assert.strictEqual(retry.ms, 3000);
  retry.f();
  assert.strictEqual(t.natives.length, 2);
});
