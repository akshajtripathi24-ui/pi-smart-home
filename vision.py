"""Computer vision for the security system: is that a safe face?

When the PIR sees motion while the alarm is armed, the camera (the Logitech webcam, on USB) looks for faces for a few
seconds. Each face is turned into a "face fingerprint": a list of numbers (an embedding) that's close to the numbers
for the same person, and far from anyone else's. If it's close enough to a safe face, there's no alarm (the house stays armed).

Two engines, so you can compare them:
  deepface: DeepFace with the Facenet512 model and the YuNet face finder (the main one)
  opencv:   OpenCV's own YuNet (finds faces) + SFace (recognizes them): lighter and faster (the backup)

Privacy: face fingerprints are saved encrypted (AES-GCM) in data/, and snapshots too. Nothing is ever uploaded.
Only add someone's face with their permission.
"""
import json
import os
import random
import threading
import time

try:
    import numpy as np
except ImportError:                                  # (only the pretend version works without numpy)
    np = None

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None

# "How sure" each engine must be (cosine similarity: 1 = identical, 0 = unrelated). These are the values the
# engines' makers recommend: DeepFace says Facenet512 faces match below a cosine *distance* of 0.30 (so a similarity
# above 0.70), and OpenCV says SFace faces match above a similarity of 0.363.
ENGINES = {"deepface": {"label": "DeepFace (Facenet512 + YuNet)", "match": 0.70},
           "opencv": {"label": "OpenCV (YuNet + SFace)", "match": 0.363}}
YUNET = "face_detection_yunet_2023mar.onnx"
SFACE = "face_recognition_sface_2021dec.onnx"


def similarity(a, b):
    a, b = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))


class Locker:
    """Saves things encrypted, with a key made once and kept in data/ (readable only by you).
    (The house has to recognize faces even when nobody is signed in, so the key has to live on the Pi. This protects
    the files if they're ever copied or shared by mistake.)"""

    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "faces.key")
        if AESGCM and not os.path.exists(path):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(AESGCM.generate_key(bit_length=256))
        self.key = open(path, "rb").read() if AESGCM else None

    def write(self, path, data, label):
        if self.key:
            nonce = os.urandom(12)
            data = b"PIAI1" + nonce + AESGCM(self.key).encrypt(nonce, data, label.encode())
        fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(path + ".tmp", path)

    def read(self, path, label):
        with open(path, "rb") as f:
            data = f.read()
        if data.startswith(b"PIAI1"):
            data = AESGCM(self.key).decrypt(data[5:17], data[17:], label.encode())
        return data


