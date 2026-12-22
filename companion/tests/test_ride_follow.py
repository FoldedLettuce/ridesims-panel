"""The companion follows the sim that is open: ride matching, the follow switch, and the separate Ride editor."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["RIDESIMS_NO_HOST_INSTALL"] = "1"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from ridesims_panel.ui.main_window import match_ride, swf_stem   # noqa: E402

NAMES = ["Default", "Colossus", "Colossos Kampf Der Giganten", "Nemesis", "Nemesis Inferno", "Nemesis Sub-Terra",
         "Arie Force One", "Big Thunder Mountain"]


def test_swf_stem():
    assert swf_stem("ColossusV1.swf") == "Colossus"
    assert swf_stem("Hyperia1.0_2.swf") == "Hyperia"
    assert swf_stem("AF1V1_4.swf") == "AF1"
    assert swf_stem("EVERESTV1.0_1.swf") == "EVEREST"


def test_match_ride_exact_then_closest_prefix():
    assert match_ride(NAMES, ["Colossus", "colossus", "Colossus"]) == "Colossus"
    assert match_ride(NAMES, ["Nemesis Sub Terra", "nemesis-sub-terra", "NemesisSubTerra"]) == "Nemesis Sub-Terra"
    assert match_ride(NAMES, ["Nemesis Inferno", "nemesis-inferno", ""]) == "Nemesis Inferno"
    assert match_ride(NAMES, ["Nemesis", "nemesis", "Nemesis"]) == "Nemesis"
    assert match_ride(NAMES, ["Colossos Kampf Der Giganten", "colossos-kampf-der-giganten", ""]) == \
        "Colossos Kampf Der Giganten"
    assert match_ride(NAMES, ["Big Thunder Mountain Railroad WDW", "", ""]) == "Big Thunder Mountain"
    assert match_ride(NAMES, ["Space Mountain", "space-mountain", "SpaceMountain"]) is None


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _window(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    from ridesims_panel.profiles import Profile, ProfileStore
    from ridesims_panel.ui.main_window import MainWindow
    store = ProfileStore(tmp_path / "store")
    for n in NAMES:
        store.save(Profile(name=n))
    return MainWindow(store)


def test_follows_the_open_sim_and_says_when_no_ride(app, tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        w.sim.client_count(1)
        w.sim.handle({"t": "vars", "all": {"ESTOP": "1"}, "swf": "ColossusV1.swf"})
        assert w.profile.name == "Colossus" and w.cmb_ride.currentText() == "Colossus"
        w.sim.handle({"t": "vars", "all": {"ESTOP": "1"}, "swf": "SomeNewSim2.swf"})
        assert w.profile.name == "Colossus"                       # nothing matches: stays put
        assert "no ride set up for SomeNewSim" in w.lbl_sim.text()
        w.chk_follow.setChecked(False)
        w.sim.handle({"t": "vars", "all": {"ESTOP": "1"}, "swf": "nemesis.swf"})
        assert w.profile.name == "Colossus" and w.store.settings["ui_follow_sim"] is False
        w.chk_follow.setChecked(True)
        w._choose_ride("Default")
        w.sim.handle({"t": "vars", "all": {"ESTOP": "1"}, "swf": "ColossusV1.swf"})
        assert w.profile.name == "Colossus"
    finally:
        w.close()


def test_ride_editor_window_holds_the_editing_pages(app, tmp_path, monkeypatch):
    w = _window(tmp_path, monkeypatch)
    try:
        assert w.tabs.window() is w.editor and w.lst_profiles.window() is w.editor
        assert w.cmb_ride.window() is w and w.lbl_sim.window() is w and w.btn_lamptest.window() is w
        assert [w.tabs.tabText(i) for i in range(w.tabs.count())] == ["Controls", "Panel settings", "Light show"]
        w.open_editor()
        assert w.editor.isVisible()
        w.cmb_ride.setCurrentIndex(w.cmb_ride.findText("Nemesis"))
        w.cmb_ride.activated.emit(w.cmb_ride.currentIndex())
        assert w.profile.name == "Nemesis" and "Nemesis" in w.lbl_current.text()
        w.editor.close()
        assert w.store.settings.get("ui_editor_geometry")
    finally:
        w.close()
