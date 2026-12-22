"""The bird recognition, in a process of its own. That way it can be frozen on the spot the moment the camera is needed,
even in the middle of a photo, so the two never draw power together. It never touches the database."""
import json, os, select, signal, subprocess, sys, threading
from pathlib import Path

IDLE = 300      # seconds without work before it closes and gives its memory back


def judge(job):
    from PIL import Image
    from . import vision
    im = Image.open(job["path"]); taken = im.getexif().get(306)
    im.draft("RGB", (2304, 1296)); im = im.convert("RGB")      # JPEGs open at half size several times faster
    score, box = vision.find(im)
    hit = bool(box) and score >= job["min"]
    names = vision.name(im, box) if hit else None
    if hit or job["always"] or job["save"]:
        k = min(1, 1600 / max(im.size)); W, H = im.size; b = box if hit else None
        im.resize((round(W * k), round(H * k)), Image.BILINEAR, reducing_gap=2).save(Path(job["views"]) / job["name"], quality=82)
        area = vision.square(im.size, b, 1.5) if b else ((W - H) // 2, 0, (W + H) // 2, H)
        im.resize((420, 420), Image.BILINEAR, box=area, reducing_gap=2).save(Path(job["thumbs"]) / job["name"], quality=80)
    return {"score": score, "box": box, "hit": hit, "names": names, "taken": taken}


def main():
    try: os.nice(10)
    except OSError: pass
    out = os.fdopen(os.dup(1), "w"); os.dup2(2, 1)      # library chatter can't get mixed into the answers
    while select.select([sys.stdin], [], [], IDLE)[0]:
        line = sys.stdin.readline()
        if not line: return
        try: r = judge(json.loads(line))
        except Exception as e: r = {"error": f"{type(e).__name__}: {e}"}
        out.write(json.dumps(r) + "\n"); out.flush()


class Brain:
    """The feeder's side of the conversation."""
    def __init__(self):
        self.p, self.asking, self.gate, self.frozen = None, threading.Lock(), threading.Lock(), False

    def _start(self):
        with self.gate:
            self.p = subprocess.Popen([sys.executable, "-u", "-m", "feeder.brain"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                      cwd=Path(__file__).resolve().parent.parent)
            if self.frozen: self.p.send_signal(signal.SIGSTOP)

    def ask(self, **job):
        with self.asking:
            for _ in range(2):
                if self.p is None or self.p.poll() is not None: self._start()
                try:
                    self.p.stdin.write(json.dumps(job) + "\n"); self.p.stdin.flush(); line = self.p.stdout.readline()
                    if line:
                        r = json.loads(line)
                        if "error" in r: raise OSError(r["error"])
                        return r
                except BrokenPipeError: pass
                self.p.wait()      # it had closed (idle, or crashed): start a fresh one and ask again
            raise OSError("bird recognition keeps stopping")

    def freeze(self):
        with self.gate:
            self.frozen = True
            if self.p and self.p.poll() is None: self.p.send_signal(signal.SIGSTOP)

    def thaw(self):
        with self.gate:
            self.frozen = False
            if self.p and self.p.poll() is None: self.p.send_signal(signal.SIGCONT)


if __name__ == "__main__":
    main()
