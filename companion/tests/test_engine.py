import json

from ridesims_panel.engine import Engine
from ridesims_panel.keys import NullSender, parse_combo
from ridesims_panel.profiles import Binding, Profile, ProfileStore
from ridesims_panel.protocol import INPUT_BY_ID, parse_line


def bit(*ids):
    m = 0
    for i in ids:
        m |= 1 << INPUT_BY_ID[i].bit
    return m


class Rig:
    def __init__(self):
        self.t = 100.0
        self.sent = []
        self.sender = NullSender()
        self.engine = Engine(self.sender, self.sent.append, clock=lambda: self.t)
        self.p = Profile(name="t")
        self.p.bindings["function"] = Binding("tap", "f")
        self.p.bindings["dispatch_left"] = Binding("hold", "space")
        self.p.bindings["gates"] = Binding("tap_both", "g", "h", "off")
        self.p.bindings["estop"] = Binding("hold", "e")
        self.p.bindings["restart"] = Binding("hold", "r")
        self.p.estop_reset.tone = 3
        self.p.estop_reset.hold_ms = 2000
        self.engine.set_profile(self.p)
        self.engine.on_connected()

    def state(self, *ids, ready=True):
        self.engine.on_state(bit(*ids), ready)

    def advance(self, s):
        self.t += s
        self.engine.tick()

    def downs(self):
        return [(c, e) for c, e, d in self.sender.events if d]

    def power_up(self, *ids):
        self.state("power_key", *ids, ready=False)
        self.state("power_key", *ids, ready=True)
        self.advance(0.1)                      # let the sync taps (gates 'off' key) finish


def test_parse_line():
    assert parse_line("HELLO RSP 1 0.0.1") == ("hello", 1, "0.0.1")
    assert parse_line("S 3FF 1") == ("state", 0x3FF, True)
    assert parse_line("S 11 0") == ("state", 0x11, False)
    assert parse_line("T 12") == ("tracks", 12)
    assert parse_line("garbage") is None
    assert parse_line("S zz 1") is None


def test_combo():
    assert parse_combo("ctrl+shift+f5") == ["lctrl", "lshift", "f5"]
    assert parse_combo("space") == ["space"]
    assert parse_combo("f+g") is None
    assert parse_combo("nope") is None
    assert parse_combo("") is None


def test_no_keys_until_ready():
    r = Rig()
    r.state("function")                         # power off, ignored
    r.state("power_key", "function", ready=False)   # starting up, ignored
    assert r.sender.events == []


def test_tap_and_hold():
    r = Rig()
    r.power_up()
    r.state("power_key", "function")
    assert r.sender.held == {"f"}
    r.advance(0.1)
    assert r.sender.held == set()               # tap released after tap_ms
    r.state("power_key", "dispatch_left")
    assert r.sender.held == {"space"}
    r.state("power_key")
    assert r.sender.held == set()


def test_tap_both_and_sync_on_ready():
    r = Rig()
    r.state("power_key", "gates", ready=False)
    r.state("power_key", "gates", ready=True)   # sync sends 'g'
    assert r.sender.held == {"g"}
    r.advance(0.1)
    r.state("power_key")                        # switched off sends 'h'
    assert r.sender.held == {"h"}


def test_power_off_releases_everything():
    r = Rig()
    r.power_up()
    r.state("power_key", "dispatch_left")
    assert r.sender.held == {"space"}
    r.state()                                   # key switched off
    assert r.sender.held == set()
    assert not r.engine.live


def test_estop_reset_full_hold():
    r = Rig()
    r.power_up()
    r.state("power_key", "estop")               # pressed in
    assert r.sender.held == {"e"}
    assert r.engine.estop_latched
    r.state("power_key")                        # twisted out
    assert r.sender.held == set()
    r.state("power_key", "restart")             # start holding
    assert r.sender.held == {"r"}
    assert "P 3" in r.sent
    r.advance(1.0)
    assert r.engine.estop_latched
    assert 0.4 < r.engine.reset_progress < 0.6
    r.advance(1.1)
    assert not r.engine.estop_latched           # done
    assert r.sender.held == {"r"}               # still held until released
    r.state("power_key")
    assert r.sender.held == set()
    assert "X" not in r.sent                    # tone not cut off


