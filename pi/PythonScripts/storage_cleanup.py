# -*- coding: utf-8 -*-
"""
STORAGE CLEANUP UTILITY

Finds and removes two kinds of garbage:

  1. ORPHANED STORAGE FILES — files in Firebase Storage under media/sightings/,
     media/snapshots/, and media/test_captures/ that are not referenced by any
     Firestore document.  These accumulate when an upload succeeds but the
     subsequent Firestore write fails, or when documents are deleted without
     deleting the underlying file.

  2. GHOST CATALOG ASSOCIATIONS — motion-instance Firestore documents in
     logs/motion_captures/data that have catalogBirdId (camelCase) set via the
     old identification flow but carry no imageUrl field.  These inflate bird
     sighting counts and appear as broken tiles on the profile screen.

USAGE
-----
Dry-run (default — safe, reports only, deletes nothing):
    python3 storage_cleanup.py

Delete orphaned Storage files only:
    python3 storage_cleanup.py --delete-storage

Fix ghost catalog associations in Firestore only:
    python3 storage_cleanup.py --fix-firestore

Do everything:
    python3 storage_cleanup.py --delete-storage --fix-firestore

Run from the PythonScripts directory so shared_config.py is importable.
The service account must have Storage Object Admin + Firestore read/write.
"""

import sys
import argparse
import traceback

import shared_config as config

# ---------------------------------------------------------------------------
# Firestore collection paths (mirror of firebase_paths.dart)
# ---------------------------------------------------------------------------
MOTION_CAPTURES_COL  = "logs/motion_captures/data"
SNAPSHOTS_COL        = "logs/snapshots/data"
TEST_CAPTURES_COL    = "logs/test_captures/history"
CATALOG_BIRDS_COL    = "catalog/birds/data"

