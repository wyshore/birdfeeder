"""Settings (one JSON file) and records (one SQLite file). Everything lives in DATA."""
import json, os, re, shutil, sqlite3, threading, time
from pathlib import Path

DATA = Path(os.environ.get("BIRD_DATA", Path.home() / "birdfeeder-data"))
PHOTOS, VIEWS, THUMBS = DATA / "photos", DATA / "views", DATA / "thumbs"
for _d in (PHOTOS, VIEWS, THUMBS):
    _d.mkdir(parents=True, exist_ok=True)

DEFAULTS = {
    "watching": True,          # take photos when something moves
    "night_wifi_off": True,    # radio off late at night (sleep_hour until just before sunrise)
    "sleep_hour": 23,
    "burst_gap": 1.0,          # seconds between photos in a burst, if the Pi can keep up
    "burst_max": 15,
    "detect_min": 0.20,        # "is there an animal in this photo?"
    "name_min": 0.40,          # "sure enough to name it without asking"
    "keep_empty_days": 3,
    "live_minutes": 5,
    "lat": 49.10, "lon": -122.66,
    "gift": {"to": "", "title": "", "message": "", "sign": ""},
    "camera": {
        "focus": "auto", "distance_cm": 25, "shutter": 0, "gain": 0, "ev": 0.0,
        "fast": True, "wb": "auto", "sharpness": 1.0, "contrast": 1.0,
        "saturation": 1.0, "brightness": 0.0, "noise": "high",
    },
}
LIMITS = {"sleep_hour": (18, 24), "burst_gap": (0.2, 30), "burst_max": (3, 40), "detect_min": (.05, .9),
          "name_min": (.05, .99), "keep_empty_days": (0, 60), "live_minutes": (1, 30), "lat": (-90, 90), "lon": (-180, 180)}
CAM_LIMITS = {"distance_cm": (8, 1000), "shutter": (0, 66000), "gain": (0, 16), "ev": (-3, 3), "sharpness": (0, 8),
              "contrast": (0, 4), "saturation": (0, 4), "brightness": (-1, 1)}
CAM_CHOICES = {"focus": ("auto", "manual"), "noise": ("off", "fast", "high"),
               "wb": ("auto", "daylight", "cloudy", "indoor", "tungsten", "fluorescent")}

_lock = threading.RLock()
_file = DATA / "settings.json"


def _merge(base, new, limits, choices):
    """Copy known keys only, checking type and range. Bad values are ignored."""
    out = dict(base)
    for k, v in (new or {}).items():
        if k not in base:
            continue
        b = base[k]
        if isinstance(b, bool):
            if isinstance(v, bool): out[k] = v
        elif isinstance(b, (int, float)):
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v:
                lo, hi = limits.get(k, (float("-inf"), float("inf")))
                out[k] = type(b)(min(hi, max(lo, v)))
        elif isinstance(b, str):
            if isinstance(v, str) and (k not in choices or v in choices[k]): out[k] = v[:2000]
        elif isinstance(b, dict):
            out[k] = _merge(b, v if isinstance(v, dict) else {}, CAM_LIMITS, CAM_CHOICES)
    return out


def _load():
    try:
        return _merge(DEFAULTS, json.loads(_file.read_text()), LIMITS, {})
    except (OSError, ValueError):
        return _merge(DEFAULTS, {}, LIMITS, {})


settings = _load()


def update_settings(new):
    with _lock:
        merged = _merge(settings, new, LIMITS, {})
        tmp = _file.with_suffix(".tmp")
        tmp.write_text(json.dumps(merged, indent=2))
        os.replace(tmp, _file)
        settings.clear(); settings.update(merged)
    return settings


SCHEMA = """
CREATE TABLE IF NOT EXISTS visits(
  id INTEGER PRIMARY KEY, started REAL, ended REAL, kind TEXT,      -- bird | unknown | empty
  species TEXT, confirmed INTEGER DEFAULT 0, score REAL DEFAULT 0, guesses TEXT DEFAULT '[]', source TEXT DEFAULT 'motion');
CREATE TABLE IF NOT EXISTS photos(
  id INTEGER PRIMARY KEY, visit INTEGER, taken REAL, file TEXT UNIQUE, score REAL DEFAULT 0, box TEXT, fav INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS species(
  id TEXT PRIMARY KEY, name TEXT, sci TEXT DEFAULT '', about TEXT DEFAULT '', notes TEXT DEFAULT '',
  cover INTEGER, greeted INTEGER DEFAULT 0, custom INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS energy(t REAL PRIMARY KEY, battery REAL, solar REAL);
CREATE TABLE IF NOT EXISTS trash(batch INTEGER, t REAL, photo TEXT, visit TEXT, cover TEXT);
CREATE INDEX IF NOT EXISTS v1 ON visits(kind, started);
CREATE INDEX IF NOT EXISTS v2 ON visits(species, started);
CREATE INDEX IF NOT EXISTS p1 ON photos(visit);
"""
_db = sqlite3.connect(DATA / "birds.db", check_same_thread=False)
_db.row_factory = sqlite3.Row
_db.execute("PRAGMA journal_mode=WAL"); _db.execute("PRAGMA synchronous=NORMAL")
_db.executescript(SCHEMA)
_have = {r[1] for r in _db.execute("PRAGMA table_info(photos)")}
for _c, _t in (("why", "TEXT"), ("verdict", "INTEGER")):      # what the models thought, and whether a person agreed
    if _c not in _have: _db.execute(f"ALTER TABLE photos ADD COLUMN {_c} {_t}")
CATALOG = json.loads((Path(__file__).parent / "species.json").read_text())
_db.executemany("INSERT INTO species(id,name,sci,about) VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET sci=excluded.sci, about=excluded.about",
                [c[:4] for c in CATALOG])
