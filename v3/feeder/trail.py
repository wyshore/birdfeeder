"""A black box recorder. The current step is forced onto the card before it starts, so after a crash we know what was running."""
import json, os, time
from pathlib import Path
from .diag import log
from .store import DATA

FILE = DATA / "trail.json"
try: _boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
except OSError: _boot = ""
_state = {"step": "idle", "crashes": []}


def _write():
    tmp = FILE.with_suffix(".tmp")
    with open(tmp, "w") as f:
        json.dump(_state, f); f.flush(); os.fsync(f.fileno())
    os.replace(tmp, FILE)


def step(what, volts=None):
    _state.update(step=what, t=time.time(), boot=_boot, volts=volts or _state.get("volts"))
    try: _state["free"] = int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvail")).split()[1]) // 1024
    except (OSError, StopIteration): pass
    _write()


def begin():
    """Called once at start. Reports how the last run ended."""
    try: old = json.loads(FILE.read_text())
    except (OSError, ValueError): old = None
    if old:
        _state["crashes"] = old.get("crashes", [])[-19:]
        if old.get("step") != "stopped":
            whole = old.get("boot") != _boot
            c = {"t": old.get("t"), "step": old.get("step"), "volts": old.get("volts"), "free": old.get("free"), "pi": whole}
            if not (whole and c["step"] == "idle"): _state["crashes"].append(c)
            log(f"last time, {'the whole Pi went down' if whole else 'the program crashed'} during: {c['step']}"
                + (f" (battery {c['volts']:.2f} V" if c["volts"] else " (battery unknown") + f", {c['free']} MB memory free)")
    step("idle")


def crashes():
    return _state["crashes"][::-1]


def shaky():
    """Three sudden stops in 30 minutes: stay up for the person using the app instead of trying again."""
    return sum(1 for c in _state["crashes"] if c["t"] and time.time() - c["t"] < 1800 and "test" not in c["step"]) >= 3
