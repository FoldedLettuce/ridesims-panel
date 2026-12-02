import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from ridesims_panel.lightshow import LightShow, ShowStore, builtin_shows, mask_of  # noqa: E402
from ridesims_panel.profiles import ProfileStore  # noqa: E402
from ridesims_panel.ui.main_window import MainWindow  # noqa: E402
from test_engine import Rig  # noqa: E402

ORDER = ("function", "restraints_unlock", "restart", "estop",
         "dispatch_left", "restraints_lock", "dispatch_right")


def test_sequence_fill_builds_up_then_clears_and_loops():
    s = builtin_shows()[0]
    t, lit = 0.0, 0
    for step, lamp in zip(s.steps, ORDER):
        lit |= mask_of(lamp)
        assert s.mask_at(t + 0.001) == lit
        t += step.ms / 1000
    assert s.mask_at(t + 0.001) == 0
    assert s.mask_at(s.total_ms / 1000 + 0.001) == mask_of("function")


def test_store_round_trip_merge_and_bad_file(tmp_path):
    st = ShowStore(tmp_path)
    n = len(st.shows)
    assert st.merge([st.shows[0].copy()]) == 0
    changed = st.shows[0].copy()
    changed.steps[0].ms = 999
    assert st.merge([changed]) == 1
    again = ShowStore(tmp_path)
    assert len(again.shows) == n + 1 and again.shows[-1].name == "Sequence fill 2"
    again.path.write_text("garbage", "utf-8")
    assert len(ShowStore(tmp_path).shows) == n
    assert (tmp_path / "lightshows.json.bad").exists()


def test_engine_runs_show_without_sending_keys():
    r = Rig()
    r.power_up()
    r.engine.start_show(builtin_shows()[0])
    before = len(r.downs())
    r.advance(0.01)
    assert r.sent[-1 if r.sent[-1] != "H" else -2] == f"L {mask_of('function'):X}"
    r.state("power_key", "dispatch_left", "estop", "restart")
    r.advance(0.4)
    assert len(r.downs()) == before and not r.sender.held
    assert f"L {mask_of('function', 'restraints_unlock'):X}" in r.sent
    r.state()                      # key off
    r.advance(0.1)
    assert r.engine._lamp_mask() == 0
    r.power_up()                   # key back on: starts from the first step
    assert r.engine._lamp_mask() == mask_of("function")
    r.engine.stop_show()
    r.state("power_key", "dispatch_left")
    assert "space" in r.sender.held


def test_ui_edit_run_and_export(tmp_path):
    app = QApplication.instance() or QApplication([])
    store = ProfileStore(tmp_path)
    store.settings.update(autoconnect=False, check_updates=False)
    w = MainWindow(store)
    page = w.show_page
    assert page.current.name == "Sequence fill"
    page.btn_run.click()
    assert w.engine.show is page.current and "Stop" in page.btn_run.text()
    n = len(page.current.steps)
    page.add_step()
    page.boxes[1]["estop"].setChecked(True)
    page.durations[1].setValue(750)
    saved = ShowStore(tmp_path).shows[0]
    assert len(saved.steps) == n + 1
    assert saved.steps[1].lamps == mask_of("estop") and saved.steps[1].ms == 750
    page.cmb_show.setCurrentIndex(1)
    assert w.engine.show.name == "Chase"
    page.btn_run.click()
    assert w.engine.show is None
    assert LightShow.from_dict(json.loads(json.dumps(saved.to_dict()))).to_dict() == saved.to_dict()
    w.show()
    w.tabs.setCurrentWidget(page)
    page.cmb_show.setCurrentIndex(0)
    w.shows.restore_builtins()
    page.reload()
    page.btn_run.click()
    w.engine._show_start -= 1.3
    w._tick_show()
    app.processEvents()
    w.grab().save(os.environ.get("SHOT", str(tmp_path / "shot.png")))
    w.close()
