"""Panel logic: turns input state from the firmware into key presses, lamps and audio.

No Qt in here so it can be unit tested. The UI calls on_state()/tick() and
supplies the send_line() callback that writes to the serial port.
"""

import time
from typing import Callable, Dict, List, Optional, Tuple

from .keys import KeySender
from .lightshow import LightShow
from .profiles import Binding, Profile
from .protocol import (
    DISPATCH_IDS, DISPATCH_LEFT, DISPATCH_RIGHT, ESTOP, INPUTS, INPUT_BY_ID,
    POWER, RESTART, PanelConfig,
)

HEARTBEAT_S = 1.0


class Engine:
    def __init__(
        self,
        sender: KeySender,
        send_line: Callable[[str], None],
        clock: Callable[[], float] = time.monotonic,
        log: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.sender = sender
        self._send_line = send_line
        self._clock = clock
        self._log = log or (lambda s: None)

        self.profile = Profile()
        self.output_enabled: Callable[[], bool] = lambda: True
        self.flash_s = 1.0                # time per flash phase, comes from the panel settings

        self.connected = False
        self.mask = 0
        self.fw_ready = False
        self.live = False                 # powered and startup sequence finished

        self.estop_latched = False        # e-stop was hit and has not been reset yet
        self._restart_consumed = False    # current restart press belongs to the reset hold
        self._reset_start: Optional[float] = None
        self._reset_done = False
        self._reset_key = ""              # key currently held for the reset hold

        self._disp_since: Dict[str, float] = {}   # when each dispatch button (or the "linked" pair) went down
        self._tap_releases: List[Tuple[float, str]] = []
        self._last_lamps: Optional[int] = None
        self._last_heartbeat = 0.0

        self.show: Optional[LightShow] = None   # running light show (display mode), else None
        self._show_start = 0.0

        # Sim link (see simlink.py). The window wires these up; the defaults keep today's behaviour.
        self.macro_available: Callable[[], bool] = lambda: False    # a reset macro can run right now
        self.run_reset_macro: Callable[[], bool] = lambda: False    # start it, True if it was sent
        self.lamp_override: Optional[Callable[[int, bool], int]] = None   # (mask, blink_on) -> mask
        self.macro_hold_s = 1.0           # hold Restart this long to run the reset macro
        self._macro_press: Optional[float] = None   # when Restart went down for a possible macro
        self._macro_fired = False

    # ------------------------------------------------------------ helpers --
    def log(self, text: str) -> None:
        self._log(text)

    def set_panel_config(self, cfg: PanelConfig) -> None:
        self.flash_s = max(0.1, cfg.flash_ms / 1000.0)

    def _bit(self, input_id: str) -> bool:
        return bool((self.mask >> INPUT_BY_ID[input_id].bit) & 1)

    @property
    def powered(self) -> bool:
        return self._bit("power_key")

    @property
    def linked(self) -> bool:
        return self.profile.dispatch_mode != "separate"

    def _dispatch_active(self, mask: int) -> bool:
        left = bool(mask >> DISPATCH_LEFT.bit & 1)
        right = bool(mask >> DISPATCH_RIGHT.bit & 1)
        return (left and right) if self.profile.dispatch_mode == "both" else (left or right)

    def _track_dispatch(self, old: int, new: int) -> None:
        """Remember when each dispatch button went down so a too-long hold can be flagged."""
        now = self._clock()
        for d in (DISPATCH_LEFT, DISPATCH_RIGHT):
            was, is_ = bool(old >> d.bit & 1), bool(new >> d.bit & 1)
            if is_ and not was:
                self._disp_since[d.id] = now
            elif not is_:
                self._disp_since.pop(d.id, None)
        if self.linked:
            was, is_ = self._dispatch_active(old), self._dispatch_active(new)
            if is_ and not was:
                self._disp_since["linked"] = now
            elif not is_:
                self._disp_since.pop("linked", None)

    def _reset_dispatch_timers(self) -> None:
        """Start counting from now for whatever is held at this moment (profile change, panel ready)."""
        self._disp_since.clear()
        self._track_dispatch(0, self.mask)

    def _dispatch_held_too_long(self, input_id: str) -> bool:
        w = self.profile.dispatch_warn
        if not w.enabled:
            return False
        since = self._disp_since.get("linked" if self.linked else input_id)
        return since is not None and self._clock() - since >= w.after_ms / 1000.0

    @property
    def reset_progress(self) -> Optional[float]:
        """0..1 while the restart button is being held for an e-stop reset, else None."""
        if self._macro_press is not None:
            return 1.0 if self._macro_fired else min(1.0, (self._clock() - self._macro_press) / self.macro_hold_s)
        if self._reset_start is None:
            return None
        if self._reset_done:
            return 1.0
        total = self.profile.estop_reset.hold_ms / 1000.0
        return min(1.0, (self._clock() - self._reset_start) / total)

    def _reset_hold_key(self) -> str:
        """Restart is always the reset button, so the Restart binding's key is held for the whole press."""
        return self.profile.bindings[RESTART.id].key

    def _can_send(self) -> bool:
        return self.show is None and self.output_enabled()   # display mode never types

    def _press(self, combo: str) -> None:
        if not combo:
            return
        if not self._can_send():
            self._log_unsent(combo)
        elif self.sender.press(combo):
            self.log(f"key down  {combo}")

    def _log_unsent(self, combo: str) -> None:
        if self.show is None:
            self.log(f"not sent  {combo}  (key sending is off or paused)")

    def _release(self, combo: str) -> None:
        if combo and combo in self.sender.held:
            self.sender.release(combo)
            self.log(f"key up    {combo}")

    def _tap(self, combo: str) -> None:
        if not combo:
            return
        if not self._can_send():
            self._log_unsent(combo)
        elif self.sender.press(combo):
            self.log(f"tap       {combo}")
            self._tap_releases.append((self._clock() + self.profile.tap_ms / 1000.0, combo))

    # --------------------------------------------------------- light show --
    def start_show(self, show: LightShow) -> None:
        """Display mode: the lamps follow the show and the controls do nothing."""
        if self.show is None:
            self.release_all()
            self._cancel_reset(stop_tone=True)
            self._restart_consumed = False
            self._disp_since.clear()
            self.log(f"light show started: {show.name}")
        self.show = show
        self._show_start = self._clock()
        self._last_lamps = None

    def update_show(self, show: LightShow) -> None:
        """Swap or edit the running show. Picking another show starts it from the top."""
        if self.show is None:
            return
        if show is not self.show:
            self.show = show
            self._show_start = self._clock()

    def stop_show(self) -> None:
        if self.show is None:
            return
        self.show = None
        self.log("light show stopped")
        self._last_lamps = None
        self._reset_dispatch_timers()
        self._sync_live_state()   # switches may have moved while keys were off

    @property
    def show_elapsed(self) -> float:
        return self._clock() - self._show_start

    # --------------------------------------------------------- connection --
    def set_profile(self, profile: Profile) -> None:
        self.release_all()
        self.profile = profile
        self._reset_dispatch_timers()
        if self.connected:
            self._send_line(f"V {profile.volume}")
            self._sync_live_state()
        self._last_lamps = None

    def on_connected(self) -> None:
        self.connected = True
        self.mask = 0
        self.fw_ready = False
        self.live = False
        self._disp_since.clear()
        self._last_lamps = None
        self._last_heartbeat = self._clock()
        self._send_line("?")
        self._send_line(f"V {self.profile.volume}")

    def on_disconnected(self) -> None:
        self.release_all()
        self.connected = False
        self._disp_since.clear()
        self.mask = 0
        self.fw_ready = False
        self.live = False
        self.estop_latched = False
        self._cancel_reset(stop_tone=False)
        self._macro_press = None

    def release_all(self) -> None:
        self.sender.release_all()
        self._tap_releases.clear()

    # -------------------------------------------------------------- state --
    def on_state(self, mask: int, ready: bool) -> None:
        old = self.mask
        self.mask = mask
        self.fw_ready = ready
        changed = old ^ mask
        if self.show is not None:
            powered_on = bool(mask >> POWER.bit & 1)
            live = powered_on and ready
            if live and not self.live:
                self._show_start = self._clock()   # start from the first step on the panel
            if not powered_on:
                self.estop_latched = False
            self.live = live
            return
        self._track_dispatch(old, mask)

        # power key edge is always reported, even during startup
        pbit = 1 << POWER.bit
        if changed & pbit:
            self._edge(POWER.id, bool(mask & pbit))

        powered = bool(mask & pbit)
        live = powered and ready
        if live and not self.live:
            self.live = True
            self.log("panel ready")
            self._reset_dispatch_timers()
            self._sync_live_state()
            return
        if not live and self.live:
            self.live = False
            self.log("panel off")
            self._disp_since.clear()
            self.release_all()
            self.estop_latched = False
            self._cancel_reset(stop_tone=False)
            self._macro_press = None
            return
        if not live:
            return

        for inp in INPUTS:
            if inp.id == POWER.id:
                continue
            if self.linked and inp.id in DISPATCH_IDS:
                continue
            if changed & (1 << inp.bit):
                self._edge(inp.id, bool(mask & (1 << inp.bit)))

        if self.linked:
            new, prev = self._dispatch_active(mask), self._dispatch_active(old)
            if new != prev:
                self.log(f"Dispatch (linked): {'ACTIVE' if new else 'inactive'}")
                self._apply_binding(self.profile.dispatch, new)

    def _sync_live_state(self) -> None:
        """Called when the panel becomes ready: make the sim match the current switch positions."""
        if not self.live:
            return
        if self._bit("estop"):
            self.estop_latched = True
        for inp in INPUTS:
            if inp.id == POWER.id:
                continue
            if self.linked and inp.id in DISPATCH_IDS:
                continue
            self._sync_binding(self.profile.bindings[inp.id], self._bit(inp.id))
        if self.linked:
            self._sync_binding(self.profile.dispatch, self._dispatch_active(self.mask))

    def _sync_binding(self, b: Binding, active: bool) -> None:
        if b.mode in ("hold", "hold_then_tap") and active:
            self._press(b.key)
        elif b.mode == "tap_both":
            self._tap(b.key if active else b.key2)
        elif b.mode == "hold_both":
            self._press_once(b.key if active else b.key2)

    def _press_once(self, combo: str) -> None:
        if combo not in self.sender.held:
            self._press(combo)

    def _keep_positions_held(self) -> None:
        """Position keys come back by themselves after a pause or an edit released everything."""
        if not self.live or not self._can_send():
            return
        for inp in INPUTS:
            b = self.profile.bindings[inp.id]
            if b.mode == "hold_both":
                self._press_once(b.key if self._bit(inp.id) else b.key2)

    # -------------------------------------------------------------- edges --
    def _apply_binding(self, b: Binding, active: bool) -> None:
        if b.mode == "hold":
            if active:
                self._press(b.key)
            else:
                self._release(b.key)
        elif b.mode == "tap":
            if active:
                self._tap(b.key)
        elif b.mode == "tap_both":
            self._tap(b.key if active else b.key2)
        elif b.mode == "hold_then_tap":
            if active:
                self._press(b.key)
            else:
                self._release(b.key)
                self._tap(b.key2)
        elif b.mode == "hold_both":
            self._release(b.key2 if active else b.key)
            self._press_once(b.key if active else b.key2)

    def _edge(self, input_id: str, active: bool) -> None:
        name = INPUT_BY_ID[input_id].label
        self.log(f"{name}: {'ACTIVE' if active else 'inactive'}")

        if input_id == ESTOP.id:
            if active:
                self.estop_latched = True
                self._cancel_reset(stop_tone=True)
        if input_id == RESTART.id and self._handle_restart_for_macro(active):
            return
        if input_id == RESTART.id and self._handle_restart_for_reset(active):
            return
        self._apply_binding(self.profile.bindings[input_id], active)

    # ---------------------------------------------------- sim reset macro --
    def _handle_restart_for_macro(self, active: bool) -> bool:
        """With a sim profile that has a reset macro: hold Restart to run it, a short press is a normal press."""
        if active:
            if not self.live or not self.macro_available():
                return False
            self._macro_press = self._clock()
            self._macro_fired = False
            return True
        if self._macro_press is None:
            return False
        fired, self._macro_press = self._macro_fired, None
        self._macro_fired = False
        if not fired:
            b = self.profile.bindings[RESTART.id]
            if b.mode in ("hold", "tap", "hold_then_tap"):
                self._tap(b.key)        # short press: the Restart key, same as before
            else:
                self._apply_binding(b, True)
                self._apply_binding(b, False)
        return True

    def _tick_macro(self, now: float) -> None:
        if self._macro_press is None or self._macro_fired:
            return
        if now - self._macro_press < self.macro_hold_s:
            return
        self._macro_fired = True
        if self._bit("estop"):
            self.log("sim reset not started, the panel e-stop is still pressed")
            return
        if self.run_reset_macro():
            self.estop_latched = False
            self._send_line(f"P {self.profile.estop_reset.tone}")
            self.log("Restart held: sim reset macro started")
        else:
            self.log("Restart held: sim reset macro not available")

    # ------------------------------------------------------- e-stop reset --
    def _handle_restart_for_reset(self, active: bool) -> bool:
        """Returns True if the restart edge was consumed by the e-stop reset logic."""
        er = self.profile.estop_reset
        if active:
            if not self.live or not self.estop_latched:
                return False
            self._restart_consumed = True
            if self._bit("estop"):
                self.log("restart ignored, e-stop is still pressed")
                return True
            self._reset_start = self._clock()
            self._reset_done = False
            self._reset_key = self._reset_hold_key()
            self._press(self._reset_key)
            self._send_line(f"P {er.tone}")
            self.log(f"e-stop reset: hold for {er.hold_ms / 1000:.1f}s")
            return True

        if self._restart_consumed:
            self._restart_consumed = False
            was_done = self._reset_done
            self._release(self._reset_key)
            self._reset_key = ""
            if self._reset_start is not None and not was_done:
                self.log("e-stop reset aborted, released too early")
                self._send_line("X")
            self._reset_start = None
            self._reset_done = False
            return True
        return False

    def _cancel_reset(self, stop_tone: bool) -> None:
        if self._reset_start is not None:
            self._release(self._reset_key)
            self._reset_key = ""
            if stop_tone and not self._reset_done:
                self._send_line("X")
        self._reset_start = None
        self._reset_done = False

    # --------------------------------------------------------------- lamps --
    def _lamp_mask(self) -> int:
        if not self.live:
            return 0
        if self.show is not None:
            return self.show.mask_at(self.show_elapsed)
        blink_on = int(self._clock() / self.flash_s) % 2 == 0
        linked = self.linked
        dispatch_active = self._dispatch_active(self.mask)
        mask = 0
        for inp in INPUTS:
            if inp.lamp_bit is None:
                continue
            if linked and inp.id in DISPATCH_IDS:
                b, active = self.profile.dispatch, dispatch_active
            else:
                b, active = self.profile.bindings[inp.id], self._bit(inp.id)
            on = {"off": False, "on": True, "flash": blink_on,
                  "active": active, "inactive": not active}[b.lamp]
            # E-stop sequence: pressed -> E-stop lamp solid. Released but not reset yet ->
            # E-stop lamp stays solid and Restart flashes. Holding Restart -> Restart solid.
            if inp.id == ESTOP.id and self.estop_latched and b.lamp != "off":
                on = True
            if inp.id == RESTART.id and self.estop_latched and not self._bit("estop"):
                on = True if self._reset_start is not None else blink_on
            # Dispatch held too long: flash this lamp (fast) until the button is let go.
            if inp.id in DISPATCH_IDS and self._dispatch_held_too_long(inp.id):
                warn_s = self.profile.dispatch_warn.flash_ms / 1000.0
                on = int(self._clock() / warn_s) % 2 == 0
            if on:
                mask |= 1 << inp.lamp_bit
        if self.lamp_override is not None:
            mask = self.lamp_override(mask, blink_on)   # lamps the sim profile covers follow the sim
        return mask

    # ---------------------------------------------------------------- tick --
    def tick(self) -> None:
        now = self._clock()

        # taps
        if self._tap_releases:
            due = [t for t in self._tap_releases if t[0] <= now]
            self._tap_releases = [t for t in self._tap_releases if t[0] > now]
            for _, combo in due:
                self._release(combo)

        self._tick_macro(now)

        # reset hold progress
        if self._reset_start is not None and not self._reset_done:
            if now - self._reset_start >= self.profile.estop_reset.hold_ms / 1000.0:
                self._reset_done = True
                self.estop_latched = False
                self.log("e-stop reset complete, keep holding Restart to restart the sim")

        # output gate closed: never leave keys stuck down
        if self.sender.held and not self._can_send():
            self.sender.release_all()
        self._keep_positions_held()

        if not self.connected:
            return

        lamps = self._lamp_mask()
        if lamps != self._last_lamps:
            self._last_lamps = lamps
            self._send_line(f"L {lamps:X}")

        if now - self._last_heartbeat >= HEARTBEAT_S:
            self._last_heartbeat = now
            self._send_line("H")
