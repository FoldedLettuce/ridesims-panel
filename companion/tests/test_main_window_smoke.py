"""Builds the whole main window offscreen: every widget wires up and the folding sections remember their state."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["RIDESIMS_NO_HOST_INSTALL"] = "1"
QtWidgets = pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_main_window_builds_and_fits(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / ".local/share"))
    from ridesims_panel.profiles import ProfileStore
    from ridesims_panel.ui.main_window import MainWindow
    store = ProfileStore(tmp_path / "store") if "root" in ProfileStore.__init__.__code__.co_varnames else ProfileStore()
    w = MainWindow(store)
    try:
        assert not w.more.is_open() and not w.log_section.is_open()          # folded by default
        assert w.minimumSizeHint().height() <= 800
        w.more.set_open(True)
        w.log_section.set_open(True)
        assert w.store.settings["ui_more_open"] is True and w.store.settings["ui_log_open"] is True
        assert w.minimumSizeHint().height() <= 800                          # the Controls page scrolls instead
        w.sim.client_count(1)
        w.sim.handle({"t": "vars", "all": {"ESTOP": "1", "Power": "1", "SystemMode": "0"}, "swf": "ColossusV1.swf"})
        w._update_sim_status()
        assert "Colossus" in w.lbl_sim.text() and not w.lbl_sim_note.isHidden()
    finally:
        w.sim_server.close() if hasattr(w.sim_server, "close") else None
        w.close()
