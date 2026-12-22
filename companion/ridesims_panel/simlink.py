"""Two-way link to the Ride Sims browser add-on (no Qt in here so it can be unit tested).

The add-on reads the sim's own state (its _root variables and the position of its named panel
parts) and sends it up as JSON messages. Through the same link the companion sends key presses,
clicks and whole macros (the E-stop reset) back down. See docs/SIMLINK.md.

Up (add-on -> companion):   hello, vars {changed, all, swf}, bounds {bounds}, macro {name, ok, msg, ms},
                            state, pong, native-hello (from the relay)
Down (companion -> add-on): key {code, action, ms}, click {x, y}, macro {name, steps}, release, ping, vars?
"""

import json
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

from .keys import parse_combo

STANDBY_ESTOP_FLASH = True          # E-stop lamp flashes opposite the available buttons while they flash
STALE_S = 3.0                       # vars older than this = no sim state, lamps fall back to the panel logic
PROFILE_DIR = Path(__file__).with_name("sim_profiles")

# profile lamp rule name -> firmware lamp bits (docs/PROTOCOL.md: 0 e-stop, 1 restart, 2 restraints unlock,
# 3 function, 4 dispatch left, 5 dispatch right, 6 restraints lock)
LAMP_BITS: Dict[str, Tuple[int, ...]] = {
    "estop": (0,),
    "reset": (1,),
    "restraints_unlock": (2,),
    "function": (3,),
    "dispatch": (4, 5),
    "restraints": (6,),
}

# companion key names (keys.py) -> KeyboardEvent.code the add-on sends into the sim
_CODE = {
    "space": "Space", "enter": "Enter", "numenter": "NumpadEnter", "esc": "Escape", "tab": "Tab",
    "backspace": "Backspace", "up": "ArrowUp", "down": "ArrowDown", "left": "ArrowLeft", "right": "ArrowRight",
    "minus": "Minus", "equals": "Equal", "comma": "Comma", "period": "Period", "slash": "Slash",
    "semicolon": "Semicolon", "quote": "Quote", "lbracket": "BracketLeft", "rbracket": "BracketRight",
    "backslash": "Backslash", "backtick": "Backquote", "pageup": "PageUp", "pagedown": "PageDown",
    "home": "Home", "end": "End", "insert": "Insert", "delete": "Delete",
    "lshift": "ShiftLeft", "rshift": "ShiftRight", "lctrl": "ControlLeft", "rctrl": "ControlRight",
    "lalt": "AltLeft", "ralt": "AltRight", "lwin": "MetaLeft", "rwin": "MetaRight",
    "capslock": "CapsLock", "numlock": "NumLock", "scrolllock": "ScrollLock",
    "nummul": "NumpadMultiply", "numminus": "NumpadSubtract", "numplus": "NumpadAdd", "numdot": "NumpadDecimal",
    "numdiv": "NumpadDivide",
}


def key_code(name: str) -> Optional[str]:
    """'a' -> 'KeyA', 'space' -> 'Space', 'num4' -> 'Numpad4' (KeyboardEvent.code)."""
    if name in _CODE:
        return _CODE[name]
    if len(name) == 1 and name.isalpha():
        return "Key" + name.upper()
    if len(name) == 1 and name.isdigit():
        return "Digit" + name
    m = re.fullmatch(r"f(\d{1,2})", name)
    if m and 1 <= int(m.group(1)) <= 12:
        return "F" + m.group(1)
    m = re.fullmatch(r"num(\d)", name)
    if m:
        return "Numpad" + m.group(1)
    return None


def combo_codes(combo: str) -> List[str]:
    """'ctrl+s' -> ['ControlLeft', 'KeyS']; unknown or empty -> []."""
    names = parse_combo(combo) or []
    codes = [key_code(n) for n in names]
    return [c for c in codes if c] if all(codes) else []


# ------------------------------------------------------------------ conditions --
_PART = re.compile(r"^\s*([\w$@.]+)\s*(==|!=|>=|<=|>|<)\s*(.+?)\s*$")
_SHOWN = re.compile(r"^\s*(shown|hidden):([\w$.]+)\s*$")


def _on_stage(b) -> bool:
    if not b or len(b) != 4:
        return False
    x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    return 0 < x < 920 and 0 < y < 550


