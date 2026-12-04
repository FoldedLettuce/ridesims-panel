# RideSims Panel

A physical control panel for [ridesims.com](https://ridesims.com) (and other ride sims), built on an Arduino
Leonardo with a companion app for Windows and Linux.

Current version: **0.0.15**. Versions stay below 1.0 until the main release is final.

## How it works

- **Firmware** (`firmware/RideSimsPanel`) is deliberately dumb and never needs to change after the wiring is done. It reads the
  10 controls, drives the 7 button lamps, plays audio through a DFPlayer Mini, and runs the power-on sequence
  (panel-on tone + lamp test). That is all.
- **Companion app** (`companion/`) is where everything is configured. It turns control changes into keystrokes,
  runs the E-stop reset hold, drives the lamps, and stores one profile per ride.

Because all behavior lives in the companion, shipping a new feature means shipping a new `.exe`. You do not
reflash the Arduino. The only hard-coded thing is the pin wiring.

A few panel-level settings are stored on the Arduino itself (EEPROM) and set from the companion's
**Panel settings** section: power-on tone, lamp test length, debounce, volume at power-up, and which lamps
are steady or flashing when no companion is running. With no companion, the panel still powers on, plays the
tone, runs the lamp test, and then shows that standalone lamp pattern (default: E-stop lamp flashing). It
cannot send keystrokes without the companion.

## Install

Download **`RideSimsPanel-Setup-<version>.exe`** from the [Releases](../../releases) page and run it. It installs
for your user account only (no admin prompt), adds a Start menu entry (and optionally a desktop shortcut and
start-with-Windows), and shows up under Windows **Installed apps** so you can uninstall it normally. Profiles and
settings stay in `%APPDATA%\RideSimsPanel`. The uninstaller asks whether to delete them (default: keep).

An installed copy updates itself: it downloads the new Setup, runs it silently, and reopens. The loose
`RideSimsPanel-<version>.exe` is still attached to each release for people who want a portable copy.

### Linux (CachyOS and other distros)

Download **`RideSimsPanel-Linux-<version>.tar.gz`** from Releases, then:

```
tar -xzf RideSimsPanel-Linux-<version>.tar.gz
./RideSimsPanel-Linux-<version>/install.sh        # add --autostart to start it at login
```

It installs to `~/.local/opt/ridesims-panel` with an app menu entry. It asks for sudo once to add a udev rule, so
your user can create the virtual keyboard (`/dev/uinput`) and open the panel's serial port. Profiles live in
`~/.config/RideSimsPanel`. The in-app updater works the same as on Windows. Remove it with
`~/.local/opt/ridesims-panel/uninstall.sh` (`--purge` also deletes profiles). On Wayland the app runs through
XWayland so the virtual panel can stay on top without taking focus.

## Virtual panel (testing without hardware)

**View > Virtual panel** (Ctrl+Shift+V) opens an on-screen copy of the panel and uses it in place of the Arduino
until you close it. It behaves like the firmware (power-on lamp test, Restart to acknowledge, lamps, stored panel
settings) and shows which audio track would play. Hold the left mouse button to hold a button, right-click to keep
it held. It does not take keyboard focus, so keys go to whatever window you were using, such as the sim. While the
companion window is focused keys are paused as usual and the log shows what would have been sent.

## Companion app

- **Profiles** (one per ride) are listed down the left side with a search box (Ctrl+F), so a long list stays
  easy to get around: type part of a ride name, press Enter to open the first match. They are sorted by name
  (Ride 2 before Ride 10). You can create, duplicate, rename and delete them there, and right-click a ride for
  the same actions.
  - **Export all...** saves every profile into one file. **Import...** loads that file (or an older
    single-profile file, or several files at once) and asks what to do about rides that already exist: replace
    them, keep both, or skip them. Right-click a ride > *Export this profile only* for just one.
  - They save automatically to `%APPDATA%\RideSimsPanel\profiles` (Help > Open profiles and settings folder),
    which is separate from the program, so installing, updating, or uninstalling never touches them.
- **Theme:** dark by default. Switch under **View** (Dark mode / Light mode), and it is remembered.
- **Per control:** what it does when operated (hold the key while active, tap on activation, tap one key on and
  another off for switches, or nothing), the key or combo (type it or press **Rec**), and the lamp behavior
  (off, on, flashing, on while active, on while not active).
- **Hold then tap (buttons):** one key stays down the whole time the button is pushed, and a second key is
  tapped once when you let go (for example hold F, then tap L).
- **Selectors (Gates, Station):** each has a key for the **left** position and one for the **right** position,
  either tapped when you move to that side or held while the switch stays there.
- **Dispatch buttons:** keep them **separate** (each has its own binding) or **linked** as one binding, either
  triggered by either button or only when both are pressed together.
- **Dispatch held too long:** per profile, the dispatch lamps flash until you let go if a dispatch button is held
  past a set time. You choose whether it's on, how long before it starts, and the flash speed. Keys aren't affected.
- **Light show (display mode):** the **Light show** tab runs lamp patterns just to look cool. While it runs the
  controls are ignored and no keys are sent. A show is a looping list of steps, each with its own lit lamps and
  duration. Built in: Sequence fill (Function, Unlock, Restart, E-stop, L dispatch, Lock, R dispatch come on one
  by one, then all off), Chase, Bounce, Top and bottom, Alternate and Dispatch ready. Edit them or make your own,
  and preview on screen without the panel. The panel needs its key on and the lamp test acknowledged. Shows are
  saved in `lightshows.json` and included in **Export all...**.
- **Starter rides:** a new PC starts with the full ride list and light shows built in. Updating never
  overwrites a ride and never adds a duplicate; a PC that already has the list is left alone. Rides new in a
  later version are added once. **Rides > Add missing starter rides** brings back any you removed.
- **Light shows without the PC:** under **Light show > On the panel without the PC**, press **Save shows to
  panel** to store every show on the Arduino (needs firmware 0.0.5). With the companion closed, or the panel on
  a USB charger, turning the key on plays the show that was selected when you saved. The chosen button
  (Function by default) steps to the next show and the panel remembers it. With "Start right after key on"
  the Restart press is skipped when no PC app is there.
- **E-stop reset:** how long Restart must be held and the tone played while holding. Restart is always the reset button and E-stop is always E-stop. The Restart key stays down from the first moment Restart is pressed until it is
  released, and the panel's E-stop clears when the timer finishes, so one continuous hold is enough. Release
  early and it aborts and stops the tone.
- **E-stop lamps:** the E-stop lamp flashes while idle. Press E-stop and it goes solid. Release it and the
  E-stop lamp stays solid while Restart flashes. Hold Restart and Restart goes solid. Finish the hold and
  everything returns to normal.
- Keys are sent as hardware scancodes. If a sim runs as administrator, run the companion as administrator too.
- Keys are not sent while the companion window itself is focused (so you can test the panel without typing into
  the settings). Untick that if you want otherwise.

When the panel powers up and the lamp test is acknowledged, the companion syncs the current switch positions
to the sim, so the sim matches the gates and station selector from the first moment.

### Power-on sequence

Key on plays the startup tone and starts the lamp test: the Restart lamp alternates with all the other lamps.
Press **Restart** to acknowledge and the panel goes live. (Panel settings can switch this to a timed test.)

### Panel settings (stored on the Arduino)

A few panel-level settings live in the Arduino's EEPROM and are set from the **Panel settings** tab with
**Write to panel**: power-on tone, whether the lamp test waits for Restart, timed test length, flash speed,
debounce, volume at power-up, and which lamps are steady or flashing when no companion is running. With no
companion the panel still powers on, plays the tone, runs the lamp test, and then shows that standalone lamp
pattern (default: E-stop lamp flashing). It cannot send keystrokes without the companion.

### Updates

The app checks GitHub releases when it launches (turn that off under Help) and on **Help > Check for updates**.
If there is a newer version it asks, downloads it, verifies it, and restarts into it. An installed copy runs the
new Setup silently. A loose `.exe` is replaced by the new `.exe` next to it. This needs the repo (or at least its releases) to be **public**. If the app is
running from Python source instead of the `.exe`, it just opens the releases page.

If the app ever closes unexpectedly, look at `crash.log` in the profiles and settings folder.

## Build and release

Pushing to `main` builds the `.exe` in GitHub Actions and test-compiles the firmware. The first time a new version
number shows up, the workflow also publishes a **GitHub release** with both files, named with the version:

```
RideSimsPanel-Setup-0.0.6.exe     the installer (what most people want)
RideSimsPanel-0.0.6.exe           portable single exe
RideSimsPanel-Firmware-0.0.4.ino
```

To release: bump `__version__` in `companion/ridesims_panel/__init__.py`, commit, push to `main`. A version that
already has a release is skipped. Pushing a `v*` tag does the same and must match `__version__`.

The exe is unsigned, so Windows SmartScreen may warn the first time you download it in a browser (the in-app
updater does not trigger that).

## Flashing the firmware (once)

Close the companion app (and any serial monitor) first, since they hold the COM port. Then open
`firmware/RideSimsPanel/RideSimsPanel.ino` in the Arduino IDE, pick **Arduino Leonardo**, and upload.
Releases include the sketch as `RideSimsPanel-Firmware-<version>.ino`. The Arduino IDE will offer to put it in a
folder of the same name when you open it, which is fine. Wiring is in [docs/WIRING.md](docs/WIRING.md) and the
serial protocol in [docs/PROTOCOL.md](docs/PROTOCOL.md).

## Running from source

```
cd companion
pip install -r requirements-dev.txt
python -m ridesims_panel
python -m pytest
```

## Roadmap

- Browser extension for ridesims.com (Chrome and Firefox), possibly two-way
- 1.0 is the final main release
