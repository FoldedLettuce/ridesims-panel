"""Light shows: lamp patterns for display mode. Pure data, no Qt.

A show is a list of steps. Each step says which lamps are lit and for how long,
and the show loops. All shows live in <data_dir>/lightshows.json.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import List

from .protocol import INPUT_BY_ID

# lamps in the order they sit on the panel: top row left to right, then bottom row
SHOW_LAMPS = ("function", "restraints_unlock", "restart", "estop",
              "dispatch_left", "restraints_lock", "dispatch_right")

MIN_MS, MAX_MS = 50, 60000
FILE_NAME = "lightshows.json"

# what fits in the Arduino's EEPROM (must match the firmware)
PANEL_BYTES = 954           # 1 byte per show + 3 bytes per step
PANEL_MAX_SHOWS = 32
PANEL_MAX_STEPS = 255       # per show
NO_BUTTON = 255


def mask_of(*ids: str) -> int:
    m = 0
    for i in ids:
        m |= 1 << INPUT_BY_ID[i].lamp_bit
    return m


ALL_LAMPS = mask_of(*SHOW_LAMPS)


def _clamp_ms(ms) -> int:
    return max(MIN_MS, min(MAX_MS, int(ms)))


@dataclass
class Step:
    lamps: int = 0     # lamp bits lit during this step, 0 = everything off
    ms: int = 400


@dataclass
class LightShow:
    name: str = "New show"
    steps: List[Step] = field(default_factory=lambda: [Step()])

    @property
    def total_ms(self) -> int:
        return sum(s.ms for s in self.steps)

    def step_at(self, elapsed_s: float) -> int:
        """Index of the step showing this long after the start (loops)."""
        total = self.total_ms
        if total <= 0:
            return 0
        t = int(round(elapsed_s * 1000)) % total
        for i, s in enumerate(self.steps):
            if t < s.ms:
                return i
            t -= s.ms
        return len(self.steps) - 1

    def mask_at(self, elapsed_s: float) -> int:
        return self.steps[self.step_at(elapsed_s)].lamps if self.steps else 0

    def to_dict(self) -> dict:
        # lamps are saved by name so files stay readable
        return {"name": self.name, "steps": [
            {"lamps": [i for i in SHOW_LAMPS if s.lamps & mask_of(i)], "ms": s.ms}
            for s in self.steps
        ]}

    @staticmethod
    def from_dict(d: dict) -> "LightShow":
        steps = [
            Step(mask_of(*[i for i in s.get("lamps", []) if i in SHOW_LAMPS]), _clamp_ms(s.get("ms", 400)))
            for s in d.get("steps", []) if isinstance(s, dict)
        ]
        return LightShow(str(d.get("name", "Imported show")), steps or [Step()])

    def copy(self) -> "LightShow":
        return LightShow.from_dict(self.to_dict())


def _fill(name: str, order, step_ms: int, full_ms: int, off_ms: int) -> LightShow:
    """Lamps come on one by one and stay on, then all go off."""
    steps, lit = [], 0
    for n, i in enumerate(order):
        lit |= mask_of(i)
        steps.append(Step(lit, full_ms if n == len(order) - 1 else step_ms))
    steps.append(Step(0, off_ms))
    return LightShow(name, steps)


def builtin_shows() -> List[LightShow]:
    sequence = ("function", "restraints_unlock", "restart", "estop",
                "dispatch_left", "restraints_lock", "dispatch_right")
    top = mask_of(*SHOW_LAMPS[:4])
    bottom = mask_of(*SHOW_LAMPS[4:])
    one = [mask_of(i) for i in sequence]
    odd = mask_of(*sequence[0::2])
    return [
        _fill("Sequence fill", sequence, 400, 1200, 600),
        LightShow("Chase", [Step(m, 150) for m in one]),
        LightShow("Bounce", [Step(m, 120) for m in one + one[-2:0:-1]]),
        LightShow("Top and bottom", [Step(top, 500), Step(bottom, 500)]),
        LightShow("Alternate", [Step(odd, 350), Step(ALL_LAMPS & ~odd, 350)]),
        LightShow("Dispatch ready", [
            Step(mask_of("dispatch_left", "dispatch_right"), 250), Step(0, 150),
            Step(mask_of("dispatch_left", "dispatch_right"), 250), Step(0, 150),
            Step(top | mask_of("restraints_lock"), 600), Step(0, 300),
        ]),
    ]


def panel_bytes(shows: List[LightShow]) -> int:
    return sum(1 + 3 * len(s.steps) for s in shows)


def panel_problem(shows: List[LightShow]) -> str:
    """Why these shows cannot be saved to the panel, or "" if they can."""
    if len(shows) > PANEL_MAX_SHOWS:
        return f"The panel holds {PANEL_MAX_SHOWS} shows, there are {len(shows)}."
    for s in shows:
        if len(s.steps) > PANEL_MAX_STEPS:
            return f"'{s.name}' has more than {PANEL_MAX_STEPS} steps."
    used = panel_bytes(shows)
    if used > PANEL_BYTES:
        return f"Too big for the panel ({used} of {PANEL_BYTES} bytes). Delete a show or some steps."
    return ""


def panel_checksum(shows: List[LightShow]) -> int:
    """Same sum the firmware reports, to tell whether the panel's copy matches the PC's."""
    data = [len(shows)]
    for s in shows:
        data.append(len(s.steps))
        for st in s.steps:
            data += (st.lamps, st.ms & 0xFF, st.ms >> 8)
    total = 0
    for b in data:
        total = (total * 31 + b) & 0xFFFF
    return total


def panel_lines(shows: List[LightShow], enabled: bool, current: int, button: int, auto_start: bool) -> List[str]:
    """Serial lines that store the shows on the panel."""
    lines = [f"SB {len(shows)}"]
    for s in shows:
        lines.append(f"SS {len(s.steps)}")
        lines += [f"SP {st.lamps:X} {st.ms}" for st in s.steps]
    lines.append(f"SE {int(enabled)} {current} {button} {int(auto_start)}")
    return lines


class ShowStore:
    def __init__(self, root: Path) -> None:
        self.path = Path(root) / FILE_NAME
        self.shows: List[LightShow] = []
        try:
            data = json.loads(self.path.read_text("utf-8"))
            self.shows = [LightShow.from_dict(d) for d in data["shows"] if isinstance(d, dict)]
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            # keep an unreadable file around instead of silently overwriting it
            if self.path.exists():
                self.path.replace(self.path.with_suffix(".json.bad"))
        if not self.shows:
            self.shows = builtin_shows()
            self.save()

    def save(self) -> None:
        self.path.write_text(json.dumps({"shows": [s.to_dict() for s in self.shows]}, indent=2), "utf-8")

    def names(self) -> List[str]:
        return [s.name for s in self.shows]

    def unique_name(self, base: str) -> str:
        have = {n.lower() for n in self.names()}
        name, n = base, 2
        while name.lower() in have:
            name, n = f"{base} {n}", n + 1
        return name

    def add(self, show: LightShow) -> int:
        show.name = self.unique_name(show.name)
        self.shows.append(show)
        self.save()
        return len(self.shows) - 1

    def delete(self, index: int) -> None:
        del self.shows[index]
        if not self.shows:
            self.shows = builtin_shows()
        self.save()

    def restore_builtins(self) -> None:
        """Put the built-in shows back as shipped. Shows with other names are left alone."""
        for b in builtin_shows():
            for i, s in enumerate(self.shows):
                if s.name == b.name:
                    self.shows[i] = b
                    break
            else:
                self.shows.append(b)
        self.save()

    def merge(self, incoming: List[LightShow]) -> int:
        """Add imported shows, skipping exact copies. A different show with a taken name is renamed."""
        added = 0
        for s in incoming:
            if any(s.to_dict() == have.to_dict() for have in self.shows):
                continue
            self.add(s)
            added += 1
        return added