def test_estop_reset_one_continuous_hold():
    r = Rig()
    r.power_up()
    r.state("power_key", "estop")
    r.state("power_key")
    r.state("power_key", "restart")
    assert r.sender.held == {"r"}               # sent from the first moment
    r.advance(2.1)
    assert not r.engine.estop_latched           # panel e-stop cleared
    assert r.sender.held == {"r"}               # same hold, no release and re-press
    assert [c for c, _ in r.downs()].count(0x13) == 1
    r.state("power_key")
    assert r.sender.held == set()


def test_estop_reset_released_early():
    r = Rig()
    r.power_up()
    r.state("power_key", "estop")
    r.state("power_key")
    r.state("power_key", "restart")
    r.advance(0.5)
    r.state("power_key")
    assert r.sender.held == set()
    assert "X" in r.sent                        # tone stopped
    assert r.engine.estop_latched               # still needs a full hold


def test_restart_ignored_while_estop_pressed():
    r = Rig()
    r.power_up()
    r.state("power_key", "estop")
    r.state("power_key", "estop", "restart")
    assert r.sender.held == {"e"}               # no reset key
    assert r.engine.reset_progress is None


def test_estop_at_power_on_is_latched():
    r = Rig()
    r.power_up("estop")
    assert r.engine.estop_latched
    assert r.sender.held == {"e"}


def test_restart_normal_when_not_latched():
    r = Rig()
    r.p.bindings["restart"] = Binding("tap", "x")
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "restart")
    assert r.sender.held == {"x"}


def test_lamps():
    r = Rig()
    r.p.bindings["function"].lamp = "active"
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "function")
    r.advance(0.0)
    mask = int([x for x in r.sent if x.startswith("L ")][-1].split()[1], 16)
    assert mask & (1 << INPUT_BY_ID["function"].lamp_bit)


def test_restart_lamp_blinks_when_reset_needed():
    r = Rig()
    r.power_up()
    r.state("power_key", "estop")
    r.state("power_key")
    lamp = 1 << INPUT_BY_ID["restart"].lamp_bit
    seen = set()
    for _ in range(6):
        r.advance(0.5)
        lamps = [x for x in r.sent if x.startswith("L ")]
        seen.add(bool(int(lamps[-1].split()[1], 16) & lamp))
    assert seen == {True, False}


def test_heartbeat():
    r = Rig()
    r.advance(1.1)
    assert "H" in r.sent


def test_output_gate_releases_keys():
    r = Rig()
    r.power_up()
    r.state("power_key", "dispatch_left")
    assert r.sender.held == {"space"}
    r.engine.output_enabled = lambda: False
    r.advance(0.0)
    assert r.sender.held == set()


def test_disconnect_releases():
    r = Rig()
    r.power_up()
    r.state("power_key", "dispatch_left")
    r.engine.on_disconnected()
    assert r.sender.held == set()


def test_profile_roundtrip(tmp_path):
    store = ProfileStore(tmp_path)
    p = Profile(name="Maxx Force / test")
    p.bindings["gates"] = Binding("tap_both", "g", "h", "off")
    p.estop_reset.hold_ms = 4500
    p.estop_reset.tone = 7
    store.save(p)
    assert store.list_names() == ["Maxx Force / test"]
    q = store.load("Maxx Force / test")
    assert q.to_dict() == p.to_dict()
    # unknown inputs and bad values in a file do not crash loading
    bad = p.to_dict()
    bad["bindings"]["nonsense"] = {"mode": "hold"}
    bad["bindings"]["gates"]["mode"] = "wat"
    bad["volume"] = 999
    r = Profile.from_dict(json.loads(json.dumps(bad)))
    assert r.volume == 30 and r.bindings["gates"].mode == "tap_both"


def test_estop_lamp_always_flashes_by_default():
    r = Rig()
    r.engine.set_profile(Profile(name="fresh"))
    r.power_up()
    lamp = 1 << INPUT_BY_ID["estop"].lamp_bit
    seen = set()
    for _ in range(6):
        r.advance(0.5)
        lamps = [x for x in r.sent if x.startswith("L ")]
        seen.add(bool(int(lamps[-1].split()[1], 16) & lamp))
    assert seen == {True, False}


