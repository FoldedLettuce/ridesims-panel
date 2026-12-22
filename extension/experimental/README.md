# Experimental: panel straight from the browser (Web Serial)

Not loaded by the extension yet. `panel-core.js` is the companion's panel logic in JavaScript (inputs to sim keys,
dispatch on both buttons, the Restart hold, the two flash circuits, restraint lamps, heartbeat), and `serial.js` opens
the Leonardo over Web Serial (Chrome/Edge, Firefox 151+). With both wired into the page script, playing would need no
companion app at all. Needs a test with the real panel first. `node panel-core.test.js` runs the logic tests.
