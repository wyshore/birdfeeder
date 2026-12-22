# Birdfeeder v3: local, no cloud

The Pi takes photos, filters out empty ones, names the birds and serves the app. Any phone or laptop on the home WiFi opens it in a browser.

| Command (on the Pi, from this folder) | What it does |
|---|---|
| `bash setup/install.sh` | Installs v3 beside the old system and switches the old one off (nothing is deleted) |
| `bash setup/bring_photos.sh` | Copies old photos out of Firebase and sorts them |
| `bash setup/save_power.sh` | Turns off HDMI, Bluetooth and other unused parts, then reboot |
| `bash setup/update.sh` | Gets the latest version from GitHub and restarts |
| `bash setup/steady.sh` | Lower power spikes, crash-proof logs, restart if frozen (install.sh runs it too) |
| `bash setup/rollback.sh` | Puts the old system back |
| `journalctl -u birdfeeder-v3 -f` | Shows what it's doing |

**Phone:** open the address, then Share > Add to Home Screen. **Welcome note:** add `#gift` to the address. **Debug page:** add `#workshop`.

## How it works
- `feeder/watch.py`: the motion sensor wakes the camera, and the picture decides the rest. Frames are kept only if something changed, and a burst ends when the scene goes still. Every photo with a bird is kept as one visit.
- `feeder/brain.py`: runs recognition in a separate process that is frozen whenever a burst is being taken, so the two never draw power together.
- `feeder/vision.py`: a quick SSD check rules out empty photos, EfficientDet-Lite1 confirms animals, then an iNaturalist MobileNet names them from 32 local species. Unsure ones go to "Who's this?".
- `feeder/power.py`: battery readings, daylight hours, late-night WiFi rest.
- `feeder/__main__.py`: the web server. `web/`: the app, no build step.
- Photos and records live in `~/birdfeeder-data`. Empty photos clear after 3 days. Bird photos are never deleted automatically. If the card gets nearly full, old unpicked ones drop to a phone-sized copy.

## Working on it without a feeder
`BIRD_FAKE_CAMERA=some/photos BIRD_PORT=8099 python -m feeder`, and `python -m tests.test_feeder some/photos empty.jpg`

Models are from [google-coral/test_data](https://github.com/google-coral/test_data) (Apache 2.0). Font: Bricolage Grotesque (OFL).
