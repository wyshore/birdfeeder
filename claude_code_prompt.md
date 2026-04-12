# Two Fixes Needed: Data Logger I2C + Motion Instance Cataloging

## Fix 1: Data Logger ADS1115 I2C Error

### Problem
`data_logger.py` fails with `OSError: [Errno 5] Input/output error` when trying to write the config register to the ADS1115 ADC at address 0x48. `i2cdetect -y 1` confirms the device IS present at 0x48, so the hardware wiring is fine. No code changes were made — the script used to work. The error occurs both from cron and when run directly. The debug test script in `debug_test_capture.py` also fails with the same error (note: that script is for camera test captures, not ADC testing).

The error trace shows the failure happens deep in the Adafruit library stack during a multi-byte I2C write (`ads.gain = config.ADC_GAIN` → `_write_config()` → `_write_register` → `smbus.write_bytes` → `OSError: [Errno 5]`). Since `i2cdetect` works (simple byte reads) but multi-byte writes fail, this is likely an I2C bus timing/speed issue — possibly caused by a system or library update.

### What to do

**A) Create a diagnostic test script** at `pi/PythonScripts/test_adc.py` that:
1. Checks if I2C is enabled (`/dev/i2c-1` exists)
2. Runs `i2cdetect` equivalent to verify device at 0x48
3. Tries a direct SMBus2 read of the ADS1115 config register (address 0x48, register 0x01) — this bypasses the Adafruit library entirely
4. Tries the Adafruit library initialization (the current failing path)
5. If Adafruit fails but SMBus2 works, reports that clearly
6. Prints clear diagnostic output for each step (PASS/FAIL)

The script should be standalone and runnable with `python3 test_adc.py` from the PythonScripts directory. It should import `shared_config` for the ADC_ADDRESS.

**B) Make `data_logger.py` more resilient:
1. Add retry logic around `init_ads1115()` — try up to 3 times with 0.5s delays between attempts
2. Before initializing the Adafruit ADS1115, add a quick I2C bus probe (try reading register 0x01 via smbus2) to verify the bus is responsive
3. If the Adafruit library fails all retries, add a **fallback path using smbus2 directly** to read the raw ADC values. The ADS1115 conversion register is at pointer 0x00. To read channel 0 (solar): write config 0xC3E3 to register 0x01, wait 10ms, read 2 bytes from register 0x00. For channel 1 (battery): write config 0xD3E3. The raw 16-bit value converts to voltage as: `voltage = (raw_value * 4.096) / 32768` (for gain 2/3 which gives ±6.144V range, but the actual full-scale is 4.096V for the default). Actually — just use the formula: `voltage = raw_value * 6.144 / 32768` for gain 2/3.
4. Keep the existing CSV output format unchanged

Key files:
- `pi/PythonScripts/data_logger.py` — main script to modify
- `pi/PythonScripts/shared_config.py` — has ADC_ADDRESS (0x48), ADC_GAIN (2/3), channel constants, voltage dividers

---

## Fix 2: Motion Instance Cataloging Workflow

### Problem
When a user opens a motion instance (multi-photo capture group) from the Activity screen and catalogs a photo to a bird species, three things go wrong:

1. **Photo stays in the instance** — it should be removed from the instance's `image_urls` and `storage_paths` arrays
2. **Photo doesn't appear in the bird's profile** — it should be viewable on the bird profile screen as an individual sighting
3. **Bird profile query mismatch** — `bird_profile_screen.dart` queries `catalogBirdId` (camelCase) from `logs/motion_captures/data`, but motion instance documents use `catalog_bird_id` (snake_case). Even if you set the field, the query won't find it.

The bird catalog count DOES increment and new species cover images DO get set — so the transaction partially works, but the photo itself isn't properly moved.

### Desired workflow
The user opens a motion instance with N photos and swipes through them. For each photo they either:
- **Catalog**: Picks a species → the photo is REMOVED from the motion instance and a NEW standalone sighting document is created (with the photo's URL, storage path, species info, marked as identified). This standalone doc should use camelCase fields so the bird profile screen can find it. When the last photo is removed from an instance, the instance document itself should be deleted.
- **Delete**: The photo is removed from the instance and deleted from Storage (this already works via `_deleteCurrentPhoto()`).

### What to change

**In `activity_screen.dart`, `_InstanceDetailScreenState`:**

Modify `_openSpeciesPicker()` so that after the species picker transaction completes:
1. The selected photo's URL and storage path are removed from the motion instance document's `image_urls` and `storage_paths` arrays (use `FieldValue.arrayRemove`), and `file_count` is decremented
2. A new standalone sighting document is created in `logs/motion_captures/data` (using `.add()` for auto-ID) with these camelCase fields matching the `Sighting` model:
   - `imageUrl`: the cataloged photo's URL
   - `storagePath`: the photo's storage path
   - `resolution`: copied from the instance
   - `timestamp`: copied from the instance
   - `isIdentified`: true
   - `catalogBirdId`: the bird's document ID
   - `speciesName`: the species name
   - `sourceType`: 'motion_capture'
3. If the instance has only 1 photo left (i.e., this was the last one), delete the instance document entirely instead of doing arrayRemove
4. Update the local `_imageUrls` and `_storagePaths` lists and adjust `_currentPhotoIndex` (same pattern as `_deleteCurrentPhoto()` already does)
5. If the instance is now empty, pop the detail screen

The simplest approach: refactor the `_SpeciesPickerSheet._identify()` method to accept an optional callback `onTransactionComplete` or modify `_openSpeciesPicker` to perform the photo removal AFTER the species picker's `onIdentified` callback fires. Or pass additional data to the species picker so it can do the removal inside the same transaction.

**Important**: Keep the `_SightingDetailScreen._openSpeciesPicker()` (for old snapshots/legacy captures) working as-is — it uses `markAsIdentified: true` and that flow is correct.

**In `bird_profile_screen.dart`:**
The existing query on `catalogBirdId` (camelCase) should now work since the new standalone sighting docs use camelCase. But verify the query also handles the case where `catalog_bird_id` (snake_case) exists on old documents — add a second query stream for snake_case if needed, or just let old ones be found by the existing camelCase query since legacy docs already use camelCase.

### Key files
- `app/lib/screens/activity_screen.dart` — main file, the `_InstanceDetailScreenState` and `_SpeciesPickerSheet` classes
- `app/lib/models/sighting.dart` — the `Sighting` model (camelCase fields)
- `app/lib/models/motion_instance.dart` — the `MotionInstance` model (snake_case fields)
- `app/lib/screens/bird_profile_screen.dart` — verify queries work with new standalone docs
- `app/lib/config/firebase_paths.dart` — collection paths
