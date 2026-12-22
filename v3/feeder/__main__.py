"""The whole feeder in one small program: python -m feeder"""
import json, os, signal, threading, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse
import shutil
from . import diag, power, store, trail
from .store import q, run, settings
from .watch import Feeder

WEB = Path(__file__).resolve().parent.parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".woff2": "font/woff2",
         ".png": "image/png", ".jpg": "image/jpeg", ".json": "application/json", ".webmanifest": "application/manifest+json", ".svg": "image/svg+xml"}
feeder = Feeder()
STARTED = time.time()


def status():
    counts = {r["kind"]: r["n"] for r in q("SELECT kind, count(*) n FROM visits GROUP BY kind")}
    up, down = power.sun()
    last = q("SELECT started FROM visits WHERE kind<>'empty' ORDER BY started DESC LIMIT 1")
    disk = shutil.disk_usage(store.DATA)
    return {"now": time.time(), "battery": power.battery(), "counts": counts, "photos": q("SELECT count(*) n FROM photos")[0]["n"],
            "last": last[0]["started"] if last else None, "sunrise": up.timestamp(), "sunset": down.timestamp(),
            "daylight": power.daylight(), "resting": power.low(), "waiting": feeder.waiting(), "news": q("SELECT count(*) n, max(id) m FROM photos")[0], "live": feeder.want_live, "free_gb": round(disk.free / 1e9, 1), "started": STARTED,
            "settings": settings}


def visits(a):
    where, args = ["kind=?"], [a.get("kind", "bird")]
    if a.get("before"): where.append("started<?"); args.append(float(a["before"]))
    if a.get("species"): where.append("species=?"); args.append(a["species"])
    if a.get("fav"): where.append("EXISTS(SELECT 1 FROM photos p WHERE p.visit=v.id AND p.fav=1)")
    n = min(200, int(a.get("n", 60)))
    return store.with_photos(q(f"SELECT v.*, s.name FROM visits v LEFT JOIN species s ON s.id=v.species WHERE {' AND '.join('v.' + w if not w.startswith('EXISTS') else w for w in where)} ORDER BY started DESC LIMIT ?", *args, n))


def species():
    rows = q("""SELECT s.*, count(v.id) visits, min(v.started) first, max(v.started) last,
      coalesce((SELECT file FROM photos WHERE id=s.cover),
        (SELECT p.file FROM photos p JOIN visits w ON w.id=p.visit WHERE w.species=s.id AND w.kind='bird' ORDER BY p.fav DESC, p.score DESC LIMIT 1)) photo
      FROM species s LEFT JOIN visits v ON v.species=s.id AND v.kind='bird' GROUP BY s.id""")
    order = {c[0]: i for i, c in enumerate(store.CATALOG)}
    rows = [r for r in rows if r["visits"] or not r["custom"]]
    return sorted(rows, key=lambda r: (not r["visits"], -r["visits"], order.get(r["id"], 99)))


def hours(sid):
    out = [0] * 24
    for r in q("SELECT started FROM visits WHERE species=? AND kind='bird'", sid): out[datetime.fromtimestamp(r["started"]).hour] += 1
    return out


def energy(a):
    """Battery and solar history, averaged into at most 360 points so long ranges stay quick on a phone."""
    h = min(2160, max(1, float(a.get("hours", 24)))); now = time.time(); w = max(300, h * 10)
    rows = q("SELECT avg(t) t, avg(battery) battery, avg(solar) solar FROM energy WHERE t>? AND battery>2 GROUP BY cast(t/? AS INTEGER) ORDER BY t", now - h * 3600, w)
    return {"from": now - h * 3600, "to": now, "step": w, "points": [[round(r["t"]), power.percent(r["battery"]), round(r["battery"], 3), round(max(0, r["solar"]), 3)] for r in rows]}


def workshop():
    left = max(0, round(feeder.test_until - time.monotonic()))
    return {**diag.system(), "moving": bool(feeder.pir and feeder.pir.value), "moves": feeder.moves, "last_move": feeder.last_move, "test_left": left,
            "blocked": feeder.not_now(), "camera": "live view" if feeder.want_live else "taking photos" if feeder.busy.locked() else "off", "waiting": feeder.waiting(), "events": diag.events(), "crashes": trail.crashes()[:5]}


