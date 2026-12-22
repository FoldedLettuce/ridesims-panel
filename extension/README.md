# Ride Sims Panel Link (browser extension)

Links a sim on ridesims.com to the RideSims Panel Companion app on the same PC, so the panel's lamps follow the
sim and the companion can press keys and buttons in it (including the full E-stop reset).

## What it does

- **Reads the sim's own state.** When a sim loads, the extension adds a small read-only reporter to the sim file
  in memory. Ten times a second the reporter passes the sim's state variables (E-stop, mode, gates, restraints,
  blocks, ...) to the extension. Once a second it also passes where each named part of the panel sits on screen.
  The reporter never changes the sim or anything on ridesims.com.
- **Sends that state to the companion.** It goes through the companion's native messaging link. The companion
  turns it into lamp states and decides when a reset can run.
- **Presses for the companion.** Panel buttons are typed straight into the sim, so the browser doesn't need to be
  the focused window (the companion's virtual panel can be clicked freely). The companion can also send clicks
  and whole sequences like the E-stop reset.

## Linking

Linking happens by itself. As soon as a ridesims.com tab has a sim open, the extension starts the companion's
link helper. It keeps retrying every 3 s while a sim tab is open, and closes the helper when the last sim tab
closes. It doesn't matter whether the app or the sim starts first.

The toolbar badge shows the state:

| Badge | Meaning |
|---|---|
| (none) | no sim open |
| **ON** (green) | linked to the companion |
| **OFF** (grey) | the companion app isn't running |
| **!** (red) | the link helper isn't set up: start the companion once, then restart the browser |

A small "Panel linked" note shows on the sim page for 3 s whenever the link comes up.

## Install (testing)

The companion registers its link helper every time it starts. Start it at least once before installing this.

- **Firefox:** `about:debugging` → This Firefox → **Load Temporary Add-on** → pick `manifest.json` in this
  folder. Firefox removes temporary add-ons when it closes, so load it again after every restart.
- **Chrome / Edge / Brave:** `chrome://extensions` → turn on Developer mode → **Load unpacked** → pick this
  folder.

This extension uses the same ID as the recon tool (`tools/` recon kit), so the companion's link helper accepts
both. Only load one of them at a time.

## Privacy

- It only runs on ridesims.com and only reads the sim.
- It only talks to the companion app on this PC, through the browser's native messaging. Nothing is sent
  anywhere else, and it keeps no data.
- Its only permission is native messaging, plus access to ridesims.com.

## Files

| File | Runs in | Job |
|---|---|---|
| `manifest.json` | | MV3 manifest |
| `core.js` | page | pure helpers: the reporter and file patch, conditions, key codes, stage mapping |
| `bridge.js` | page | hooks the sim file and Ruffle, sends state up, carries out keys, clicks and macros |
| `relay.js` | extension (isolated) | passes messages between the page and the background |
| `background.js` | extension | the native messaging link and the toolbar badge |
| `test/` | node | `node --test test/` (`bridge.test.js` needs `npm i jsdom`, and skips without it) |