def test_parse_config_roundtrip():
    from ridesims_panel.protocol import PanelConfig
    msg = parse_line("C 1 2500 25 20 0 1 1000 1")
    assert msg[0] == "config"
    c = msg[1]
    assert (c.startup_track, c.lamp_test_ms, c.debounce_ms, c.volume) == (1, 2500, 25, 20)
    assert (c.idle_on, c.idle_flash, c.flash_ms, c.ack_required) == (0, 1, 1000, 1)
    assert c.to_line() == "C 1 2500 25 20 0 1 1000 1"
    assert parse_line(PanelConfig(3, 1000, 30, 15, 0x4A, 0x01, 750, 0).to_line())[1].flash_ms == 750
    # old v2 firmware line (6 values) is not understood
    assert parse_line("C 1 2500 25 20 0 1") is None


def lamp_bit(name):
    return 1 << INPUT_BY_ID[name].lamp_bit


def last_lamps(r):
    return int([x for x in r.sent if x.startswith("L ")][-1].split()[1], 16)


def test_flash_speed_follows_panel_setting():
    from ridesims_panel.protocol import PanelConfig
    r = Rig()
    r.engine.set_panel_config(PanelConfig(flash_ms=1000))
    r.engine.set_profile(Profile(name="fresh"))
    r.power_up()
    r.t = 1000.0
    r.advance(0.0)
    first = bool(last_lamps(r) & lamp_bit("estop"))
    r.advance(0.6)                       # still inside the same 1 s phase
    assert bool(last_lamps(r) & lamp_bit("estop")) == first
    r.advance(0.5)                       # now past 1 s, phase flipped
    assert bool(last_lamps(r) & lamp_bit("estop")) != first


def test_estop_lamp_sequence():
    r = Rig()
    r.engine.set_profile(Profile(name="fresh"))
    r.power_up()
    estop, restart = lamp_bit("estop"), lamp_bit("restart")
    r.state("power_key", "estop")        # pressed: e-stop solid
    for _ in range(5):
        r.advance(0.5)
        assert last_lamps(r) & estop
    r.state("power_key")                 # released: e-stop stays solid, restart flashes
    seen = set()
    for _ in range(6):
        r.advance(0.5)
        assert last_lamps(r) & estop
        seen.add(bool(last_lamps(r) & restart))
    assert seen == {True, False}
    r.state("power_key", "restart")      # holding: restart solid
    for _ in range(3):
        r.advance(0.5)
        assert last_lamps(r) & restart and last_lamps(r) & estop
    r.advance(2.5)                       # reset completes: back to normal
    assert not r.engine.estop_latched


def test_dispatch_separate_by_default():
    r = Rig()
    r.p.bindings["dispatch_left"] = Binding("hold", "a")
    r.p.bindings["dispatch_right"] = Binding("hold", "b")
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "dispatch_left")
    assert r.sender.held == {"a"}
    r.state("power_key", "dispatch_left", "dispatch_right")
    assert r.sender.held == {"a", "b"}


def test_dispatch_linked_either():
    r = Rig()
    r.p.dispatch_mode = "either"
    r.p.dispatch = Binding("hold", "d")
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "dispatch_right")
    assert r.sender.held == {"d"}
    r.state("power_key", "dispatch_right", "dispatch_left")
    assert r.sender.held == {"d"}          # still one key
    r.state("power_key", "dispatch_left")
    assert r.sender.held == {"d"}          # one still down
    r.state("power_key")
    assert r.sender.held == set()


def test_dispatch_linked_both():
    r = Rig()
    r.p.dispatch_mode = "both"
    r.p.dispatch = Binding("hold", "d")
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "dispatch_left")
    assert r.sender.held == set()          # one hand is not enough
    r.state("power_key", "dispatch_left", "dispatch_right")
    assert r.sender.held == {"d"}
    r.state("power_key", "dispatch_right")
    assert r.sender.held == set()


def test_dispatch_linked_lamps_follow_link():
    r = Rig()
    r.p.dispatch_mode = "both"
    r.p.dispatch = Binding("hold", "d", lamp="active")
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "dispatch_left")
    r.advance(0.0)
    assert not last_lamps(r) & lamp_bit("dispatch_left")
    r.state("power_key", "dispatch_left", "dispatch_right")
    r.advance(0.0)
    assert last_lamps(r) & lamp_bit("dispatch_left") and last_lamps(r) & lamp_bit("dispatch_right")


