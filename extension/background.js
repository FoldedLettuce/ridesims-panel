// Ride Sims Panel Link - background (Chrome service worker / Firefox background script).
// Links ridesims.com tabs to the RideSims Panel Companion through native messaging. The companion registers
// the host "com.foldedlettuce.ridesims_panel" every time it starts. The host stays up while a sim tab is open
// and connects to the app by itself, so the link comes up on its own whichever starts first.
const ext = typeof browser !== 'undefined' ? browser : chrome;
const HOST = 'com.foldedlettuce.ridesims_panel';
const RETRY_MS = 3000;

const tabs = new Set();        // ports from relay.js, one per frame that has a sim
let native = null, retry = null;
let linked = false;            // the host reached the running companion app
let status = 'idle';           // idle / linked / app / missing

function badge(st, detail) {
  status = st;
  const a = ext.action || ext.browserAction;
  if (!a) return;
  const look = {
    idle: ['', '#868e96', 'Ride Sims Panel Link: open a sim on ridesims.com'],
    linked: ['ON', '#2f9e44', 'Ride Sims Panel Link: linked to the companion app'],
    app: ['OFF', '#868e96', 'Ride Sims Panel Link: companion app not running'],
    missing: ['!', '#e03131', 'Ride Sims Panel Link: companion app not set up (start it once so it registers itself)'],
  }[st];
  try {
    a.setBadgeText({ text: look[0] });
    a.setBadgeBackgroundColor({ color: look[1] });
    a.setTitle({ title: look[2] + (detail ? `\n${detail}` : '') });
  } catch (e) { /* ignore */ }
}
function tellTabs(m) { for (const p of tabs) try { p.postMessage(m); } catch (e) { tabs.delete(p); } }
function setLinked(on) {
  if (on === linked) return;
  linked = on;
  tellTabs({ kind: 'link', linked: on });
}

function connect() {
  clearTimeout(retry); retry = null;
  if (native || !tabs.size) return;
  let port;
  try { port = ext.runtime.connectNative(HOST); } catch (e) { badge('missing', String(e)); schedule(); return; }
  native = port;
  port.onMessage.addListener((m) => {
    if (m && m.t === 'native-hello') {   // from the host itself: whether it reached the app
      setLinked(!!m.relay);
      badge(m.relay ? 'linked' : 'app', m.note || '');
      return;
    }
    tellTabs({ kind: 'down', m });
  });
  port.onDisconnect.addListener(() => {
    const le = (ext.runtime.lastError && ext.runtime.lastError.message) || '';
    if (native === port) native = null;
    setLinked(false);
    badge(tabs.size ? (/not found|specified|no such|not installed/i.test(le) ? 'missing' : 'app') : 'idle', le);
    schedule();
  });
}
function schedule() { clearTimeout(retry); retry = tabs.size ? setTimeout(connect, RETRY_MS) : null; }
function drop() {
  clearTimeout(retry); retry = null;
  if (native) { const p = native; native = null; try { p.disconnect(); } catch (e) { /* ignore */ } }
  setLinked(false);
  badge('idle');
}

ext.runtime.onConnect.addListener((p) => {
  if (p.name !== 'rspl-tab') return;
  tabs.add(p);
  if (linked) p.postMessage({ kind: 'link', linked: true });
  connect();
  p.onMessage.addListener((msg) => {
    if (msg.kind === 'up' && native) try { native.postMessage(msg.m); } catch (e) { /* host gone, onDisconnect retries */ }
  });
  p.onDisconnect.addListener(() => { tabs.delete(p); if (!tabs.size) drop(); });
});
badge('idle');
