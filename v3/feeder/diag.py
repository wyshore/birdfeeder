"""Health checks and a short in-memory activity log for the #workshop page. Costs nothing until someone opens it."""
import collections, os, shutil, subprocess, threading, time
from pathlib import Path

_log = collections.deque(maxlen=150)


def log(msg):
    _log.append([time.time(), msg]); print(msg, flush=True)


def events():
    return list(_log)[::-1]


def cmd(*a, timeout=5):
    if not shutil.which(a[0]): return ""
    try: return subprocess.run(a, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.SubprocessError): return ""


def system():
    mem = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in Path("/proc/meminfo").read_text().splitlines()[:5]}
    rss = next((int(l.split()[1]) // 1024 for l in Path("/proc/self/status").read_text().splitlines() if l.startswith("VmRSS")), 0)
    try: temp = int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000
    except OSError: temp = None
    try: flags = int((cmd("vcgencmd", "get_throttled") or "=0").split("=")[1], 16)
    except (ValueError, IndexError): flags = 0
    wifi = next((l.split() for l in Path("/proc/net/wireless").read_text().splitlines() if "wlan" in l), None) if Path("/proc/net/wireless").exists() else None
    return {"up": float(Path("/proc/uptime").read_text().split()[0]), "load": os.getloadavg()[1], "cpu": time.process_time(), "free_mb": mem.get("MemAvailable"), "used_mb": rss,
            "temp": temp, "power_low_now": bool(flags & 1), "power_low_before": bool(flags & 0x10000), "wifi_dbm": float(wifi[3]) if wifi else None}


_i2c = threading.Lock()


def sensor_check():
    """Step by step check of the battery sensor. Only talks to its own four possible addresses, never the whole bus."""
    out = []
    say = lambda ok, text: out.append({"ok": ok, "text": text})
    with _i2c:
        if not Path("/dev/i2c-1").exists():
            say(False, "I2C is switched off on the Pi (sudo raspi-config, Interface Options, I2C)."); return out
        for pin, wire in ((2, "SDA (data, pin 3)"), (3, "SCL (clock, pin 5)")):
            s = cmd("pinctrl", "get", str(pin)) or cmd("raspi-gpio", "get", str(pin))
            if s:
                high = "| hi" in s or "level=1" in s
                say(high, f"{wire} rests {'high, as it should' if high else 'LOW. Something is holding it down: a short, a loose power wire on the sensor, or a stuck chip'}.")
        try: import smbus2
        except ImportError:
            say(False, "The smbus2 library is missing."); return out
        from .power import ADC, BATTERY, SOLAR, _read
        why = {121: "no reply", 5: "the bus got stuck", 110: "timed out"}
        found = []
        try:
            with smbus2.SMBus(1) as bus:
                for a in range(0x48, 0x4C):
                    try: bus.read_byte(a); found.append(a)
                    except OSError as e:
                        if a == ADC: say(False, f"Nothing answered at 0x48 ({why.get(e.errno, e)}).")
                if found: say(ADC in found, "Answered at " + ", ".join(hex(a) for a in found) + ("" if ADC in found else ". It should be 0x48, so check the ADDR pin") + ".")
                if ADC in found:
                    good = 0; err = None
                    for _ in range(20):
                        try: _read(bus, *BATTERY); good += 1
                        except OSError as e: err = e
                    say(good == 20, f"{good} of 20 test readings worked" + (f" ({why.get(err.errno, err)}). An unsteady result usually means a loose wire" if err else "") + ".")
                    if good:
                        for label, (word, ratio) in (("Battery (A1)", BATTERY), ("Solar (A0)", SOLAR)):
                            try:
                                v = _read(bus, word, ratio); say(-.1 < v < 7 and (label[0] == "S" or v > 2.8), f"{label}: {v:.3f} V, {v / ratio:.3f} V at the sensor pin.")
                            except OSError: say(False, f"{label}: this reading failed.")
        except OSError as e: say(False, f"Couldn't open the bus: {e}")
    return out


def journal():
    return cmd("journalctl", "-u", "birdfeeder-v3", "-n", "60", "--no-pager", "-o", "short", timeout=15) or "No service log available here."
