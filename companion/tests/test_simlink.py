import json
import struct

from ridesims_panel import nmhost
from ridesims_panel.engine import Engine
from ridesims_panel.keys import NullSender
from ridesims_panel.profiles import Binding, Profile
from ridesims_panel.protocol import INPUT_BY_ID
from ridesims_panel.simlink import (
    LAMP_BITS, RoutedSender, SimLink, SimProfiles, combo_codes, cond, key_code,
)


def bit(*ids):
    m = 0
    for i in ids:
        m |= 1 << INPUT_BY_ID[i].bit
    return m


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


AF1_VARS = {"ESTOP": "1", "Power": "1", "SystemMode": "0", "Gates": "0", "Restraints": "2", "StationTrain": "1",
            "BBlock": "0", "Breakdown": "0", "UnloadRequired": "0", "Layout@": "1"}


def linked(clock=None, vars_=None, swf="AF1V1_4.swf"):
    sent = []
    clock = clock or Clock()
    link = SimLink(sent.append, clock=clock)
    link.client_count(1)
    link.handle({"t": "hello", "ua": "Firefox"})
    link.handle({"t": "vars", "changed": {}, "all": dict(vars_ or AF1_VARS), "swf": swf})
    return link, sent, clock


# --------------------------------------------------------------- conditions --
def test_cond_numbers_strings_and_and():
    v = {"ESTOP": "1", "Power": "1", "Name": "AF1", "Layout@": "2"}
    assert cond("ESTOP==1 && Power==1", v)
    assert not cond("ESTOP==1 && Power==0", v)
    assert cond("Name==AF1", v) and cond("Name!=X", v)
    assert cond("Layout@>=2", v) and not cond("Layout@<2", v)
    assert not cond("Missing==1", v)                       # unknown variable never matches
    assert cond("Layout@==$Layout@", v, saved={"Layout@": "2"})
    assert not cond("Layout@==$Layout@", v, saved={"Layout@": "1"})


def test_cond_shown_hidden():
    b = {"Panel.Msg": [100, 100, 300, 200], "Panel.Off": [-900, 10, -700, 50]}
    assert cond("shown:Panel.Msg", {}, b) and cond("hidden:Panel.Off", {}, b) and cond("hidden:Nope", {}, b)
    assert not cond("shown:Panel.Off", {}, b)


# ------------------------------------------------------------------- profiles --
def test_bundled_profiles_and_auto_select():
    profs = SimProfiles()
    assert len(profs) >= 100
    with_reset = 0
    for p in profs.by_swf.values():
        reset = (p.get("macros") or {}).get("reset")
        assert reset is None or len(reset) > 0, p["sim"]      # a profile may have keys and lamps only
        with_reset += bool(reset)
        assert set(p.get("lamps", {})) <= set(LAMP_BITS) | {"power", "gates"}
    assert with_reset >= 70
    link, _, _ = linked()
    assert link.profile["sim"] == "Arie Force 1" and link.has_reset()
    link.handle({"t": "vars", "all": {"ESTOP": "0"}, "swf": "hyperia1.0_2.SWF"})   # switches sim, case-insensitive
    assert link.profile["id"] == "hyperia"
    link.handle({"t": "vars", "all": {"ESTOP": "0"}, "swf": "SomethingNew.swf"})
    assert link.profile is None and not link.has_reset()
    assert "no profile yet" in link.status_text()


# --------------------------------------------------------------------- lamps --
def test_lamp_mapping_and_fallback():
    link, _, clock = linked()
    st = link.lamp_states()
    assert st["estop"] == "flash" and st["reset"] == "flash" and st["restraints"] == "on" and st["dispatch"] == "off"
    a = link.apply_lamps(0b1111111, blink_on=True)
    b = link.apply_lamps(0b1111111, blink_on=False)
    assert a & 2 and not a & 1                             # phase A: restart (available) lit, e-stop dark
    assert b & 1 and not b & 2                             # phase B: e-stop lit, restart dark
    assert a & (1 << 6) and b & (1 << 6)                   # restraints locked: lock lamp solid
    assert not a & (1 << 2) and not b & (1 << 2)           # E-stopped: unlock not available, dark
    assert not a & (1 << 4) and not a & (1 << 5)           # dispatch off
    assert a & (1 << 3)                                    # function keeps the panel logic value
    clock.t += 5                                            # no vars for 5 s: stale, panel logic wins
    assert link.lamp_states() is None and link.apply_lamps(0b101, True) == 0b101


