"""Pi Smart Home: the website, and the program that runs everything.

  python3 server.py           on the Raspberry Pi, with the real parts
  python3 server.py --test    on any computer, with pretend parts (try everything before you wire it)

Then open http://<the Pi's address>:8200 (or http://localhost:8200 in test mode).
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import hardware
import vision
from home import DIRS, Home

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")


def load_config():
    try:
        with open(CONFIG) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    tmp = CONFIG + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG)


class Guard:
    """The house password. Anyone on your Wi-Fi can open the website, so arming, disarming, the door and the camera
    need it. It's saved as a scrypt "fingerprint", never as the password itself."""

    def __init__(self, data_dir):
        self.file = os.path.join(data_dir, "password.json")
        self.sessions, self.fails, self.lock = {}, [], threading.Lock()

    def has_password(self):
        return os.path.exists(self.file)

    def _hash(self, password, salt):
        return hashlib.scrypt(password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)

    def set_password(self, password):
        password = str(password or "")
        if len(password) < 8:
            raise ValueError("The house password needs at least 8 characters.")
        salt = os.urandom(16)
        fd = os.open(self.file, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump({"salt": salt.hex(), "hash": self._hash(password, salt).hex()}, f)
        return self.new_session()

    def login(self, password):
        with self.lock:
            now = time.time()
            self.fails = [t for t in self.fails if now - t < 60]
            if len(self.fails) >= 5:
                raise ValueError("Too many wrong passwords. Wait a minute.")
        with open(self.file) as f:
            saved = json.load(f)
        if not hmac.compare_digest(self._hash(str(password or ""), bytes.fromhex(saved["salt"])), bytes.fromhex(saved["hash"])):
            with self.lock:
                self.fails.append(time.time())
            raise ValueError("Wrong password.")
        return self.new_session()

    def new_session(self):
        sid = secrets.token_urlsafe(32)
        with self.lock:
            self.sessions[sid] = time.time() + 7 * 86400
        return sid

    def ok(self, sid):
        with self.lock:
            return bool(sid) and self.sessions.get(sid, 0) > time.time()

    def logout(self, sid):
        with self.lock:
            self.sessions.pop(sid, None)


class Handler(BaseHTTPRequestHandler):
    home = faces = guard = cfg = None
    jobs = {}                                       # face jobs running in the background (adding a face, comparing)

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", cookie=None):
        data = body if isinstance(body, bytes) else json.dumps(body, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        if cookie is not None:
            self.send_header("Set-Cookie", "home=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=%d" % (cookie, 7 * 86400 if cookie else 0))
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _sid(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "home":
                return v
        return None

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if not self.guard.ok(self._sid()):
            return self._send(401, {"login": True, "setup": not self.guard.has_password()})
        if url.path == "/api/state":
            st = self.home.status()
            st["faces"] = {"people": self.faces.list_people(), "status": self.faces.status, "engine": self.faces.engine,
                           "busy": self.faces.busy, "sees": getattr(self.faces, "sees", None), "jobs": self.jobs,
                           "camera_on": getattr(self.faces, "camera_on", False), "using": self.faces.pick_engine(),
                           "missing": self.faces.missing("arcface"), "dark": bool(getattr(self.faces, "dark", False))}
            lv = self.faces._live if hasattr(self.faces, "_live") else self.faces.live()
            st["faces"]["live"] = {k: v for k, v in lv.items() if k != "jpg"}
            lu = getattr(self.faces, "last_unknown", None)
            st["faces"]["last_unknown"] = {"score": lu["score"], "t": lu["t"], "snapshot": lu.get("snapshot")} if lu else None
            return self._send(200, st)
        if url.path == "/api/camera/live":                   # the live view: only for people signed in, never saved
            lv = self.faces.live()
            if not lv.get("jpg"):
                return self._send(503, {"error": lv.get("error") or "starting…", "things": lv.get("things", {})})
            return self._send(200, lv["jpg"], "image/jpeg")
        if url.path == "/api/snapshot":
            try:
                return self._send(200, self.faces.snapshot(parse_qs(url.query).get("id", [""])[0]), "image/jpeg")
            except Exception:
                return self._send(404, {"error": "no such snapshot"})
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100000:
            return self._send(413, {"error": "too big"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        except ValueError:
            body = {}
        if not isinstance(body, dict):
            body = {}
        h, g = self.home, self.guard
        try:
            if path == "/api/setup":                       # the very first visit: make the house password
                if g.has_password():
                    return self._send(400, {"error": "There's already a house password."})
                return self._send(200, {"ok": True}, cookie=g.set_password(body.get("password")))
            if path == "/api/login":
                return self._send(200, {"ok": True}, cookie=g.login(body.get("password")))
            if path == "/api/logout":
                g.logout(self._sid())
                return self._send(200, {"ok": True}, cookie="")
            if not g.ok(self._sid()):
                return self._send(401, {"login": True})
            if path == "/api/security":
                ok = h.arm("the website") if body.get("action") == "arm" else h.disarm("the website")
                return self._send(200, {"ok": ok})
            if path == "/api/door":
                h.set_door("locked" if body.get("action") == "lock" else "unlocked", "the website")
                return self._send(200, {"ok": True})
            if path == "/api/lid":
                h.set_lid(body.get("action") == "open", "the website")
                if body.get("action") == "open":
                    h.lid["close_at"] = time.time() + 5
                return self._send(200, {"ok": True})
            if path == "/api/lights":
                L = h.lights
                if "flood" in body:
                    L["manual_flood"] = bool(body["flood"])
                if "night" in body:
                    L["manual_night"] = None if body["night"] == "auto" else bool(body["night"])
                if "lamp_on" in body:
                    L["lamp_on"] = bool(body["lamp_on"])
                if "color" in body:
                    c = str(body["color"])
                    if not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
                        raise ValueError("Pick a color like #ff8800.")
                    L["color"], L["lamp_on"] = c.lower(), True
                if "brightness" in body:
                    L["brightness"] = max(0, min(100, int(body["brightness"])))
                return self._send(200, {"ok": True})
            if path == "/api/settings":
                return self._send(200, self.settings(body))
            if path == "/api/faces/enroll":
                name = " ".join(str(body.get("name", "")).split())[:30]
                if not name:
                    raise ValueError("Type the person's name first.")
                if not body.get("consent"):
                    raise ValueError("Only add someone's face if they said yes. Tick the box to confirm.")
                return self._send(200, self.background("enroll", lambda: self.faces.enroll(name), "Added %s" % name))
            if path == "/api/faces/learn_last":            # "That was me": learn the last unknown face
                self.faces.learn_last(str(body.get("name", "")))
                self.home.log("camera", "Learned the last unknown face as %s (told on the website)" % body.get("name"))
                return self._send(200, {"ok": True})
            if path == "/api/camera":                      # switch the always-on camera off or on
                self.faces.camera_on = bool(body.get("on"))
                self.cfg["camera_always_on"] = self.faces.camera_on; save_config(self.cfg)
                self.home.log("camera", "Camera switched %s on the website" % ("on" if self.faces.camera_on else "off"))
                return self._send(200, {"ok": True})
            if path == "/api/faces/remove":
                return self._send(200, {"ok": self.faces.remove(str(body.get("name", "")))})
            if path == "/api/faces/compare":
                return self._send(200, self.background("compare", self.faces.compare, "Done"))
            if path == "/api/test":                        # the test panel (test mode only)
                if not h.hw.test:
                    raise ValueError("The test panel only works in test mode.")
                what = str(body.get("what", ""))
                if what.startswith("sees:"):
                    self.faces.sees = what[5:]
                else:
                    h.hw.poke(what)
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})
        except ValueError as e:
            return self._send(400, {"error": str(e)})

    def background(self, job, fn, done):
        """Face jobs take a few seconds (the camera looks for a while), so they run in the background."""
        if self.faces.busy or any(j.get("running") for j in self.jobs.values()):
            raise ValueError("The camera is busy. Try again in a few seconds.")
        self.jobs[job] = {"running": True, "started": time.time()}

        def run():
            try:
                self.jobs[job] = {"running": False, "ok": True, "message": done, "result": fn()}
            except Exception as e:
                self.jobs[job] = {"running": False, "ok": False, "message": str(e)}
        threading.Thread(target=run, daemon=True).start()
        return {"started": True}

    def settings(self, body):
        h, cfg = self.home, self.cfg
        changes = {}
        if "code" in body:
            code = [d for d in body["code"] if d in DIRS]
            if not 4 <= len(code) <= 8 or len(code) != len(body["code"]):
                raise ValueError("The code needs 4 to 8 joystick moves.")
            changes["code"] = code
        for k, lo, hi in (("exit_delay", 5, 120), ("entry_delay", 8, 120), ("trash_open_cm", 5, 50), ("dark_below", 1, 90)):
            if k in body:
                changes[k] = max(lo, min(hi, int(body[k])))
        for k in ("voice", "auto_night_light"):
            if k in body:
                changes[k] = bool(body[k])
        if "face_engine" in body and body["face_engine"] in vision.ENGINES:
            changes["face_engine"] = body["face_engine"]
            self.faces.engine = body["face_engine"]
        if "ntfy_topic" in body:
            topic = "".join(c for c in str(body["ntfy_topic"]) if c.isalnum() or c in "-_")[:64]
            if len(topic) < 8:
                raise ValueError("Use a topic with at least 8 letters and numbers, so nobody can guess it.")
            changes["ntfy_topic"] = topic
        h.cfg.update(changes)
        cfg.update(changes)
        save_config(cfg)
        if "code" in changes:
            h.log("security", "The joystick code was changed (on the website)")
        return {"ok": True}


def main():
    ap = argparse.ArgumentParser(description="Pi Smart Home")
    ap.add_argument("--test", action="store_true", help="pretend parts (try it on any computer)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("HOME_PORT", "8200")))
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    args = ap.parse_args()
    os.makedirs(args.data, exist_ok=True)
    cfg = load_config()
    hw = hardware.make(cfg, test=args.test)
    faces = vision.make(args.data, cfg, test=args.test or hw.test)
    home = Home(hw, faces, args.data, cfg)
    cfg.setdefault("ntfy_topic", home.cfg["ntfy_topic"])   # (keep the random phone-alert topic it made)
    save_config(cfg)
    Handler.home, Handler.faces, Handler.guard, Handler.cfg = home, faces, Guard(args.data), cfg
    threading.Thread(target=home.run, daemon=True).start()

    def stop(*_):
        home.running = False
        home.save()
        hw.close()
        print("saved. bye!", flush=True)
        os._exit(0)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    for name, state in sorted(hw.parts.items()):
        print("  %-16s %s" % (name, state), flush=True)
    print("Pi Smart Home running on port %d%s" % (args.port, " (TEST MODE: pretend parts)" if hw.test else ""), flush=True)
    ThreadingHTTPServer(("0.0.0.0", args.port), Handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