def review():
    """Every photo the models have judged, newest decision first, with their reasons."""
    rows = q("""SELECT p.id, p.file, p.taken, p.why, p.verdict, v.id visit, v.kind, v.confirmed, s.name FROM photos p JOIN visits v ON v.id=p.visit
      LEFT JOIN species s ON s.id=v.species WHERE p.why IS NOT NULL ORDER BY p.id DESC LIMIT 400""")
    for r in rows: r["why"] = json.loads(r["why"])
    tally = q("SELECT v.kind, sum(p.verdict=1) yes, sum(p.verdict=0) no FROM photos p JOIN visits v ON v.id=p.visit WHERE p.verdict IS NOT NULL GROUP BY v.kind")
    return {"photos": rows, "tally": tally, "cutoff": settings["detect_min"], "names": {r["id"]: r["name"] for r in q("SELECT id, name FROM species")}}


def edit_visit(vid, d):
    batch = None
    if d.get("species"):
        sid = store.species_id(d["species"])
        if sid: run("UPDATE visits SET kind='bird', species=?, confirmed=1 WHERE id=?", sid, vid)
    elif d.get("kind") in ("empty", "unknown"):
        run("UPDATE visits SET kind=?, species=NULL, confirmed=0 WHERE id=?", d["kind"], vid)
    if isinstance(d.get("keep"), list) and d["keep"]:      # keep these photos, delete the rest of the visit
        mine = {p["id"] for p in q("SELECT id FROM photos WHERE visit=?", vid)}
        if set(d["keep"]) & mine and mine - set(d["keep"]): batch = store.trash(mine - set(d["keep"]))
    if isinstance(d.get("drop"), list):
        mine = {p["id"] for p in q("SELECT id FROM photos WHERE visit=?", vid)}
        if set(d["drop"]) & mine: batch = store.trash(set(d["drop"]) & mine)
    if d.get("confirm") or d.get("keep"):
        run("UPDATE visits SET confirmed=1 WHERE id=? AND kind='bird'", vid)
    return {**(store.visit(vid) or {}), "undo": batch}


def bulk(d):
    """One action for many visits at once."""
    ids = [int(i) for i in d.get("visits", [])][:500]; do, batch = d.get("do"), None
    if do == "delete": batch = store.trash([p["id"] for i in ids for p in q("SELECT id FROM photos WHERE visit=?", i)])
    elif do == "name":
        for i in ids: edit_visit(i, {"species": d.get("species")})
    elif do == "empty":
        for i in ids: edit_visit(i, {"kind": "empty"})
    elif do == "keep":
        for i in ids: edit_visit(i, {"confirm": True})
    return {"undo": batch, "n": len(ids)}


def edit_photo(pid, d):
    p = q("SELECT p.*, v.species FROM photos p JOIN visits v ON v.id=p.visit WHERE p.id=?", pid)
    if not p: return {}
    batch = None
    if d.get("verdict") in (0, 1, None) and "verdict" in d: run("UPDATE photos SET verdict=? WHERE id=?", d["verdict"], pid)
    if "fav" in d: run("UPDATE photos SET fav=? WHERE id=?", int(bool(d["fav"])), pid)
    if d.get("cover") and p[0]["species"]: run("UPDATE species SET cover=? WHERE id=?", pid, p[0]["species"])
    if d.get("delete"): batch = store.trash([pid])
    return {**(store.visit(p[0]["visit"]) or {}), "undo": batch}


def edit_species(sid, d):
    if "notes" in d: run("UPDATE species SET notes=? WHERE id=?", str(d["notes"])[:4000], sid)
    if d.get("greeted"): run("UPDATE species SET greeted=1 WHERE id=?", sid)
    return {"ok": True}