def test_profile_dispatch_roundtrip_and_user_default(tmp_path):
    p = Profile(name="x")
    p.dispatch_mode = "both"
    p.dispatch = Binding("tap", "space")
    q = Profile.from_dict(json.loads(json.dumps(p.to_dict())))
    assert q.dispatch_mode == "both" and q.dispatch.key == "space"
    # defaults match the starting profile: restart/dispatch hold, e-stop tap with flashing lamp
    f = Profile(name="fresh")
    assert f.bindings["restart"].mode == "hold" and f.bindings["dispatch_left"].mode == "hold"
    assert f.bindings["estop"].mode == "tap" and f.bindings["estop"].lamp == "flash"
    # an older profile file without dispatch settings still loads
    old = f.to_dict()
    del old["dispatch_mode"], old["dispatch"]
    assert Profile.from_dict(old).dispatch_mode == "separate"


def test_dispatch_held_too_long_flashes_until_released():
    r = Rig()
    r.p.dispatch_warn.after_ms = 2000
    r.p.dispatch_warn.flash_ms = 250
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "dispatch_left")
    r.advance(1.0)
    r.advance(0.0)
    assert last_lamps(r) & lamp_bit("dispatch_left")        # solid while held normally
    seen = set()
    r.advance(1.1)                                           # past 2s: now flashing
    for _ in range(8):
        r.advance(0.125)
        seen.add(bool(last_lamps(r) & lamp_bit("dispatch_left")))
    assert seen == {True, False}
    assert not last_lamps(r) & lamp_bit("dispatch_right")   # the other button was never pressed
    r.state("power_key")                                     # let go
    r.advance(0.0)
    assert not last_lamps(r) & lamp_bit("dispatch_left")
    r.state("power_key", "dispatch_left")                    # a fresh press starts the clock over
    r.advance(0.0)
    assert last_lamps(r) & lamp_bit("dispatch_left")
    r.advance(0.6)
    assert last_lamps(r) & lamp_bit("dispatch_left")


def test_dispatch_hold_warning_can_be_disabled_per_profile():
    r = Rig()
    r.p.dispatch_warn.enabled = False
    r.p.dispatch_warn.after_ms = 500
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "dispatch_left")
    for _ in range(12):
        r.advance(0.125)
        assert last_lamps(r) & lamp_bit("dispatch_left")


def test_dispatch_hold_warning_linked_both_times_from_full_press():
    r = Rig()
    r.p.dispatch_mode = "both"
    r.p.dispatch = Binding("hold", "d", lamp="active")
    r.p.dispatch_warn.after_ms = 1000
    r.p.dispatch_warn.flash_ms = 250
    r.engine.set_profile(r.p)
    r.power_up()
    r.state("power_key", "dispatch_left")
    r.advance(5.0)                                           # one hand for ages does nothing
    assert not last_lamps(r) & lamp_bit("dispatch_left")
    r.state("power_key", "dispatch_left", "dispatch_right")  # dispatch happens now
    r.advance(0.0)
    assert last_lamps(r) & lamp_bit("dispatch_left")
    r.advance(1.0)                                           # 1s later both lamps flash together
    seen_l, seen_r = set(), set()
    for _ in range(8):
        r.advance(0.125)
        seen_l.add(bool(last_lamps(r) & lamp_bit("dispatch_left")))
        seen_r.add(bool(last_lamps(r) & lamp_bit("dispatch_right")))
    assert seen_l == {True, False} and seen_r == {True, False}


def test_dispatch_warn_roundtrip_and_old_profiles(tmp_path):
    p = Profile(name="x")
    p.dispatch_warn.enabled = False
    p.dispatch_warn.after_ms = 4500
    p.dispatch_warn.flash_ms = 400
    q = Profile.from_dict(json.loads(json.dumps(p.to_dict())))
    assert (q.dispatch_warn.enabled, q.dispatch_warn.after_ms, q.dispatch_warn.flash_ms) == (False, 4500, 400)
    old = Profile(name="old").to_dict()
    del old["dispatch_warn"]
    w = Profile.from_dict(old).dispatch_warn
    assert w.enabled and w.after_ms == 3000 and w.flash_ms == 250