def cond(expr: str, v: Dict[str, str], bounds: Optional[Dict[str, list]] = None,
         saved: Optional[Dict[str, str]] = None) -> bool:
    """Same rules as the add-on: 'ESTOP==1 && Power==1', 'shown:Panel.X'. Every part must hold."""
    for part in str(expr).split("&&"):
        sh = _SHOWN.match(part)
        if sh:
            on = _on_stage((bounds or {}).get(sh.group(2)))
            if on != (sh.group(1) == "shown"):
                return False
            continue
        m = _PART.match(part)
        if not m or m.group(1) not in v:
            return False
        a, op, b = str(v[m.group(1)]), m.group(2), m.group(3)
        if b.startswith("$") and saved is not None:
            b = str(saved.get(b[1:]))
        try:
            fa, fb = float(a), float(b)
            num = True
        except ValueError:
            num = False
        if op == "==":
            ok = fa == fb if num else a == b
        elif op == "!=":
            ok = fa != fb if num else a != b
        elif num:
            ok = {">": fa > fb, "<": fa < fb, ">=": fa >= fb, "<=": fa <= fb}[op]
        else:
            ok = False
        if not ok:
            return False
    return True


# -------------------------------------------------------------------- profiles --
class SimProfiles:
    """The bundled per-sim profiles (keys, lamp rules, reset macro), found by the sim's SWF file name."""

    def __init__(self, folder: Path = PROFILE_DIR) -> None:
        self.by_swf: Dict[str, dict] = {}
        for path in sorted(Path(folder).glob("*.json")):
            try:
                p = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if p.get("swf"):
                p.setdefault("id", path.stem)
                self.by_swf[str(p["swf"]).lower()] = p

    def find(self, swf: str) -> Optional[dict]:
        return self.by_swf.get(str(swf or "").lower())

    def __len__(self) -> int:
        return len(self.by_swf)


