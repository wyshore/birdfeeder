#!/bin/bash
# Copies the old photos out of Firebase (read only), then sorts them into the new bird book. Safe to run again.
set -euo pipefail
cd "$(dirname "$0")/.."; OLD=${1:-$HOME/Birdfeeder/pi}; OUT=$HOME/birdfeeder-salvage
PY=""; for p in $(find "$HOME" -maxdepth 6 -path '*/bin/python3' -not -path "$PWD/*" 2>/dev/null) /usr/bin/python3; do "$p" -c 'import firebase_admin' 2>/dev/null && { PY=$p; break; }; done
[ -n "$PY" ] || { echo "Couldn't find the old system's Python with firebase-admin."; exit 1; }
"$PY" setup/salvage_firebase.py "$OLD/birdfeeder-sa.json" "$OUT"
echo "Sorting. This takes a few seconds per photo."
sudo systemctl stop birdfeeder-v3 2>/dev/null || true
trap 'sudo systemctl start birdfeeder-v3 2>/dev/null || true' EXIT
.venv/bin/python -m setup.import_old "$OUT" "$OLD"
echo "Done. The originals are still in $OUT"
