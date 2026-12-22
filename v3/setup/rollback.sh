#!/bin/bash
# Puts the old birdfeeder back exactly as it was. The new one's photos are kept in ~/birdfeeder-data.
STATE=$HOME/.birdfeeder-rollback; CFG=/boot/firmware/config.txt; [ -f $CFG ] || CFG=/boot/config.txt
sudo systemctl disable -q --now birdfeeder-v3 2>/dev/null
sudo rm -f /etc/systemd/system/birdfeeder-v3.service /etc/sudoers.d/birdfeeder-v3 /etc/NetworkManager/conf.d/birdfeeder-power.conf
sudo systemctl daemon-reload; sudo rfkill unblock wifi
[ -f "$STATE/config.txt" ] && sudo cp "$STATE/config.txt" $CFG
for f in "$STATE"/cron.*; do [ -f "$f" ] && sudo crontab -u "${f##*.}" "$f"; done
cat "$STATE/units" "$STATE/power_units" 2>/dev/null | sort -u | while read -r u; do sudo systemctl enable -q "$u"; done
mv "$STATE" "$STATE.used.$(date +%s)"; echo "Old system restored. Reboot to start it: sudo reboot"