class FaceID:
    """The real thing: a webcam, DeepFace and OpenCV."""
    test = False

    def __init__(self, data_dir, cfg):
        self.cfg, self.dir = cfg, data_dir
        self.lock = threading.Lock()
        self.locker = Locker(data_dir)
        self.file = os.path.join(data_dir, "faces.bin")
        self.snap_dir = os.path.join(data_dir, "snapshots")
        os.makedirs(self.snap_dir, exist_ok=True)
        self.people = self._load()
        self.engine = cfg.get("face_engine", "deepface")
        self.status = {"deepface": "loading", "opencv": "loading", "camera": "not used yet",
                       "encrypted": bool(self.locker.key)}
        self.busy = False
        self._yunet = self._sface = self._deepface = None
        threading.Thread(target=self._load_engines, daemon=True).start()

    # ------------------------------------------------------------ the safe faces, saved encrypted
    def _load(self):
        try:
            return json.loads(self.locker.read(self.file, "faces"))
        except (OSError, ValueError):
            return {}

    def _save(self):
        self.locker.write(self.file, json.dumps(self.people).encode(), "faces")

    def list_people(self):
        return [{"name": n, "added": p["added"], "engines": [e for e in ENGINES if p.get(e)]}
                for n, p in sorted(self.people.items())]

    def remove(self, name):
        with self.lock:
            if self.people.pop(name, None) is not None:
                self._save()
                return True
        return False

    # ------------------------------------------------------------ the engines (loaded in the background: DeepFace takes a while)
    def _load_engines(self):
        import cv2
        models = os.path.join(self.dir, "models")
        try:
            self._yunet = cv2.FaceDetectorYN.create(os.path.join(models, YUNET), "", (640, 480), 0.8, 0.3, 50)
            self._sface = cv2.FaceRecognizerSF.create(os.path.join(models, SFACE), "")
            self.status["opencv"] = "ok"
        except Exception as e:
            self.status["opencv"] = "missing: run setup.sh to download its models (%s)" % str(e)[:60]
        try:
            from deepface import DeepFace
            DeepFace.build_model(self.cfg.get("deepface_model", "Facenet512"))       # (downloads it the first time)
            self._deepface = DeepFace
            self.status["deepface"] = "ok"
        except Exception as e:
            self.status["deepface"] = "missing: %s" % str(e)[:80]

    def ready(self, engine):
        return self.status.get(engine) == "ok"

    # ------------------------------------------------------------ the camera
    def frames(self, seconds, every=0.35):
        """Photos from the webcam for a few seconds (opened only while needed, so the light only comes on then)."""
        import cv2
        cam = cv2.VideoCapture(int(self.cfg.get("camera", 0)))
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
        if not cam.isOpened():
            self.status["camera"] = "not found: is the webcam plugged in?"
            return
        self.status["camera"] = "ok"
        try:
            end = time.time() + seconds
            for _ in range(5):                               # (the first few photos are often dark while it adjusts)
                cam.read()
            while time.time() < end:
                ok, frame = cam.read()
                if ok:
                    yield frame
                time.sleep(every)
        finally:
            cam.release()

    def faces(self, frame, engine):
        """Every face in a photo: [(box, fingerprint, is_real)]. is_real is None unless anti-spoofing is on."""
        if engine == "opencv":
            h, w = frame.shape[:2]
            self._yunet.setInputSize((w, h))
            _, found = self._yunet.detect(frame)
            out = []
            for f in (found if found is not None else []):
                aligned = self._sface.alignCrop(frame, f)
                out.append(([int(v) for v in f[:4]], self._sface.feature(aligned).flatten().tolist(), None))
            return out
        extra = {"anti_spoofing": True} if self.cfg.get("anti_spoofing") else {}    # (needs PyTorch: see the docs)
        found = self._deepface.represent(img_path=frame, model_name=self.cfg.get("deepface_model", "Facenet512"),
                                         detector_backend=self.cfg.get("deepface_detector", "yunet"),
                                         enforce_detection=False, align=True, **extra)
        out = []
        for f in found:
            if f.get("face_confidence", 1) < 0.6:            # (with no face, DeepFace returns the whole photo instead)
                continue
            a = f["facial_area"]
            out.append(([a["x"], a["y"], a["w"], a["h"]], f["embedding"], f.get("is_real")))
        return out

    def best_match(self, fingerprint, engine):
        best = (None, -1.0)
        for name, p in self.people.items():
            for saved in p.get(engine, []):
                s = similarity(fingerprint, saved)
                if s > best[1]:
                    best = (name, s)
        return best

    # ------------------------------------------------------------ adding a safe face
    def enroll(self, name, seconds=6):
        """About 6 seconds of photos of one person. Every engine that's ready learns their face fingerprint."""
        engines = [e for e in ENGINES if self.ready(e)]
        if not engines:
            raise ValueError("No face engine is ready yet. Check the Faces tab for what's missing.")
        got = {e: [] for e in engines}
        self.busy, photos = True, 0
        try:
            for frame in self.frames(seconds, every=0.5):
                photos += 1
                for e in engines:
                    found = self.faces(frame, e)
                    if len(found) == 1:                      # exactly one face, so we know it's them
                        got[e].append(found[0][1])
        finally:
            self.busy = False
        if not photos:
            raise ValueError("The camera isn't working (%s)." % self.status["camera"])
        if max(len(v) for v in got.values()) < 3:
            raise ValueError("I couldn't see one clear face. Face the camera, alone, in good light, and try again.")
        with self.lock:
            person = self.people.setdefault(name, {"added": time.time()})
            for e, prints in got.items():
                if prints:
                    person[e] = (person.get(e, []) + prints)[-12:]
            self._save()
        return {e: len(v) for e, v in got.items()}

    # ------------------------------------------------------------ is this a safe face?
    def identify(self, seconds=8):
        """Looks for up to `seconds`. Stops as soon as it's sure it's a safe face. Returns what it decided."""
        engine = self.engine if self.ready(self.engine) else next((e for e in ENGINES if self.ready(e)), None)
        if not engine:
            return {"result": "no camera check", "why": "no face engine is ready"}
        best = {"result": "no face", "engine": engine}
        best_frame, best_score = None, -1
        self.busy, photos = True, 0
        try:
            for frame in self.frames(seconds):
                photos += 1
                for box, fp, real in self.faces(frame, engine):
                    name, score = self.best_match(fp, engine)
                    if real is False:                        # anti-spoofing: that looked like a photo or a screen
                        best = {"result": "fake face", "engine": engine, "score": round(score, 3)}
                        best_frame = frame
                        continue
                    if score > best_score:
                        best_score, best_frame = score, frame
                        known = name is not None and score >= ENGINES[engine]["match"]
                        best = {"result": "safe face" if known else "unknown face", "name": name if known else None,
                                "score": round(score, 3), "engine": engine}
                    if best["result"] == "safe face":
                        break
                if best["result"] == "safe face":
                    break
        finally:
            self.busy = False
        if not photos:                                       # (say so: a broken camera mustn't look like "no face")
            return {"result": "camera not working", "why": self.status["camera"], "engine": engine}
        if best_frame is not None:
            best["snapshot"] = self._snapshot(best_frame)
        return best

    def _snapshot(self, frame):
        import cv2
        ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            return None
        sid = time.strftime("%Y%m%d-%H%M%S")
        self.locker.write(os.path.join(self.snap_dir, sid + ".bin"), jpg.tobytes(), "snapshot")
        for old in sorted(os.listdir(self.snap_dir))[:-20]:              # keep the last 20
            os.remove(os.path.join(self.snap_dir, old))
        return sid

    def snapshot(self, sid):
        sid = os.path.basename(str(sid))
        return self.locker.read(os.path.join(self.snap_dir, sid + ".bin"), "snapshot")

    # ------------------------------------------------------------ the experiment: which engine is better?
    def compare(self, seconds=4):
        """Both engines on the same photos: how long each took, and who each thought it was."""
        results = {e: {"times": [], "names": []} for e in ENGINES if self.ready(e)}
        self.busy = True
        try:
            for frame in self.frames(seconds, every=0.6):
                for e, r in results.items():
                    t0 = time.time()
                    found = self.faces(frame, e)
                    r["times"].append(time.time() - t0)
                    for _, fp, _ in found:
                        name, score = self.best_match(fp, e)
                        ok = name is not None and score >= ENGINES[e]["match"]
                        r["names"].append("%s (%.2f)" % (name if ok else "unknown", score))
        finally:
            self.busy = False
        return {e: {"label": ENGINES[e]["label"], "seconds": round(sum(r["times"]) / max(1, len(r["times"])), 2),
                    "saw": r["names"][-4:]} for e, r in results.items()}


