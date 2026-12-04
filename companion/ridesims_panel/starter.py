"""Starter rides and light shows that ship with the app.

The rule: never overwrite, never duplicate. A starter ride is only written if there is no ride with that
name, and each one is offered once, so rides the user later deletes or renames do not come back.
"""

import json
from pathlib import Path
from typing import List

from .lightshow import FILE_NAME, LightShow, ShowStore
from .profiles import Profile, ProfileStore, slugify

STARTER_FILE = Path(__file__).with_name("starter_rides.json")
SEEDED = "seeded_rides"      # settings key: every starter ride that has already been dealt with


def load_starter() -> dict:
    return json.loads(STARTER_FILE.read_text("utf-8"))


def _slug(name: str) -> str:
    return slugify(name).lower()


def _fingerprint(p: Profile) -> str:
    d = p.to_dict()
    del d["name"]
    return json.dumps(d, sort_keys=True)


def _is_blank_default(p: Profile) -> bool:
    return p.to_dict() == Profile(name="Default").to_dict()


def seed(store: ProfileStore) -> int:
    """Run at launch, before the window opens. Returns how many rides were added."""
    try:
        data = load_starter()
    except (OSError, ValueError):
        return 0
    rides = [Profile.from_dict(d) for d in data["profiles"]]
    seeded = set(store.settings.get(SEEDED, []))
    mine = store.load_all()

    new_pc = not mine or all(_is_blank_default(p) for p in mine)
    if new_pc:
        _seed_shows(store.root, data.get("light_shows", []))

    have = {_slug(p.name) for p in mine}
    # A first run on a PC that already holds most of these rides is the library they came from. Anything
    # "missing" there was renamed or deleted on purpose, so add nothing.
    own_library = not seeded and sum(_slug(p.name) in have for p in rides) * 2 >= len(rides)

    added = 0
    if not own_library:
        # identical settings under another name = a renamed copy. Several starter rides share identical
        # settings with each other, so this only applies to rides the user already had.
        contents = {_fingerprint(p) for p in mine if not _is_blank_default(p)}
        for p in rides:
            slug = _slug(p.name)
            if slug in seeded or slug in have or _fingerprint(p) in contents:
                continue
            store.save(p)
            added += 1
        if added and new_pc and mine:
            store.delete("Default")      # the untouched placeholder is not needed any more

    store.settings[SEEDED] = sorted(seeded | {_slug(p.name) for p in rides})
    store.save_settings()
    return added


def restore_missing(store: ProfileStore) -> List[str]:
    """Menu action: bring back starter rides that are not there. Existing rides are left as they are."""
    rides = [Profile.from_dict(d) for d in load_starter()["profiles"]]
    missing = [p for p in rides if store.conflicts([p]) == []]
    for p in missing:
        store.save(p)
    return [p.name for p in missing]


def _seed_shows(root: Path, shows: list) -> None:
    """Only on a PC with no light show file yet."""
    if not shows or (Path(root) / FILE_NAME).exists():
        return
    store = ShowStore.__new__(ShowStore)
    store.path = Path(root) / FILE_NAME
    store.shows = [LightShow.from_dict(d) for d in shows]
    store.save()