def test_restraint_lamps_follow_state_and_availability():
    v = dict(AF1_VARS, ESTOP="0", SystemMode="1", Loaded="0", Restraints="2")
    link, _, _ = linked(vars_=v)
    st = link.lamp_states()
    assert st["restraints"] == "on" and st["restraints_unlock"] == "flash"      # locked, may unlock
    link.vars.update(Restraints="1")
    st = link.lamp_states()
    assert st["restraints_unlock"] == "on" and st["restraints"] == "flash"      # open, gates shut: may lock
    link.vars.update(Gates="2")
    assert link.lamp_states()["restraints"] == "off"                            # gates open: lock not available


def test_estopped_lamps_swap_fast_and_held_button_is_solid():
    link, _, _ = linked()
    a, b = link.apply_lamps(0, True, fast_on=True), link.apply_lamps(0, True, fast_on=False)
    assert a & 2 and not a & 1 and b & 1 and not b & 2     # restart and e-stop swap on the fast beat
    held = link.apply_lamps(0, True, fast_on=True, estop_held=True)
    assert held & 1                                        # panel e-stop held down: e-stop lamp solid


def test_moving_restraints_fast_flash_the_lamp_they_head_to():
    v = dict(AF1_VARS, ESTOP="0", SystemMode="1", Loaded="0", Restraints="2")
    link, _, _ = linked(vars_=v)
    link.handle({"t": "vars", "all": dict(v, Restraints="0"), "swf": "AF1V1_4.swf"})      # unlocking
    st = link.lamp_states()
    assert st["restraints_unlock"] == "fast" and st["restraints"] == "off"
    a, b = link.apply_lamps(0, True, fast_on=True), link.apply_lamps(0, True, fast_on=False)
    assert a & (1 << 2) and not b & (1 << 2)                                               # unlock on the fast beat
    link.handle({"t": "vars", "all": dict(v, Restraints="1"), "swf": "AF1V1_4.swf"})      # open: unlock solid
    assert link.lamp_states()["restraints_unlock"] == "on"
    link.handle({"t": "vars", "all": dict(v, Restraints="0"), "swf": "AF1V1_4.swf"})      # locking
    st = link.lamp_states()
    assert st["restraints"] == "fast" and st["restraints_unlock"] != "fast"


def test_standby_estop_flashes_opposite_available_buttons():
    v = dict(AF1_VARS, ESTOP="0", SystemMode="1", Loaded="0", Restraints="2")
    link, _, _ = linked(vars_=v)
    a, b = link.apply_lamps(0, blink_on=True), link.apply_lamps(0, blink_on=False)
    assert a & (1 << 2) and not a & 1                      # phase A: unlock flashes
    assert b & 1 and not b & (1 << 2)                      # phase B: e-stop flashes


def test_dispatch_lamp_when_ready():
    v = dict(AF1_VARS, ESTOP="0", SystemMode="1")
    link, _, _ = linked(vars_=v)
    m = link.apply_lamps(0, blink_on=True)
    assert m & (1 << 4) and m & (1 << 5)


# ---------------------------------------------------------------------- keys --
def test_key_codes():
    assert key_code("a") == "KeyA" and key_code("space") == "Space" and key_code("up") == "ArrowUp"
    assert key_code("f5") == "F5" and key_code("7") == "Digit7" and key_code("num4") == "Numpad4"
    assert combo_codes("ctrl+s") == ["ControlLeft", "KeyS"] and combo_codes("bogus") == []


