from ridesims_panel.profiles import Binding, Profile
from test_engine import Rig


def test_hold_while_pushed_then_tap_on_release():
    r = Rig()
    r.p.bindings["function"] = Binding("hold_then_tap", "f", "l")
    r.power_up()
    r.sender.events.clear()
    r.state("power_key", "function")
    r.advance(2.0)
    assert r.sender.held == {"f"}
    r.state("power_key")
    assert r.sender.held == {"l"}
    r.advance(0.2)
    assert not r.sender.held
    r.advance(2.0)
    assert len(r.downs()) == 2      # one F, one L, nothing after


def test_mode_survives_save_and_load():
    p = Profile()
    p.bindings["function"] = Binding("hold_then_tap", "f", "l")
    assert Profile.from_dict(p.to_dict()).bindings["function"] == p.bindings["function"]
