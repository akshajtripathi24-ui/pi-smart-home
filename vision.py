"""Computer vision for the security system: is that a safe face?

When the PIR sees motion while the alarm is armed, the camera (the Logitech webcam, on USB) looks for faces for a few
seconds. Each face is turned into a "face fingerprint": a list of numbers (an embedding) that's close to the numbers
for the same person, and far from anyone else's. If it's close enough to a safe face, there's no alarm (the house stays armed).

Three engines, so you can compare them:
  arcface:  InsightFace's SCRFD (finds faces) + ArcFace R50 (recognizes them), with a night mode that cleans up dark
            photos first (the main one: it was by far the best in our dark-room test, see NightFaces below)
  deepface: DeepFace with the Facenet512 model and the YuNet face finder (the main one until December 2026)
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
# ArcFace has no official line, so we measured one: in our dark-room test (LFW faces made dark, 200 safe people and
# 60 strangers), the closest a stranger ever got was 0.33, in about 240,000 comparisons, so the line is 0.35. (At its
# 0.70, Facenet512 let 57 of those 240,000 through.)
ENGINES = {"arcface": {"label": "ArcFace (SCRFD + ArcFace R50), night mode", "match": 0.35},
           "deepface": {"label": "DeepFace (Facenet512 + YuNet)", "match": 0.70},
           "opencv": {"label": "OpenCV (YuNet + SFace)", "match": 0.363}}
ARC_DET = "det_10g.onnx"                              # SCRFD-10G face finder   } from InsightFace's buffalo_l pack
ARC_REC = "w600k_r50.onnx"                            # ArcFace ResNet-50       }
YUNET = "face_detection_yunet_2023mar.onnx"
SFACE = "face_recognition_sface_2021dec.onnx"
NANODET = "object_detection_nanodet_2022nov.onnx"     # finds people (and 79 other kinds of things): fast, for checks
YOLOX = "object_detection_yolox_2022nov.onnx"         # the live view's object finder: slower, but finds far more (see below)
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


# The 80 kinds of things NanoDet knows (the COCO list)
THINGS = ["person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck", "boat", "traffic light", "fire hydrant",
          "stop sign", "parking meter", "bench", "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra", "giraffe",
          "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee", "skis", "snowboard", "sports ball", "kite", "baseball bat",
          "baseball glove", "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup", "fork", "knife", "spoon", "bowl",
          "banana", "apple", "sandwich", "orange", "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
          "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse", "remote", "keyboard", "cell phone", "microwave",
          "oven", "toaster", "sink", "refrigerator", "book", "clock", "vase", "scissors", "teddy bear", "hair drier", "toothbrush"]


def find_people(net, frame, sure=0.5):
    """Every person NanoDet finds in a photo, as [x, y, w, h] boxes."""
    return [box for box, kind, _ in find_things(net, frame, sure, only=0)]


def find_things(net, frame, sure=0.45, only=None):
    """Everything NanoDet finds in a photo: [([x, y, w, h], kind, how sure)]. kind is a number in THINGS (0 = person).
    (The photo is shrunk to 416x416, keeping its shape.)"""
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
    boxes, scores, kinds = [], [], []
    for stride in (8, 16, 32):
        n = 416 // stride
        if n * n not in cls_by_n or n * n not in reg_by_n:
            continue
        cls, reg = cls_by_n[n * n], reg_by_n[n * n].reshape(-1, 4, 8)
        ys, xs = np.mgrid[0:n, 0:n]
        cx, cy = (xs.ravel() + 0.5) * stride - 0.5, (ys.ravel() + 0.5) * stride - 0.5
        e = np.exp(reg - reg.max(axis=2, keepdims=True))
        d = (e / e.sum(axis=2, keepdims=True) * np.arange(8)).sum(axis=2) * stride     # distances to the 4 sides
        kind = np.full(len(cls), only) if only is not None else cls.argmax(axis=1)   # the most likely kind of thing in each spot
        best = cls[np.arange(len(cls)), kind]
        keep = best >= sure
        for x1, y1, x2, y2, sc, k in zip(cx[keep] - d[keep, 0], cy[keep] - d[keep, 1], cx[keep] + d[keep, 2],
                                         cy[keep] + d[keep, 3], best[keep], kind[keep]):
            x1, x2 = (max(0.0, x1) - left) / scale, (min(416.0, x2) - left) / scale
            y1, y2 = (max(0.0, y1) - top) / scale, (min(416.0, y2) - top) / scale
            boxes.append([int(max(0, x1)), int(max(0, y1)), int(min(w, x2) - max(0, x1)), int(min(h, y2) - max(0, y1))])
            scores.append(float(sc)); kinds.append(int(k))
    out = []
    for k in sorted(set(kinds)):                                  # overlapping boxes of the same kind of thing: keep the best
        idx = [i for i in range(len(boxes)) if kinds[i] == k]
        keep = cv2.dnn.NMSBoxes([boxes[i] for i in idx], [scores[i] for i in idx], sure, 0.6)
        out += [(boxes[idx[j]], k, scores[idx[j]]) for j in np.array(keep).flatten()] if len(keep) else []
    return out


class YoloX:
    """OpenCV's YOLOX-S object finder (80 kinds of things). On the same street video it found all 5 people where NanoDet
    found 3, and didn't call a yellow bag a "bird". It's about 4 times slower, so it's only used for the live view."""
    def __init__(self, path):
        import cv2
        self.net = cv2.dnn.readNet(path)
        g, st = [], []
        for s in (8, 16, 32):
            n = 640 // s; xv, yv = np.meshgrid(np.arange(n), np.arange(n))
            g.append(np.stack((xv, yv), 2).reshape(-1, 2)); st.append(np.full((n * n, 1), s))
        self.grid, self.stride = np.concatenate(g), np.concatenate(st)

    def find(self, frame, sure=0.45):
        """Like find_things: [([x, y, w, h], kind, how sure)]."""
        import cv2
        r = min(640 / frame.shape[0], 640 / frame.shape[1])
        pad = np.full((640, 640, 3), 114.0, np.float32)          # (shrunk to fit 640x640, keeping its shape, grey around it)
        pad[:int(frame.shape[0] * r), :int(frame.shape[1] * r)] = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB),
                                                                             (int(frame.shape[1] * r), int(frame.shape[0] * r)))
        self.net.setInput(np.transpose(pad, (2, 0, 1))[None])
        d = self.net.forward(self.net.getUnconnectedOutLayersNames())[0][0]
        xy, wh = (d[:, :2] + self.grid) * self.stride, np.exp(d[:, 2:4]) * self.stride
        sc = d[:, 4:5] * d[:, 5:]; best, kind = sc.max(1), sc.argmax(1)
        keep = best >= sure
        boxes = [[float(x - w / 2) / r, float(y - h / 2) / r, float(w) / r, float(h) / r] for (x, y), (w, h) in zip(xy[keep], wh[keep])]
        if not boxes:
            return []
        idx = cv2.dnn.NMSBoxesBatched(boxes, best[keep].tolist(), kind[keep].tolist(), sure, 0.5)
        return [([int(v) for v in boxes[i]], int(kind[keep][i]), float(best[keep][i])) for i in np.array(idx).flatten()]