def test_routed_sender_uses_sim_when_up_else_os():
    link, sent, clock = linked()
    os_s = NullSender()
    rs = RoutedSender(os_s, link)
    assert rs.press("s")
    assert sent[-1] == {"t": "key", "code": "KeyS", "action": "down"} and os_s.events == []
    assert rs.held == {"s"}
    rs.release("s")
    assert sent[-1] == {"t": "key", "code": "KeyS", "action": "up"} and rs.held == set()
    clock.t += 10                                           # link stale: back to OS keystrokes
    rs.press("r")
    assert os_s.events and rs.held == {"r"}
    rs.release_all()
    assert rs.held == set()


def test_combo_release_order():
    link, sent, _ = linked()
    rs = RoutedSender(NullSender(), link)
    rs.press("ctrl+s")
    rs.release("ctrl+s")
    assert [m["code"] for m in sent] == ["ControlLeft", "KeyS", "KeyS", "ControlLeft"]


# -------------------------------------------------------------- reset macro --
class Rig:
    def __init__(self, with_link=True):
        self.clock = Clock()
        self.sent_lines = []
        self.link, self.cmds, _ = linked(self.clock)
        if not with_link:
            self.link.client_count(0)
        self.os = NullSender()
        self.engine = Engine(RoutedSender(self.os, self.link), self.sent_lines.append, clock=self.clock)
        self.engine.reset_press = self.link.press_reset
        self.engine.reset_release = lambda: (self.link.reset_state in ("pre", "holding"), self.link.release_reset())[0]
        self.engine.lamp_override = self.link.apply_lamps
        p = Profile(name="t")
        p.bindings["restart"] = Binding("hold", "r")
        p.bindings["estop"] = Binding("hold", "s")
        self.engine.set_profile(p)
        self.engine.on_connected()
        self.engine.on_state(bit("power_key"), False)
        self.engine.on_state(bit("power_key"), True)

    def state(self, *ids):
        self.engine.on_state(bit("power_key", *ids), True)

    def advance(self, s):
        self.clock.t += s
        self.link.vars_at = self.clock.t        # the sim keeps talking
        self.engine.tick()


def _vars(r, **kw):
    r.link.handle({"t": "vars", "all": dict(r.link.vars, **kw), "swf": "AF1V1_4.swf"})


def test_restart_holds_reset_key_then_finishes_after_estop_clears():
    r = Rig()
    r.state("restart")                                     # press: the steps before the key hold run first
    pre = [c for c in r.cmds if c["t"] == "macro"]
    assert pre and pre[-1]["name"] == "reset-pre" and r.link.reset_state == "pre"
    r.link.handle({"t": "macro", "name": "reset-pre", "ok": True, "msg": "done", "ms": 5})
    assert {"t": "key", "code": "KeyR", "action": "down"} in r.cmds and r.link.reset_state == "holding"
    assert "holding reset" in r.link.status_text()
    _vars(r, ESTOP="0")                                    # the sim cleared the E-stop: key up, rest of the reset
    assert {"t": "key", "code": "KeyR", "action": "up"} in r.cmds
    post = [c for c in r.cmds if c["t"] == "macro"][-1]
    assert post["name"] == "reset-post" and not any(st.get("key") == "R" for st in post["steps"])
    r.state()                                              # letting go now does not stop it
    assert r.link.reset_state == "post" and "X" not in r.sent_lines
    r.link.handle({"t": "macro", "name": "reset-post", "ok": True, "msg": "done", "ms": 4200})
    assert "last reset OK in 4.2 s" in r.link.status_text() and r.link.reset_state == "idle"


def test_letting_go_before_estop_clears_stops_the_reset():
    r = Rig()
    r.state("restart")
    r.link.handle({"t": "macro", "name": "reset-pre", "ok": True, "msg": "done", "ms": 5})
    r.advance(1.0)
    r.state()                                              # let go early
    assert {"t": "key", "code": "KeyR", "action": "up"} in r.cmds
    assert r.link.reset_state == "idle" and "X" in r.sent_lines
    assert not any(c["t"] == "macro" and c["name"] == "reset-post" for c in r.cmds)
    assert "let go before the E-stop cleared" in r.link.status_text()