# ------------------------------------------------------------------------ link --
class SimLink:
    """State of the add-on link plus the helpers the engine and the window use."""

    def __init__(self, send: Callable[[dict], None], profiles: Optional[SimProfiles] = None,
                 clock: Optional[Callable[[], float]] = None, log: Optional[Callable[[str], None]] = None) -> None:
        import time
        self._send = send
        self.profiles = profiles if profiles is not None else SimProfiles()
        self._clock = clock or time.monotonic
        self._log = log or (lambda s: None)
        self.clients = 0                 # relays connected to the companion
        self.browser = ""                # user agent from the add-on's hello
        self.vars: Dict[str, str] = {}
        self.vars_at: Optional[float] = None
        self.bounds: Dict[str, list] = {}
        self.swf = ""
        self.profile: Optional[dict] = None
        self.macro_running = False
        self.last_macro: Optional[dict] = None    # {name, ok, msg, ms}
        self.reset_state = "idle"                 # idle / pre / holding / post (see press_reset)
        self._last_stable: Dict[str, str] = {}   # last locked/open value of each restraint var (moving lamps)
        self._reset_parts = None
        self._reset_code = "KeyR"
        self.on_change: Callable[[], None] = lambda: None

    # ---------------------------------------------------------------- state --
    def up(self) -> bool:
        """The add-on is reachable (some relay is connected and the sim has talked recently)."""
        return self.clients > 0 and self.vars_at is not None and self._clock() - self.vars_at < STALE_S

    @property
    def sim_name(self) -> str:
        if self.profile:
            return str(self.profile.get("sim", self.swf))
        return self.swf

    def has_reset(self) -> bool:
        return bool(self.profile and (self.profile.get("macros") or {}).get("reset"))

    def client_count(self, n: int) -> None:
        self.clients = max(0, n)
        if self.clients == 0:
            self.vars_at = None
            self.macro_running = False
            self.reset_state = "idle"
        self.on_change()

    def handle(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "hello":
            self.browser = str(msg.get("ua", ""))
            self.on_change()
        elif t == "vars":
            self.vars = {str(k): str(v) for k, v in (msg.get("all") or {}).items()}
            self.vars_at = self._clock()
            swf = str(msg.get("swf") or "")
            if swf and swf.lower() != self.swf.lower():
                self.swf = swf
                self.profile = self.profiles.find(swf)
                self._last_stable = {}
                self._log(f"sim link: {self.sim_name}" + ("" if self.profile else " (no profile yet, reset off, panel lamp logic)"))
                self.on_change()
            self._track_stable()
            self._reset_vars()
        elif t == "bounds":
            self.bounds = dict(msg.get("bounds") or {})
        elif t == "macro":
            if self._reset_macro_reply(msg):
                return
            self.macro_running = False
            self.last_macro = {k: msg.get(k) for k in ("name", "ok", "msg", "ms")}
            self._log(f"sim reset {'done' if msg.get('ok') else 'FAILED'}: {msg.get('msg')} ({msg.get('ms')} ms)")
            self.on_change()

    # ---------------------------------------------------------------- lamps --
    def lamp_states(self) -> Optional[Dict[str, str]]:
        """'on' / 'flash' / 'off' per profile lamp rule, or None when the sim cannot drive the lamps."""
        if not self.up() or not self.profile:
            return None
        out = {}
        for name, rule in (self.profile.get("lamps") or {}).items():
            if name not in LAMP_BITS:
                continue
            mv = rule.get("moving")
            if mv and str(self.vars.get(mv["var"])) not in [str(x) for x in mv["stable"]] \
                    and mv["var"] in self.vars and self._last_stable.get(mv["var"]) == str(mv["from"]):
                out[name] = "fast"      # on its way to this state: fast flash until it gets there
            elif "flash" in rule and cond(rule["flash"], self.vars, self.bounds):
                out[name] = "flash"
            elif "on" in rule and cond(rule["on"], self.vars, self.bounds):
                out[name] = "on"
            else:
                out[name] = "off"
        return out

    def _track_stable(self) -> None:
        for rule in (self.profile or {}).get("lamps", {}).values():
            mv = rule.get("moving") if isinstance(rule, dict) else None
            if mv and str(self.vars.get(mv["var"])) in [str(x) for x in mv["stable"]]:
                self._last_stable[mv["var"]] = str(self.vars[mv["var"]])

    def apply_lamps(self, mask: int, blink_on: bool, fast_on: Optional[bool] = None, estop_held: bool = False) -> int:
        """Lamps the profile covers follow the sim, the rest keep the panel logic's value.

        Two flash circuits, like the lamp test: the buttons the sim would take right now flash on one phase and
        the E-stop lamp flashes on the other, so the panel goes back and forth between "you can press these"
        and the E-stop. With nothing E-stopped, the E-stop lamp still takes its phase while anything else flashes.
        While the sim is E-stopped the E-stop and Restart lamps swap fast. The panel E-stop button held down
        keeps the E-stop lamp solid.
        """
        states = self.lamp_states()
        if not states:
            return mask
        estopped = states.get("estop") == "flash"
        if STANDBY_ESTOP_FLASH and states.get("estop") == "off" and any(
                st == "flash" for name, st in states.items() if name != "estop"):
            states["estop"] = "flash"
        fast = blink_on if fast_on is None else fast_on
        for name, st in states.items():
            if estopped and name in ("estop", "reset"):
                phase = fast if name == "reset" else not fast
            else:
                phase = (not blink_on) if name == "estop" else blink_on
            on = st == "on" or (st == "flash" and phase) or (st == "fast" and fast)
            if name == "estop" and estop_held:
                on = True
            for bit in LAMP_BITS[name]:
                mask = (mask | (1 << bit)) if on else (mask & ~(1 << bit))
        return mask

    # ------------------------------------------------------------- commands --
    def key(self, combo: str, down: bool) -> bool:
        codes = combo_codes(combo)
        if not codes:
            return False
        for c in (codes if down else list(reversed(codes))):
            self._send({"t": "key", "code": c, "action": "down" if down else "up"})
        return True

    def release_all(self) -> None:
        self._send({"t": "release"})

    # ------------------------------------------------------------ live reset --
    # Restart works like a person holding the sim's reset key: the key goes down the moment Restart does and
    # stays down while Restart is held. Let go before the sim clears the E-stop and the reset stops there.
    # Once the E-stop has cleared, the rest of the profile's reset (MAINT, blocks, NORMAL, view) runs by itself,
    # held or not. Steps before the key hold (close a message, power on) run first, as soon as Restart goes down.
    def _split_reset(self):
        steps = (self.profile.get("macros") or {}).get("reset") or []
        for i, st in enumerate(steps):
            if st.get("key") and st.get("hold") and "ESTOP" in str(st.get("until", "")):
                return steps[:i], st, steps[i + 1:]
        return None

    def reset_wanted(self) -> bool:
        """Restart should drive the sim's reset now: linked, a profile with a reset, and the sim is E-stopped."""
        return self.up() and self.has_reset() and self.vars.get("ESTOP") == "1" and self._split_reset() is not None

    def press_reset(self) -> bool:
        if self.reset_state != "idle" or not self.reset_wanted():
            return False
        pre, hold, post = self._split_reset()
        self._reset_parts = (pre, hold, post)
        self.macro_running = True
        self.on_change()
        if pre:
            self.reset_state = "pre"
            self._send({"t": "macro", "name": "reset-pre", "steps": pre})
        else:
            self._hold_down()
        return True

    def _hold_down(self) -> None:
        self.reset_state = "holding"
        self._reset_code = key_code(str(self._reset_parts[1]["key"]).lower()) or "KeyR"
        self._send({"t": "key", "code": self._reset_code, "action": "down"})
        self._log("Restart held: reset key down, let go before the E-stop clears to stop")

    def release_reset(self) -> None:
        if self.reset_state == "pre":
            self.reset_state = "idle"
            self._send({"t": "release"})
            self._end("reset stopped (Restart let go)", ok=False)
        elif self.reset_state == "holding":
            self.reset_state = "idle"
            self._send({"t": "key", "code": self._reset_code, "action": "up"})
            self._end("reset stopped: Restart let go before the E-stop cleared", ok=False)
        # "post": the E-stop already cleared, the rest of the reset finishes on its own

    def _end(self, msg: str, ok: bool) -> None:
        self.macro_running = False
        self.last_macro = {"name": "reset", "ok": ok, "msg": msg, "ms": None}
        self._log("sim " + msg)
        self.on_change()

    def _reset_vars(self) -> None:
        if self.reset_state == "holding" and self.vars.get("ESTOP") == "0":
            self._send({"t": "key", "code": self._reset_code, "action": "up"})
            post = self._reset_parts[2]
            if post:
                self.reset_state = "post"
                self._send({"t": "macro", "name": "reset-post", "steps": post})
                self._log("E-stop cleared: finishing the reset (MAINT, blocks, NORMAL)")
            else:
                self.reset_state = "idle"
                self._end("reset done", ok=True)

    def _reset_macro_reply(self, msg: dict) -> bool:
        name = msg.get("name")
        if name == "reset-pre":
            if self.reset_state == "pre":
                if msg.get("ok"):
                    self._hold_down()
                else:
                    self.reset_state = "idle"
                    self._end(f"reset FAILED: {msg.get('msg')}", ok=False)
            return True
        if name == "reset-post":
            self.reset_state = "idle"
            self._end(("reset done" if msg.get("ok") else f"reset FAILED: {msg.get('msg')}"), ok=bool(msg.get("ok")))
            if msg.get("ms") and self.last_macro:
                self.last_macro["ms"] = msg.get("ms")
            return True
        return False

    def send_reset(self) -> bool:
        if not self.up() or not self.has_reset():
            return False
        self.macro_running = True
        self._send({"t": "macro", "name": "reset", "steps": self.profile["macros"]["reset"]})
        self._log(f"sim reset started ({self.sim_name})")
        self.on_change()
        return True

    def status_text(self) -> str:
        if self.clients == 0:
            return "Sim link: add-on not connected"
        if not self.up():
            return "Sim link: add-on connected, no sim open"
        prof = f"profile {self.profile.get('id')}" if self.profile else "no profile yet"
        txt = f"Sim link: {self.sim_name} ({prof})"
        if self.reset_state in ("pre", "holding"):
            txt += " - holding reset..."
        elif self.reset_state == "post":
            txt += " - E-stop cleared, finishing reset..."
        elif self.macro_running:
            txt += " - reset running..."
        elif self.last_macro:
            m = self.last_macro
            txt += f" - last reset {'OK' if m.get('ok') else 'FAILED'}"
            if m.get("ms"):
                txt += f" in {float(m['ms']) / 1000:.1f} s"
            if not m.get("ok") and m.get("msg"):
                txt += f": {str(m['msg'])[:80]}"
        return txt


class RoutedSender:
    """KeySender front: keys go through the add-on while the sim link is up, else to the OS injector.

    The add-on types straight into the sim, so the browser does not need the OS keyboard focus
    (the virtual panel window can be clicked without breaking anything)."""

    def __init__(self, os_sender, link: SimLink) -> None:
        self.os = os_sender
        self.link = link
        self._sim_held: Dict[str, int] = {}

    @property
    def problem(self) -> str:
        return getattr(self.os, "problem", "")

    @property
    def held(self):
        return set(self.os.held) | set(self._sim_held)

    def press(self, combo: str) -> bool:
        if self.link.up() and self.link.key(combo, True):
            self._sim_held[combo] = self._sim_held.get(combo, 0) + 1
            return True
        return self.os.press(combo)

    def release(self, combo: str) -> None:
        if combo in self._sim_held:
            self.link.key(combo, False)
            self._sim_held[combo] -= 1
            if self._sim_held[combo] <= 0:
                del self._sim_held[combo]
            return
        self.os.release(combo)

    def release_all(self) -> None:
        for combo in list(self._sim_held):
            while combo in self._sim_held:
                self.release(combo)
        self.os.release_all()
