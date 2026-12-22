"""Battery readings, daylight times and the late-night WiFi rest."""
import math, subprocess, time
from datetime import datetime, timedelta, timezone
from .diag import _i2c, log
from .store import run, q, settings

_bad = False

ADC, SOLAR, BATTERY = 0x48, (0xC183, 2.419), (0xD183, 1.435)   # config word, divider ratio
# Resting voltage to charge for one lithium-ion cell. The curve is flat in the middle, so a straight line misleads.
CURVE = [(3.2, 0), (3.45, 5), (3.6, 12), (3.68, 20), (3.74, 30), (3.79, 40), (3.84, 50), (3.92, 60), (3.99, 70), (4.06, 80), (4.12, 90), (4.18, 100)]


def _read(bus, word, ratio):
    bus.write_i2c_block_data(ADC, 1, [word >> 8, word & 255]); time.sleep(.015)
    hi, lo = bus.read_i2c_block_data(ADC, 0, 2)
    v = (hi << 8) | lo
    return (v - 65536 if v > 32767 else v) * 6.144 / 32768 * ratio


def log_energy():
    global _bad
    try:
        import smbus2
    except ImportError:
        return
    for attempt in range(3):
        try:
            with _i2c, smbus2.SMBus(1) as bus:
                run("INSERT OR REPLACE INTO energy VALUES(?,?,?)", time.time(), round(_read(bus, *BATTERY), 3), round(_read(bus, *SOLAR), 3))
            _bad = False
            return
        except OSError as e:
            err = e; time.sleep(.3)
    if not _bad: log(f"battery sensor failed: {err}")
    _bad = True


def volts():
    """One quick battery reading for the crash recorder. None if the sensor isn't cooperating."""
    try:
        import smbus2
        with _i2c, smbus2.SMBus(1) as bus:
            v = _read(bus, *BATTERY); return round(v, 2) if v > 2 else None
    except (ImportError, OSError): return None


def percent(v):
    if v <= CURVE[0][0]: return 0
    for (a, pa), (b, pb) in zip(CURVE, CURVE[1:]):
        if v <= b: return round(pa + (pb - pa) * (v - a) / (b - a))
    return 100


def battery():
    r = q("SELECT * FROM energy WHERE t>? AND battery>2.5 ORDER BY t DESC LIMIT 1", time.time() - 1800)
    if not r: return None
    return {"percent": percent(r[0]["battery"]), "volts": r[0]["battery"], "solar": r[0]["solar"], "charging": r[0]["solar"] > 4.4, "at": r[0]["t"]}


def low():
    b = battery()
    return bool(b and b["volts"] < 3.4 and not b["charging"])


def sun(day=None):
    """Sunrise and sunset (local datetimes), good to a couple of minutes."""
    day = day or datetime.now().date()
    lat, lon = settings["lat"], settings["lon"]
    g = 2 * math.pi / 365 * (day.timetuple().tm_yday - .5)
    eq = 229.18 * (.000075 + .001868 * math.cos(g) - .032077 * math.sin(g) - .014615 * math.cos(2 * g) - .040849 * math.sin(2 * g))
    dec = .006918 - .399912 * math.cos(g) + .070257 * math.sin(g) - .006758 * math.cos(2 * g) + .000907 * math.sin(2 * g)
    c = math.cos(math.radians(90.833)) / (math.cos(math.radians(lat)) * math.cos(dec)) - math.tan(math.radians(lat)) * math.tan(dec)
    ha = math.degrees(math.acos(max(-1, min(1, c))))
    base = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    return tuple((base + timedelta(minutes=720 - 4 * (lon + s * ha) - eq)).astimezone().replace(tzinfo=None) for s in (1, -1))


def daylight(now=None):
    now = now or datetime.now(); up, down = sun(now.date())
    return up - timedelta(minutes=20) <= now <= down + timedelta(minutes=20)


def radio_rest(now=None):
    """True when WiFi may be switched off: from sleep_hour until 30 minutes before sunrise."""
    now = now or datetime.now()
    if not settings["night_wifi_off"]: return False
    wake = sun(now.date())[0] - timedelta(minutes=30)
    h = settings["sleep_hour"]
    return now < wake or (h < 24 and now.hour >= h)


def wifi(on):
    subprocess.run(["sudo", "-n", "/usr/sbin/rfkill", "unblock" if on else "block", "wifi"], timeout=10, capture_output=True)


def clock_ok():
    """The Pi has no clock of its own. Don't trust the time until the internet has set it."""
    from pathlib import Path
    return Path("/run/systemd/timesync/synchronized").exists()
