// Ride Sims Panel Link - pure helpers (no DOM). Loaded into the page before bridge.js, and required by the
// node tests in test/. Everything that can be checked without a browser lives here.
(function (root) {
  'use strict';
  const STAGE_W = 920, STAGE_H = 550;   // every Ride Sims sim uses this stage size

  // ------------------------------------------------------------- SWF reporter --
  // A tiny AS2 DoAction added to frame 1 of the sim (built by tools/reporter.py in the recon kit). Every
  // 100 ms it walks _root and, when anything changed, calls fscommand("rsr", "Name=value;..."); once a
  // second it sends fscommand("rsrb", "path#=xMin,yMin,xMax,yMax;...") with where each named clip sits.
  // It only reads: it never writes a sim variable. AS3 sims are left untouched.
  const REPORTER_TAG = '3f0379060000960900005f676c6f62616c001c960d00005f5f7273724e0007000000004f960900005f676c6f62616c001c960c00005f5f72737257616c6b42009b0b000003006f0070006400d00196050000730000003c960300006f001c554c96010002499d0200ab01960300006b004d3c960600007600006f001c960300006b001c4e3c9603000076001c44960b00006d6f766965636c69700049129d0200bdff96120000696e7374616e6365000701000000006b001c96090000696e6465784f6600529605000700000000499d02008cff9603000076001c960a00005f76697369626c65004e129d020071ff960a00006200005f726f6f74001c96080007010000000076001c960b0000676574426f756e647300523c9606000073000073001c9603000070001c47960300006b001c4796040000233d00479603000062001c96060000784d696e004e47960300002c00479603000062001c96060000794d696e004e47960300002c00479603000062001c96060000784d6178004e47960300002c00479603000062001c96060000794d6178004e47960300003b00471d9603000064001c960500070600000048129d0200aafe9606000073000073001c9603000064001c9605000701000000479603000070001c960300006b001c47960300002e00479603000076001c960e000703000000005f676c6f62616c001c960c00005f5f72737257616c6b420052471d9902004afe179603000073001c3e4f960900005f676c6f62616c001c960d00005f5f727372426f756e6473009b0500000000b100960900005f676c6f62616c001c961100005f5f7273724e00005f676c6f62616c001c960800005f5f7273724e004e9605000701000000474f960900005f676c6f62616c001c960800005f5f7273724e004e960500070a0000003f960500070100000049129d02004800961e00004653436f6d6d616e643a727372620007000000000000005f726f6f74001c960e000703000000005f676c6f62616c001c960c00005f5f72737257616c6b4200529a0100004f960e000764000000005f676c6f62616c001c960d00005f5f727372426f756e6473004e961200070200000000736574496e74657276616c003d17960900005f676c6f62616c001c960d00005f5f7273724c6173740000004f960900005f676c6f62616c001c960b00005f5f72737257616c6b009b0b000003006f0070006400100296050000730000003c960300006f001c554c96010002499d0200eb01960300006b004d3c960600007600006f001c960300006b001c4e3c9606000074000076001c443c9603000074001c960b00006d6f766965636c69700049129d0200100196120000696e7374616e6365000701000000006b001c96090000696e6465784f6600529605000700000000499d020081ff96080007010000000076001c960e00005f746f74616c6672616d6573004e48129d020045009606000073000073001c9603000070001c47960300006b001c4796040000403d00479603000076001c960f00005f63757272656e746672616d65004e47960300003b00471d9603000064001c960500070000000049129d020001ff9606000073000073001c9603000064001c9605000701000000479603000070001c960300006b001c47960300002e00479603000076001c960e000703000000005f676c6f62616c001c960b00005f5f72737257616c6b0052471d990200a2fe9603000064001c960500070000000049129d02008cfe9603000074001c960800006e756d62657200499603000074001c96090000626f6f6c65616e0049119603000074001c96080000737472696e6700499603000076001c1496050007280000000f1011129d020038fe9606000073000073001c960300006b001c47960300003d00479603000076001c47960300003b00471d9902000afe179603000073001c3e4f960900005f676c6f62616c001c960b00005f5f7273725469636b009b05000000009a0096110000730007000000000000005f726f6f74001c960e000703000000005f676c6f62616c001c960b00005f5f72737257616c6b00523c9603000073001c960900005f676c6f62616c001c960b00005f5f7273724c617374004e499d02003a00960900005f676c6f62616c001c960e00005f5f7273724c617374000073001c4f961200004653436f6d6d616e643a727372000073001c9a0100004f960e000764000000005f676c6f62616c001c960b00005f5f7273725469636b004e961200070200000000736574496e74657276616c003d1700';
  function hexBytes(h) { const o = new Uint8Array(h.length / 2); for (let i = 0; i < o.length; i++) o[i] = parseInt(h.substr(i * 2, 2), 16); return o; }

  // inflate(Uint8Array) -> Promise<Uint8Array|ArrayBuffer>, used for compressed (CWS) files
  async function patchSwf(buf, inflate) {
    let u8 = new Uint8Array(buf);
    const sig = String.fromCharCode(u8[0], u8[1], u8[2]);
    if (sig === 'CWS') {
      const body = new Uint8Array(await inflate(u8.subarray(8)));
      const b = new Uint8Array(8 + body.length); b.set(u8.subarray(0, 8)); b.set(body, 8); u8 = b;
    } else if (sig !== 'FWS') return { status: 'skipped: ' + sig + ' file' };
    if (u8[3] < 6) return { status: 'skipped: SWF v' + u8[3] };
    let p = 8 + Math.ceil((5 + (u8[8] >> 3) * 4) / 8) + 4;
    for (;;) {   // insert after FileAttributes / SetBackgroundColor / Metadata / ScriptLimits
      if (p + 2 > u8.length) return { status: 'skipped: no frame 1' };
      const h = u8[p] | (u8[p + 1] << 8), code = h >> 6; let ln = h & 0x3f, hl = 2;
      if (ln === 0x3f) { ln = (u8[p + 2] | (u8[p + 3] << 8) | (u8[p + 4] << 16) | (u8[p + 5] << 24)) >>> 0; hl = 6; }
      if (code === 69 && (u8[p + hl] & 0x08)) return { status: 'skipped: AS3 sim' };
      if (code === 69 || code === 9 || code === 77 || code === 65) { p += hl + ln; continue; }
      break;
    }
    const ins = hexBytes(REPORTER_TAG);
    const out = new Uint8Array(u8.length + ins.length);
    out.set(u8.subarray(0, p)); out.set(ins, p); out.set(u8.subarray(p), p + ins.length);
    out[0] = 0x46;   // 'F': written back uncompressed
    const n = out.length; out[4] = n & 255; out[5] = (n >> 8) & 255; out[6] = (n >> 16) & 255; out[7] = (n >>> 24) & 255;
    return { status: 'injected', buf: out.buffer };
  }

  // ------------------------------------------------------------ sim messages --
  function parseVars(str) {
    const cur = {};
    for (const kv of String(str).split(';')) { const i = kv.indexOf('='); if (i > 0) cur[kv.slice(0, i)] = kv.slice(i + 1); }
    return cur;
  }
  function parseBounds(str) {
    const out = {};
    for (const kv of String(str).split(';')) {
      const i = kv.indexOf('#='); if (i <= 0) continue;
      const n = kv.slice(i + 2).split(',').map(Number);
      if (n.length === 4 && n.every(isFinite) && n[2] > n[0] && n[3] > n[1]) out[kv.slice(0, i)] = n.map((x) => Math.round(x * 10) / 10);
    }
    return out;
  }
  // Changes worth telling the companion about right away: skips loader noise and anything that changes on
  // almost every tick (animations, timers). The full state still goes up once a second as a heartbeat.
  const NOISE = /^($version|percent_output|bytes_output|AmbianceCounter|Name|SimName)$/;
  function makeVarFilter() {
    const churn = {};
    return function (prev, cur, tNow) {
      const changed = {};
      for (const k in cur) if (prev[k] !== cur[k]) changed[k] = cur[k];
      for (const k in prev) if (!(k in cur)) changed[k] = null;
      for (const k in changed) { const h = (churn[k] = (churn[k] || []).filter((x) => tNow - x < 3000)); h.push(tNow); }
      const real = {};
      for (const k in changed) if (!NOISE.test(k) && churn[k].length <= 8) real[k] = changed[k];
      return real;
    };
  }

  // ------------------------------------------------------------- conditions --
  const onStage = (p) => !!(p && p[0] > 0 && p[0] < STAGE_W && p[1] > 0 && p[1] < STAGE_H);
  function boundsCenter(bounds, name) { const b = bounds[name]; return b ? [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] : null; }
  // "ESTOP==0 && SystemMode==2", "Layout@==$Layout@" (value saved earlier), "shown:Panel.X" / "hidden:Panel.X"
  function cond(expr, vars, bounds, saved) {
    return String(expr).split('&&').every((part) => {
      const sh = part.trim().match(/^(shown|hidden):([\w$.]+)$/);
      if (sh) { const on = onStage(boundsCenter(bounds || {}, sh[2])); return sh[1] === 'shown' ? on : !on; }
      const m = part.trim().match(/^([\w$@.]+)\s*(==|!=|>=|<=|>|<)\s*(.+)$/);
      if (!m) return false;
      const a = vars[m[1]]; let b = m[3].trim(); if (b[0] === '$') b = String((saved || {})[b.slice(1)]);
      if (a === undefined || a === null) return false;
      const na = parseFloat(a), nb = parseFloat(b), num = !isNaN(na) && !isNaN(nb);
      switch (m[2]) {
        case '==': return num ? na === nb : String(a) === b;
        case '!=': return num ? na !== nb : String(a) !== b;
        case '>': return na > nb; case '<': return na < nb; case '>=': return na >= nb; case '<=': return na <= nb;
      }
      return false;
    });
  }
  // {clip, at:[fx,fy], offset:[dx,dy] | offsets:[[dx,dy],...]}: a point on a named clip, null if off stage
  function relPoint(bounds, c, k = 0) {
    const b = bounds[c.clip]; if (!b) return null;
    const f = c.at || [0.5, 0.5], o = c.offsets ? c.offsets[k % c.offsets.length] : (c.offset || [0, 0]);
    const p = [b[0] + f[0] * (b[2] - b[0]) + o[0], b[1] + f[1] * (b[3] - b[1]) + o[1]];
    return onStage(p) ? p : null;
  }
  // each retry of a fixed-spot click moves a few stage px, in case the first spot is on the edge of the button
  const NUDGES = [[0, 0], [0, -5], [5, 0], [-5, 0], [0, 5], [0, -9]];

  // ------------------------------------------------------------------- keys --
  const KC = { Space: [' ', 32], Enter: ['Enter', 13], NumpadEnter: ['Enter', 13], Escape: ['Escape', 27], Tab: ['Tab', 9], Backspace: ['Backspace', 8],
    ArrowLeft: ['ArrowLeft', 37], ArrowUp: ['ArrowUp', 38], ArrowRight: ['ArrowRight', 39], ArrowDown: ['ArrowDown', 40],
    ShiftLeft: ['Shift', 16], ShiftRight: ['Shift', 16], ControlLeft: ['Control', 17], ControlRight: ['Control', 17], AltLeft: ['Alt', 18], AltRight: ['Alt', 18],
    Minus: ['-', 189], Equal: ['=', 187], Comma: [',', 188], Period: ['.', 190], Slash: ['/', 191], Semicolon: [';', 186], Quote: ["'", 222],
    BracketLeft: ['[', 219], BracketRight: [']', 221], Backslash: ['\\', 220], Backquote: ['`', 192],
    PageUp: ['PageUp', 33], PageDown: ['PageDown', 34], End: ['End', 35], Home: ['Home', 36], Insert: ['Insert', 45], Delete: ['Delete', 46] };
  const ALIAS = { space: 'Space', enter: 'Enter', return: 'Enter', esc: 'Escape', escape: 'Escape', tab: 'Tab', up: 'ArrowUp', down: 'ArrowDown',
    left: 'ArrowLeft', right: 'ArrowRight', shift: 'ShiftLeft', ctrl: 'ControlLeft', control: 'ControlLeft', alt: 'AltLeft', backspace: 'Backspace' };
  function normCode(s) {
    s = String(s == null ? '' : s).trim(); if (!s) return null;
    if (ALIAS[s.toLowerCase()]) return ALIAS[s.toLowerCase()];
    if (/^[a-z]$/i.test(s)) return 'Key' + s.toUpperCase();
    if (/^[0-9]$/.test(s)) return 'Digit' + s;
    if (/^f([1-9]|1[0-2])$/i.test(s)) return 'F' + s.slice(1);
    return s;
  }
  // KeyboardEvent.code -> [key, keyCode] (Flash reads keyCode)
  function keyInfo(code) {
    if (/^Key[A-Z]$/.test(code)) return [code.slice(3).toLowerCase(), code.charCodeAt(3)];
    if (/^Digit[0-9]$/.test(code)) return [code.slice(5), 48 + +code.slice(5)];
    if (/^Numpad[0-9]$/.test(code)) return [code.slice(6), 96 + +code.slice(6)];
    if (/^F([1-9]|1[0-2])$/.test(code)) return [code, 111 + +code.slice(1)];
    return KC[code] || [code, 0];
  }

  // ---------------------------------------------------------------- mapping --
  // Stage coords -> page (client) coords for a player drawn "showAll" (letterboxed) into its canvas.
  function mapping(stageW, stageH, canvasW, canvasH, rect) {
    const s = Math.min(canvasW / stageW, canvasH / stageH);
    return { s, ox: (canvasW - stageW * s) / 2, oy: (canvasH - stageH * s) / 2, rect, cssX: rect.width / canvasW, cssY: rect.height / canvasH };
  }
  const stageToClient = (mp, x, y) => [mp.rect.left + (mp.ox + x * mp.s) * mp.cssX, mp.rect.top + (mp.oy + y * mp.s) * mp.cssY];

  const api = { STAGE_W, STAGE_H, REPORTER_TAG, hexBytes, patchSwf, parseVars, parseBounds, makeVarFilter, onStage, boundsCenter, cond,
    relPoint, NUDGES, normCode, keyInfo, mapping, stageToClient };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.__RSPLcore = api;
})(typeof window !== 'undefined' ? window : this);
