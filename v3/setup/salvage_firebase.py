"""Copies everything worth keeping out of Firebase. Only reads: nothing in the cloud is changed.
Run with the OLD system's Python, which already has firebase-admin. Safe to stop and run again."""
import json, shutil, sys
from pathlib import Path
import firebase_admin
from firebase_admin import credentials, firestore, storage

key, out = Path(sys.argv[1]), Path(sys.argv[2])
(out / "files").mkdir(parents=True, exist_ok=True)
project = json.loads(key.read_text())["project_id"]
firebase_admin.initialize_app(credentials.Certificate(str(key)), {"storageBucket": f"{project}.firebasestorage.app"})
db, bucket = firestore.client(), storage.bucket()


def plain(v):
    if hasattr(v, "timestamp"): return {"ts": v.timestamp()}
    if isinstance(v, dict): return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [plain(x) for x in v]
    return v if isinstance(v, (str, int, float, bool, type(None))) else str(v)


dump, want = {}, set()
for path in ("logs/motion_captures/data", "logs/snapshots/data", "catalog/birds/data", "logs/energy/data"):
    try:
        dump[path] = [{"_id": d.id, **plain(d.to_dict() or {})} for d in db.collection(path).stream()]
    except Exception as e:
        dump[path] = []; print(f"  could not read {path}: {e}")
    print(f"{path}: {len(dump[path])} records")
    for d in dump[path]: want.update(p for p in [d.get("storagePath"), *(d.get("storage_paths") or [])] if p)
(out / "firestore.json").write_text(json.dumps(dump))
sizes = {b.name: b.size or 0 for b in bucket.list_blobs(prefix="media/")}
need = sum(sizes.get(p, 0) for p in want if not (out / "files" / Path(p).name).exists()); free = shutil.disk_usage(out).free
print(f"{len(want)} photos to copy: {need / 1e9:.2f} GB. Free on the card: {free / 1e9:.0f} GB.")
if need * 1.3 > free - 8e9: sys.exit("Not enough room, so nothing was copied.")
got = bad = 0
for i, p in enumerate(sorted(want), 1):
    f = out / "files" / Path(p).name
    if not f.exists():
        try:
            tmp = f.with_suffix(".part"); bucket.blob(p).download_to_filename(str(tmp), timeout=120); tmp.rename(f)
        except Exception as e:
            bad += 1; Path(f.with_suffix(".part")).unlink(missing_ok=True); print(f"  missing: {p} ({type(e).__name__})"); continue
    got += 1
    if i % 25 == 0: print(f"  {i} of {len(want)} photos")
print(f"Saved {got} photos, {bad} could not be downloaded.")
