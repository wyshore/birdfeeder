#!/bin/bash
# Puts the old birdfeeder back exactly as it was. The new one's photos are kept in ~/birdfeeder-data.
STATE=$HOME/.birdfeeder-rollback; CFG=/boot/firmware/config.txt; [ -f $CFG ] || CFG=/boot/config.txt
sudo systemctl disable -q --now birdfeeder-v3 2>/dev/null
sudo rm -rf /etc/systemd/system/birdfeeder-v3.service.d /etc/systemd/system.conf.d/birdfeeder.conf /etc/systemd/journald.conf.d/birdfeeder.conf
sudo rm -f /etc/systemd/system/birdfeeder-v3.service /etc/sudoers.d/birdfeeder-v3 /etc/NetworkManager/conf.d/birdfeeder-power.conf
sudo systemctl daemon-reload; sudo rfkill unblock wifi
[ -f "$STATE/config.txt" ] && sudo cp "$STATE/config.txt" $CFG
for f in "$STATE"/cron.*; do [ -f "$f" ] && sudo crontab -u "${f##*.}" "$f"; done
cat "$STATE/units" "$STATE/power_units" 2>/dev/null | sort -u | while read -r u; do sudo systemctl enable -q "$u"; done
[ -f "$STATE/target" ] && sudo systemctl set-default -q "$(cat "$STATE/target")"
[ -f "$STATE/avahi.conf" ] && sudo cp "$STATE/avahi.conf" /etc/avahi/avahi-daemon.conf
[ -f "$STATE/ufw80" ] && sudo ufw delete allow 80/tcp >/dev/null
mv "$STATE" "$STATE.used.$(date +%s)"; echo "Old system restored. Reboot to start it: sudo reboot"