class TestFaceID:
    """Pretend face recognition: the test panel decides what the camera "sees"."""
    test = True

    def __init__(self, data_dir, cfg):
        self.cfg, self.people, self.busy = cfg, {}, False
        self.engine = cfg.get("face_engine", "deepface")
        self.status = {"deepface": "pretend", "opencv": "pretend", "camera": "pretend", "encrypted": True}
        self.sees = "nobody"                                  # set by the test panel: a name, "stranger" or "nobody"

    def ready(self, engine):
        return True

    def list_people(self):
        return [{"name": n, "added": p["added"], "engines": list(ENGINES)} for n, p in sorted(self.people.items())]

    def remove(self, name):
        return self.people.pop(name, None) is not None

    def enroll(self, name, seconds=6):
        time.sleep(min(seconds, 1.5))
        self.people[name] = {"added": time.time()}
        return {e: 8 for e in ENGINES}

    def identify(self, seconds=8):
        time.sleep(1.5)
        if self.sees in self.people:
            return {"result": "safe face", "name": self.sees, "score": round(random.uniform(0.78, 0.9), 3), "engine": self.engine}
        if self.sees == "nobody":
            return {"result": "no face", "engine": self.engine}
        return {"result": "unknown face", "name": None, "score": round(random.uniform(0.1, 0.4), 3), "engine": self.engine}

    def snapshot(self, sid):
        raise OSError("no snapshots in test mode")

    def compare(self, seconds=4):
        time.sleep(1)
        return {"deepface": {"label": ENGINES["deepface"]["label"], "seconds": 0.62, "saw": ["(pretend) %s" % self.sees]},
                "opencv": {"label": ENGINES["opencv"]["label"], "seconds": 0.09, "saw": ["(pretend) %s" % self.sees]}}


def make(data_dir, cfg, test=False):
    if test:
        return TestFaceID(data_dir, cfg)
    try:
        import cv2  # noqa: F401
        return FaceID(data_dir, cfg)
    except ImportError:
        print("OpenCV isn't installed, so face recognition is pretend (see docs/03-face-recognition.md)", flush=True)
        return TestFaceID(data_dir, cfg)
