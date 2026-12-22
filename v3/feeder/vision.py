"""Small on-device models: a quick 'could there be an animal?', a careful second look, then 'which bird is it?'."""
import json, threading
from pathlib import Path
import numpy as np
from PIL import Image

CATALOG = json.loads((Path(__file__).parent / "species.json").read_text())

M = Path(__file__).resolve().parent.parent / "models"
ANIMALS = {15, 16, 17, 18, 19, 20, 21, 22, 23}  # COCO bird, cat, dog... A bird up close often scores as "bear".
MIN_AREA = .006   # smaller than this and it's a sunflower seed
_lock = threading.Lock()
_quick = _det = _sp = _groups = None
QUICK_MIN = .2      # every bird photo tested scores .28 or more here, and empty ones .24 or less


def _load():
    global _quick, _det, _sp, _groups
    if _det:
        return
    try:
        from ai_edge_litert.interpreter import Interpreter
    except ImportError:
        from tflite_runtime.interpreter import Interpreter
    _det = Interpreter(str(M / "detector.tflite"), num_threads=1); _det.allocate_tensors()
    _quick = Interpreter(str(M / "screen.tflite"), num_threads=1); _quick.allocate_tensors()
    _sp = Interpreter(str(M / "species.tflite"), num_threads=1); _sp.allocate_tensors()
    labels = (M / "species_labels.txt").read_text().splitlines()
    # Only birds that turn up around the Lower Mainland, so it can't guess a vulture.
    _groups = [(c[0], [i for i, l in enumerate(labels) if any(n in l for n in c[4])]) for c in CATALOG]
    _groups = [g for g in _groups if g[1]]


def _run(it, im):
    d = it.get_input_details()[0]
    h, w = d["shape"][1:3]
    a = np.asarray(im.resize((w, h), Image.BILINEAR, reducing_gap=2), np.uint8)[None]
    it.set_tensor(d["index"], a if d["dtype"] == np.uint8 else (a.astype(np.int16) - 128).astype(np.int8))
    it.invoke()
    return it.get_output_details()


def _best(it, im):
    out = [it.get_tensor(o["index"])[0] for o in _run(it, im) if len(o["shape"]) > 1]
    boxes = next(o for o in out if o.ndim == 2)
    flat = [o for o in out if o.ndim == 1]
    # Scores are the sorted 0..1 list; class ids are whole numbers.
    scores = next((o for o in flat if o.max() <= 1 and o.min() >= 0 and np.any(o != np.round(o))), None)
    if scores is None: return 0.0, None
    classes = next(o for o in flat if o is not scores)
    for s, c, (y0, x0, y1, x1) in zip(scores, classes, boxes):
        if int(c) in ANIMALS and MIN_AREA < (y1 - y0) * (x1 - x0) < .9:
            return float(s), [float(min(1, max(0, v))) for v in (x0, y0, x1, y1)]
    return 0.0, None


def find(im):
    """Best animal in a PIL image: (score, [x0,y0,x1,y1] as 0..1) or (0, None)."""
    with _lock:
        _load()
        quick = _best(_quick, im)
        return quick if quick[0] < QUICK_MIN else _best(_det, im)


def scene(im):
    """A tiny fingerprint of a photo, ignoring overall brightness."""
    a = np.asarray(im.convert("L").resize((96, 54), Image.BOX), np.float32)
    return a - a.mean()


def same_scene(a, b, limit=12):
    """True if no patch of the picture has really changed. Empty scenes differ by about 5, a bird arriving by 50 or more."""
    d = np.abs(a - b).astype(np.float64).cumsum(0).cumsum(1); d = np.pad(d, ((1, 0), (1, 0)))
    return float((d[4:, 4:] - d[:-4, 4:] - d[4:, :-4] + d[:-4, :-4]).max()) / 16 < limit


def square(size, box, grow=1.15):
    w, h = size
    x0, y0, x1, y1 = box[0] * w, box[1] * h, box[2] * w, box[3] * h
    s = min(max(x1 - x0, y1 - y0) * grow, w, h)
    cx = min(w - s / 2, max(s / 2, (x0 + x1) / 2)); cy = min(h - s / 2, max(s / 2, (y0 + y1) / 2))
    return int(cx - s / 2), int(cy - s / 2), int(cx + s / 2), int(cy + s / 2)


def name(im, box):
    """Scores per species id, averaged over the crop, a wider crop and mirrored copies."""
    total = np.zeros(1)
    crops = [im.resize((224, 224), Image.BILINEAR, box=square(im.size, box, g), reducing_gap=3) for g in (1.05, 1.25)]
    crops += [c.transpose(Image.FLIP_LEFT_RIGHT) for c in crops]
    with _lock:
        _load()
        for c in crops:
            o = _run(_sp, c)[0]
            scale, zero = o["quantization"]
            total = total + (_sp.get_tensor(o["index"])[0].astype(float) - zero) * scale
    total /= len(crops)
    return {sid: float(sum(total[i] for i in idx)) for sid, idx in _groups}


def decide(per_photo):
    """Combine every photo of a visit. Returns (kind, species, score, top guesses)."""
    from .store import settings      # here, so the recognition process never opens the database
    if not per_photo:
        return "unknown", None, 0.0, []
    # The clearest looks count most: a face-on photo beats three of its tail.
    best = {s: sum(sorted((p[s] for p in per_photo), reverse=True)[:3]) / min(3, len(per_photo)) for s in per_photo[0]}
    top = sorted(best, key=best.get, reverse=True)[:3]
    guesses = [[s, round(best[s], 3)] for s in top if best[s] > .02]
    sure = guesses and guesses[0][1] >= settings["name_min"]
    return ("bird" if sure else "unknown"), (top[0] if sure else None), best[top[0]], guesses
