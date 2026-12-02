#!/usr/bin/env bash
# Installs RideSims Panel Companion for the current user. Only the permission rules need sudo.
#   ./install.sh              install or upgrade
#   ./install.sh --autostart  also start it when you log in
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_DIR="$HOME/.local/opt/ridesims-panel"
BIN="$HOME/.local/bin/ridesims-panel"
DESKTOP="${XDG_DATA_HOME:-$HOME/.local/share}/applications/ridesims-panel.desktop"
AUTOSTART="${XDG_CONFIG_HOME:-$HOME/.config}/autostart/ridesims-panel.desktop"
RULES=/etc/udev/rules.d/70-ridesims-panel.rules
MODULES=/etc/modules-load.d/ridesims-panel.conf

update=0; autostart=0; wait_pid=""
while [ $# -gt 0 ]; do
  case "$1" in
    --update) update=1 ;;
    --autostart) autostart=1 ;;
    --wait-pid) wait_pid="$2"; shift ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done
if [ "$(id -u)" = 0 ]; then echo "Run this as your normal user, not with sudo." >&2; exit 1; fi

# the in-app updater waits for the old copy to exit
if [ -n "$wait_pid" ]; then
  for _ in $(seq 100); do kill -0 "$wait_pid" 2>/dev/null || break; sleep 0.2; done
fi

mkdir -p "$(dirname "$APP_DIR")" "$(dirname "$BIN")" "$(dirname "$DESKTOP")"
rm -rf "$APP_DIR.new"
cp -a "$HERE/app" "$APP_DIR.new"
cp "$HERE/uninstall.sh" "$APP_DIR.new/uninstall.sh"
touch "$APP_DIR.new/.installed"
rm -rf "$APP_DIR"
mv "$APP_DIR.new" "$APP_DIR"
ln -sfn "$APP_DIR/RideSimsPanel" "$BIN"

cat > "$DESKTOP" <<DESK
[Desktop Entry]
Type=Application
Name=RideSims Panel
Comment=Companion app for the RideSims control panel
Exec="$APP_DIR/RideSimsPanel"
Icon=input-gaming
Terminal=false
Categories=Game;Utility;
StartupWMClass=ridesims-panel
DESK
if [ "$autostart" = 1 ]; then
  mkdir -p "$(dirname "$AUTOSTART")"
  cp "$DESKTOP" "$AUTOSTART"
fi

if [ "$update" = 1 ]; then
  setsid "$APP_DIR/RideSimsPanel" >/dev/null 2>&1 &
  exit 0
fi

if ! cmp -s "$HERE/70-ridesims-panel.rules" "$RULES" 2>/dev/null; then
  echo "Setting up access to the virtual keyboard and the panel's serial port (needs sudo)..."
  sudo install -Dm644 "$HERE/70-ridesims-panel.rules" "$RULES"
  echo uinput | sudo tee "$MODULES" >/dev/null
  sudo modprobe uinput
  sudo udevadm control --reload-rules
  sudo udevadm trigger --subsystem-match=misc --subsystem-match=tty
  sudo udevadm settle || true
fi

echo "Installed. Start 'RideSims Panel' from your app menu, or run: $APP_DIR/RideSimsPanel"
echo "If keys or the panel are not accessible, log out and back in once."
