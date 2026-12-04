from ridesims_panel.lightshow import NO_BUTTON, ShowStore, builtin_shows, panel_checksum, panel_lines, panel_problem
from ridesims_panel.profiles import Profile, ProfileStore
from ridesims_panel.protocol import INPUT_BY_ID, parse_line
from ridesims_panel.starter import load_starter, restore_missing, seed
from ridesims_panel.virtual import VirtualPanel

N = len(load_starter()["profiles"])


def test_new_pc_gets_everything_once(tmp_path):
    s = ProfileStore(tmp_path)
    assert seed(s) == N == len(s.list_names())
    assert [sh.to_dict() for sh in ShowStore(tmp_path).shows] == load_starter()["light_shows"]
    assert seed(ProfileStore(tmp_path)) == 0


def test_untouched_default_is_replaced(tmp_path):
    s = ProfileStore(tmp_path)
    s.ensure_default()
    assert seed(s) == N and "Default" not in s.list_names()


def test_existing_library_is_left_alone(tmp_path):
    s = ProfileStore(tmp_path)
    for d in load_starter()["profiles"]:
        s.save(Profile.from_dict(d))
    p = s.load("Helix")
    p.volume = 3
    s.save(p)
    s.rename("Apocalyspe", "Apocalypse")
    s.delete("Duel")
    before = {f.name: f.read_text() for f in s.dir.glob("*.json")}
    assert seed(s) == 0
    assert {f.name: f.read_text() for f in s.dir.glob("*.json")} == before
    assert not (tmp_path / "lightshows.json").exists()
    assert sorted(restore_missing(s)) == ["Apocalyspe", "Duel"]   # only when asked
    assert s.load("Helix").volume == 3


def test_small_own_library_gets_missing_rides_without_overwriting(tmp_path):
    s = ProfileStore(tmp_path)
    s.save(Profile(name="Helix", volume=1))
    assert seed(s) == N - 1 and s.load("Helix").volume == 1
    s.delete("Duel")
    assert seed(s) == 0 and "Duel" not in s.list_names()


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


def test_virtual_panel_plays_saved_shows_alone(tmp_path):
    c = Clock()
    v = VirtualPanel(tmp_path, clock=c)
    v.start()
    shows = builtin_shows()
    fn = INPUT_BY_ID["function"].bit
    for line in panel_lines(shows, True, 3, fn, True):
        assert len(line) < 47
        v.send(line)
    i = v.show_info
    assert (i.count, i.current, i.checksum) == (len(shows), 3, panel_checksum(shows))
    assert parse_line(v._shows_line())[1] == i
    v.set_companion_closed(True)
    v.set_input("power_key", True)
    c.t += 3
    v.tick()
    assert v.ready and v.lamp_mask() == shows[3].steps[0].lamps
    v.set_input("function", True)
    assert v.show_info.current == 4 and v.lamp_mask() == shows[4].steps[0].lamps
    v.set_companion_closed(False)                       # app comes back: normal lamp test again
    assert v.lamp_test
    assert VirtualPanel(tmp_path).show_info.current == 4


def test_size_limit():
    assert not panel_problem(builtin_shows())
    assert panel_problem(builtin_shows() * 20)
    assert panel_lines(builtin_shows(), False, 0, NO_BUTTON, False)[-1] == "SE 0 0 255 0"
