"""Native messaging host for the Ride Sims add-on.

The browser starts this host itself (it cannot reach the running companion directly), so the host is
a small relay: browser <-> stdin/stdout (4-byte length + JSON) <-> 127.0.0.1:PORT (one JSON per line)
<-> the companion. If the companion is not running yet the relay keeps trying, so starting the app
later still links up without reloading the sim.

install() registers the host for the current user (Chrome, Chromium, Brave, Edge and Firefox) and is
called by the companion on every start, so moving or updating the app never breaks the link.
"""

import json
import os
import socket
import struct
import sys
import threading
import time
from pathlib import Path
from typing import List

HOST_NAME = "com.foldedlettuce.ridesims_panel"
PORT = int(os.environ.get("RIDESIMS_SIMLINK_PORT", "47811"))
CHROME_ID = "fcpeedmogoaeedaenhgkldppfdgggkgb"
FIREFOX_ID = "rsr-recon@foldedlettuce"


def is_host_launch(argv: List[str]) -> bool:
    """Browsers start a native host with the caller's origin (Chrome) or add-on id (Firefox) as an argument."""
    return any(a.startswith("chrome-extension://") or a == FIREFOX_ID for a in argv[1:])


# ------------------------------------------------------------------ relay --
def relay_main() -> int:
    if sys.platform == "win32":
        import msvcrt
        msvcrt.setmode(0, os.O_BINARY)
        msvcrt.setmode(1, os.O_BINARY)
    out_lock = threading.Lock()
    state = {"sock": None}

    def read_exact(n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = os.read(0, n - len(buf))
            if not chunk:
                raise EOFError
            buf += chunk
        return buf

    def to_browser(obj) -> None:
        data = json.dumps(obj).encode()
        with out_lock:
            os.write(1, struct.pack("<I", len(data)) + data)

    def connector() -> None:
        told = None
        while True:
            if state["sock"] is None:
                try:
                    s = socket.create_connection(("127.0.0.1", PORT), timeout=1)
                    s.settimeout(None)
                    state["sock"] = s
                    to_browser({"t": "native-hello", "relay": True, "app": "ridesims-panel"})
                    told = True
                    threading.Thread(target=from_app, args=(s,), daemon=True).start()
                except OSError:
                    if told is not False:
                        to_browser({"t": "native-hello", "relay": False, "note": "companion app not running"})
                        told = False
            time.sleep(2)

    def from_app(s: socket.socket) -> None:
        try:
            for line in s.makefile("rb"):
                try:
                    to_browser(json.loads(line))
                except ValueError:
                    pass
        except OSError:
            pass
        if state["sock"] is s:
            state["sock"] = None
            to_browser({"t": "native-hello", "relay": False, "note": "companion app closed"})

    threading.Thread(target=connector, daemon=True).start()
    try:
        while True:
            n = struct.unpack("<I", read_exact(4))[0]
            msg = read_exact(n)
            s = state["sock"]
            if s is not None:
                try:
                    s.sendall(msg + b"\n")
                except OSError:
                    state["sock"] = None
    except (EOFError, OSError):
        pass   # browser closed the port
    return 0


# --------------------------------------------------------------- install --
def _host_command(data_dir: Path) -> str:
    """Path the browser runs: the app itself when frozen, else a wrapper around this Python."""
    folder = data_dir / "native-host"
    folder.mkdir(parents=True, exist_ok=True)
    frozen = getattr(sys, "frozen", False)
    if sys.platform == "win32":
        if frozen:
            return sys.executable          # the .exe sees the origin argument and runs the relay
        wrapper = folder / "ridesims_panel_host.bat"
        pkg_root = Path(__file__).resolve().parent.parent
        wrapper.write_text(f'@echo off\r\ncd /d "{pkg_root}"\r\n"{sys.executable}" -u -m ridesims_panel.nmhost %*\r\n')
        return str(wrapper)
    wrapper = folder / "ridesims_panel_host.sh"
    if frozen:
        body = f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'
    else:
        pkg_root = Path(__file__).resolve().parent.parent
        body = f'#!/bin/sh\ncd "{pkg_root}" || exit 1\nexec "{sys.executable}" -u -m ridesims_panel.nmhost "$@"\n'
    wrapper.write_text(body)
    wrapper.chmod(0o755)
    return str(wrapper)


def install(data_dir: Path, home: Path = None, uninstall: bool = False) -> List[str]:
    """Register (or remove) the host for this user. Returns what was done, for the log."""
    home = Path(home or Path.home())
    path = _host_command(data_dir) if not uninstall else ""
    base = {"name": HOST_NAME, "description": "RideSims Panel Companion sim link", "path": path, "type": "stdio"}
    chrome_m = dict(base, allowed_origins=[f"chrome-extension://{CHROME_ID}/"])
    firefox_m = dict(base, allowed_extensions=[FIREFOX_ID])
    done: List[str] = []

    def write(p: Path, data: dict) -> None:
        if uninstall:
            if p.exists():
                p.unlink()
                done.append(f"removed {p}")
            return
        text = json.dumps(data, indent=2)
        try:
            if p.exists() and p.read_text(encoding="utf-8") == text:
                return
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text, encoding="utf-8")
            done.append(f"wrote {p}")
        except OSError as e:
            done.append(f"could not write {p}: {e}")

    if sys.platform == "win32":
        import winreg
        folder = data_dir / "native-host"
        cm, fm = folder / f"{HOST_NAME}.chrome.json", folder / f"{HOST_NAME}.firefox.json"
        write(cm, chrome_m)
        write(fm, firefox_m)
        keys = [(r"Software\Google\Chrome\NativeMessagingHosts", cm), (r"Software\Microsoft\Edge\NativeMessagingHosts", cm),
                (r"Software\BraveSoftware\Brave-Browser\NativeMessagingHosts", cm),
                (r"Software\Chromium\NativeMessagingHosts", cm), (r"Software\Mozilla\NativeMessagingHosts", fm)]
        for k, manifest in keys:
            full = k + "\\" + HOST_NAME
            try:
                if uninstall:
                    winreg.DeleteKey(winreg.HKEY_CURRENT_USER, full)
                    done.append(f"removed HKCU\\{full}")
                else:
                    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, full) as h:
                        winreg.SetValueEx(h, "", 0, winreg.REG_SZ, str(manifest))
            except OSError:
                pass
        return done

    if sys.platform == "darwin":
        chrome_dirs = [home / "Library/Application Support/Google/Chrome/NativeMessagingHosts"]
        ff_dirs = [home / "Library/Application Support/Mozilla/NativeMessagingHosts"]
    else:
        chrome_dirs = [home / ".config/google-chrome/NativeMessagingHosts", home / ".config/chromium/NativeMessagingHosts",
                       home / ".config/BraveSoftware/Brave-Browser/NativeMessagingHosts",
                       home / ".config/microsoft-edge/NativeMessagingHosts"]
        ff_dirs = [home / ".mozilla/native-messaging-hosts"]
    # only for browsers that are set up on this PC (their config folder exists)
    for d in chrome_dirs:
        if d.parent.exists() or uninstall:
            write(d / f"{HOST_NAME}.json", chrome_m)
    for d in ff_dirs:
        if d.parent.exists() or uninstall:
            write(d / f"{HOST_NAME}.json", firefox_m)
    return done


if __name__ == "__main__":
    sys.exit(relay_main())
