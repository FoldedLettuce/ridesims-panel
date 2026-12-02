"""A software stand-in for the Arduino, for testing without the physical panel.

Mirrors firmware/RideSimsPanel/RideSimsPanel.ino and speaks the same protocol lines, and has the same
signals and methods as link.PanelLink so the rest of the app cannot tell the difference. No widgets here.
"""

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QObject, Signal

from . import PROTOCOL_VERSION
from .protocol import INPUT_BY_ID, PanelConfig, parse_line

PORT_NAME = "virtual panel"
TRACKS = 3
HEARTBEAT_TIMEOUT_S = 4.0
LAMP_ALL = 0x7F
RESTART_LAMP = 1 << INPUT_BY_ID["restart"].lamp_bit
POWER_BIT = 1 << INPUT_BY_ID["power_key"].bit
RESTART_BIT = 1 << INPUT_BY_ID["restart"].bit


class VirtualPanel(QObject):
    connected = Signal(str, int, str)
    disconnected = Signal()
    status = Signal(str)
    state = Signal(int, bool)
    tracks = Signal(int)
    config = Signal(object)
    firmware_error = Signal(str)
    audio = Signal(str)                 # what the DFPlayer would be doing

    def __init__(self, root: Optional[Path] = None, parent: Optional[QObject] = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(parent)
        self._clock = clock
        self._path = Path(root) / "virtual_panel.json" if root else None   # stands in for the EEPROM
        self.cfg = self._load_cfg()
        self.want_connection = False
        self.mask = 0                   # physical switch positions, kept while closed
        self.volume = self.cfg.volume
        self._queue: List[str] = []
        self._reset()

    def _reset(self) -> None:
        self.powered = False
        self.ready = False
        self.lamp_test = False
        self._test_start = 0.0
        self._masked = 0
        self._companion_lamps = 0
        self._heard = False
        self._last_heard = 0.0

    def _load_cfg(self) -> PanelConfig:
        try:
            return PanelConfig(**json.loads(self._path.read_text("utf-8")))
        except (AttributeError, OSError, ValueError, TypeError):
            return PanelConfig()

    # ---- the PanelLink interface
    @property
    def is_open(self) -> bool:
        return self.want_connection

    @property
    def is_ready(self) -> bool:
        return self.want_connection

    def start(self, port_name: str = "") -> None:
        if self.want_connection:
            return
        self.want_connection = True
        self._reset()
        self._queue.clear()
        self.volume = self.cfg.volume
        self.connected.emit(PORT_NAME, PROTOCOL_VERSION, "virtual")
        if self.mask & POWER_BIT:
            self._power_on()

    def stop(self) -> None:
        if not self.want_connection:
            return
        self.want_connection = False
        self._reset()
        self._queue.clear()
        self.disconnected.emit()

    def send(self, line: str) -> None:
        if not self.want_connection or not line:
            return
        if line[0] == "?":
            self._queue.append(self._config_line())
            self._send_state()
            self._queue.append(f"T {TRACKS}")
            return
        self._heard = True
        self._last_heard = self._clock()
        cmd, _, rest = line.partition(" ")
        if cmd == "C":
            self._set_config(line)
        elif cmd == "LT":
            if self.powered:
                self._start_lamp_test()
                self._send_state()
        elif cmd == "L":
            self._companion_lamps = int(rest, 16) & LAMP_ALL
        elif cmd == "P":
            self.audio.emit(f"playing track {int(rest)}  (volume {self.volume})")
        elif cmd == "X":
            self.audio.emit("audio stopped")
        elif cmd == "V":
            self.volume = max(0, min(30, int(rest)))

    # ---- the physical controls
    def set_input(self, input_id: str, active: bool) -> None:
        bit = 1 << INPUT_BY_ID[input_id].bit
        if bool(self.mask & bit) == active:
            return
        self.mask = self.mask | bit if active else self.mask & ~bit
        if not self.want_connection:
            return
        if bit == POWER_BIT:
            if active:
                self._power_on()
            else:
                self._power_off()
            return
        if bit == RESTART_BIT:
            if not active:
                self._masked &= ~RESTART_BIT
            elif self.powered and self.lamp_test and self.cfg.ack_required:
                self._finish_lamp_test()
                self._masked |= RESTART_BIT      # the acknowledging press is hidden until released
        self._send_state()

    def is_active(self, input_id: str) -> bool:
        return bool(self.mask >> INPUT_BY_ID[input_id].bit & 1)

    # ---- firmware behaviour
    def _config_line(self) -> str:
        return self.cfg.to_line()

    def _set_config(self, line: str) -> None:
        msg = parse_line(line)
        if not msg:
            return
        c = msg[1]
        c.startup_track = max(1, min(255, c.startup_track))
        c.lamp_test_ms = max(0, min(10000, c.lamp_test_ms))
        c.debounce_ms = max(5, min(100, c.debounce_ms))
        c.volume = max(0, min(30, c.volume))
        c.flash_ms = max(100, min(5000, c.flash_ms))
        c.idle_on &= LAMP_ALL
        c.idle_flash &= LAMP_ALL
        self.cfg = c
        if self._path:
            try:
                self._path.write_text(json.dumps(asdict(c)), "utf-8")
            except OSError:
                pass
        self._queue.append(self._config_line())

    def _send_state(self) -> None:
        self._queue.append(f"S {self.mask & ~self._masked:X} {int(self.ready)}")

    def _power_on(self) -> None:
        self.powered = True
        self._masked = 0
        self.audio.emit(f"playing track {self.cfg.startup_track}  (power-on tone)")
        self._start_lamp_test()
        self._send_state()

    def _power_off(self) -> None:
        self.powered = self.ready = self.lamp_test = False
        self._masked = 0
        self.audio.emit("audio stopped")
        self._send_state()

    def _start_lamp_test(self) -> None:
        self.ready = False
        self.lamp_test = True
        self._test_start = self._clock()

    def _finish_lamp_test(self) -> None:
        self.lamp_test = False
        self.ready = True

    def lamp_mask(self) -> int:
        """What the seven lamps are doing right now."""
        if not self.want_connection or not self.powered:
            return 0
        since = self._test_start if self.lamp_test else 0.0
        first_phase = int((self._clock() - since) * 1000 / self.cfg.flash_ms) % 2 == 0
        if self.lamp_test:
            return RESTART_LAMP if first_phase else LAMP_ALL & ~RESTART_LAMP
        if not self.ready:
            return 0
        if self._heard:
            return self._companion_lamps
        return self.cfg.idle_on | (self.cfg.idle_flash if first_phase else 0)

    def tick(self) -> None:
        """Run timers and deliver queued messages. Called from the app's timer."""
        if not self.want_connection:
            return
        now = self._clock()
        if (self.powered and self.lamp_test and not self.cfg.ack_required
                and (now - self._test_start) * 1000 >= self.cfg.lamp_test_ms):
            self._finish_lamp_test()
            self._send_state()
        if self._heard and now - self._last_heard > HEARTBEAT_TIMEOUT_S:
            self._heard = False
            self._companion_lamps = 0
        pending, self._queue = self._queue, []
        for line in pending:
            msg = parse_line(line)
            if not msg or not self.want_connection:
                continue
            if msg[0] == "state":
                self.state.emit(msg[1], msg[2])
            elif msg[0] == "config":
                self.config.emit(msg[1])
            elif msg[0] == "tracks":
                self.tracks.emit(msg[1])
