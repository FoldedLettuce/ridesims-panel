'use strict';
// Web Serial transport for the panel (Chrome/Edge, Firefox 151+). Runs in the ridesims.com page.
// First time: connect() must come from a click (the browser shows its port picker). After that,
// reconnect() reopens the granted port with no prompt.
class PanelSerial {
  constructor(onLine, log = () => {}) { this.onLine = onLine; this.log = log; this.port = null; this.writer = null; }
  static supported() { return typeof navigator !== 'undefined' && 'serial' in navigator; }
  async connect() { const port = await navigator.serial.requestPort({ filters: [{ usbVendorId: 0x2341 }, { usbVendorId: 0x1b4f }] }); return this._open(port); }
  async reconnect() { const ports = await navigator.serial.getPorts(); if (!ports.length) return false; await this._open(ports[0]); return true; }
  async _open(port) {
    await port.open({ baudRate: 115200 });
    try { await port.setSignals({ dataTerminalReady: true }); } catch (e) {}   // the Leonardo only talks with DTR set
    this.port = port; this.writer = port.writable.getWriter();
    this._read(port); await this.send('?'); return true;
  }
  async _read(port) {
    const dec = new TextDecoder(); let buf = '';
    while (port.readable) {
      const reader = port.readable.getReader();
      try {
        for (;;) {
          const { value, done } = await reader.read(); if (done) break;
          buf += dec.decode(value, { stream: true });
          let i; while ((i = buf.indexOf('\n')) >= 0) { const line = buf.slice(0, i).replace(/\r$/, ''); buf = buf.slice(i + 1); if (line) this.onLine(line); }
        }
      } catch (e) { this.log('serial read: ' + e); break; } finally { reader.releaseLock(); }
    }
    this.port = null; this.writer = null; this.log('panel disconnected');
  }
  async send(line) { if (this.writer) await this.writer.write(new TextEncoder().encode(line + '\n')); }
}
if (typeof module !== 'undefined') module.exports = { PanelSerial };
