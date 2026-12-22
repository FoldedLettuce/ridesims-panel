'use strict';
// Ride Sims panel driven straight from the browser (Web Serial), no companion app needed while playing.
// Pure logic, no DOM: the extension feeds it serial lines and sim state, it answers with serial lines and sim
// commands. Ports the companion's engine + simlink behaviour (docs/PROTOCOL.md, simlink.py).

const BIT = { power_key: 0, function: 1, restraints_unlock: 2, restart: 3, estop: 4, dispatch_left: 5, gates: 6,
              restraints_lock: 7, station: 8, dispatch_right: 9 };
const LAMP = { estop: 0, reset: 1, restraints_unlock: 2, function: 3, dispatch: [4, 5], restraints: 6 };
const KEYCODE = { S: 'KeyS', R: 'KeyR', Space: 'Space', Up: 'ArrowUp', Down: 'ArrowDown', Left: 'ArrowLeft', Right: 'ArrowRight' };
const STALE_MS = 3000;

function cond(expr, v, saved = {}) {
  return String(expr).split('&&').every((part) => {
    const m = part.trim().match(/^([\w$@.]+)\s*(==|!=|>=|<=|>|<)\s*(.+)$/);
    if (!m || !(m[1] in v)) return false;
    const a = String(v[m[1]]); let b = m[3].trim(); if (b[0] === '$') b = String(saved[b.slice(1)]);
    const na = parseFloat(a), nb = parseFloat(b), num = !isNaN(na) && !isNaN(nb);
    switch (m[2]) {
      case '==': return num ? na === nb : a === b;
      case '!=': return num ? na !== nb : a !== b;
      case '>': return na > nb; case '<': return na < nb; case '>=': return na >= nb; case '<=': return na <= nb;
    }
    return false;
  });
}

class PanelCore {
  // io: { send(line), key(code, down), macro(name, steps) -> Promise<{ok,msg}>, release(), log(text) }
  constructor(io, opts = {}) {
    this.io = io; this.now = opts.now || (() => Date.now());
    this.flashMs = opts.flashMs || 1000; this.dispatchBoth = opts.dispatchBoth !== false;
    this.mask = 0; this.ready = false; this.fw = null; this.profile = null;
    this.vars = {}; this.varsAt = -1e9; this.lastL = null; this.lastH = -1e9;
    this.reset = 'idle'; this.resetParts = null; this.held = new Set();
  }

  // ---------------------------------------------------------------- sim side --
  setProfile(p) { this.profile = p || null; }
  setVars(all) {
    this.vars = Object.assign({}, all); this.varsAt = this.now();
    if (this.reset === 'holding' && this.vars.ESTOP === '0') this._estopCleared();
  }
  simUp() { return this.now() - this.varsAt < STALE_MS; }
  _key(code, down) {
    if (!code) return;
    if (down) this.held.add(code); else this.held.delete(code);
    this.io.key(code, down);
  }
  _tap(code) { this._key(code, true); setTimeout(() => this._key(code, false), 80); }
  _profileKey(name, fallback) { const k = this.profile && this.profile.keys && this.profile.keys[name]; return KEYCODE[k || fallback] || null; }

  // ------------------------------------------------------------- panel side --
  onLine(line) {
    const p = String(line).trim().split(/\s+/);
    if (p[0] === 'HELLO') { this.fw = { protocol: p[2], version: p[3] }; this.io.send('?'); }
    else if (p[0] === 'S') this._state(parseInt(p[1], 16) || 0, p[2] === '1');
  }
  _bit(m, id) { return !!(m & (1 << BIT[id])); }
  _state(mask, ready) {
    const was = this.mask; this.mask = mask;
    if (!ready || !this._bit(mask, 'power_key')) {   // panel off or lamp test still running: nothing reaches the sim
      if (this.ready) this.releaseAll();
      this.ready = ready && this._bit(mask, 'power_key'); return;
    }
    if (!this.ready) { this.ready = true; return; }        // first state after the lamp test: just the baseline
    const first = false;
    const edge = (id) => { const a = this._bit(was, id), b = this._bit(mask, id); return first ? (b ? 1 : 0) : (a === b ? 0 : b ? 1 : -1); };
    const e = edge('estop'); if (e === 1) this._tap(this._profileKey('estop', 'S'));
    const r = edge('restart'); if (r) this._restart(r === 1);
    const dispatchOn = (m) => this.dispatchBoth ? this._bit(m, 'dispatch_left') && this._bit(m, 'dispatch_right')
                                                  : this._bit(m, 'dispatch_left') || this._bit(m, 'dispatch_right');
    if (dispatchOn(mask) !== dispatchOn(was) || first) {
      const code = this._profileKey('dispatch', 'Space');
      if (dispatchOn(mask)) this._key(code, true); else if (this.held.has(code)) this._key(code, false);
    }
    if (edge('restraints_unlock') === 1) this._tap(this._profileKey('restraints_open', 'Up'));
    if (edge('restraints_lock') === 1) this._tap(this._profileKey('restraints_close', 'Down'));
    const g = edge('gates'); if (g) this._tap(this._profileKey(g === 1 ? 'gates_open' : 'gates_close', g === 1 ? 'Right' : 'Left'));
  }
  releaseAll() { for (const c of [...this.held]) this._key(c, false); this.io.release && this.io.release(); }