_db.commit()


def q(sql, *a):
    with _lock:
        return [dict(r) for r in _db.execute(sql, a)]


def run(sql, *a):
    with _lock:
        cur = _db.execute(sql, a); _db.commit()
        return cur.lastrowid


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower().replace("'", "")).strip("-")


def species_id(name):
    """Find a species by id or name, adding it if she typed a new one."""
    name = " ".join(str(name).split())[:60]
    sid = slug(name)
    if not sid:
        return None
    if not q("SELECT id FROM species WHERE id=?", sid):
        run("INSERT INTO species(id,name,custom) VALUES(?,?,1)", sid, name)
    return sid


def visit(vid):
    r = q("SELECT v.*, s.name FROM visits v LEFT JOIN species s ON s.id=v.species WHERE v.id=?", vid)
    return with_photos(r)[0] if r else None


def with_photos(rows):
    if not rows:
        return rows
    ids = [r["id"] for r in rows]
    by = {}
    for p in q(f"SELECT * FROM photos WHERE visit IN ({','.join('?' * len(ids))}) ORDER BY taken", *ids):
        by.setdefault(p["visit"], []).append(p)
    for r in rows:
        r["photos"] = by.get(r["id"], [])
        r["guesses"] = json.loads(r["guesses"] or "[]")
    return rows


def delete_photo_files(name):
    for d in (PHOTOS, VIEWS, THUMBS):
        (d / name).unlink(missing_ok=True)


def delete_photo(pid):
    for p in q("SELECT * FROM photos WHERE id=?", pid):
        delete_photo_files(p["file"])
        run("DELETE FROM photos WHERE id=?", pid)
        run("UPDATE species SET cover=NULL WHERE cover=?", pid)
        run("DELETE FROM visits WHERE id=? AND NOT EXISTS(SELECT 1 FROM photos WHERE visit=?)", p["visit"], p["visit"])


def delete_visit(vid):
    for p in q("SELECT id FROM photos WHERE visit=?", vid):
        delete_photo(p["id"])
    run("DELETE FROM visits WHERE id=?", vid)


def trash(pids):
    """Take photos out of the app but keep the files for a day, so deleting never needs an "are you sure?"."""
    with _lock:
        batch = (q("SELECT max(batch) b FROM trash")[0]["b"] or 0) + 1
        for pid in pids:
            for p in q("SELECT * FROM photos WHERE id=?", pid):
                v = q("SELECT * FROM visits WHERE id=?", p["visit"]); c = q("SELECT id FROM species WHERE cover=?", pid)
                run("INSERT INTO trash VALUES(?,?,?,?,?)", batch, time.time(), json.dumps(p), json.dumps(v[0] if v else {}), c[0]["id"] if c else None)
                run("DELETE FROM photos WHERE id=?", pid); run("UPDATE species SET cover=NULL WHERE cover=?", pid)
                run("DELETE FROM visits WHERE id=? AND NOT EXISTS(SELECT 1 FROM photos WHERE visit=?)", p["visit"], p["visit"])
        return batch


def _put(table, row):
    run(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", *row.values())


def undo(batch):
    with _lock:
        moved = {}
        for r in q("SELECT * FROM trash WHERE batch=? ORDER BY rowid", batch):
            p, v = json.loads(r["photo"]), json.loads(r["visit"])
            if v and v["id"] not in moved:
                now = q("SELECT started, source FROM visits WHERE id=?", v["id"])
                same = now and abs(now[0]["started"] - v["started"]) < 1 and now[0]["source"] == v["source"]
                old = v["id"]
                if not now: _put("visits", v)
                elif not same:      # that number has since gone to a newer visit
                    v["id"] = q("SELECT max(id)+1 n FROM visits")[0]["n"]; _put("visits", v)
                moved[old] = v["id"]
            p["visit"] = moved.get(p["visit"], p["visit"])
            if q("SELECT 1 FROM photos WHERE id=?", p["id"]): p["id"] = q("SELECT max(id)+1 n FROM photos")[0]["n"]
            _put("photos", p)
            if r["cover"]: run("UPDATE species SET cover=? WHERE id=?", p["id"], r["cover"])
        run("DELETE FROM trash WHERE batch=?", batch)


def tidy():
    """Empties the trash after a day, and throws away old empty frames. Anything with a bird in it is never deleted automatically."""
    for r in q("SELECT rowid i, photo FROM trash WHERE t<?", time.time() - 86400):
        name = json.loads(r["photo"])["file"]
        if not q("SELECT 1 FROM photos WHERE file=?", name): delete_photo_files(name)
        run("DELETE FROM trash WHERE rowid=?", r["i"])
    old = time.time() - settings["keep_empty_days"] * 86400
    for v in q("SELECT v.id, p.file FROM visits v JOIN photos p ON p.visit=v.id WHERE v.kind='empty' AND v.confirmed=0 AND v.started<?", old):
        f = VIEWS / v["file"]
        if not f.exists() or f.stat().st_mtime < old: delete_visit(v["id"])      # imported photos get their full stay too
    # Nearly full: the oldest photos nobody has picked or hearted lose their full-size file. The phone-sized copy stays.
    if shutil.disk_usage(DATA).free < 5e9:
        for p in q("SELECT p.file FROM photos p JOIN visits v ON v.id=p.visit WHERE p.fav=0 AND v.confirmed=0 ORDER BY p.taken LIMIT 2000"):
            if shutil.disk_usage(DATA).free > 6e9: break
            (PHOTOS / p["file"]).unlink(missing_ok=True)
    run("DELETE FROM energy WHERE t<?", time.time() - 90 * 86400)
