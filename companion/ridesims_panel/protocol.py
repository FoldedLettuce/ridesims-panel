"""Panel layout and serial protocol (see docs/PROTOCOL.md)."""

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class InputDef:
    id: str            # key used in profile files, never rename
    label: str         # shown in the UI
    bit: int           # bit position in the firmware S mask
    kind: str          # "button", "switch", "estop", "power"
    lamp_bit: Optional[int] = None   # bit in the firmware L mask, None = no lamp


# Order matches the firmware. Do not reorder bits.
INPUTS = [
    InputDef("power_key",         "Power key",          0, "power"),
    InputDef("function",          "Function (white)",   1, "button", 3),
    InputDef("restraints_unlock", "Restraints unlock",  2, "button", 2),
    InputDef("restart",           "Restart (blue)",     3, "button", 1),
    InputDef("estop",             "E-stop",             4, "estop",  0),
    InputDef("dispatch_left",     "Dispatch left",      5, "button", 4),
    InputDef("gates",             "Gates selector",     6, "switch"),
    InputDef("restraints_lock",   "Restraints lock",    7, "button", 6),
    InputDef("station",           "Station selector",   8, "switch"),
    InputDef("dispatch_right",    "Dispatch right",     9, "button", 5),
]

INPUT_BY_ID = {i.id: i for i in INPUTS}

POWER = INPUT_BY_ID["power_key"]
ESTOP = INPUT_BY_ID["estop"]
DISPATCH_LEFT = INPUT_BY_ID["dispatch_left"]
DISPATCH_RIGHT = INPUT_BY_ID["dispatch_right"]
DISPATCH_IDS = (DISPATCH_LEFT.id, DISPATCH_RIGHT.id)
RESTART = INPUT_BY_ID["restart"]

# Selectors as seen from the front: (left, right), each (position label, binding field).
# "key" goes with the closed contact, "key2" with the open one (see docs/WIRING.md).
SWITCH_SIDES = {
    "gates": (("CLOSE", "key2"), ("OPEN", "key")),
    "station": (("2", "key"), ("1", "key2")),
}


@dataclass
class PanelConfig:
    """Panel-level settings stored in the Arduino's EEPROM (not per profile)."""
    startup_track: int = 1
    lamp_test_ms: int = 2500
    debounce_ms: int = 25
    volume: int = 20
    idle_on: int = 0        # lamp bits steady on when no companion is connected
    idle_flash: int = 0x01  # lamp bits flashing when no companion is connected (e-stop)
    flash_ms: int = 1000    # time per flash phase (on, then off)
    ack_required: int = 1   # 1 = lamp test runs until Restart is pressed

    def to_line(self) -> str:
        return (f"C {self.startup_track} {self.lamp_test_ms} {self.debounce_ms} "
                f"{self.volume} {self.idle_on:X} {self.idle_flash:X} {self.flash_ms} {int(self.ack_required)}")


@dataclass
class PanelShows:
    """What the panel reports about the light shows stored on it."""
    enabled: bool = False       # play them when no companion is connected
    current: int = 0
    button: int = 255           # input bit that steps to the next show, 255 = none
    auto_start: bool = True     # without a companion, no Restart press needed after power-on
    count: int = 0
    checksum: int = 0


# (lamp bit, label) sorted by bit, for the UI
LAMPS = sorted(((i.lamp_bit, i.label) for i in INPUTS if i.lamp_bit is not None))


def parse_line(line: str) -> Optional[Tuple]:
    """Parse one line from the firmware.

    Returns one of:
      ("hello", protocol:int, fw_version:str)
      ("state", mask:int, ready:bool)
      ("tracks", count:int)
      ("config", PanelConfig)
      ("shows", PanelShows)
      ("error", text:str)
    or None if the line is not understood.
    """
    line = line.strip()
    if not line:
        return None
    parts = line.split()
    try:
        if parts[0] == "HELLO" and len(parts) >= 4 and parts[1] == "RSP":
            return ("hello", int(parts[2]), parts[3])
        if parts[0] == "S" and len(parts) >= 3:
            return ("state", int(parts[1], 16), parts[2] == "1")
        if parts[0] == "C" and len(parts) >= 9:
            return ("config", PanelConfig(
                startup_track=int(parts[1]), lamp_test_ms=int(parts[2]),
                debounce_ms=int(parts[3]), volume=int(parts[4]),
                idle_on=int(parts[5], 16), idle_flash=int(parts[6], 16),
                flash_ms=int(parts[7]), ack_required=1 if int(parts[8]) else 0))
        if parts[0] == "SI" and len(parts) >= 7:
            return ("shows", PanelShows(
                enabled=parts[1] == "1", current=int(parts[2]), button=int(parts[3]),
                auto_start=parts[4] == "1", count=int(parts[5]), checksum=int(parts[6], 16)))
        if parts[0] == "T" and len(parts) >= 2:
            return ("tracks", int(parts[1]))
        if parts[0] == "E":
            return ("error", " ".join(parts[1:]))
    except ValueError:
        return None
    return None
