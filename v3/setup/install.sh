#!/bin/bash
# Installs the local birdfeeder next to the old one. The old system is switched off, never deleted.
# Undo everything with: bash setup/rollback.sh
set -euo pipefail
cd "$(dirname "$0")/.."; V3=$PWD; ME=$(id -un); [ "$ME" = root ] && { echo "Run this without sudo."; exit 1; }
STATE=$HOME/.birdfeeder-rollback; mkdir -p "$STATE"
case "$(python3 -c 'import struct,sys;print(struct.calcsize("P")*8, "%d.%d"%sys.version_info[:2])')" in
  64*) RUNTIME=ai-edge-litert;;
  "32 3.11") RUNTIME=tflite-runtime==2.14.0;;      # the last version built for 32-bit Raspberry Pi OS
  *) echo "Unsupported Python on 32-bit Raspberry Pi OS. Nothing was changed."; exit 1;;
esac

echo "== Python packages"
sudo apt-get update -qq
sudo apt-get install -y -qq tzdata python3-venv python3-picamera2 python3-gpiozero python3-lgpio python3-pil python3-smbus2 avahi-daemon rfkill >/dev/null
[ -d .venv ] || python3 -m venv --system-site-packages .venv
.venv/bin/pip install -q "$RUNTIME"
.venv/bin/python - <<'P'
from feeder import vision
from PIL import Image
import time
vision.find(Image.new("RGB", (640, 360))); t = time.time(); vision.find(Image.new("RGB", (640, 360))); print("bird detector works: %.1fs per photo" % (time.time() - t))
P

echo "== Switching off the old system"
for f in $(grep -lE 'master_control|Birdfeeder/pi' /etc/systemd/system/*.service 2>/dev/null || true); do
  u=$(basename "$f"); [ "$u" = birdfeeder.service ] && grep -q "$V3" "$f" && continue
  systemctl is-enabled -q "$u" && { echo "$u" >> "$STATE/units"; sudo systemctl disable -q --now "$u"; echo "  disabled $u"; }
done
for who in "$ME" root; do
  C=$(sudo crontab -u "$who" -l 2>/dev/null || true)
  if grep -qE '^[^#].*(Birdfeeder|master_control|data_logger)' <<<"$C"; then
    [ -f "$STATE/cron.$who" ] || printf '%s\n' "$C" > "$STATE/cron.$who"
    sed -E '/^[^#].*(Birdfeeder|master_control|data_logger)/s/^/#old# /' <<<"$C" | sudo crontab -u "$who" -; echo "  paused old cron jobs for $who"
  fi
done
sudo pkill -f PythonScripts/master_control.py || true; sleep 2
sudo pkill -f 'PythonScripts/(camera_server|motion_capture|system_updater)\.py' || true

echo "== Starting the new one"
.venv/bin/python -m setup.import_old --settings-only "$HOME/Birdfeeder/pi" || echo "  (old camera settings not copied)"
if sudo ufw status 2>/dev/null | grep -q '^Status: active' && ! sudo ufw status | grep -q '^80/tcp'; then sudo ufw allow 80/tcp >/dev/null; touch "$STATE/ufw80"; echo "  opened the app's port in the firewall"; fi
A=/etc/avahi/avahi-daemon.conf      # friendly address on the home network; the Pi's own name stays the same
if ! grep -q '^host-name=' $A; then cp $A "$STATE/avahi.conf"; sudo sed -i '/^\[server\]/a host-name=birdfeeder' $A; sudo systemctl restart avahi-daemon; fi
echo "$ME ALL=(root) NOPASSWD: /usr/sbin/rfkill block wifi, /usr/sbin/rfkill unblock wifi" | sudo tee /etc/sudoers.d/birdfeeder-v3 >/dev/null
sudo chmod 440 /etc/sudoers.d/birdfeeder-v3; sudo visudo -cqf /etc/sudoers.d/birdfeeder-v3
sudo tee /etc/systemd/system/birdfeeder-v3.service >/dev/null <<U
[Unit]
Description=Birdfeeder
After=network.target
[Service]
User=$ME
WorkingDirectory=$V3
ExecStartPre=+/usr/sbin/rfkill unblock wifi
ExecStartPre=-+/bin/sh -c 'echo none > /sys/class/leds/ACT/trigger; echo 0 > /sys/class/leds/ACT/brightness'
ExecStart=$V3/.venv/bin/python -u -m feeder
ExecStopPost=+/usr/sbin/rfkill unblock wifi
Environment=MALLOC_ARENA_MAX=2 MALLOC_TRIM_THRESHOLD_=131072
AmbientCapabilities=CAP_NET_BIND_SERVICE
Restart=always
RestartSec=10
[Install]
WantedBy=multi-user.target
U
sudo systemctl daemon-reload; bash setup/steady.sh >/dev/null; sudo systemctl enable -q birdfeeder-v3; sudo systemctl restart birdfeeder-v3
for i in $(seq 30); do curl -sf localhost/api/status >/dev/null && break; sleep 2; done
curl -sf localhost/api/status >/dev/null || { echo "It did not start. See: journalctl -u birdfeeder-v3 -n 40"; exit 1; }
echo; echo "The Pi thinks it is $(date "+%H:%M, %A")"; free -m | sed -n 1,2p; echo; echo "Done. Open http://birdfeeder.local  (or http://$(hostname -I | cut -d' ' -f1))"
