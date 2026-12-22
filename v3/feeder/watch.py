"""Waits for the motion sensor, photographs visitors and decides who they are."""
import json, os, threading, time
from datetime import datetime
from PIL import Image
from . import trail, vision, power
from .camera import open_camera
from .diag import log
from .store import PHOTOS, VIEWS, THUMBS, q, run, settings, tidy

MERGE = 90   # the same species back within this many seconds is still the same visit


def shrink(im, size=1600):
    """A small copy made directly, because a full-size copy costs 36 MB on a Pi with 512."""
    k = min(1, size / max(im.size))
    return im.resize((round(im.width * k), round(im.height * k)), Image.BILINEAR, reducing_gap=2)


def save_photo(im, vid, taken, score, box, small=False, why=None):
    """Full photo, a phone-sized copy, and a square thumbnail zoomed in on the bird."""
    name = datetime.fromtimestamp(taken).strftime("%Y%m%d_%H%M%S_") + f"{int(taken * 1000) % 1000:03d}.jpg"
    view = shrink(im)
    if not small:
        ex = Image.Exif(); ex[306] = datetime.fromtimestamp(taken).strftime("%Y:%m:%d %H:%M:%S")
        im.save(PHOTOS / name, quality=92, exif=ex)
    view.save(VIEWS / name, quality=82)
    area = vision.square(im.size, box, 1.5) if box else ((im.width - im.height) // 2, 0, (im.width + im.height) // 2, im.height)
    im.resize((420, 420), Image.BILINEAR, box=area, reducing_gap=2).save(THUMBS / name, quality=80)
    return run("INSERT INTO photos(visit,taken,file,score,box,why) VALUES(?,?,?,?,?,?)", vid, taken, name, score, json.dumps(box) if box else None, json.dumps(why) if why else None)


class Visit:
    """Builds one visit photo by photo, so only a single full-size image is ever in memory."""
    def __init__(self, source="motion"):
        self.source, self.id, self.names, self.empty = source, None, [], None

    def add(self, im, t, score, box):
        """score and box are the detector's best idea, even if it's below the cutoff. Returns True if it counts as a bird."""
        if not box or score < settings["detect_min"]:
            if self.id is None and (self.empty is None or score > self.empty[2]["score"]):
                self.empty = (shrink(im), t, {"score": score, "box": box})      # keep the most bird-like of the empties
            return False
        if self.id is None:
            self.id = run("INSERT INTO visits(started,ended,kind,source) VALUES(?,?,'unknown',?)", t, t, self.source)
        names = vision.name(im, box)
        why = {"score": score, "box": box, "names": [[k, round(names[k], 3)] for k in sorted(names, key=names.get, reverse=True)[:3]]}
        pid = save_photo(im, self.id, t, score, box, why=why)
        if score >= .3:      # a faint box is too unsure to earn a name
            self.names.append((pid, names))
        return True

    def close(self, keep_unknown=False):
        """Name the visit. Returns its id, or None when nothing was photographed."""
        if self.id is None:
            if not self.empty: return None
            im, t, why = self.empty
            vid = run("INSERT INTO visits(started,ended,kind,source) VALUES(?,?,?,?)", t, t, "unknown" if keep_unknown else "empty", self.source)
            save_photo(im, vid, t, 0, None, small=True, why=why)
            return vid
        # Two different birds can share a visit. Each surely named species gets its own; unsure photos stay with the main one.
        sure = {}
        for pid, scores in self.names:
            kind, species, _, _ = vision.decide([scores])
            if kind == "bird": sure.setdefault(species, []).append((pid, scores))
        main = max(sure, key=lambda k: len(sure[k])) if sure else None
        for species in [k for k in sure if k != main]:
            pids = [pid for pid, _ in sure[species]]
            t0, t1 = [r["taken"] for r in q("SELECT min(taken) taken FROM photos WHERE id IN (%s) UNION ALL SELECT max(taken) FROM photos WHERE id IN (%s)" % ((",".join("?" * len(pids)),) * 2), *pids, *pids)]
            vid = run("INSERT INTO visits(started,ended,kind,source) VALUES(?,?,'unknown',?)", t0, t1, self.source)
            for pid in pids: run("UPDATE photos SET visit=? WHERE id=?", vid, pid)
            self._finish(vid, [n for _, n in sure[species]])
        self.id = self._finish(self.id, [n for pid, n in self.names if not any(pid == x for k in sure if k != main for x, _ in sure[k])])
        return self.id

    def _finish(self, vid, names):
        kind, species, score, guesses = vision.decide(names)
        t0, t1 = (q("SELECT min(taken) a, max(taken) b FROM photos WHERE visit=?", vid)[0][k] for k in "ab")
        run("UPDATE visits SET started=?,ended=?,kind=?,species=?,score=?,guesses=? WHERE id=?", t0, t1, kind, species, score, json.dumps(guesses), vid)
        if kind == "bird" and self.source == "motion":
            prev = q("SELECT id FROM visits WHERE kind='bird' AND species=? AND source='motion' AND id<>? AND ended BETWEEN ? AND ? ORDER BY ended DESC LIMIT 1",
                     species, vid, t0 - MERGE, t0)
            if prev:
                run("UPDATE photos SET visit=? WHERE visit=?", prev[0]["id"], vid)
                run("UPDATE visits SET ended=?, score=max(score,?) WHERE id=?", t1, score, prev[0]["id"])
                run("DELETE FROM visits WHERE id=?", vid)
                return prev[0]["id"]
        return vid


class Feeder:
    def __init__(self):
        self.cam = open_camera()
        self.busy = threading.Lock()          # held by whoever is using the camera
        self.motion = threading.Event()
        self.want_live = False
        self.frame, self.frame_no, self.cond = None, 0, threading.Condition()
        self.viewers, self.live_until = 0, 0
        self.pir = None
        self.pause_until = self.test_until = 0
        self.moves, self.last_move, self.forced = 0, None, False
        self.awake_until = time.monotonic() + 900   # reachable for 15 minutes after every start

    # ---- motion ----
    def run(self):
        if not os.environ.get("BIRD_FAKE_CAMERA"):
            from gpiozero import DigitalInputDevice   # hardware interrupt: no polling while it waits
            self.pir = DigitalInputDevice(4, pull_up=False)
            self.pir.when_activated = self.motion.set
        threading.Thread(target=self._chores, daemon=True).start()
        log("feeder started")
        while True:
            self.motion.wait(); self.motion.clear()
            self.moves += 1; self.last_move = time.time()
            why = None if self.forced and not self.want_live else self.not_now()
            log(("pretend movement" if self.forced else "movement") + (f", ignored: {why}" if why else ""))
            self.forced = False
            if why:
                if why == "short rest": self.look_again()
                continue
            try:
                self.capture_visit()
            except Exception as e:
                log(f"capture failed: {e!r}"); time.sleep(5)
            trail.step("idle")
            self.look_again()

    def poke(self):
        """The Workshop's pretend button: one visit right now, day or night."""
        if self.want_live: return "The live view is using the camera. Stop it first."
        self.forced = True; self.motion.set()

    def not_now(self):
        if not settings["watching"]: return "Watch for birds is off"
        if not (power.daylight() or time.monotonic() < self.test_until): return "it's dark out"
        if power.low(): return "battery is low"
        if trail.shaky(): return "it stopped suddenly 3 times, so it's taking a 30 minute break"
        if self.want_live: return "live view is using the camera"
        if time.monotonic() < self.pause_until: return "short rest"

    def look_again(self):
        """The sensor only speaks up when movement starts. If it's still going after our rest, count that as new movement."""
        self.motion.wait(max(0, self.pause_until - time.monotonic()))      # the pretend button can cut the rest short
        if self.pir and self.pir.value: self.motion.set()

    def capture_visit(self):
        visit, misses, hits = Visit(), 0, 0
        with self.busy:
            trail.step("starting the camera", power.volts())
            self.cam.start_stills(); on = True
            try:
                while True:
                    time.sleep(.6)      # let exposure and focus settle
                    t = time.time()
                    im = self.cam.grab(); self.cam.rest(); on = False
                    trail.step("looking for a bird", power.volts())
                    score, box = vision.find(im)
                    if box and score >= settings["detect_min"]: trail.step("naming and saving the photo")
                    found = visit.add(im, t, score, box)
                    im = None           # let go of 36 MB before taking the next one
                    hits, misses = (hits + 1, 0) if found else (hits, misses + 1)
                    if hits >= settings["max_photos"] or misses >= 3 or self.want_live: break
                    time.sleep(max(0, (settings["photo_gap"] if found else .7) - .6 - (time.time() - t)))
                    trail.step("taking another photo", power.volts())
                    self.cam.wake(); on = True
            finally:
                if on: self.cam.stop()
        trail.step("finishing a visit")
        visit.close(); os.sync()      # onto the card now, in case the battery dies
        r = q("SELECT v.kind, s.name FROM visits v LEFT JOIN species s ON s.id=v.species WHERE v.id=?", visit.id) if visit.id else []
        log(f"visit: {hits} photos, {(r[0]['name'] or 'not sure who') if r else 'gone'}" if hits else "movement, but no bird in the picture")
        self.pause_until = time.monotonic() + (20 if hits >= settings["max_photos"] else 0 if hits else 10)

    def take_photo(self):
        """The shutter button: works with or without the live view."""
        if self.want_live and self.frame:
            im = self.cam.grab()
        else:
            with self.busy:
                self.cam.start_stills()
                try:
                    time.sleep(1); im = self.cam.grab()
                finally:
                    self.cam.stop()
        score, box = vision.find(im)
        v = Visit("snapshot"); t = time.time()
        v.add(im, t, score, box)
        return v.close(keep_unknown=True)

    def power_test(self):
        """Ten seconds each of detector, camera, and both. If the Pi goes down, the recorder shows which one did it."""
        if self.want_live or not self.busy.acquire(blocking=False): return log("power test skipped: the camera is busy")
        im = Image.new("RGB", (1152, 648), (90, 110, 80))

        def think(sec):
            end = time.monotonic() + sec
            while time.monotonic() < end: vision.find(im)
        try:
            log("power test 1 of 3: bird detector only"); trail.step("power test: detector only", power.volts()); think(10)
            log("power test 2 of 3: camera only"); trail.step("power test: camera only", power.volts())
            self.cam.start_stills()
            try:
                time.sleep(10)
                log("power test 3 of 3: both together"); trail.step("power test: both together", power.volts()); think(10)
            finally: self.cam.stop()
            log("power test passed: all three stages survived")
        except Exception as e: log(f"power test failed: {e!r}")
        finally: self.busy.release(); trail.step("idle")

    # ---- live view ----
    def _on_frame(self, b):
        with self.cond:
            self.frame, self.frame_no = b, self.frame_no + 1
            self.cond.notify_all()

    def frames(self):
        """Yields JPEG frames. The camera starts with the first viewer and stops soon after the last leaves."""
        with self.cond:
            self.viewers += 1
            self.live_until = time.monotonic() + settings["live_minutes"] * 60
            if not self.want_live:
                self.want_live = True
                threading.Thread(target=self._live, daemon=True).start()
        seen = 0
        try:
            while True:
                with self.cond:
                    if not self.cond.wait_for(lambda: self.frame_no != seen and self.frame or not self.want_live, timeout=25) or not self.want_live:
                        return
                    seen, f = self.frame_no, self.frame
                yield f
        finally:
            with self.cond: self.viewers -= 1

    def _live(self):
        try:
            with self.busy:
                trail.step("live view", power.volts())
                self.cam.start_live(self._on_frame)
                try:
                    idle = 0
                    while time.monotonic() < self.live_until and idle < 4:
                        time.sleep(1); idle = 0 if self.viewers else idle + 1
                finally:
                    self.cam.stop(); trail.step("idle")
        except Exception as e:
            log(f"live view failed: {e!r}")
        finally:
            with self.cond:
                self.want_live, self.frame = False, None
                self.cond.notify_all()

    # ---- slow background jobs ----
    def _chores(self):
        n, resting = 0, False
        while True:
            try:
                if n % 5 == 0: power.log_energy()
                if n % 720 == 0: tidy()
                rest = power.radio_rest() and power.clock_ok() and time.monotonic() > self.awake_until and not self.want_live
                if rest != resting:
                    power.wifi(not rest); resting = rest
            except Exception as e:
                log(f"chore failed: {e!r}")
            n += 1; time.sleep(60)
