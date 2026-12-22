"""Runs without a Pi: python -m tests.test_feeder PHOTO_FOLDER EMPTY_PHOTO"""
import os, sys, tempfile, time, json, urllib.request, urllib.error, subprocess
from datetime import datetime
from pathlib import Path
folder, empty = sys.argv[1:3]
os.environ.update(BIRD_DATA=tempfile.mkdtemp(), BIRD_FAKE_CAMERA=folder)
from PIL import Image
from feeder import store, watch, power
from feeder.camera import controls


class Cam:
    def __init__(s, frames): s.f = list(frames)
    def start_stills(s): pass
    def stop(s): pass
    rest = wake = stop
    def grab(s): return Image.open(s.f.pop(0) if len(s.f) > 1 else s.f[0]).convert("RGB")


store.update_settings({"photo_gap": .5})
F = watch.Feeder()
bird = sorted(Path(folder).glob("Sparrow[1-4].jpg"))
F.cam = Cam([empty]); F.capture_visit()
v = store.q("SELECT * FROM visits"); assert [x["kind"] for x in v] == ["empty"], v
F.cam = Cam(bird + [empty]); F.capture_visit(); F.capture_visit()
v = store.q("SELECT * FROM visits WHERE kind='bird'"); assert len(v) == 1 and v[0]["species"] == "song-sparrow", v
assert len(store.visit(v[0]["id"])["photos"]) == 4
F.cam = Cam(bird + [empty]); F.capture_visit()      # same bird straight back: same visit
v = store.q("SELECT * FROM visits WHERE kind='bird'"); assert len(v) == 1 and len(store.visit(v[0]["id"])["photos"]) == 8, v
# two species in one visit become two visits
for x in store.q('SELECT id FROM visits'): store.delete_visit(x['id'])
assert not list(store.PHOTOS.iterdir())
F.cam = Cam([Path(folder) / n for n in ('Bird3.jpg', 'Bird5.jpg', 'Chickadee8.jpg')] + [empty]); F.capture_visit()
v = {x['species']: len(store.visit(x['id'])['photos']) for x in store.q('SELECT * FROM visits')}
assert v == {'dark-eyed-junco': 2, 'black-capped-chickadee': 1}, v
# movement that carries on through the rest after a false alarm still counts
import threading
class Pir: value = 1
F.pir = Pir(); F.pause_until = time.monotonic() + .2; F.motion.clear(); F.look_again(); assert F.motion.is_set(); F.pir = None; F.motion.clear()
F.pause_until = 0; F.test_until = time.monotonic() + 99; assert F.not_now() is None, F.not_now()
F.want_live = True; assert "live" in F.not_now(); F.want_live = False
# the whole loop, from a movement to a saved visit
F.cam = Cam([empty]); n = len(store.q("SELECT id FROM visits")); threading.Thread(target=F.run, daemon=True).start(); F.motion.set(); time.sleep(6)
assert len(store.q("SELECT id FROM visits")) == n + 1 and F.moves == 1
# the pretend button works in the dark, and the recorder notices a sudden stop
F.test_until = 0; F.pause_until = 0; n = len(store.q("SELECT id FROM visits")); assert F.poke() is None; time.sleep(6)
assert len(store.q("SELECT id FROM visits")) == n + 1
from feeder import trail
trail.step("looking for a bird"); trail.begin(); assert trail.crashes()[0]["step"] == "looking for a bird" and not trail.crashes()[0]["pi"]
trail.step("stopped"); trail.begin(); assert len(trail.crashes()) == 1
F.power_test(); assert not F.busy.locked()
assert all(json.loads(p["why"])["score"] >= 0 for p in store.q("SELECT why FROM photos"))
# settings refuse nonsense
s = store.update_settings({"sleep_hour": 99, "watching": "yes", "evil": 1, "camera": {"wb": "purple", "ev": 9, "shutter": 1000}})
assert s["sleep_hour"] == 24 and s["watching"] is True and "evil" not in s and s["camera"]["wb"] == "auto" and s["camera"]["ev"] == 3
c = controls(s["camera"]); assert c["ExposureTime"] == 1000 and "AeEnable" not in c
# sun times for Langley BC
os.environ["TZ"] = "America/Vancouver"; time.tzset()
up, down = power.sun(datetime(2026, 12, 21).date()); print("Dec 21", up.time(), down.time())
utc = lambda d: (d.astimezone().timestamp() % 86400) / 60      # compared in UTC because BC no longer changes its clocks
assert abs(utc(up) - (16 * 60 + 4)) < 8 and abs(utc(down) - 17) < 8, (up, down)
store.settings["sleep_hour"] = 23
assert power.radio_rest(datetime(2026, 12, 21, 23, 5)) and power.radio_rest(datetime(2026, 12, 22, 5)) and not power.radio_rest(datetime(2026, 12, 22, 9, 0)) and not power.radio_rest(datetime(2026, 12, 22, 20))
assert power.percent(3.0) == 0 and power.percent(4.2) == 100 and 40 < power.percent(3.82) < 50
print("all good")
