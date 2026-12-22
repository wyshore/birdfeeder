"""Shoot first, sort later. The motion sensor starts a quick burst; once the birds have gone, a second worker
looks through the burst, throws out empty photos and works out who came."""
import collections, json, os, shutil, threading, time
from datetime import datetime
from pathlib import Path
from PIL import Image
from . import trail, vision, power
from .camera import open_camera
from .diag import log
from .store import DATA, PHOTOS, VIEWS, THUMBS, q, run, settings, tidy

MERGE = 90          # the same species back within this many seconds is still the same visit...
MERGE_MAX = 30      # ...unless that would make a huge pile of photos to go through
WAIT_MAX = 150      # photos allowed to queue up before new bursts wait
# Bursts wait in memory, so false alarms never wear out the SD card. Anything big spills over to the card.
RAM, CARD = Path(os.environ.get("BIRD_RAM", "/dev/shm/birdfeeder")), DATA / "waiting"


def shrink(im, size=1600):
    k = min(1, size / max(im.size))
    return im.resize((round(im.width * k), round(im.height * k)), Image.BILINEAR, reducing_gap=2)


def open_half(path):
    """Opens a big photo at half size. JPEGs can do that directly, which is several times faster than shrinking later."""
    im = Image.open(path); im.draft("RGB", (2304, 1296))
    return im.convert("RGB")


def open_tiny(path):
    im = Image.open(path); im.draft("RGB", (576, 324)); return im


def write_jpeg(im, path, taken):
    ex = Image.Exif(); ex[306] = datetime.fromtimestamp(taken).strftime("%Y:%m:%d %H:%M:%S")
    im.save(path, "JPEG", quality=90, exif=ex)