class NightFaces:
    """The ArcFace engine, made for the dark. Three steps:
      1. If the photo is dark, smooth away the grain first (OpenCV's non-local means). A webcam in the dark turns its
         brightness right up, and that turns up the grain too, so face finders stop seeing faces.
      2. Find faces with SCRFD (InsightFace's 10G model): it found 99% of faces in our dim-room test, where YuNet found 69%.
      3. Line each face up (eyes, nose, mouth in the same places) and turn it into 512 numbers with ArcFace (InsightFace's
         ResNet-50, trained on 600,000 people): it recognized 98% of the dark faces YuNet could find, where SFace got 61%.
    Both models are ONNX files from InsightFace's buffalo_l pack (setup.sh downloads them), run with ONNX Runtime."""
    REF = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655],
                    [70.7299, 92.2041]], np.float32) if np else None     # where ArcFace wants the eyes, nose and mouth

    def __init__(self, models, cfg):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads = int(cfg.get("onnx_threads", 3))
        o.log_severity_level = 3
        self.det = ort.InferenceSession(os.path.join(models, ARC_DET), o, providers=["CPUExecutionProvider"])
        self.rec = ort.InferenceSession(os.path.join(models, ARC_REC), o, providers=["CPUExecutionProvider"])
        self.det_in, self.rec_in = self.det.get_inputs()[0].name, self.rec.get_inputs()[0].name
        self.dark_below = float(cfg.get("night_below", 90))           # average brightness (0-255) that counts as dark
        self.sure = float(cfg.get("face_sure", 0.5))
        self._centers = {}
        self.last_dark = False                               # (for the website: was the last picture dark?)

    @staticmethod
    def denoise(img):
        import cv2
        return cv2.fastNlMeansDenoisingColored(img, None, 7, 7, 5, 15)

    def find(self, frame):
        """Every face: ([(box, 5 landmarks, how sure)], was it dark), in the full photo's pixels. Looks at a 640-wide copy."""
        import cv2
        h, w = frame.shape[:2]
        k = min(1.0, 640.0 / max(h, w))
        small = cv2.resize(frame, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else frame
        dark = float(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).mean()) < self.dark_below
        self.last_dark = dark
        if dark:
            small = self.denoise(small)
        size = 640
        canvas = np.zeros((size, size, 3), np.uint8)
        canvas[:small.shape[0], :small.shape[1]] = small[:size, :size]
        blob = cv2.dnn.blobFromImage(canvas, 1 / 128.0, (size, size), (127.5, 127.5, 127.5), swapRB=True)
        outs = self.det.run(None, {self.det_in: blob})
        boxes, scores, marks = [], [], []
        for i, st in enumerate((8, 16, 32)):                 # 3 grids; each spot has 2 anchors
            n = size // st
            if n not in self._centers:
                c = np.stack(np.mgrid[:n, :n][::-1], axis=-1).astype(np.float32).reshape(-1, 2) * st
                self._centers[n] = np.repeat(c, 2, axis=0)
            c = self._centers[n]
            s = outs[i].reshape(-1)
            keep = np.where(s >= self.sure)[0]
            if not len(keep):
                continue
            b, m = outs[i + 3].reshape(-1, 4)[keep] * st, outs[i + 6].reshape(-1, 10)[keep] * st
            cc = c[keep]
            boxes += [[x0, y0, x1 - x0, y1 - y0] for x0, y0, x1, y1 in
                      zip(cc[:, 0] - b[:, 0], cc[:, 1] - b[:, 1], cc[:, 0] + b[:, 2], cc[:, 1] + b[:, 3])]
            marks += [np.tile(p, 5) + mm for p, mm in zip(cc, m)]
            scores += s[keep].tolist()
        if not boxes:
            return [], dark
        idx = np.array(cv2.dnn.NMSBoxes([[float(v) for v in bx] for bx in boxes], scores, self.sure, 0.4)).reshape(-1)
        return [(np.array(boxes[i], np.float32) / k, marks[i].astype(np.float32) / k, scores[i]) for i in idx], dark

    def print_of(self, frame, box, marks, dark=False):
        """The 512-number face print of one face."""
        import cv2
        x, y, w, h = box
        pad = 0.4 * max(w, h)                                # cut out the face (with room around it), clean it if dark
        x0, y0 = int(max(0, x - pad)), int(max(0, y - pad))
        crop = frame[y0:int(min(frame.shape[0], y + h + pad)), x0:int(min(frame.shape[1], x + w + pad))]
        if dark:
            crop = self.denoise(crop)
        pts = marks.reshape(5, 2) - np.array([x0, y0], np.float32)
        M, _ = cv2.estimateAffinePartial2D(pts, self.REF, method=cv2.LMEDS)
        face = cv2.warpAffine(crop, M, (112, 112), borderValue=0)
        blob = cv2.dnn.blobFromImage(face, 1 / 127.5, (112, 112), (127.5, 127.5, 127.5), swapRB=True)
        f = self.rec.run(None, {self.rec_in: blob})[0][0]
        return (f / (np.linalg.norm(f) + 1e-9)).tolist()

    def faces(self, frame):
        """Like FaceID.faces: [(box, fingerprint, None)]."""
        found, dark = self.find(frame)
        return [([int(v) for v in box], self.print_of(frame, box, marks, dark), None) for box, marks, _ in found]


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
        self.engine = cfg.get("face_engine", "arcface")
        self.status = {"arcface": "loading", "deepface": "loading", "opencv": "loading", "camera": "not used yet",
                       "encrypted": bool(self.locker.key)}
        self.busy = False
        self._yunet = self._sface = self._deepface = self._night = None
        self._people_net = self._reid = None
        self.status["body"] = "loading" if cfg.get("body_recognition", True) else "off (body_recognition is false)"
        self.last_unknown = None                             # the best face in the last check, if it wasn't a safe face
        # the camera: one shared, always-on camera, read by its own thread (so checks start instantly, with the light right)
        self._frame, self._frame_t, self._frame_n = None, 0.0, 0
        self._frame_lock = threading.Lock()
        self.camera_on = bool(cfg.get("camera_always_on", True))
        self.dark, self._dark_t = False, 0.0                 # the camera's own "it's dark in here" (checked twice a second)
        self._live = {"jpg": None, "t": 0, "things": {}, "faces": []}
        self._viewer_t = 0.0                                 # when someone last looked at the live view
        self._live_seen = []                                 # who the live view named lately, and where
        threading.Thread(target=self._load_engines, daemon=True).start()
        threading.Thread(target=self._camera_loop, daemon=True).start()
        threading.Thread(target=self._live_loop, daemon=True).start()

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
            out.append({"name": n, "added": p["added"], "engines": [e for e in ENGINES if p.get(e) or p.get(e + "_seen")],
                        "body": len(outfits), "body_at": outfits[0]["last"] if outfits else None,
                        "learned": sum(len(p.get(e + "_seen", [])) for e in ENGINES)})
        return out

    # ------------------------------------------------------------ it keeps learning what you look like at home
    # Adding a face is done close up, in good light. At home you're further away, in other light, turned a bit, so the
    # match can fall just under the line (64% when 70% is needed). So it also keeps face prints from real checks:
    #   - when it's sure it's you (5 points over the line), and
    #   - when you tell it "that was me" on the website, after it said "unknown face".
    # The line itself never moves, so a stranger doesn't get any easier to let in.
    SEEN_KEEP = 20

    def _learn_face(self, name, engine, fp):
        with self.lock:
            p = self.people.get(name)
            if p is None:
                return False
            p[engine + "_seen"] = (p.get(engine + "_seen", []) + [fp])[-self.SEEN_KEEP:]
            self._save()
        return True

    def learn_last(self, name):
        """The website's "That was me" button: the last check's unknown face was this person."""
        lu = self.last_unknown
        if not lu or time.time() - lu["t"] > 1800:
            raise ValueError("There's no recent unknown face to learn (it has to be from the last 30 minutes).")
        if name not in self.people:
            raise ValueError("Add that person's face first.")
        self._learn_face(name, lu["engine"], lu["fp"])
        self.last_unknown = None
        return True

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
            self._night = NightFaces(models, self.cfg)
            self.status["arcface"] = "ok"
        except Exception as e:
            self.status["arcface"] = "missing: run setup.sh to get ONNX Runtime and its models (%s)" % str(e)[:60]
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
    def _open_camera(self):
        import cv2
        cam = cv2.VideoCapture(int(self.cfg.get("camera", 0)))
        w, h = self.cfg.get("camera_size", [1280, 720])
        cam.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))    # (USB webcams only do 720p quickly as MJPG)
        cam.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cam.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        return cam

    def _camera_loop(self):
        """Keeps the webcam on and the newest photo ready, all the time (unless the website switched it off)."""
        import cv2
        cam, fails = None, 0
        while True:
            if not self.camera_on:
                if cam is not None:
                    cam.release(); cam = None
                    self.status["camera"] = "off (switched off on the website)"
                time.sleep(0.5); continue
            if cam is None:
                cam = self._open_camera()
                if not cam.isOpened():
                    cam.release(); cam = None
                    self.status["camera"] = "not found: is the webcam plugged in?"
                    time.sleep(5); continue
                self.status["camera"] = "ok (on all the time)"; fails = 0
            ok, frame = cam.read()
            if not ok:
                fails += 1
                if fails > 30:                               # unplugged? try opening it again
                    cam.release(); cam = None; self.status["camera"] = "stopped: trying again…"
                time.sleep(0.05); continue
            fails = 0
            with self._frame_lock:
                self._frame, self._frame_t, self._frame_n = frame, time.time(), self._frame_n + 1
            if time.time() - self._dark_t > 0.5:              # is the room dark? (the floodlight comes on for checks if so)
                self._dark_t = time.time()
                self.dark = float(cv2.cvtColor(frame[::8, ::8], cv2.COLOR_BGR2GRAY).mean()) < float(self.cfg.get("night_below", 90))

    def latest(self):
        """The newest photo from the always-on camera, or None if it hasn't got a fresh one."""
        with self._frame_lock:
            return (self._frame, self._frame_n) if self._frame is not None and time.time() - self._frame_t < 2 else (None, 0)

    def frames(self, seconds, every=0.35):
        """Photos from the webcam for a few seconds: from the always-on camera when it's running (instant, and already
        used to the light), or by opening the camera just for now."""
        if self.latest()[0] is not None:
            end, last = time.time() + seconds, 0
            while time.time() < end:
                frame, n = self.latest()
                if frame is None:
                    break
                if n != last:
                    last = n
                    yield frame.copy()
                time.sleep(every)
            return
        cam = self._open_camera()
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
        if engine == "arcface":
            return self._night.faces(frame)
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
        for name, p in list(self.people.items()):
            for saved in p.get(engine, []) + p.get(engine + "_seen", []):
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
    def missing(self, engine):
        """The people with no face prints for this engine yet (added before it existed): add their face again."""
        return [n for n, p in self.people.items() if not (p.get(engine) or p.get(engine + "_seen"))]

    def pick_engine(self):
        """The engine a check uses: the one chosen on the website, if it's ready and knows everyone's face. If not
        (say ArcFace is new and someone's face hasn't been added again yet), the first engine that does, so nobody who
        was a safe face yesterday sets the alarm off today."""
        ready = [e for e in ENGINES if self.ready(e)]
        if self.engine in ready and not self.missing(self.engine):
            return self.engine
        return next((e for e in ready if not self.missing(e)), self.engine if self.engine in ready else (ready or [None])[0])

    def identify(self, seconds=8):
        """Looks for up to `seconds`. Stops as soon as it's sure it's a safe face. Returns what it decided."""
        engine = self.pick_engine()
        if not engine:
            return {"result": "no camera check", "why": "no face engine is ready"}
        best = {"result": "no face", "engine": engine}
        best_frame, best_score, best_fp = None, -1, None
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
                        best_score, best_frame, best_fp = score, frame, fp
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
        if best["result"] == "safe face" and best_fp is not None and best["score"] >= ENGINES[engine]["match"] + 0.05:
            self._learn_face(best["name"], engine, best_fp)  # sure it's them: remember how they look here, today
        if best["result"] == "unknown face" and best_fp is not None:   # for the website's "That was me" button
            self.last_unknown = {"engine": engine, "fp": best_fp, "score": best["score"], "t": time.time(),
                                 "snapshot": best.get("snapshot")}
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

    # ------------------------------------------------------------ the live view: what the camera sees, labelled
    # Only while someone has the website open (so it doesn't use the Pi's processor for nobody). Nothing is saved:
    # the picture only lives in memory, and only people signed in to the website can see it.
    def live(self):
        """The newest labelled picture (JPEG), and that someone is watching."""
        self._viewer_t = time.time()
        return self._live

    def _live_loop(self):
        import cv2
        nets = None
        while True:
            time.sleep(float(self.cfg.get("live_every", 0.6)))
            if not self.cfg.get("live_view", True) or time.time() - self._viewer_t > 15:
                continue
            frame, _ = self.latest()
            if frame is None:
                continue
            if nets is None:                                 # its own copies of the models: two threads mustn't share one
                models = os.path.join(self.dir, "models")
                try:
                    yx = os.path.join(models, YOLOX)
                    if os.path.exists(yx) and self.cfg.get("live_model", "yolox") == "yolox":
                        finder = YoloX(yx).find
                    else:                                    # (no YOLOX yet: run setup.sh. NanoDet works meanwhile)
                        nd = cv2.dnn.readNet(os.path.join(models, NANODET))
                        finder = lambda f, sure: find_things(nd, f, sure)
                    nets = {"things": finder,
                            "yunet": cv2.FaceDetectorYN.create(os.path.join(models, YUNET), "", (640, 480), 0.8, 0.3, 50),
                            "sface": cv2.FaceRecognizerSF.create(os.path.join(models, SFACE), "")}
                except Exception:
                    self._live = {"jpg": None, "t": time.time(), "things": {}, "faces": [], "error": "models missing: run setup.sh"}
                    time.sleep(10); continue
            try:
                self._live = self._label(frame, nets)
            except Exception as e:
                self._live = dict(self._live, error=str(e)[:80])

    def _label(self, frame, nets):
        """Finds the things and faces in a photo and draws them on a copy (people green, faces green or red)."""
        import cv2
        h, w = frame.shape[:2]
        k = 960.0 / max(w, h)
        img = cv2.resize(frame, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA) if k < 1 else frame.copy()
        k = min(k, 1.0)
        things = nets["things"](frame, float(self.cfg.get("live_sure", 0.45)))
        faces = []
        if self.pick_engine() == "arcface":                  # the same engine (and night mode) as the real checks
            found = [(box, fp) for box, fp, _ in self._night.faces(frame)]
            engine = "arcface"
        else:                                                # (DeepFace is too slow for live: YuNet + SFace instead)
            nets["yunet"].setInputSize((w, h)); _, raw = nets["yunet"].detect(frame)
            found = [([int(v) for v in f[:4]], nets["sface"].feature(nets["sface"].alignCrop(frame, f)).flatten().tolist())
                     for f in (raw if raw is not None else [])]
            engine = "opencv"
        for box, fp in found:
            name, score = self.best_match(fp, engine)
            known = name is not None and score >= ENGINES[engine]["match"]
            faces.append({"box": box, "name": name if known else None, "score": round(score, 2)})
        # When the lights switch, the webcam takes a moment to catch up, and one picture can be too dark or washed out
        # to be sure. So that the live view doesn't flash "unknown face" for that one picture, a face in the same spot
        # as someone it named in the last 3 seconds keeps the name, marked "(1 s ago)". (Only on the live view:
        # the alarm's checks never do this.)
        now = time.time()
        recent = [r for r in self._live_seen if now - r["t"] < 3]
        for f in faces:
            x, y, fw, fh = f["box"]
            near = [r for r in recent if abs(r["x"] - (x + fw / 2)) < fw * 0.6 and abs(r["y"] - (y + fh / 2)) < fh * 0.6]
            if not f["name"] and near:
                f["name"], f["ago"] = near[-1]["name"], now - near[-1]["t"]
        self._live_seen = recent + [{"x": f["box"][0] + f["box"][2] / 2, "y": f["box"][1] + f["box"][3] / 2,
                                     "name": f["name"], "t": now} for f in faces if f["name"] and "ago" not in f]
        count = {}
        def draw(box, text, color, thick=2):
            x, y, bw, bh = [int(v * k) for v in box]
            cv2.rectangle(img, (x, y), (x + bw, y + bh), color, thick)
            (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2)
            ty = y - 6 if y - th - 10 > 0 else y + th + 8
            cv2.rectangle(img, (x, ty - th - 6), (x + tw + 8, ty + 4), color, -1)
            cv2.putText(img, text, (x + 4, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 0), 2, cv2.LINE_AA)
        for box, kind, sc in sorted(things, key=lambda t: t[0][2] * t[0][3], reverse=True):
            label = THINGS[kind]
            count[label] = count.get(label, 0) + 1
            if kind == 0:                                    # a person: say who, if their face is showing and known
                who = next((f for f in faces if inside(f["box"], box)), None)
                tag = ("person: %s" % who["name"]) if who and who["name"] else "person"
                draw(box, "%s %d%%" % (tag, sc * 100), (110, 231, 183))
            else:
                draw(box, "%s %d%%" % (label, sc * 100), (238, 211, 34))
        for f in faces:
            text = ("%s (%.0f s ago)" % (f["name"], max(1, f["ago"]))) if "ago" in f else (f["name"] or "unknown face") + " %d%%" % (f["score"] * 100)
            draw(f["box"], text, (94, 197, 34) if f["name"] else (113, 113, 248), 3)
        ok, jpg = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 72])
        return {"jpg": jpg.tobytes() if ok else None, "t": time.time(), "things": count,
                "faces": [f["name"] or "unknown face" for f in faces], "dark": bool(self._night and self._night.last_dark)}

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
        self.engine = cfg.get("face_engine", "arcface")
        self.status = {"arcface": "pretend", "deepface": "pretend", "opencv": "pretend", "camera": "pretend", "encrypted": True, "body": "pretend"}
        self.sees = "nobody"          # set by the test panel: a name, "back:" + a name (from behind, in clothes it has seen),
                                      # "newclothes:" + a name (from behind, in clothes it hasn't), "stranger", "stranger-back" or "nobody"
        self.face_seen = {}           # name -> when their face was last recognized (that's when it learns their clothes)
        self.last_unknown, self.camera_on, self.learned = None, True, {}
        self.dark = False             # the test panel can make the room "dark"

    def ready(self, engine):
        return True

    def missing(self, engine):
        return []

    def pick_engine(self):
        return self.engine

    def _body_fresh(self, name):
        t = self.face_seen.get(name)
        return t if t and time.time() - t < 86400 * self.cfg.get("body_days", 30) else None

    def list_people(self):
        return [{"name": n, "added": p["added"], "engines": list(ENGINES), "body": 1 if self._body_fresh(n) else 0,
                 "body_at": self._body_fresh(n), "learned": self.learned.get(n, 0)} for n, p in sorted(self.people.items())]

    def remove(self, name):
        return self.people.pop(name, None) is not None

    def live(self):
        return {"jpg": None, "t": time.time(), "things": {"person": 1, "chair": 1, "bed": 1} if self.sees != "nobody" else {"chair": 1, "bed": 1},
                "faces": [self.sees] if self.sees in self.people else (["unknown face"] if self.sees == "stranger" else []),
                "error": "test mode: no camera, so there's no picture (the list is pretend)"}

    def learn_last(self, name):
        if not self.last_unknown or name not in self.people:
            raise ValueError("There's no recent unknown face to learn.")
        self.learned[name] = self.learned.get(name, 0) + 1; self.last_unknown = None
        return True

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
        r = {"result": "unknown face", "name": None, "score": round(random.uniform(0.1, 0.4), 3), "engine": self.engine}
        self.last_unknown = {"engine": self.engine, "fp": None, "score": r["score"], "t": time.time()}
        return r

    def snapshot(self, sid):
        raise OSError("no snapshots in test mode")

    def compare(self, seconds=4):
        time.sleep(1)
        return {"arcface": {"label": ENGINES["arcface"]["label"], "seconds": 0.45, "saw": ["(pretend) %s" % self.sees]},
                "deepface": {"label": ENGINES["deepface"]["label"], "seconds": 0.62, "saw": ["(pretend) %s" % self.sees]},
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
