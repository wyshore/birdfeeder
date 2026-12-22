#!/bin/bash
# Gets the latest version from GitHub and restarts the feeder. Photos and settings aren't touched.
set -euo pipefail
{   # read the whole script first, because it replaces itself
cd "$(dirname "$0")/.."; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
curl -fsSL "https://github.com/wyshore/birdfeeder/archive/refs/heads/${1:-v3-local}.tar.gz" | tar xz -C "$T" --wildcards --strip-components=2 '*/v3/*'
[ -f "$T/feeder/__main__.py" ] || { echo "Download failed. Nothing was changed."; exit 1; }
.venv/bin/python -m compileall -q "$T/feeder" || { echo "The new version looks broken. Nothing was changed."; exit 1; }
cp -r "$T"/. .
sudo systemctl restart birdfeeder-v3
for i in $(seq 30); do curl -sf localhost/api/status >/dev/null && { echo "Updated and running."; exit 0; }; sleep 2; done
echo "It didn't start. See: journalctl -u birdfeeder-v3 -n 40"; exit 1
}
