"""Computer vision for the security system: is that a safe face?

When the PIR sees motion while the alarm is armed, the camera (the Logitech webcam, on USB) looks for faces for a few
seconds. Each face is turned into a "face fingerprint": a list of numbers (an embedding) that's close to the numbers
for the same person, and far from anyone else's. If it's close enough to a safe face, there's no alarm (the house stays armed).

Two engines, so you can compare them:
  deepface: DeepFace with the Facenet512 model and the YuNet face finder (the main one)
  opencv:   OpenCV's own YuNet (finds faces) + SFace (recognizes them): lighter and faster (the backup)

Body recognition (for when your back is to the camera): each time it recognizes a safe face, it also saves a "body
fingerprint" of that person from the same photo, using OpenCV's NanoDet (finds people) and Youtu ReID (turns a whole
body, mostly the clothes, into 768 numbers). It remembers each outfit you've been seen in (up to 10, for 30 days), so
clothes you've worn before work from behind. Clothes it has never seen you in don't, until it sees your face in them
once. A body only counts if it matches in 2 photos, and never if that person's face is showing and isn't a safe face.

Privacy: face and body fingerprints are saved encrypted (AES-GCM) in data/, and snapshots too. Nothing is ever uploaded.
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
NANODET = "object_detection_nanodet_2022nov.onnx"     # finds people (and 79 other kinds of things)
REID = "person_reid_youtu_2021nov.onnx"               # body fingerprints (the full model: the small int8 one can't tell people apart)
# How close two body fingerprints must be. Measured on Market-1501 (1,501 people, 6 cameras), comparing one camera's photos
# with the average of 4 photos from another camera: at 0.75, 82% of the same person's photos matched, and 0.03% of
# strangers' photos did (3 in 10,000). Needing 2 matching photos makes a stranger much less likely still.
# Each outfit it remembers is one more thing a stranger could match: with 10 outfits, 0.3% of strangers' photos
# matched one of them (with 20, 0.8%; with 30, 1.1%). So it keeps the 10 most recent.
BODY_MATCH = 0.75
BODY_PHOTOS = 2
OUTFIT_PHOTOS = 10                                    # body fingerprints kept for each outfit


def centroid(prints):
    """The average of some fingerprints, scaled to length 1."""
    c = np.mean(prints, axis=0)
    return c / (np.linalg.norm(c) + 1e-9)


def find_people(net, frame, sure=0.5):
    """Every person NanoDet finds in a photo, as [x, y, w, h] boxes. (The photo is shrunk to 416x416, keeping its shape.)"""
    import cv2
    h, w = frame.shape[:2]
    scale = 416.0 / max(h, w)
    nh, nw = int(round(h * scale)), int(round(w * scale))
    top, left = (416 - nh) // 2, (416 - nw) // 2
    img = cv2.copyMakeBorder(cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA),
                             top, 416 - nh - top, left, 416 - nw - left, cv2.BORDER_CONSTANT, value=0).astype(np.float32)
    img = (img - np.array([103.53, 116.28, 123.675], np.float32)) / np.array([57.375, 57.12, 58.395], np.float32)
    net.setInput(cv2.dnn.blobFromImage(img))
    outs = [o.reshape(-1, o.shape[-1]) for o in net.forward(net.getUnconnectedOutLayersNames())]
    # 3 sizes of grid (52x52, 26x26, 13x13). For each: how sure it is of each of 80 kinds of things, and where the box is.
    # (Matched by shape, because OpenCV 4 and 5 give them back in a different order.)
    cls_by_n = {len(o): o for o in outs if o.shape[1] == 80}
    reg_by_n = {len(o): o for o in outs if o.shape[1] == 32}
    boxes, scores = [], []
    for stride in (8, 16, 32):
        n = 416 // stride
        if n * n not in cls_by_n or n * n not in reg_by_n:
            continue
        cls, reg = cls_by_n[n * n], reg_by_n[n * n].reshape(-1, 4, 8)
        ys, xs = np.mgrid[0:n, 0:n]
        cx, cy = (xs.ravel() + 0.5) * stride - 0.5, (ys.ravel() + 0.5) * stride - 0.5
        e = np.exp(reg - reg.max(axis=2, keepdims=True))
        d = (e / e.sum(axis=2, keepdims=True) * np.arange(8)).sum(axis=2) * stride     # distances to the 4 sides
        keep = cls[:, 0] >= sure                                                      # class 0 is "person"
        for x1, y1, x2, y2, sc in zip(cx[keep] - d[keep, 0], cy[keep] - d[keep, 1], cx[keep] + d[keep, 2],
                                      cy[keep] + d[keep, 3], cls[keep, 0]):
            x1, x2 = (max(0.0, x1) - left) / scale, (min(416.0, x2) - left) / scale
            y1, y2 = (max(0.0, y1) - top) / scale, (min(416.0, y2) - top) / scale
            boxes.append([int(max(0, x1)), int(max(0, y1)), int(min(w, x2) - max(0, x1)), int(min(h, y2) - max(0, y1))])
            scores.append(float(sc))
    keep = cv2.dnn.NMSBoxes(boxes, scores, sure, 0.6) if boxes else []
    return [boxes[i] for i in np.array(keep).flatten()] if len(keep) else []


def body_print(net, frame, box):
    """A body fingerprint: the person's part of the photo, 128x256, turned into 768 numbers (scaled to length 1)."""
    import cv2
    x, y, w, h = box
    crop = frame[max(0, y):y + h, max(0, x):x + w]
    if crop.size == 0 or w < 24 or h < 48:
        return None
    img = cv2.resize(crop, (128, 256))[:, :, ::-1] / 255.0
    img = (img - np.array([0.485, 0.456, 0.406])) / np.array([0.229, 0.224, 0.225])
    net.setInput(cv2.dnn.blobFromImage(img.astype(np.float32)))
    f = net.forward().flatten()
    return (f / (np.linalg.norm(f) + 1e-9)).tolist()


