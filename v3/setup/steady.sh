#!/bin/bash
# Makes the Pi steadier: lower peak power, logs that survive a crash, and an automatic restart if it freezes.
set -euo pipefail
sudo mkdir -p /etc/systemd/system/birdfeeder-v3.service.d /etc/systemd/system.conf.d /etc/systemd/journald.conf.d /var/log/journal
sudo tee /etc/systemd/system/birdfeeder-v3.service.d/steady.conf >/dev/null <<'U'
[Service]
# 800 MHz instead of 1000: a little slower, with a noticeably smaller spike in current.
ExecStartPre=-+/bin/sh -c 'for c in /sys/devices/system/cpu/cpu[0-9]*/cpufreq; do echo 800000 > $c/scaling_max_freq; done'
U
printf '[Manager]\nRuntimeWatchdogSec=15\n' | sudo tee /etc/systemd/system.conf.d/birdfeeder.conf >/dev/null
printf '[Journal]\nStorage=persistent\nSystemMaxUse=50M\n' | sudo tee /etc/systemd/journald.conf.d/birdfeeder.conf >/dev/null
sudo systemctl daemon-reexec; sudo systemctl daemon-reload; sudo systemctl restart systemd-journald birdfeeder-v3
echo "Done."
