// Ride Sims Panel Link - page-world script. Runs in the page's own JS world at document_start, before
// Ruffle loads, so it can add the state reporter to the sim file and hook Ruffle's fscommand. It talks to
// relay.js (isolated world) with window.postMessage. Up: hello, vars, bounds, macro, pong. Down: key,
// click, macro, release, ping, vars?.
(() => {
  'use strict';
  if (window.__RSPL) return;
  const C = window.__RSPLcore;
  if (!C) return;
  const VERSION = '1.0.0';
  const T0 = performance.now();
  const now = () => Math.round(performance.now() - T0);
  const S = { focusFirst: true, keepFocus: true, repeat: true, clickHoverMs: 120, clickHoldMs: 120 };
  const state = window.__RSPL = { version: VERSION, reporter: null, player: false, linked: false, vars: 0, errors: [] };
  const err = (where, e) => { state.errors.push(`${now()} ${where}: ${e && e.message || e}`); if (state.errors.length > 50) state.errors.shift(); };

  // ------------------------------------------------------- open shadow roots --
  // Ruffle draws into a shadow root. Keep it open so we can find the canvas to aim keys and clicks at.
  const origAttach = Element.prototype.attachShadow;
  Element.prototype.attachShadow = function (init) {
    return origAttach.call(this, init && init.mode === 'closed' ? Object.assign({}, init, { mode: 'open' }) : init);
  };

  // ------------------------------------------------ add the reporter to the sim --
  const inflate = async (u8) => new Response(new Blob([u8]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer();
  let swfName = '';
  const origFetch = window.fetch;
  window.fetch = async function (...args) {
    const res = await origFetch.apply(this, args);
    try {
      const url = String(res.url || (args[0] && args[0].url) || args[0]);
      const ct = res.headers.get('content-type') || '';
      if (res.ok && (/\.swf(\?|#|$)/i.test(url) || /shockwave|x-swf/i.test(ct))) {
        const buf = await res.arrayBuffer();
        let r;
        try { r = await C.patchSwf(buf, inflate); } catch (e) { err('patchSwf', e); r = { status: 'error' }; }
        state.reporter = r.status;
        if (r.buf) {
          swfName = url.split('/').pop().split('?')[0];
          return new Response(r.buf, { status: 200, headers: { 'content-type': 'application/x-shockwave-flash' } });
        }
        return new Response(buf, { status: res.status, statusText: res.statusText, headers: res.headers });
      }
    } catch (e) { err('fetch', e); }
    return res;
  };

  // -------------------------------------------------------------- sim state --
  let vars = {}, bounds = {}, boundsSig = '', lastUp = 0;
  const filter = C.makeVarFilter();
  function sendVars(changed) {
    lastUp = performance.now();
    sendUp({ t: 'vars', changed, all: vars, swf: swfName });
  }
  function onVars(str) {
    const cur = C.parseVars(str);
    const real = filter(vars, cur, now());
    vars = cur; state.vars = Object.keys(cur).length;
    if (Object.keys(real).length) sendVars(real);
  }
  function onBounds(str) {
    bounds = C.parseBounds(str);
    const sig = Object.entries(bounds).map(([k, v]) => k + v.join(',')).join('|');
    if (sig !== boundsSig) { boundsSig = sig; sendUp({ t: 'bounds', bounds }); }
  }
  // heartbeat: the companion treats the link as down when it has heard nothing for 3 s
  setInterval(() => { if (state.vars && performance.now() - lastUp > 1000) sendVars({}); }, 1000);

  // ---------------------------------------------------------- Ruffle player --
  let player = null, api = null, shadow = null, canvas = null, container = null;
  function hookPlayer(el) {
    if (el === player) return;
    player = el; state.player = true;
    try { api = typeof el.ruffle === 'function' ? el.ruffle() : el; } catch (e) { api = el; }
    const onFs = (c, a) => {
      if (String(c) === 'rsr') { onVars(a); return true; }
      if (String(c) === 'rsrb') { onBounds(a); return true; }
      return false;
    };
    try {
      if (typeof api.addFSCommandHandler === 'function') api.addFSCommandHandler(onFs);
      else { const prev = el.onFSCommand; el.onFSCommand = (c, a) => onFs(c, a) || (prev ? prev(c, a) : false); }
    } catch (e) { err('fscommand', e); }
    sendUp({ t: 'hello', v: VERSION, ua: navigator.userAgent });
  }
  function findPlayer() {
    const el = document.querySelector('ruffle-embed, ruffle-player, ruffle-object');
    if (el) hookPlayer(el);
    if (player) {
      shadow = player.shadowRoot || null;
      canvas = shadow ? shadow.querySelector('canvas') : null;
      container = shadow ? (shadow.querySelector('#container') || (canvas && canvas.parentElement)) : null;
    }
  }
  new MutationObserver(() => { if (!player || !canvas) findPlayer(); }).observe(document, { childList: true, subtree: true });
  setInterval(findPlayer, 1000);
  function stageMap() {
    if (!canvas || !canvas.width) return null;
    let m = null;
    try { m = (api && api.metadata) || (player && player.metadata); } catch (e) { /* not loaded yet */ }
    return C.mapping((m && m.width) || C.STAGE_W, (m && m.height) || C.STAGE_H, canvas.width, canvas.height, canvas.getBoundingClientRect());
  }

  // ------------------------------------------------------------------ focus --
  // Ruffle ignores keys once it has seen a focusout, which the browser sends whenever another window (the
  // companion's virtual panel, a terminal) is clicked. Swallow those before Ruffle sees them.
  window.addEventListener('focusout', (e) => {
    if (!S.keepFocus || !e.isTrusted || !player) return;
    const path = e.composedPath ? e.composedPath() : [];
    if (path.includes(player) || (container && path.includes(container))) e.stopImmediatePropagation();
  }, true);
  window.addEventListener('blur', (e) => {
    if (S.keepFocus && e.isTrusted && e.target !== window && player && e.composedPath && e.composedPath().includes(player)) e.stopImmediatePropagation();
  }, true);

  // ------------------------------------------------------------------- keys --
  const held = new Map();   // code -> auto-repeat timer
  function keyEvent(type, code, repeat) {
    const [key, kc] = C.keyInfo(code);
    const tg = container || canvas || player;
    if (!tg) return;
    if (S.focusFirst && type === 'keydown' && !repeat) {
      try {   // re-focus the player and re-announce focus, in case Ruffle had decided it lost it
        if (!shadow || shadow.activeElement !== tg) tg.focus({ preventScroll: true });
        tg.dispatchEvent(new FocusEvent('focusin', { bubbles: true, composed: true }));
        tg.dispatchEvent(new FocusEvent('focus'));
      } catch (e) { /* ignore */ }
    }
    const ev = new KeyboardEvent(type, { key, code, repeat: !!repeat, bubbles: true, composed: true, cancelable: true });
    try { Object.defineProperty(ev, 'keyCode', { get: () => kc }); Object.defineProperty(ev, 'which', { get: () => kc }); } catch (e) { /* ignore */ }
    tg.dispatchEvent(ev);
  }
  function key(codeIn, action = 'tap', ms = 80) {
    findPlayer();
    const code = C.normCode(codeIn); if (!code) return;
    if (action === 'down' || action === 'hold') {
      if (held.has(code)) return;
      keyEvent('keydown', code, false);
      // like a real keyboard: repeats after 500 ms, every 33 ms (sims poll Key.isDown, so this is a safety net)
      const timer = S.repeat ? setTimeout(function rep() { keyEvent('keydown', code, true); held.set(code, setTimeout(rep, 33)); }, 500) : null;
      held.set(code, timer);
      if (action === 'hold') setTimeout(() => key(code, 'up'), ms);
    } else if (action === 'up') {
      if (held.has(code)) { clearTimeout(held.get(code)); held.delete(code); }
      keyEvent('keyup', code, false);
    } else {
      keyEvent('keydown', code, false);
      setTimeout(() => keyEvent('keyup', code, false), ms);
    }
  }
  function releaseAll() { [...held.keys()].forEach((c) => key(c, 'up')); }

  // ----------------------------------------------------------------- clicks --
  function click(sx, sy, hoverMs) {
    findPlayer();
    const mp = stageMap(); if (!mp || !canvas) return false;
    const [X, Y] = C.stageToClient(mp, sx, sy);
    const tg = canvas;
    const base = { clientX: X, clientY: Y, screenX: X, screenY: Y, bubbles: true, composed: true, cancelable: true, view: window };
    const pe = (type, buttons, extra) => new PointerEvent(type, Object.assign({}, base, { pointerId: 1, pointerType: 'mouse', isPrimary: true, button: 0, buttons, width: 1, height: 1, pressure: buttons ? 0.5 : 0 }, extra));
    const me = (type, buttons, extra) => new MouseEvent(type, Object.assign({}, base, { button: 0, buttons }, extra));
    // If the real mouse has left the player, Ruffle treats the mouse as outside the stage and ignores presses,
    // so bring the pointer back in first. Flash buttons also need to see the mouse hover before a press.
    tg.dispatchEvent(pe('pointerover', 0)); tg.dispatchEvent(pe('pointerenter', 0, { bubbles: false }));
    tg.dispatchEvent(me('mouseover', 0)); tg.dispatchEvent(me('mouseenter', 0, { bubbles: false }));
    tg.dispatchEvent(pe('pointermove', 0)); tg.dispatchEvent(me('mousemove', 0));
    setTimeout(() => {
      tg.dispatchEvent(pe('pointermove', 0));
      tg.dispatchEvent(pe('pointerdown', 1)); tg.dispatchEvent(me('mousedown', 1));
      setTimeout(() => { tg.dispatchEvent(pe('pointerup', 0)); tg.dispatchEvent(me('mouseup', 0)); tg.dispatchEvent(me('click', 0)); }, S.clickHoldMs);
    }, hoverMs || S.clickHoverMs);
    return true;
  }

  // ----------------------------------------------------------------- macros --
  // A macro is a list of steps the companion sends for one sim (the E-stop reset). Steps can wait for a sim
  // variable ("until"), so a missed click is retried instead of throwing the sequence out of step.
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const saved = {};
  const ok = (expr) => C.cond(expr, vars, bounds, saved);
  async function waitFor(expr, ms) { const t = performance.now(); while (performance.now() - t < ms) { if (ok(expr)) return true; await sleep(50); } return ok(expr); }
  const isClip = (c) => c && typeof c === 'object' && !Array.isArray(c);

  // Turn on a set of blocks. A sim only lets a block on while the section after it is clear, and says
  // "You must be in system mode MAINT" when it refuses, so: click every block still off, close that message
  // when it shows, and keep going round while trains move up, until all are on or time runs out.
  async function enableAll(st, cancelled) {
    const t0 = performance.now(), limit = st.timeout || 60000;
    const msgShown = () => st.message && C.relPoint(bounds, st.message.close) && !ok('hidden:' + st.message.clip);
    const closeMsg = async () => {
      for (let k = 0; k < 6 && msgShown(); k++) { const p = C.relPoint(bounds, st.message.close, k); if (p) click(p[0], p[1], S.clickHoverMs + k * 60); await sleep(900); }
    };
    while (performance.now() - t0 < limit) {
      if (cancelled()) return 'cancelled';
      const off = st.enable.filter((b) => vars[b.v] !== '1');
      if (!off.length) return true;
      for (const b of off) {
        if (cancelled()) return 'cancelled';
        await closeMsg();
        const at = typeof b.click === 'string' ? C.boundsCenter(bounds, b.click) : b.click;
        if (!C.onStage(at)) continue;
        click(at[0], at[1]);
        const t1 = performance.now();
        while (vars[b.v] !== '1' && !msgShown() && performance.now() - t1 < 1200) await sleep(50);
      }
      await closeMsg();
      if (st.enable.some((b) => vars[b.v] !== '1')) await sleep(800);
    }
    return 'still off: ' + st.enable.filter((b) => vars[b.v] !== '1').map((b) => b.v).join(', ') + ' (a train may be holding the section after them)';
  }

  async function clickPoint(st, k) {
    if (isClip(st.click)) return C.relPoint(bounds, st.click, k);
    if (typeof st.click === 'string') {   // a clip by name: wait for it to be on stage (panels slide in)
      const t0 = performance.now();
      let c = C.boundsCenter(bounds, st.click);
      while (!C.onStage(c) && performance.now() - t0 < 4000) { await sleep(100); c = C.boundsCenter(bounds, st.click); }
      if (!C.onStage(c)) return null;
      return st.offset ? [c[0] + st.offset[0], c[1] + st.offset[1]] : c;
    }
    const n = C.NUDGES[k % C.NUDGES.length];
    return [+st.click[0] + n[0], +st.click[1] + n[1]];
  }

  let macroRun = 0;
  async function runMacro(name, steps) {
    const id = ++macroRun, t0 = now();
    const report = (good, msg) => sendUp({ t: 'macro', name, ok: good, msg, ms: now() - t0 });
    const cancelled = () => id !== macroRun;
    for (let i = 0; i < steps.length; i++) {
      if (cancelled()) return report(false, 'cancelled');
      const st = steps[i], tries = st.tries || 1, label = st.label || `step ${i + 1}`;
      if (st.save) { [].concat(st.save).forEach((k) => (saved[k] = vars[k])); continue; }
      if (st.skipIf && ok(st.skipIf)) continue;
      if (st.enable) { const r = await enableAll(st, cancelled); if (r !== true) return report(false, `${label}: ${r}`); continue; }
      let done = false;
      for (let k = 0; k < tries && !done; k++) {
        if (st.key) { key(st.key, st.hold ? 'hold' : 'tap', st.hold || st.ms || 120); if (!st.until) await sleep((st.hold || st.ms || 120) + 50); }
        if (st.click) {
          const at = await clickPoint(st, k);
          if (!at) { if (st.optional) { done = true; break; } return report(false, `${label}: ${isClip(st.click) ? st.click.clip : st.click} is not on screen`); }
          click(at[0], at[1], S.clickHoverMs + (isClip(st.click) ? 0 : k * 120));
        }
        if (st.wait) await sleep(st.wait);
        done = st.until ? await waitFor(st.until, st.timeout || 3000) : true;
      }
      if (st.key && st.hold) key(st.key, 'up');
      if (!done) {
        const names = new Set(['SystemMode', 'ESTOP', 'Power']);
        String(st.until).split('&&').forEach((p) => { const m = p.trim().match(/^([\w$@.]+)/); if (m) names.add(m[1]); });
        const snap = [...names].filter((n) => n in vars).map((n) => n + '=' + vars[n]).join(' ');
        return report(false, `${label} failed (${st.until} not reached after ${tries} tries). now: ${snap}`);
      }
    }
    report(true, 'done');
  }

  // --------------------------------------------------------------- commands --
  function command(m) {
    try {
      if (!m || typeof m !== 'object') return;
      if (m.t === 'key') key(m.code, m.action || 'tap', m.ms || (m.action === 'hold' ? 3000 : 80));
      else if (m.t === 'click') click(+m.x, +m.y);
      else if (m.t === 'macro') runMacro(String(m.name || 'macro'), Array.isArray(m.steps) ? m.steps : []);
      else if (m.t === 'release') { macroRun++; releaseAll(); }
      else if (m.t === 'ping') sendUp({ t: 'pong', id: m.id, ts: now(), sent: m.sent });
      else if (m.t === 'vars?') { if (state.vars) sendVars({}); if (boundsSig) sendUp({ t: 'bounds', bounds }); }
    } catch (e) { err('command', e); }
  }

  // ------------------------------------------------------------- messaging --
  function sendUp(m) { window.postMessage({ __rspl: 'up', m }, '*'); }
  window.addEventListener('message', (e) => {
    const d = e.data;
    if (!d || e.source !== window || typeof d.__rspl !== 'string') return;
    if (d.__rspl === 'down') command(d.m);
    else if (d.__rspl === 'link') {
      const was = state.linked;
      state.linked = !!d.linked;
      if (state.linked && !was) {   // the app just came up: give it the whole picture, then say hello on screen
        if (player) sendUp({ t: 'hello', v: VERSION, ua: navigator.userAgent });
        command({ t: 'vars?' });
        if (player) toast('Panel linked');
      }
      if (!state.linked && was) releaseAll();   // app gone: never leave a key held down in the sim
    }
  });

  // ------------------------------------------------------------------ toast --
  function toast(text) {
    try {
      const host = document.createElement('div');
      host.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483647;pointer-events:none';
      const root = host.attachShadow({ mode: 'closed' });
      root.innerHTML = '<div style="font:600 13px system-ui,sans-serif;color:#fff;background:#2f9e44;padding:8px 14px;border-radius:8px;box-shadow:0 2px 10px rgba(0,0,0,.3);transition:opacity .4s"></div>';
      root.firstChild.textContent = text;
      (document.body || document.documentElement).appendChild(host);
      setTimeout(() => { root.firstChild.style.opacity = '0'; }, 2600);
      setTimeout(() => host.remove(), 3100);
    } catch (e) { /* ignore */ }
  }
})();
