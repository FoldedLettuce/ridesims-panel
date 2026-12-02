import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from ridesims_panel.keys import NullSender, _K, linux_keycode  # noqa: E402
from ridesims_panel.profiles import Binding, ProfileStore  # noqa: E402
from ridesims_panel.ui.main_window import MainWindow  # noqa: E402
from ridesims_panel.updater import pick_release  # noqa: E402


def test_virtual_panel_end_to_end(tmp_path):
    app = QApplication.instance() or QApplication([])
    store = ProfileStore(tmp_path)
    store.settings.update(autoconnect=False, check_updates=False, pause_when_focused=False)
    w = MainWindow(store)
    w.engine.sender = sender = NullSender()
    w.profile.bindings["dispatch_left"] = Binding("hold", "space")
    w.show()
    w.set_virtual(True)
    face = w.virtual_window.face

    def run():
        QTest.qWait(80)

    def mouse(fn, input_id, button=Qt.LeftButton):
        fn(face, button, Qt.NoModifier, QPoint(face.control_pos(input_id).toPoint()))
        run()

    run()
    mouse(QTest.mouseClick, "power_key")
    assert w.virtual.powered and not w.engine.live and w.virtual.lamp_mask()
    mouse(QTest.mouseClick, "restart")           # acknowledges the lamp test
    assert w.engine.live and "VIRTUAL" in w.lbl_status.text()
    mouse(QTest.mousePress, "dispatch_left")
    assert sender.held == {"space"}
    mouse(QTest.mouseRelease, "dispatch_left")
    assert not sender.held
    mouse(QTest.mouseClick, "estop")
    assert w.engine.estop_latched and w.virtual.lamp_mask() & 1
    w.virtual_window.grab().save(os.environ.get("SHOT", str(tmp_path / "v.png")))
    mouse(QTest.mousePress, "dispatch_left", Qt.RightButton)
    assert sender.held == {"space"}
    w.virtual_window.close()
    run()
    assert not w.virtual_active and w.link is w.real_link and not sender.held
    assert w.cmb_port.isEnabled() and not w.act_virtual.isChecked()
    w.set_virtual(True)                          # reopen: key is still on
    run()
    assert w.virtual.powered
    w.close()
    assert w.virtual_window is None


def test_linux_keys_and_release_asset():
    assert linux_keycode(*_K["a"]) == 30 and linux_keycode(*_K["f12"]) == 88
    assert linux_keycode(*_K["up"]) == 103 and linux_keycode(*_K["delete"]) == 111
    assert all(linux_keycode(*v) for v in _K.values())
    rel = {"tag_name": "v9.0.0", "assets": [
        {"name": n, "browser_download_url": "u"} for n in
        ("RideSimsPanel-9.0.0.exe", "RideSimsPanel-Linux-9.0.0.tar.gz")]}
    assert pick_release([rel], "0.0.1", want_linux=True).asset_name.endswith(".tar.gz")
    assert pick_release([rel], "0.0.1").asset_name == "RideSimsPanel-9.0.0.exe"
