#!/usr/bin/env bash
# Builds RideSimsPanel-Linux-<version>.tar.gz into companion/release-linux (run from anywhere).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
VERSION=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' ridesims_panel/__init__.py)
pyinstaller --noconfirm --onedir --windowed --name RideSimsPanel --add-data "ridesims_panel/starter_rides.json:ridesims_panel" --add-data "ridesims_panel/sim_profiles:ridesims_panel/sim_profiles" --add-data "../extension:extension" \
  --distpath dist-linux --workpath build-linux run.py
NAME="RideSimsPanel-Linux-$VERSION"
rm -rf release-linux && mkdir -p "release-linux/$NAME"
cp -a dist-linux/RideSimsPanel "release-linux/$NAME/app"
cp linux/install.sh linux/uninstall.sh linux/70-ridesims-panel.rules "release-linux/$NAME/"
tar -C release-linux -czf "release-linux/$NAME.tar.gz" "$NAME"
rm -rf "release-linux/$NAME"
echo "release-linux/$NAME.tar.gz"