def inside(face_box, body_box):
    """Is the middle of this face inside this body's box?"""
    fx, fy = face_box[0] + face_box[2] / 2, face_box[1] + face_box[3] / 2
    x, y, w, h = body_box
    return x <= fx <= x + w and y <= fy <= y + h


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
        self._people_net = self._reid = None
        self.status["body"] = "loading" if cfg.get("body_recognition", True) else "off (body_recognition is false)"
        threading.Thread(target=self._load_engines, daemon=True).start()

    # ------------------------------------------------------------ the safe faces, saved encrypted
    def _load(self):
        try:
            people = json.loads(self.locker.read(self.file, "faces"))
        except (OSError, ValueError):
            return {}
        for p in people.values():
            old = p.pop("body", None)                        # (the first version kept one list: today's clothes only)
            if old:
                p["outfits"] = [{"fps": [b["fp"] for b in old][-OUTFIT_PHOTOS:], "first": old[0]["t"], "last": old[-1]["t"]}]
        return people

    def _save(self):
        self.locker.write(self.file, json.dumps(self.people).encode(), "faces")

    def list_people(self):
        out = []
        for n, p in sorted(self.people.items()):
            outfits = self._outfits(p)
            out.append({"name": n, "added": p["added"], "engines": [e for e in ENGINES if p.get(e)],
                        "body": len(outfits), "body_at": outfits[0]["last"] if outfits else None})
        return out

    # ------------------------------------------------------------ body fingerprints: the outfits it has seen you in
    def _outfits(self, person, now=None):
        """This person's outfits, most recently seen first. Each is up to 10 body fingerprints of them in one set of
        clothes. An outfit is forgotten when it hasn't been seen with their face for `body_days` (30) days."""
        oldest = (now or time.time()) - 86400 * self.cfg.get("body_days", 30)
        return sorted((o for o in person.get("outfits", []) if o["last"] >= oldest), key=lambda o: -o["last"])

    def learn_body(self, frame, name, face_box, now=None):
        """A safe face was just recognized: remember what they're wearing. Clothes it has seen them in before get one more
        photo; new clothes become a new outfit (it keeps the 10 most recently seen)."""
        now = now or time.time()
        if self.status.get("body") != "ok" or name not in self.people:
            return False
        bodies = [b for b in find_people(self._people_net, frame) if inside(face_box, b)]
        if len(bodies) != 1:                                  # not sure which body is theirs: don't guess
            return False
        fp = body_print(self._reid, frame, bodies[0])
        if fp is None:
            return False
        with self.lock:
            p = self.people[name]
            outfits = self._outfits(p, now)
            scores = [float(np.dot(fp, centroid(o["fps"]))) for o in outfits]
            if outfits and now - outfits[0]["last"] < 120:   # seen a moment ago: still the same clothes
                same = outfits[0]
            elif scores and max(scores) >= BODY_MATCH:       # clothes it has seen them in before
                same = outfits[scores.index(max(scores))]
            else:                                            # new clothes
                same = {"fps": [], "first": now}
                outfits.append(same)
            same["fps"] = (same["fps"] + [fp])[-OUTFIT_PHOTOS:]
            same["last"] = now
            c = centroid(same["fps"])                        # one photo that didn't look like it can make a second copy
            for o in [o for o in outfits if o is not same]:  # of the same clothes: if they match now, join them
                if float(np.dot(c, centroid(o["fps"]))) >= BODY_MATCH:
                    same["fps"] = (o["fps"] + same["fps"])[-OUTFIT_PHOTOS:]
                    same["first"] = min(same["first"], o["first"])
                    outfits.remove(o)
            outfits.sort(key=lambda o: -o["last"])
            p["outfits"] = outfits[:self.cfg.get("body_outfits", 10)]
            self._save()
        return True

    def match_body(self, frame, face_boxes, now=None):
        """The best-matching safe person for any body in this photo whose face isn't showing: (name, score) or (None, -1).
        A body with a face showing is skipped: the face already said who it is (or that it's not a safe face).
        Every outfit counts: it only has to look like one of the outfits it has seen you in."""
        best = (None, -1.0)
        bodies = [b for b in find_people(self._people_net, frame) if not any(inside(f, b) for f in face_boxes)]
        if not bodies:
            return best, 0
        saved = [(name, centroid(o["fps"])) for name, p in self.people.items() for o in self._outfits(p, now)]
        for box in bodies:
            fp = body_print(self._reid, frame, box)
            for name, c in (saved if fp is not None else ()):
                s = float(np.dot(fp, c))
                if s > best[1]:
                    best = (name, s)
        return best, len(bodies)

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
        if self.cfg.get("body_recognition", True):
            try:
                self._people_net = cv2.dnn.readNet(os.path.join(models, NANODET))
                self._reid = cv2.dnn.readNet(os.path.join(models, REID))
                self.status["body"] = "ok"
            except Exception as e:
                self.status["body"] = "missing: run setup.sh to download its models (%s)" % str(e)[:60]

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
        seen = []                                            # (photo, face box): to learn what they're wearing too
        self.busy, photos = True, 0
        try:
            for frame in self.frames(seconds, every=0.5):
                photos += 1
                for e in engines:
                    found = self.faces(frame, e)
                    if len(found) == 1:                      # exactly one face, so we know it's them
                        got[e].append(found[0][1])
                        if e == engines[0]:
                            seen.append((frame, found[0][0]))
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
        if self.status.get("body") == "ok":                  # and their clothes (adding your face again = "learn this outfit")
            for frame, box in seen[::3][:4]:
                self.learn_body(frame, name, box)
        return {e: len(v) for e, v in got.items()}

    # ------------------------------------------------------------ is this a safe face?
    def identify(self, seconds=8):
        """Looks for up to `seconds`. Stops as soon as it's sure it's a safe face. Returns what it decided."""
        engine = self.engine if self.ready(self.engine) else next((e for e in ENGINES if self.ready(e)), None)
        if not engine:
            return {"result": "no camera check", "why": "no face engine is ready"}
        best = {"result": "no face", "engine": engine}
        best_frame, best_score = None, -1
        bodies_on = self.status.get("body") == "ok"
        hits = {}                                            # name -> how many photos their body matched in
        self.busy, photos = True, 0
        try:
            for frame in self.frames(seconds):
                photos += 1
                found = self.faces(frame, engine)
                for box, fp, real in found:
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
                        if bodies_on:
                            self.learn_body(frame, name, box)    # remember what they're wearing, for when their back is turned
                        break
                if best["result"] == "safe face":
                    break
                if bodies_on and best["result"] in ("no face", "person, no face"):   # no face to go by: try the body
                    (name, score), people = self.match_body(frame, [box for box, _, _ in found])
                    if name is not None and score >= BODY_MATCH:
                        hits[name] = hits.get(name, 0) + 1
                        if hits[name] >= BODY_PHOTOS:
                            best, best_frame = {"result": "safe body", "name": name, "score": round(score, 3),
                                                "engine": "body (NanoDet + Youtu ReID)", "photos": hits[name]}, frame
                            break
                    elif people and best["result"] == "no face":
                        best, best_frame = {"result": "person, no face", "engine": engine,
                                            "score": round(score, 3) if name else None}, frame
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
        self.status = {"deepface": "pretend", "opencv": "pretend", "camera": "pretend", "encrypted": True, "body": "pretend"}
        self.sees = "nobody"          # set by the test panel: a name, "back:" + a name (from behind, in clothes it has seen),
                                      # "newclothes:" + a name (from behind, in clothes it hasn't), "stranger", "stranger-back" or "nobody"
        self.face_seen = {}           # name -> when their face was last recognized (that's when it learns their clothes)

    def ready(self, engine):
        return True

    def _body_fresh(self, name):
        t = self.face_seen.get(name)
        return t if t and time.time() - t < 86400 * self.cfg.get("body_days", 30) else None

    def list_people(self):
        return [{"name": n, "added": p["added"], "engines": list(ENGINES), "body": 1 if self._body_fresh(n) else 0,
                 "body_at": self._body_fresh(n)} for n, p in sorted(self.people.items())]

    def remove(self, name):
        return self.people.pop(name, None) is not None

    def enroll(self, name, seconds=6):
        time.sleep(min(seconds, 1.5))
        self.people[name] = {"added": time.time()}
        return {e: 8 for e in ENGINES}

    def identify(self, seconds=8):
        time.sleep(1.5)
        if self.sees in self.people:
            self.face_seen[self.sees] = time.time()           # (the real one learns their body now)
            return {"result": "safe face", "name": self.sees, "score": round(random.uniform(0.78, 0.9), 3), "engine": self.engine}
        if self.sees == "nobody":
            return {"result": "no face", "engine": self.engine}
        if self.sees.startswith("newclothes:"):              # clothes it has never seen them in: just a person
            return {"result": "person, no face", "engine": self.engine}
        if self.sees.startswith("back:") or self.sees == "stranger-back":
            name = self.sees[5:]
            if name in self.people and self._body_fresh(name) and self.cfg.get("body_recognition", True):
                return {"result": "safe body", "name": name, "score": round(random.uniform(0.76, 0.86), 3),
                        "engine": "body (NanoDet + Youtu ReID)", "photos": 2}
            return {"result": "person, no face", "engine": self.engine}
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