class Web(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 30
    log_message = lambda *a: None      # no log writes to the SD card for every photo viewed

    def send(self, body, kind="application/json", code=200, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", kind); self.send_header("Content-Length", str(len(body))); self.send_header("Cache-Control", cache)
        self.end_headers()
        if self.command != "HEAD": self.wfile.write(body)

    def json(self, o, code=200):
        self.send(json.dumps(o).encode(), code=code)

    def file(self, root, name, cache):
        f = (root / name).resolve()
        if root.resolve() not in f.parents or not f.is_file(): return self.json({"error": "not found"}, 404)
        self.send(f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream"), cache=cache)

    def do_GET(self):
        u = urlparse(self.path); a = {k: v[0] for k, v in parse_qs(u.query).items()}; p = unquote(u.path).strip("/")
        try:
            top, _, rest = p.partition("/")
            keep = "private, max-age=31536000, immutable"
            if top == "api":
                fn = {"status": status, "species": species, "energy": lambda: energy(a), "workshop": workshop, "review": review, "journal": lambda: {"text": diag.journal()}, "visits": lambda: visits(a)}.get(rest)
                if fn: return self.json(fn())
                if rest.startswith("visit/"): return self.json(store.visit(int(rest[6:])) or {})
                if rest.startswith("hours/"): return self.json(hours(rest[6:]))
                return self.json({"error": "not found"}, 404)
            if top in ("thumb", "view", "photo"):
                root = {"thumb": store.THUMBS, "view": store.VIEWS, "photo": store.PHOTOS}[top]
                if top == "photo" and not (root / rest).is_file(): root = store.VIEWS
                return self.file(root, rest, keep)
            if p == "live.mjpg": return self.live()
            return self.file(WEB, p or "index.html", "no-cache" if not p.startswith("fonts/") else keep)
        except (BrokenPipeError, ConnectionResetError, TimeoutError): self.close_connection = True
        except (ValueError, OSError) as e: self.json({"error": str(e)}, 400)

    do_HEAD = do_GET

    def do_POST(self):
        try:
            # The custom header stops other websites from pressing buttons on the feeder.
            n = int(self.headers.get("Content-Length") or 0)
            if self.headers.get("X-Feeder") != "1" or n > 65536: self.close_connection = True; return self.json({"error": "refused"}, 403)
            d = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(d, dict): raise ValueError("expected an object")
            _, what, *rest = urlparse(self.path).path.strip("/").split("/") + [""]
            key = unquote(rest[0]) if rest else ""
            if what == "settings":
                store.update_settings(d)
                if "camera" in d and feeder.want_live: feeder.cam.apply()
                return self.json(settings)
            if what == "test": feeder.test_until = time.monotonic() + 900; diag.log("watching for 15 minutes, even in the dark"); return self.json({"ok": True})
            if what == "check": return self.json(diag.sensor_check())
            if what == "pretend":
                no = feeder.poke(); return self.json({"error": no} if no else {"ok": True}, 409 if no else 200)
            if what == "powertest": threading.Thread(target=feeder.power_test, daemon=True).start(); return self.json({"ok": True})
            if what == "restart":
                self.json({"ok": True}); diag.log("restarting"); trail.step("stopped"); threading.Timer(.5, os._exit, (1,)).start(); return
            if what == "bulk": return self.json(bulk(d))
            if what == "undo": store.undo(int(key)); return self.json({"ok": True})
            if what == "greetall": run("UPDATE species SET greeted=1 WHERE id IN (SELECT species FROM visits WHERE kind='bird')"); return self.json({"ok": True})
            if what == "rewrap": run("UPDATE species SET greeted=0"); return self.json({"ok": True})
            if what == "snap": return self.json(store.visit(feeder.take_photo()) or {})
            if what == "visit": return self.json(edit_visit(int(key), d))
            if what == "photo": return self.json(edit_photo(int(key), d))
            if what == "species": return self.json(edit_species(key, d))
            self.json({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError, TimeoutError): self.close_connection = True
        except ValueError as e: self.json({"error": str(e)}, 400)
        except Exception as e:
            diag.log(f"request failed: {e!r}"); self.json({"error": "The camera didn't respond. Try again in a moment."}, 500)

    def live(self):
        self.close_connection = True
        self.send_response(200); self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f"); self.send_header("Cache-Control", "no-store"); self.end_headers()
        frames = feeder.frames()
        try:
            for f in frames: self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n\r\n%s\r\n" % (len(f), f))
        finally: frames.close()


if __name__ == "__main__":
    trail.begin()
    signal.signal(signal.SIGTERM, lambda *a: (trail.step("stopped"), os._exit(0)))
    srv = ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("BIRD_PORT", 80))), Web)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 60}, daemon=True).start()
    print("feeder is up", flush=True)
    feeder.run()
