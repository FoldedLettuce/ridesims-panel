import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from ridesims_panel.profiles import Binding, Profile, ProfileStore  # noqa: E402
from ridesims_panel.ui.main_window import MainWindow  # noqa: E402
from test_engine import Rig  # noqa: E402


def test_hold_the_key_for_the_current_side():
    r = Rig()
    r.p.bindings["gates"] = Binding("hold_both", "o", "c", "off")
    r.power_up()
    assert r.sender.held >= {"c"} and "o" not in r.sender.held
    r.state("power_key", "gates")
    assert "o" in r.sender.held and "c" not in r.sender.held
    allowed = [False]
    r.engine.output_enabled = lambda: allowed[0]
    r.advance(0.1)
    assert not r.sender.held
    allowed[0] = True
    r.advance(0.1)
    assert r.sender.held == {"o"}


def test_old_one_key_switch_modes_are_upgraded():
    p = Profile.from_dict({"name": "x", "bindings": {
        "gates": {"mode": "hold", "key": "g", "key2": "stale"},
        "station": {"mode": "tap", "key": "s"}}})
    assert (p.bindings["gates"].mode, p.bindings["gates"].key2) == ("hold_both", "")
    assert p.bindings["station"].mode == "tap_both"


def test_left_and_right_fields(tmp_path):
    app = QApplication.instance() or QApplication([])
    store = ProfileStore(tmp_path)
    store.settings.update(autoconnect=False, check_updates=False)
    w = MainWindow(store)
    for sw in ("gates", "station"):
        assert w.key_edits[sw].isEnabled() and w.key2_edits[sw].isEnabled()
        w.key_edits[sw].changed.emit("l")     # left column
        w.key2_edits[sw].changed.emit("r")    # right column
    g, s = w.profile.bindings["gates"], w.profile.bindings["station"]
    assert (g.key2, g.key) == ("l", "r")      # gates: right side closes the contact
    assert (s.key, s.key2) == ("l", "r")      # station: left side closes the contact
    w._populate_widgets()
    assert w.key_edits["gates"].text() == "l" and w.key2_edits["station"].text() == "r"
    w.resize(1240, 900)
    w.show()
    app.processEvents()
    w.grab().save(os.environ.get("SHOT", str(tmp_path / "s.png")))
    w.close()