class Visit:
    """Turns the photo files of one burst into a visit."""
    def __init__(self, source="motion", seen=None):
        self.seen = collections.deque(maxlen=6) if seen is None else seen      # fingerprints of scenes known to be empty
        self.skipped = 0
        self.source, self.id, self.names, self.empty, self.found = source, None, [], None, []

    def look(self, path, taken, always=False):
        """Judge one photo. always=True keeps it even without a bird (someone already named it, or pressed the shutter)."""
        mark = vision.scene(open_tiny(path))
        if not always and any(vision.same_scene(mark, m) for m in self.seen):
            self.skipped += 1
            if self.empty is None: self.empty = (shrink(open_half(path)), taken, {"score": 0, "box": None, "same": True})
            return False
        im = open_half(path)
        score, box = vision.find(im)
        if score < .1: self.seen.append(mark)      # only when it's clearly empty, so a near miss is never copied to the next photo
        if not box or score < settings["detect_min"]:
            why = {"score": score, "box": box}
            if not always:
                if self.empty is None or score > self.empty[2]["score"]: self.empty = (shrink(im), taken, why)
                return False
            box, names = None, None
        else:
            names = vision.name(im, box)
            why = {"score": score, "box": box, "names": [[k, round(names[k], 3)] for k in sorted(names, key=names.get, reverse=True)[:3]]}
        name = datetime.fromtimestamp(taken).strftime("%Y%m%d_%H%M%S_") + f"{int(taken * 1000) % 1000:03d}.jpg"
        self._small(im, name, box)
        self.found.append((Path(path), name, taken, score, box, why, names))
        return bool(box)

    def _small(self, im, name, box):
        shrink(im).save(VIEWS / name, quality=82)
        area = vision.square(im.size, box, 1.5) if box else ((im.width - im.height) // 2, 0, (im.width + im.height) // 2, im.height)
        im.resize((420, 420), Image.BILINEAR, box=area, reducing_gap=2).save(THUMBS / name, quality=80)

    def close(self, move=True):
        """File everything. Nothing is recorded until here, so a crash halfway just means the burst is looked at again."""
        if not self.found:
            if not self.empty: return None
            im, t, why = self.empty
            name = datetime.fromtimestamp(t).strftime("%Y%m%d_%H%M%S_") + f"{int(t * 1000) % 1000:03d}.jpg"
            self._small(im, name, None)
            vid = run("INSERT INTO visits(started,ended,kind,source) VALUES(?,?,'empty',?)", t, t, self.source)
            run("INSERT OR IGNORE INTO photos(visit,taken,file,why) VALUES(?,?,?,?)", vid, t, name, json.dumps(why))
            return vid
        self.id = run("INSERT INTO visits(started,ended,kind,source) VALUES(?,?,'unknown',?)", self.found[0][2], self.found[-1][2], self.source)
        for path, name, taken, score, box, why, names in self.found:
            if not move:
                try: os.link(path, PHOTOS / name)      # same file, second name: takes no extra space
                except FileExistsError: pass
                except OSError: shutil.copyfile(path, PHOTOS / name)
            else: shutil.move(str(path), PHOTOS / name)
            pid = run("INSERT OR REPLACE INTO photos(visit,taken,file,score,box,why) VALUES(?,?,?,?,?,?)", self.id, taken, name, score if box else 0,
                      json.dumps(box) if box else None, json.dumps(why))
            if names and score >= .3: self.names.append((pid, names))      # a faint box is too unsure to earn a name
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
            if prev and q("SELECT count(*) n FROM photos WHERE visit IN (?,?)", prev[0]["id"], vid)[0]["n"] <= MERGE_MAX:
                run("UPDATE photos SET visit=? WHERE visit=?", prev[0]["id"], vid)
                run("UPDATE visits SET ended=?, score=max(score,?) WHERE id=?", t1, score, prev[0]["id"])
                run("DELETE FROM visits WHERE id=?", vid)
                return prev[0]["id"]
        return vid


class Feeder:
    def __init__(self):
        self.cam = open_camera()
        self.busy = threading.Lock()          # held by whoever is using the camera
        self.motion, self.work = threading.Event(), threading.Event()
        self.quiet = threading.Event(); self.quiet.set()      # off while a burst is being taken: sorting steps aside
        self.want_live = False
        self.frame, self.frame_no, self.cond = None, 0, threading.Condition()
        self.viewers, self.live_until = 0, 0
        self.pir = None
        self.seen = collections.deque(maxlen=6)
        self.pause_until = self.test_until = 0
        self.moves, self.last_move, self.forced = 0, None, False
        self.awake_until = time.monotonic() + 900   # reachable for 15 minutes after every start

    # ---- taking photos ----
    def run(self):
        if not os.environ.get("BIRD_FAKE_CAMERA"):
            from gpiozero import DigitalInputDevice   # hardware interrupt: no polling while it waits
            self.pir = DigitalInputDevice(4, pull_up=False)
            self.pir.when_activated = self.motion.set
        threading.Thread(target=self._chores, daemon=True).start()
        threading.Thread(target=self._sorter, daemon=True).start()
        self.work.set()      # anything left from before a restart
        log("feeder started")
        while True:
            self.motion.wait(); self.motion.clear()
            self.moves += 1; self.last_move = time.time()
            why = None if self.forced and not self.want_live else self.not_now()
            forced, self.forced = self.forced, False
            log(("pretend movement" if forced else "movement") + (f", ignored: {why}" if why else ""))
            if not why:
                try: self.burst(forced)
                except Exception as e: log(f"capture failed: {e!r}"); self.pause_until = time.monotonic() + 5
            self.motion.wait(max(0, self.pause_until - time.monotonic()))
            # The sensor only speaks up when movement starts, so ask whether it's still going.
            if self.pir and self.pir.value and why in (None, "short rest"): self.motion.set()

    def not_now(self):
        if not settings["watching"]: return "Watch for birds is off"
        if not (power.daylight() or time.monotonic() < self.test_until): return "it's dark out"
        if power.low(): return "battery is low"
        if trail.shaky(): return "it stopped suddenly 3 times, so it's taking a 30 minute break"
        if self.want_live: return "live view is using the camera"
        if self.waiting() >= WAIT_MAX: return "still sorting earlier photos"
        if time.monotonic() < self.pause_until: return "short rest"

    def poke(self):
        """The Workshop's pretend button: one burst right now, day or night."""
        if self.want_live: return "The live view is using the camera. Stop it first."
        self.forced = True; self.motion.set()

    def waiting(self):
        return sum(1 for d in (RAM, CARD) for _ in d.glob("*/*.jpg"))

    def burst(self, forced=False):
        self.quiet.clear()
        try: self._burst(forced)
        finally: self.quiet.set(); self.work.set()

    def _burst(self, forced):
        """Photos as fast as the camera allows, until the movement stops. No detection here at all."""
        room = shutil.disk_usage(RAM.parent).free > 80e6 and sum(f.stat().st_size for f in RAM.glob("*/*.jpg")) < 50e6
        t0 = time.time(); d = (RAM if room else CARD) / f"{t0:.3f}"; d.mkdir(parents=True)
        least = 5 if forced else 3
        n, still = 0, time.monotonic()
        with self.busy:
            trail.step("taking a burst of photos", power.volts())
            self.cam.start_stills()
            try:
                time.sleep(.5)      # let the exposure settle
                while n < settings["burst_max"] and not self.want_live:
                    t = time.time(); im = self.cam.grab()
                    write_jpeg(im, d / f"{t:.3f}.jpg", t); im = None; n += 1
                    if self.pir and self.pir.value: still = time.monotonic()
                    if n >= least and time.monotonic() - still > 1.5: break
                    time.sleep(max(0, settings["burst_gap"] - (time.time() - t)))
            finally: self.cam.stop()
        (d / "done").touch(); trail.step("idle")
        log(f"took {n} photos in {time.time() - t0:.0f} seconds")
        self.pause_until = time.monotonic() + (3 if n >= settings["burst_max"] else 0)

    # ---- sorting them ----
    def _sorter(self):
        try: os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)      # the app and the camera come first
        except OSError: pass
        while True:
            self.work.wait(); self.work.clear()
            while True:
                todo = sorted((x for r in (RAM, CARD) for x in r.glob("*") if x.is_dir()), key=lambda x: x.name)
                if not todo: break
                self.quiet.wait()
                try: self.sort_burst(todo[0])
                except Exception as e: log(f"sorting failed: {e!r}"); shutil.rmtree(todo[0], ignore_errors=True)

    def sort_burst(self, d):
        # A burst that has already brought the Pi down twice isn't worth a third go.
        tries = d / "tries"; n = len(tries.read_text()) if tries.exists() else 0
        if n >= 2: log("skipped a burst that failed twice"); return shutil.rmtree(d, ignore_errors=True)
        tries.write_text("x" * (n + 1))
        t0, v, files = time.time(), Visit(seen=self.seen), sorted(d.glob("*.jpg"))
        for f in files:
            self.quiet.wait()
            while self.want_live: time.sleep(1)      # one demanding job at a time
            trail.step("looking for birds in a photo")
            try: v.look(f, float(f.stem))
            except (OSError, ValueError) as e: log(f"unreadable photo skipped: {e}")
        vid = v.close(); os.sync(); shutil.rmtree(d, ignore_errors=True); trail.step("idle")
        r = q("SELECT s.name FROM visits v JOIN species s ON s.id=v.species WHERE v.id=?", vid) if vid else []
        log(f"sorted {len(files)} photos in {time.time() - t0:.0f} seconds ({v.skipped} unchanged): " + (f"{len(v.found)} with a bird, {r[0]['name'] if r else 'not sure who'}" if v.found else "nobody there"))

    def take_photo(self):
        """The shutter button: works with or without the live view."""
        t = time.time(); f = DATA / f"snap_{t:.3f}.jpg"
        if self.want_live and self.frame: im = self.cam.grab()
        else:
            with self.busy:
                self.cam.start_stills()
                try: time.sleep(.8); im = self.cam.grab()
                finally: self.cam.stop()
        write_jpeg(im, f, t); im = None
        v = Visit("snapshot"); v.look(f, t, always=True)
        return v.close()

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
