// Ride Sims Panel Link - relay (extension's isolated world). Passes messages between bridge.js (page world)
// and background.js. It only opens its line to the background once the page has a sim to report.
(() => {
  const ext = typeof browser !== 'undefined' ? browser : chrome;
  let port = null;
  function connect() {
    if (port) return port;
    port = ext.runtime.connect({ name: 'rspl-tab' });
    port.onMessage.addListener((m) => {
      if (m.kind === 'down') window.postMessage({ __rspl: 'down', m: m.m }, '*');
      else if (m.kind === 'link') window.postMessage({ __rspl: 'link', linked: !!m.linked }, '*');
    });
    port.onDisconnect.addListener(() => {
      port = null;
      window.postMessage({ __rspl: 'link', linked: false }, '*');
    });
    return port;
  }
  window.addEventListener('message', (e) => {
    const d = e.data;
    if (e.source !== window || !d || d.__rspl !== 'up') return;
    try { connect().postMessage({ kind: 'up', m: d.m }); } catch (x) { port = null; }
  });
})();
