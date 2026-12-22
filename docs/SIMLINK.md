# Sim link (two-way, browser add-on)

The Ride Sims browser add-on reads the running sim's own state and talks to the companion:

```
sim (Ruffle) <-> add-on (bridge.js / background.js) <-> native host relay <-> 127.0.0.1:47811 <-> companion
```

* **Native host**: `com.foldedlettuce.ridesims_panel`. The companion registers it for the current user on
  every start (Chrome, Chromium, Brave, Edge, Firefox; Windows via HKCU). The browser starts the host itself,
  so the host is a relay (`python -m ridesims_panel.nmhost`, or the app binary when frozen: a browser launch
  is detected from the origin argument). It keeps retrying the companion every 2 s, so the app can start
  after the sim.
* **Up**: `hello`, `vars {changed, all, swf}`, `bounds`, `macro {name, ok, msg, ms}`, `native-hello` (relay).
* **Down**: `key {code, action}`, `click {x, y}`, `macro {name, steps}`, `release`, `ping`, `vars?`.

## Behaviour in the app

* **Profiles**: `ridesims_panel/sim_profiles/*.json`, picked by the `swf` the add-on reports. No profile:
  no reset macro, the panel lamp logic stays as it is.
* **Lamps**: each profile lamp rule (`estop`, `reset`, `restraints`, `dispatch`, optional `restraints_unlock`,
  `function`) drives its lamp bits (`on` / `flash` at the panel flash rate). Lamps a profile does not cover,
  and every lamp when the sim has not reported for 3 s, keep the normal panel logic.
* **Keys**: while the sim link is up, panel keys go through the add-on into the sim (no OS focus needed,
  "pause while this window is focused" is ignored). Otherwise the OS key injector is used as before.
* **Restart**: with a reset macro available, holding Restart for 1 s runs the sim's E-stop reset macro
  (power, R hold, MAINT, blocks, NORMAL, view). A short press sends the Restart key as a tap.