def test_restart_when_not_estopped_is_a_normal_press():
    r = Rig()
    _vars(r, ESTOP="0", SystemMode="1")
    r.state("restart")
    assert not any(c["t"] == "macro" for c in r.cmds)
    assert {"t": "key", "code": "KeyR", "action": "down"} in r.cmds   # the Restart binding, through the add-on


def test_no_link_keeps_old_reset_hold():
    r = Rig(with_link=False)
    r.state("estop")
    r.state()
    r.state("restart")
    assert "r" in r.os.held                                # old behaviour: hold the reset key over the OS
    assert not any(c["t"] == "macro" for c in r.cmds)


def test_sim_lamps_in_engine_mask():
    r = Rig()
    r.advance(0.05)
    lamps = [l for l in r.sent_lines if l.startswith("L ")]
    m = int(lamps[-1].split()[1], 16)
    assert m & (1 << 6)                                    # restraints locked in the sim -> lock lamp on


# --------------------------------------------------------------- native host --
def test_host_launch_detection():
    assert nmhost.is_host_launch(["x", "chrome-extension://fcpeedmogoaeedaenhgkldppfdgggkgb/"])
    assert nmhost.is_host_launch(["x", "/path/manifest.json", "rsr-recon@foldedlettuce"])
    assert not nmhost.is_host_launch(["x"])


def test_install_writes_manifests_for_present_browsers(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.platform", "linux")
    home = tmp_path / "home"
    (home / ".mozilla").mkdir(parents=True)
    (home / ".config/chromium").mkdir(parents=True)
    done = nmhost.install(tmp_path / "data", home=home)
    ff = json.loads((home / ".mozilla/native-messaging-hosts" / f"{nmhost.HOST_NAME}.json").read_text())
    cr = json.loads((home / ".config/chromium/NativeMessagingHosts" / f"{nmhost.HOST_NAME}.json").read_text())
    assert ff["allowed_extensions"] == [nmhost.FIREFOX_ID]
    assert cr["allowed_origins"] == [f"chrome-extension://{nmhost.CHROME_ID}/"]
    assert not (home / ".config/google-chrome").exists()     # not installed, not touched
    assert len(done) == 2 and nmhost.install(tmp_path / "data", home=home) == []   # second run: nothing new
    assert (tmp_path / "data/native-host/ridesims_panel_host.sh").exists()


def test_relay_end_to_end(tmp_path):
    """Browser framing on stdin/stdout <-> JSON lines on the loopback port, both ways."""
    import os
    import socket
    import subprocess
    import sys
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    port = srv.getsockname()[1]
    env = dict(os.environ, RIDESIMS_SIMLINK_PORT=str(port))
    p = subprocess.Popen([sys.executable, "-u", "-m", "ridesims_panel.nmhost", "rsr-recon@foldedlettuce"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env)

    def read_msg():
        n = struct.unpack("<I", p.stdout.read(4))[0]
        return json.loads(p.stdout.read(n))

    try:
        srv.settimeout(10)
        conn, _ = srv.accept()
        assert read_msg() == {"t": "native-hello", "relay": True, "app": "ridesims-panel"}
        out = json.dumps({"t": "vars", "all": {"ESTOP": "1"}}).encode()
        p.stdin.write(struct.pack("<I", len(out)) + out)
        p.stdin.flush()
        conn.settimeout(10)
        line = conn.makefile("rb").readline()
        assert json.loads(line)["t"] == "vars"
        conn.sendall(b'{"t": "key", "code": "KeyS", "action": "down"}\n')
        assert read_msg() == {"t": "key", "code": "KeyS", "action": "down"}
    finally:
        p.stdin.close()
        p.wait(timeout=10)
        srv.close()
