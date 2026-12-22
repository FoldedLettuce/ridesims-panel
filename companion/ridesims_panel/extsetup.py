"""Browser add-on setup: the app carries the "Ride Sims Panel Link" add-on and copies it to a fixed folder,
so Chrome's "Load unpacked" (or Firefox's temporary load) can point at a path that stays put between updates."""
import shutil
import sys
from pathlib import Path

from .profiles import data_dir

SKIP = {"test", "experimental", "node_modules", "README.md"}


def bundled_dir() -> Path:
    """The add-on as shipped with the app: next to the package when frozen, the repo's extension/ from source."""
    base = Path(getattr(sys, "_MEIPASS", ""))
    for cand in (base / "extension", Path(__file__).resolve().parents[2] / "extension"):
        if (cand / "manifest.json").exists():
            return cand
    raise FileNotFoundError("browser add-on not found next to the app")


def install_dir() -> Path:
    return data_dir() / "browser-extension"


def copy_out() -> Path:
    """Copy (or refresh) the add-on into the fixed folder and return it. Reloading the add-on picks up the update."""
    src, dst = bundled_dir(), install_dir()
    dst.mkdir(parents=True, exist_ok=True)
    for old in dst.iterdir():
        if old.is_file():
            old.unlink()
    for f in src.iterdir():
        if f.is_file() and f.name not in SKIP:
            shutil.copy2(f, dst / f.name)
    return dst


STEPS = """<b>Chrome / Edge / Brave</b> (once):<ol>
<li>Open <code>chrome://extensions</code> and turn on <b>Developer mode</b> (top right).</li>
<li>Click <b>Load unpacked</b> and pick the folder this button opened.</li>
<li>Open a sim on ridesims.com. The add-on's toolbar badge shows <b>ON</b> once it is linked to this app.</li></ol>
<b>Firefox</b>: <code>about:debugging</code> &rarr; This Firefox &rarr; <b>Load Temporary Add-on</b> &rarr; pick
<code>manifest.json</code> in that folder (Firefox forgets it when it closes).<br><br>
After an app update, press this button again and click the add-on's reload arrow."""
