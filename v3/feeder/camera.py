"""The one place that touches the camera, so nothing can fight over it."""
import io, os, random, threading, time
from pathlib import Path
from PIL import Image
from .store import settings

FULL, LIVE_MAIN, LIVE_SMALL = (4608, 2592), (2560, 1440), (640, 360)
WB = {"auto": 0, "tungsten": 2, "fluorescent": 3, "indoor": 4, "daylight": 5, "cloudy": 6}
NOISE = {"off": 0, "fast": 1, "high": 2}


def controls(c):
    out = {"AwbEnable": True, "AwbMode": WB[c["wb"]], "NoiseReductionMode": NOISE[c["noise"]],
           "Sharpness": c["sharpness"], "Contrast": c["contrast"], "Saturation": c["saturation"], "Brightness": c["brightness"],
           # 0 means "camera decides" for both, so a slider can always be put back to auto.
           "ExposureTime": int(c["shutter"]), "AnalogueGain": float(c["gain"]),
           "AeExposureMode": 1 if c["fast"] else 0, "ExposureValue": c["ev"]}
    # With just one of the two set by hand, leave AeEnable alone so the other stays automatic.
    if bool(c["shutter"]) == bool(c["gain"]):
        out = {"AeEnable": not c["shutter"], **out}
    if c["focus"] == "manual":
        out.update(AfMode=0, LensPosition=100.0 / c["distance_cm"])
    else:
        out["AfMode"] = 2
    return out


class PiCamera:
    def __init__(self):
        from picamera2 import Picamera2
        self.cam = Picamera2()
        self.recording = False

    def _apply(self):
        for k, v in controls(settings["camera"]).items():   # one at a time: a bad one can't block the rest
            try:
                self.cam.set_controls({k: v})
            except Exception as e:
                print(f"camera control {k}={v} skipped: {e}", flush=True)

    apply = _apply

    def start_stills(self):
        self.cam.configure(self.cam.create_still_configuration(main={"size": FULL, "format": "BGR888"}))
        self._apply(); self.cam.start()

    def rest(self):
        """Sensor off between photos, so the camera and the bird detector never draw power together."""
        self.cam.stop()

    def wake(self):
        self._apply(); self.cam.start()

    def grab(self):
        return Image.fromarray(self.cam.capture_array("main"))   # BGR888 is R,G,B in memory

    def start_live(self, on_frame):
        from picamera2.encoders import JpegEncoder
        from picamera2.outputs import FileOutput

        class Out(io.BufferedIOBase):
            def write(self, b):
                on_frame(bytes(b)); return len(b)
        self.cam.configure(self.cam.create_video_configuration(
            main={"size": LIVE_MAIN, "format": "BGR888"}, lores={"size": LIVE_SMALL, "format": "YUV420"}, queue=False, encode="lores"))
        self._apply(); self.cam.set_controls({"FrameRate": 10})
        self.cam.start_recording(JpegEncoder(), FileOutput(Out()), name="lores")
        self.recording = True

    def stop(self):
        if self.recording:
            self.cam.stop_recording(); self.recording = False
        else:
            self.cam.stop()


class FakeCamera:
    """Plays back photos from a folder, for working on the app without a feeder."""
    def __init__(self, folder):
        self.files = sorted(Path(folder).glob("*.jpg")); self.live = False

    apply = lambda self: None
    start_stills = rest = wake = lambda self: None

    def grab(self):
        return Image.open(random.choice(self.files)).convert("RGB")

    def start_live(self, on_frame):
        self.live = True

        def loop():
            ims = []
            for f in self.files[:4]:
                b = io.BytesIO(); Image.open(f).convert("RGB").resize(LIVE_SMALL).save(b, "JPEG"); ims.append(b.getvalue())
            i = 0
            while self.live:
                on_frame(ims[i // 10 % len(ims)]); i += 1; time.sleep(.1)
        threading.Thread(target=loop, daemon=True).start()

    def stop(self):
        self.live = False


def open_camera():
    fake = os.environ.get("BIRD_FAKE_CAMERA")
    return FakeCamera(fake) if fake else PiCamera()
