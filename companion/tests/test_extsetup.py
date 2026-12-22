from ridesims_panel import extsetup


def test_addon_copies_to_a_fixed_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(extsetup, "data_dir", lambda: tmp_path)
    d = extsetup.copy_out()
    names = {p.name for p in d.iterdir()}
    assert {"manifest.json", "bridge.js", "core.js", "relay.js", "background.js"} <= names
    assert "test" not in names and "experimental" not in names