# Storage prefixes to scan
STORAGE_PREFIXES = [
    config.SIGHTINGS_STORAGE_PATH,   # media/sightings
    config.SNAPSHOTS_STORAGE_PATH,   # media/snapshots
    config.TEST_CAPTURES_STORAGE_PATH,  # media/test_captures
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _parse_args():
    p = argparse.ArgumentParser(description="Birdfeeder Storage & Firestore cleanup")
    p.add_argument("--delete-storage",  action="store_true",
                   help="Delete orphaned Storage files (default: report only)")
    p.add_argument("--fix-firestore",   action="store_true",
                   help="Fix ghost catalog associations in Firestore (default: report only)")
    return p.parse_args()


def _col_to_ref(db, path):
    """Convert a 'a/b/c' path string to a Firestore CollectionReference."""
    parts = path.split("/")
    ref = db
    for i, part in enumerate(parts):
        ref = ref.collection(part) if i % 2 == 0 else ref.document(part)
    return ref


def _stream_all(db, collection_path):
    """Return all documents from a subcollection path like 'logs/x/data'."""
    return list(_col_to_ref(db, collection_path).stream())


# ---------------------------------------------------------------------------
# Step 1: Collect all Storage paths referenced by Firestore
# ---------------------------------------------------------------------------

def collect_referenced_paths(db):
    """
    Return a set of Storage paths (e.g. 'media/sightings/foo.jpg') that are
    explicitly stored in at least one Firestore document.
    """
    referenced = set()

    # --- motion captures ---
    # New-style instance docs: storage_paths is an array of paths.
    # Old-style / standalone sighting docs: storagePath is a single string.
    print("  Scanning logs/motion_captures/data …")
    for doc in _stream_all(db, MOTION_CAPTURES_COL):
        d = doc.to_dict() or {}
        # Array field (new instances)
        for p in d.get("storage_paths", []):
            if p:
                referenced.add(p)
        # Single-path field (standalone sightings created by the app)
        p = d.get("storagePath") or d.get("storage_path", "")
        if p:
            referenced.add(p)

    # --- snapshots ---
    print("  Scanning logs/snapshots/data …")
    for doc in _stream_all(db, SNAPSHOTS_COL):
        d = doc.to_dict() or {}
        p = d.get("storagePath") or d.get("storage_path", "")
        if p:
            referenced.add(p)

    # --- test captures ---
    print("  Scanning logs/test_captures/history …")
    for doc in _stream_all(db, TEST_CAPTURES_COL):
        d = doc.to_dict() or {}
        p = d.get("storagePath") or d.get("storage_path", "")
        if p:
            referenced.add(p)

    return referenced


# ---------------------------------------------------------------------------
# Step 2: List all blobs in Storage
# ---------------------------------------------------------------------------

def list_storage_blobs(bucket):
    """Return a dict of {storage_path: blob} for all files under our prefixes."""
    blobs = {}
    for prefix in STORAGE_PREFIXES:
        for blob in bucket.list_blobs(prefix=prefix + "/"):
            if not blob.name.endswith("/"):  # skip "folder" placeholders
                blobs[blob.name] = blob
    return blobs


# ---------------------------------------------------------------------------
# Step 3: Find and optionally delete orphaned blobs
# ---------------------------------------------------------------------------

def handle_orphaned_storage(bucket, referenced_paths, delete):
    print("\n── Step 2: Orphaned Storage files ──────────────────────────────")
    all_blobs = list_storage_blobs(bucket)
    print(f"  Total Storage files found : {len(all_blobs)}")
    print(f"  Firestore-referenced paths: {len(referenced_paths)}")

    orphans = [
        (path, blob)
        for path, blob in all_blobs.items()
        if path not in referenced_paths
    ]

    if not orphans:
        print("  [OK] No orphaned Storage files found.")
        return 0

    total_bytes = sum(b.size or 0 for _, b in orphans)
    print(f"\n  Found {len(orphans)} orphaned file(s) ({total_bytes / 1024:.1f} KB):")
    for path, blob in sorted(orphans):
        size_kb = (blob.size or 0) / 1024
        print(f"    {path}  ({size_kb:.1f} KB)")

    if delete:
        print("\n  Deleting …")
        deleted = 0
        for path, blob in orphans:
            try:
                blob.delete()
                print(f"    [DELETED] {path}")
                deleted += 1
            except Exception as e:
                print(f"    [ERROR]   {path} — {e}")
        print(f"\n  Deleted {deleted}/{len(orphans)} orphaned file(s).")
        return deleted
    else:
        print("\n  [DRY RUN] Pass --delete-storage to remove these files.")
        return 0


# ---------------------------------------------------------------------------
# Step 4: Find and optionally fix ghost catalog associations
# ---------------------------------------------------------------------------

def handle_ghost_catalog_docs(db, fix):
    """
    Old identification flow: set camelCase catalog fields (catalogBirdId,
    isIdentified, speciesName) directly on multi-photo motion-instance docs.
    Those docs have no imageUrl field, so they show as broken tiles on the
    profile screen and inflate sightingCount on the bird doc.

    Fix: clear the catalog fields on the ghost docs and decrement
    sightingCount on the corresponding bird doc.
    """
    print("\n── Step 3: Ghost catalog associations ──────────────────────────")

    ghost_docs = []
    for doc in _stream_all(db, MOTION_CAPTURES_COL):
        d = doc.to_dict() or {}
        bird_id = d.get("catalogBirdId", "")
        image_url = d.get("imageUrl", "")
        # A ghost doc has a camelCase catalogBirdId but no imageUrl
        if bird_id and not image_url:
            ghost_docs.append((doc, d))

    if not ghost_docs:
        print("  [OK] No ghost catalog associations found.")
        return 0

    print(f"\n  Found {len(ghost_docs)} ghost catalog doc(s):")
    for doc, d in ghost_docs:
        print(f"    Doc ID : {doc.id}")
        print(f"    Bird   : {d.get('catalogBirdId')} / {d.get('speciesName', '?')}")
        urls = d.get("image_urls", [])
        print(f"    Images : {len(urls)} photo(s) in image_urls array")

    if not fix:
        print("\n  [DRY RUN] Pass --fix-firestore to clear these associations.")
        return 0

    print("\n  Fixing …")
    fixed = 0

    # Group by bird so we can batch-decrement sightingCount
    from collections import defaultdict
    from firebase_admin import firestore as fs_admin

    by_bird = defaultdict(list)
    for doc, d in ghost_docs:
        by_bird[d["catalogBirdId"]].append(doc)

    for bird_id, docs in by_bird.items():
        print(f"\n  Bird: {bird_id}  ({len(docs)} ghost doc(s))")
        bird_ref = _col_to_ref(db, CATALOG_BIRDS_COL).document(bird_id)

        try:
            # Clear catalog fields on each ghost doc
            batch = db.batch()
            for doc in docs:
                ref = _col_to_ref(db, MOTION_CAPTURES_COL).document(doc.id)
                batch.update(ref, {
                    "catalogBirdId": fs_admin.DELETE_FIELD,
                    "isIdentified":  fs_admin.DELETE_FIELD,
                    "speciesName":   fs_admin.DELETE_FIELD,
                })
            # Decrement sightingCount by the number of ghost docs we're removing
            batch.update(bird_ref, {
                "sightingCount": fs_admin.Increment(-len(docs))
            })
            batch.commit()
            print(f"    [FIXED] Cleared {len(docs)} ghost association(s), "
                  f"decremented sightingCount by {len(docs)}.")
            fixed += len(docs)
        except Exception as e:
            print(f"    [ERROR] {bird_id} — {e}")
            traceback.print_exc()

    return fixed


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    args = _parse_args()

    dry_run = not (args.delete_storage or args.fix_firestore)
    if dry_run:
        print("=" * 60)
        print("BIRDFEEDER STORAGE CLEANUP  [DRY RUN — read-only]")
        print("Re-run with --delete-storage and/or --fix-firestore to apply changes.")
        print("=" * 60)
    else:
        print("=" * 60)
        print("BIRDFEEDER STORAGE CLEANUP")
        if args.delete_storage:
            print("  Mode: DELETE orphaned Storage files")
        if args.fix_firestore:
            print("  Mode: FIX ghost catalog associations in Firestore")
        print("=" * 60)

    # ── Firebase init ──────────────────────────────────────────────────────
    print("\n── Step 1: Firebase initialisation ─────────────────────────────")
    try:
        db, bucket = config.init_firebase(
            app_name="storage_cleanup_app",
            require_firestore=True,
            require_storage=True,
        )
        if db is None or bucket is None:
            print("  [FAIL] Could not initialise Firebase. Check service account path.")
            sys.exit(1)
        print(f"  [OK] Connected to project: {config.FIREBASE_PROJECT_ID}")
        print(f"  [OK] Storage bucket: {config.STORAGE_BUCKET_NAME}")
    except Exception as e:
        print(f"  [FAIL] Firebase init error: {e}")
        traceback.print_exc()
        sys.exit(1)

    # ── Collect referenced paths ───────────────────────────────────────────
    print("\n  Collecting Firestore-referenced Storage paths …")
    try:
        referenced = collect_referenced_paths(db)
        print(f"  Total referenced paths: {len(referenced)}")
    except Exception as e:
        print(f"  [FAIL] Could not read Firestore: {e}")
        traceback.print_exc()
        sys.exit(1)

    # ── Orphaned Storage files ─────────────────────────────────────────────
    try:
        handle_orphaned_storage(bucket, referenced, delete=args.delete_storage)
    except Exception as e:
        print(f"  [ERROR] Storage scan failed: {e}")
        traceback.print_exc()

    # ── Ghost catalog associations ─────────────────────────────────────────
    try:
        handle_ghost_catalog_docs(db, fix=args.fix_firestore)
    except Exception as e:
        print(f"  [ERROR] Firestore ghost-doc scan failed: {e}")
        traceback.print_exc()

    # ── Done ──────────────────────────────────────────────────────────────
    print("\n" + "=" * 60)
    print("Done.")
    if dry_run:
        print("No changes were made. Add flags to apply fixes.")


if __name__ == "__main__":
    main()
