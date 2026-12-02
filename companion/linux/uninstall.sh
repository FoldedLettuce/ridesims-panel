#!/usr/bin/env bash
# Removes the app. Profiles and settings are kept unless you pass --purge.
set -euo pipefail
rm -f "$HOME/.local/bin/ridesims-panel" \
      "${XDG_DATA_HOME:-$HOME/.local/share}/applications/ridesims-panel.desktop" \
      "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/ridesims-panel.desktop"
sudo rm -f /etc/udev/rules.d/70-ridesims-panel.rules /etc/modules-load.d/ridesims-panel.conf
if [ "${1:-}" = "--purge" ]; then rm -rf "${XDG_CONFIG_HOME:-$HOME/.config}/RideSimsPanel"; fi
rm -rf "$HOME/.local/opt/ridesims-panel"
echo "RideSims Panel removed."