  // ----------------------------------------------------------- restart / reset --
  // Like a person on the sim's reset key: down while Restart is held, the reset stops if let go before the
  // E-stop clears, and once it has cleared the rest of the profile's reset finishes by itself.
  _split() {
    const steps = (this.profile && this.profile.macros && this.profile.macros.reset) || [];
    const i = steps.findIndex((s) => s.key && s.hold && /ESTOP/.test(String(s.until || '')));
    return i < 0 ? null : [steps.slice(0, i), steps[i], steps.slice(i + 1)];
  }
  _restart(down) {
    const resetCode = this._profileKey('reset', 'R');
    if (down) {
      const parts = this.simUp() && this.vars.ESTOP === '1' && this._split();
      if (!parts) { this._key(resetCode, true); this.plainRestart = true; return; }
      this.resetParts = parts; this.io.send(`P ${this.tone || 2}`);
      if (parts[0].length) {
        this.reset = 'pre';
        this.io.macro('reset-pre', parts[0]).then((r) => {
          if (this.reset !== 'pre') return;
          if (r && r.ok) this._holdDown(); else { this.reset = 'idle'; this._log('reset failed: ' + (r && r.msg)); }
        });
      } else this._holdDown();
      return;
    }
    if (this.plainRestart) { this.plainRestart = false; this._key(resetCode, false); return; }
    if (this.reset === 'pre' || this.reset === 'holding') {
      const holding = this.reset === 'holding'; this.reset = 'idle';
      if (holding) this._key(this.resetCode, false); else this.io.release && this.io.release();
      this.io.send('X'); this._log('reset stopped: Restart let go before the E-stop cleared');
    }
  }
  _holdDown() { this.reset = 'holding'; this.resetCode = KEYCODE[String(this.resetParts[1].key)] || 'KeyR'; this._key(this.resetCode, true); }
  _estopCleared() {
    this._key(this.resetCode, false);
    const post = this.resetParts[2];
    if (!post.length) { this.reset = 'idle'; return; }
    this.reset = 'post';
    this.io.macro('reset-post', post).then((r) => { this.reset = 'idle'; this._log('reset ' + (r && r.ok ? 'done' : 'failed: ' + (r && r.msg))); });
  }
  _log(t) { this.io.log && this.io.log(t); }

  // ------------------------------------------------------------------- lamps --
  lampStates() {
    if (!this.profile || !this.simUp()) return null;
    const out = {};
    for (const [name, rule] of Object.entries(this.profile.lamps || {})) {
      if (!(name in LAMP)) continue;
      out[name] = rule.flash && cond(rule.flash, this.vars) ? 'flash' : rule.on && cond(rule.on, this.vars) ? 'on' : 'off';
    }
    return out;
  }
  lampMask() {
    const t = this.now(), blink = Math.floor(t / this.flashMs) % 2 === 0, fast = Math.floor(t / (this.flashMs / 3)) % 2 === 0;
    const st = this.lampStates();
    if (!st) return blink ? 1 << LAMP.estop : 0;            // no sim: e-stop lamp flashing, like the panel's idle pattern
    const estopped = st.estop === 'flash';
    if (st.estop === 'off' && Object.entries(st).some(([n, s]) => n !== 'estop' && s === 'flash')) st.estop = 'flash';
    let mask = 0;
    for (const [name, s] of Object.entries(st)) {
      let phase = name === 'estop' ? !blink : blink;
      if (estopped && (name === 'estop' || name === 'reset')) phase = name === 'reset' ? fast : !fast;
      let on = s === 'on' || (s === 'flash' && phase);
      if (name === 'estop' && this._bit(this.mask, 'estop')) on = true;
      if (on) for (const b of [].concat(LAMP[name])) mask |= 1 << b;
    }
    return mask;
  }

  // Call about every 50 ms: heartbeat, lamps.
  tick() {
    const t = this.now();
    if (t - this.lastH >= 1000) { this.io.send('H'); this.lastH = t; }
    if (!this.ready) return;
    const L = this.lampMask();
    if (L !== this.lastL) { this.io.send('L ' + L.toString(16)); this.lastL = L; }
  }
}

if (typeof module !== 'undefined') module.exports = { PanelCore, cond, BIT, LAMP };
