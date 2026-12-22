"""Runs without a Pi: python -m tests.test_feeder PHOTO_FOLDER EMPTY_PHOTO"""
import os, sys, tempfile, time, json, urllib.request, urllib.error, subprocess
from datetime import datetime
from pathlib import Path
folder, empty = sys.argv[1:3]
os.environ.update(BIRD_DATA=tempfile.mkdtemp(), BIRD_RAM=tempfile.mkdtemp(), BIRD_FAKE_CAMERA=folder)
from PIL import Image
from feeder import store, watch, power
from feeder.camera import controls


class Cam:
    def __init__(s, frames): s.f = list(frames)
    def start_stills(s): pass
    def stop(s): pass
    def grab(s): return Image.open(s.f.pop(0) if len(s.f) > 1 else s.f[0]).convert("RGB")


import threading
from feeder import trail
F = watch.Feeder(); B = lambda *n: [Path(folder) / f"{x}.jpg" for x in n]
visits = lambda: [store.visit(x["id"]) for x in store.q("SELECT id FROM visits ORDER BY id")]


def shoot(frames, most):
    store.update_settings({"burst_gap": .2, "burst_max": most}); F.cam = Cam(frames); F.burst()
    F.sort_burst(next(x for r in (watch.RAM, watch.CARD) for x in r.glob("*")))


shoot([empty], 3)
v = visits(); assert [x["kind"] for x in v] == ["empty"] and len(v[0]["photos"]) == 1, v
assert not list(store.PHOTOS.iterdir()) and F.waiting() == 0      # false alarms leave no full-size files
shoot(B("Sparrow1", "Sparrow2") + [empty] + B("Sparrow3", "Sparrow4"), 5)      # the empty one in the middle is dropped
v = visits()[-1]; assert v["species"] == "song-sparrow" and len(v["photos"]) == 4 and not v["confirmed"], v
shoot(B("Sparrow1", "Sparrow2", "Sparrow3"), 3)      # same bird straight back: same visit
v = visits()[-1]; assert len(visits()) == 2 and len(v["photos"]) == 7, v
for x in visits(): store.delete_visit(x["id"])
assert not list(store.PHOTOS.iterdir())
shoot(B("Bird3", "Bird5", "Chickadee8"), 3)      # two species become two visits
assert {x["species"]: len(x["photos"]) for x in visits()} == {"dark-eyed-junco": 2, "black-capped-chickadee": 1}
# a crash halfway through sorting: nothing half-filed, and the burst is still there to redo
F.cam = Cam([empty]); F.burst(); d = next(watch.RAM.glob("*")); (d / "tries").write_text("xx"); n = len(visits()); F.sort_burst(d); assert not d.exists() and len(visits()) == n
# unchanged empty photos are skipped, but a bird turning up in the same scene is still found
F.seen.clear(); store.update_settings({"burst_gap": .2, "burst_max": 6}); v = watch.Visit(seen=F.seen)
for k in range(5): v.look(empty, 1e9 + k)
assert v.skipped == 4
import numpy as np
from feeder import vision
base = vision.scene(Image.open(empty).convert("RGB")); spot = base.copy(); spot[30:35, 40:46] -= 60
assert vision.same_scene(base, base + 1) and not vision.same_scene(base, spot)
# delete and undo, even after the numbers have been reused
x = visits()[0]; ids = [p["id"] for p in x["photos"]]; b = store.trash(ids); assert store.visit(x["id"]) is None
assert (store.PHOTOS / x["photos"][0]["file"]).exists(); store.run("INSERT INTO visits(id,started,ended,kind,source) VALUES(?,1,1,'empty','motion')", x["id"])
store.undo(b); back = [y for y in visits() if y["started"] == x["started"]][0]; assert len(back["photos"]) == len(ids) and back["species"] == x["species"]
store.run("DELETE FROM visits WHERE started=1"); b = store.trash([back["photos"][0]["id"]]); store.run("UPDATE trash SET t=1"); store.tidy(); assert not (store.PHOTOS / back["photos"][0]["file"]).exists()
n = len(visits())
# reasons not to shoot
F.pause_until = 0; F.test_until = time.monotonic() + 99; assert F.not_now() is None, F.not_now()
F.want_live = True; assert "live" in F.not_now() and F.poke(); F.want_live = False
# the whole loop, including the pretend button in the dark and movement that never stops
class Pir: value = 0
F.pir = Pir(); store.update_settings({"burst_max": 3}); real = power.daylight; power.daylight = lambda: False; F.test_until = 0
threading.Thread(target=F.run, daemon=True).start(); time.sleep(.3)
F.motion.set(); time.sleep(.5); assert F.moves == 1 and len(visits()) == n
assert F.poke() is None; time.sleep(6); assert len(visits()) == n + 1, len(visits())
F.test_until = time.monotonic() + 99; Pir.value = 1; m = F.moves; F.motion.set(); time.sleep(9); Pir.value = 0; assert F.moves >= m + 2, F.moves
time.sleep(6); assert F.waiting() == 0; power.daylight = real
trail.step("looking for a bird"); trail.begin(); assert trail.crashes()[0]["step"] == "looking for a bird" and not trail.crashes()[0]["pi"]
trail.step("stopped"); trail.begin(); assert len(trail.crashes()) == 1
v = store.visit(F.take_photo()); assert v["kind"] == "unknown" and len(v["photos"]) == 1 and (store.PHOTOS / v["photos"][0]["file"]).exists()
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
