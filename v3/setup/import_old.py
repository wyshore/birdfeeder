"""Brings the old system's photos, names and camera settings into the new one. Safe to run again.
python -m setup.import_old SALVAGE_FOLDER OLD_PI_FOLDER"""
import json, sys, time
from datetime import datetime
from pathlib import Path
from PIL import Image
from feeder import store, vision
from feeder.watch import Visit, save_photo

salvage, old = Path(sys.argv[1]), Path(sys.argv[2])
done_file = store.DATA / "imported.json"
done = set(json.loads(done_file.read_text())) if done_file.exists() else set()


def when(v):
    if isinstance(v, dict): return v.get("ts")
    try: return datetime.fromisoformat(str(v)).timestamp()
    except ValueError: return None


def bring(files, t, species, uid):
    """files: list of paths from one visit. Named photos keep their name; the rest get checked for birds."""
    files = [f for f in files if f.suffix.lower() in (".jpg", ".jpeg") and f.exists()]
    if uid in done or not files or not t: return
    v = Visit("import")
    for i, f in enumerate(files):
        try:
            im = Image.open(f); im.load(); taken = im.getexif().get(306); im = im.convert("RGB")
        except OSError: continue
        try: at = datetime.strptime(taken, "%Y:%m:%d %H:%M:%S").timestamp() if taken else t + i * 5
        except ValueError: at = t + i * 5
        at += (hash(f.name) % 900) / 1000          # keeps file names unique when two share a second
        score, box = vision.find(im)
        if species and (not box or score < store.settings["detect_min"]):
            if v.id is None: v.id = store.run("INSERT INTO visits(started,ended,kind,source) VALUES(?,?,'unknown','import')", at, at)
            save_photo(im, v.id, at, 0, None, why={"score": score, "box": box})
        else: v.add(im, at, score, box)
    vid = v.close()
    if species and vid:
        store.run("UPDATE visits SET kind='bird', species=?, confirmed=1 WHERE id=?", store.species_id(species), vid)
    done.add(uid); done_file.write_text(json.dumps(sorted(done)))


if sys.argv[1] == "--settings-only": salvage = Path("/nonexistent")
dump = json.loads((salvage / "firestore.json").read_text()) if (salvage / "firestore.json").exists() else {}
birds = {b["_id"]: b.get("commonName") for b in dump.get("catalog/birds/data", [])}
rows = [(d, p) for p in ("logs/motion_captures/data", "logs/snapshots/data") for d in dump.get(p, [])]
for n, (d, p) in enumerate(rows, 1):
    paths = d.get("storage_paths") or [d.get("storagePath")]
    name = birds.get(d.get("catalogBirdId")) or d.get("speciesName") if d.get("isIdentified") else None
    try: bring([salvage / "files" / Path(x).name for x in paths if x], when(d.get("timestamp")), name, f"{p}/{d['_id']}")
    except Exception as e: print(f"  skipped {d['_id']}: {e!r}")
    if n % 20 == 0: print(f"  sorted {n} of {len(rows)}", flush=True)
queue = {}      # taken but never uploaded. Grouped by name, because a power cut can leave the visit's own record empty.
if sys.argv[1] != "--settings-only":
    for f in sorted((old / "upload_queue").glob("inst_*_p*.jpg")): queue.setdefault(f.name.rsplit("_p", 1)[0], []).append(f)
for inst, files in queue.items():
    try: bring(files, datetime.strptime(inst, "inst_%Y%m%d_%H%M%S").timestamp(), None, "queue/" + inst)
    except Exception as e: print(f"  skipped {inst}: {e!r}")
for d in dump.get("logs/energy/data", []):
    t, b = when(d.get("timestamp")), (d.get("battery") or {}).get("voltage")
    if t and b and t > time.time() - 90 * 86400: store.run("INSERT OR IGNORE INTO energy VALUES(?,?,?)", t, b, (d.get("solar") or {}).get("voltage") or 0)

if "settings" not in done and (old / "local_app_settings.json").exists():
    try:
        c = json.loads((old / "local_app_settings.json").read_text()).get("camera_controls") or {}
        g = {k: c[p] for k, p in (("ev", "ExposureValue"), ("sharpness", "Sharpness"), ("contrast", "Contrast"), ("saturation", "Saturation"), ("brightness", "Brightness"), ("gain", "AnalogueGain"), ("shutter", "ExposureTime")) if p in c}
        if c.get("AfMode") == 0 and c.get("LensPosition"): g.update(focus="manual", distance_cm=round(100 / c["LensPosition"]))
        g["wb"] = {0: "auto", 2: "tungsten", 3: "fluorescent", 4: "indoor", 5: "daylight", 6: "cloudy"}.get(c.get("AwbMode"), "auto")
        store.update_settings({"camera": g}); print("Camera settings carried over:", g)
    except (ValueError, OSError) as e: print("Old camera settings skipped:", e)
    done.add("settings"); done_file.write_text(json.dumps(sorted(done)))
print({r["kind"]: r["n"] for r in store.q("SELECT kind, count(*) n FROM visits GROUP BY kind")})
