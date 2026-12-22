#!/bin/bash
# Turns off parts of the Pi the feeder never uses. Takes effect after a reboot. Undo with rollback.sh
set -euo pipefail
STATE=$HOME/.birdfeeder-rollback; mkdir -p "$STATE"; CFG=/boot/firmware/config.txt; [ -f $CFG ] || CFG=/boot/config.txt
[ -f "$STATE/config.txt" ] || cp $CFG "$STATE/config.txt"
if ! grep -q '# birdfeeder power' $CFG; then
  sudo sed -i -E 's/^dtoverlay=vc4-kms-v3d$/dtoverlay=vc4-kms-v3d,nohdmi/; s/^dtparam=audio=on/dtparam=audio=off/' $CFG
  printf '\n[all]\n# birdfeeder power\ndtoverlay=disable-bt\n' | sudo tee -a $CFG >/dev/null
fi
# No screen is attached, so skip the desktop. This also frees a lot of memory.
if [ "$(systemctl get-default)" = graphical.target ]; then echo graphical.target > "$STATE/target"; sudo systemctl set-default -q multi-user.target; echo "  off: desktop"; fi
for u in lightdm.service wayvnc-control.service smbd.service nmbd.service samba-ad-dc.service accounts-daemon.service udisks2.service NetworkManager-wait-online.service bluetooth.service hciuart.service ModemManager.service triggerhappy.service triggerhappy.socket cups.service cups-browsed.service apt-daily.timer apt-daily-upgrade.timer man-db.timer; do
  systemctl is-enabled -q $u 2>/dev/null && { echo $u >> "$STATE/power_units"; sudo systemctl disable -q --now $u; echo "  off: $u"; } || true
done
if [ -d /etc/NetworkManager/conf.d ]; then printf '[connection]\nwifi.powersave=3\n' | sudo tee /etc/NetworkManager/conf.d/birdfeeder-power.conf >/dev/null; fi
echo "Reboot to finish: sudo reboot"
