"""The brain of the smart home: it reads every sensor 20 times a second and decides what every part should do.

  Trash can:  a hand within 15 cm opens the lid (servo); it closes 3 s after the hand is gone.
  Security:   your Arduino security system, moved to the Pi, with the PIR, a camera that knows safe faces,
              a floodlight (relay + 12 V LED strip), an RGB "how close" light, a voice and phone alerts.
  Door:       a servo lock. It locks when you arm, and unlocks with your joystick code (or the website).
  Weather:    temperature and humidity (DHT22), air quality (MQ-135) and how dark it is (LDR).
  Joystick:   flick through the LCD's pages, type a secret code (like a game cheat code), or play Robo Dodge.
"""
import json
import os
import random
import secrets
import shutil
import subprocess
import threading
import time
import urllib.request
from collections import deque

SAFE = ("safe face", "safe body")                         # what the camera says when it knows the person

DEFAULTS = {
    "trash_open_cm": 15, "trash_close_after": 5,          # the trash can (open 5 s, like the original)
    "exit_delay": 15, "entry_delay": 15, "siren_minutes": 3,
    "code": ["up", "up", "down", "down", "left", "right"],  # the joystick code (change it in Settings!)
    "near_cm": [120, 50],                                  # the RGB light: yellow closer than 120 cm, red closer than 50
    "dark_below": 25, "auto_night_light": True,            # light level (%) that counts as dark
    "voice": True, "ntfy_server": "https://ntfy.sh", "ntfy_topic": "",
    "face_engine": "arcface", "camera": 0, "anti_spoofing": False,
    "night_below": 90,                                     # the camera's brightness (0-255) that counts as dark: night mode
    "camera_always_on": True, "camera_size": [1280, 720],   # the webcam stays on: checks start instantly, and the live view
    "live_view": True,                                     # the website's live view: what the camera sees, labelled
    "safe_face_greet_every": 60,                         # say "welcome" to the same safe face at most once in this many s
    "body_recognition": True, "body_days": 30, "body_outfits": 10,   # recognize safe people from behind: the last 10
                                                           # outfits it saw their face in, each for 30 days
    "joystick_swap": False, "joystick_flip_x": False, "joystick_flip_y": False,   # if the joystick's directions are wrong
    "ldr_bright_is_high": True,
}
DIRS = {"up": "^", "down": "v", "left": "<", "right": ">"}
PAGES = ["home", "weather", "air", "trash", "game"]
WRONG_LOCKOUTS = [10, 30, 60]                              # seconds, after 3, 6 and 9 wrong codes (like the Arduino)


def lamp_rgb(color, brightness):
    """"#ff8800" at 40% -> how much red, green and blue (0 to 1) to give the LED. Eyes don't see brightness in a
    straight line (half the power looks much more than half as bright), so the slider is squared to look even."""
    color = color.lstrip("#")
    level = (max(0, min(100, brightness)) / 100) ** 2
    return [round(int(color[i:i + 2], 16) / 255 * level, 4) for i in (0, 2, 4)]


class Home:
    def __init__(self, hw, faces, data_dir, cfg):
        self.hw, self.faces, self.dir = hw, faces, data_dir
        self.cfg = dict(DEFAULTS, **cfg)
        if not self.cfg["ntfy_topic"]:
            self.cfg["ntfy_topic"] = "smarthome-" + secrets.token_hex(6)   # random, so nobody can guess it
        self.lock = threading.RLock()
        self.file = os.path.join(data_dir, "state.json")
        saved = self._load()
        self.events = deque(saved.get("events", []), maxlen=300)
        self.history = deque(saved.get("history", []), maxlen=1440)   # one reading a minute, for 24 hours
        self.trash = saved.get("trash", {"today": 0, "total": 0, "day": time.strftime("%Y-%m-%d"), "last": None})
        self.best_score = saved.get("best_score", 0)
        self._looking, self._check_n = False, 0               # is the camera checking now; which check is the latest
        self.security = {"state": "disarmed", "since": time.time(), "until": None, "face": None, "wrong": 0,
                         "locked_until": 0, "why": None, "safe": None, "safe_at": 0}
        self.door = "unlocked"
        self.lid = {"open": False, "since": 0, "hand_seen": 0, "close_at": 0}
        self.lights = dict({"night": False, "flood": False, "manual_flood": False, "manual_night": None,
                            "lamp_on": False, "color": "#ffb46b", "brightness": 60}, **saved.get("lamp", {}))
        self.sensors = {"distance": None, "motion": False, "temp": None, "humidity": None, "light": None, "dark": False,
                        "air_v": None, "air": None, "air_label": "warming up", "joy": "center"}
        self.air_base, self.air_avg, self.started = None, None, time.time()
        self.page, self.mode, self.typed, self.typed_at = 0, "menu", [], 0
        self.game = None
        self.sounds = deque()                              # short sounds waiting to play: (frequency, seconds)
        self.sound_until, self.last_beep = 0, 0
        self.speaking = None
        self.last_dht, self.last_slow, self.last_minute, self.last_save = 0, 0, 0, time.time()
        self.joy_last, self.button_was = "center", False
        self.running = True
        self.hw.servo("lid", 0)
        self.hw.servo("door", 1)
        self.log("system", "Smart home started" + (" (test mode: pretend parts)" if hw.test else ""))

    # ------------------------------------------------------------ saving
    def _load(self):
        try:
            with open(self.file) as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def save(self):
        with self.lock:
            data = {"events": list(self.events), "history": list(self.history), "trash": self.trash,
                    "best_score": self.best_score,
                    "lamp": {k: self.lights[k] for k in ("lamp_on", "color", "brightness")}}
        tmp = self.file + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f)
        os.replace(tmp, self.file)

    def log(self, kind, text):
        with self.lock:
            self.events.appendleft({"t": time.time(), "kind": kind, "text": text})
        print(time.strftime("%H:%M:%S"), kind, text, flush=True)

    # ------------------------------------------------------------ sounds, voice and phone alerts
    def beep(self, *notes):
        """Queue short sounds, like beep((2000, 0.02)) for a click."""
        self.sounds.extend(notes)

    def say(self, text):
        """Speaks with espeak-ng, through whatever speaker the Pi has (the monitor's, over HDMI, or a USB or Bluetooth
        one). Skipped if voice is off, or it's still saying something."""
        if not self.cfg["voice"]:
            return
        tts = shutil.which("espeak-ng") or shutil.which("espeak")
        if not tts or (self.speaking and self.speaking.poll() is None):
            return
        try:
            self.speaking = subprocess.Popen([tts, "-s", "150", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass

    def notify(self, title, text, urgent=False):
        """A phone alert through ntfy (text only: pictures of people at home never leave the Pi)."""
        if self.hw.test:
            self.log("phone", "(test mode, not sent) %s: %s" % (title, text))
            return

        def send():
            # Sent as JSON, which is UTF-8: a title in an HTTP header can't hold emoji (that crashed with "'latin-1' codec").
            body = json.dumps({"topic": self.cfg["ntfy_topic"], "title": title, "message": text, "priority": 5 if urgent else 3,
                               "tags": ["rotating_light"] if urgent else ["house"]}).encode("utf-8")
            req = urllib.request.Request(self.cfg["ntfy_server"].rstrip("/") + "/", data=body,
                                         headers={"Content-Type": "application/json"})
            try:
                urllib.request.urlopen(req, timeout=10).read()
            except Exception as e:
                self.log("system", "Couldn't send the phone alert (%s)" % str(e)[:60])
        threading.Thread(target=send, daemon=True).start()

    # ------------------------------------------------------------ security: what you (or the website) can do
    def arm(self, by):
        with self.lock:
            if self.security["state"] != "disarmed":
                return False
            self._set_state("leaving", until=time.time() + self.cfg["exit_delay"])
            self.set_door("locked", by)
        self.log("security", "Arming in %d s (by %s)" % (self.cfg["exit_delay"], by))
        self.say("Arming. You have %d seconds to leave." % self.cfg["exit_delay"])
        return True

    def disarm(self, by, speech="Disarmed. Welcome home."):
        with self.lock:
            if self.security["state"] == "disarmed":
                return False
            was = self.security["state"]
            self._set_state("disarmed")
            self.security["wrong"] = 0
        self.hw.tone(0)
        self.beep((1400, 0.08), (1900, 0.12))
        self.log("security", "Disarmed by %s%s" % (by, " (the alarm was going off)" if was == "alarm" else ""))
        self.say(speech)
        return True

    def _set_state(self, state, until=None, why=None):
        self.security.update(state=state, since=time.time(), until=until, why=why)
        if state != "checking":
            self.security["face"] = None
        if state in ("disarmed", "leaving"):                 # a new arming starts fresh
            self.security.update(safe=None, safe_at=0)

    def safe_face_seen(self, face, now):
        """A safe face while armed: no alarm for this motion, and the house STAYS ARMED and keeps watching.
        The next motion is checked again. The greeting isn't repeated for someone just seen, so it isn't annoying."""
        name = face.get("name") or "someone"
        with self.lock:
            was = self.security["state"]
            again = self.security.get("safe") == name and now - self.security.get("safe_at", 0) < self.cfg["safe_face_greet_every"]
            self._set_state("armed")
            self.security.update(safe=name, safe_at=now)
        self.hw.tone(0)
        sure = " (%.0f%% sure)" % (100 * face["score"]) if face.get("score") is not None else ""
        self.log("security", "%s: %s%s. %s; still armed and watching" % (
            "Safe body (clothes it has seen you in)" if face.get("result") == "safe body" else "Safe face", name, sure,
            "The alarm stopped" if was == "alarm" else "No alarm"))
        if again and was != "alarm":
            return
        self.beep((1400, 0.08), (1900, 0.12))
        self.flash = ("welcome " + name, now + 4)
        self.say("Welcome home, %s. The alarm stays on." % name)
        if was == "alarm":                                 # the phone already got an intruder alert
            self.notify("✅ It was %s" % name, "A safe face stopped the alarm. The house is still armed. %s"
                        % time.strftime("%H:%M:%S"))

    def set_door(self, state, by):
        with self.lock:
            if self.door == state:
                return
            self.door = state
        self.hw.servo("door", 0 if state == "locked" else 1)
        self.log("door", "Door %s (by %s)" % (state, by))

    def set_lid(self, opened, by="hand"):
        with self.lock:
            if self.lid["open"] == opened:
                return
            self.lid.update(open=opened, since=time.time())
            if opened:
                self._count_trash()
        self.hw.servo("lid", 1 if opened else 0)
        if by != "hand":
            self.log("trash", "Lid %s (by %s)" % ("opened" if opened else "closed", by))

    def _count_trash(self):
        today = time.strftime("%Y-%m-%d")
        if self.trash["day"] != today:
            self.trash.update(day=today, today=0)
        self.trash["today"] += 1
        self.trash["total"] += 1
        self.trash["last"] = time.time()

    def code_entered(self, typed, by="joystick"):
        """Your secret joystick code. Right: arms, or disarms and unlocks the door. Wrong too often: locked out."""
        now = time.time()
        with self.lock:
            sec = self.security
            if now < sec["locked_until"]:
                self.beep((200, 0.4))
                return "locked"
            if typed == self.cfg["code"]:
                sec["wrong"] = 0
                ok = True
            else:
                sec["wrong"] += 1
                if sec["wrong"] % 3 == 0:
                    wait = WRONG_LOCKOUTS[min(sec["wrong"] // 3 - 1, len(WRONG_LOCKOUTS) - 1)]
                    sec["locked_until"] = now + wait
                    self.log("security", "%d wrong codes: the code is locked for %d s" % (sec["wrong"], wait))
                ok = False
        if not ok:
            self.beep((200, 0.4))
            self.log("security", "Wrong code (%s)" % by)
            return "wrong"
        if self.security["state"] == "disarmed":
            self.arm(by)
            return "armed"
        self.disarm(by)
        self.set_door("unlocked", by)
        return "disarmed"

    # ------------------------------------------------------------ the main loop
    def run(self):
        while self.running:
            t0 = time.time()
            try:
                self.tick()
            except Exception as e:
                self.log("system", "Error: %s" % e)
                time.sleep(1)
            time.sleep(max(0.0, 0.05 - (time.time() - t0)))   # 20 times a second

    def tick(self):
        now = time.time()
        self.read_sensors(now)
        self.joystick(now)
        self.update_security(now)
        self.update_trash(now)
        self.update_lights(now)
        self.update_sound(now)
        self.update_lcd(now)
        if now - self.last_save > 60:
            self.last_save = now
            self.save()

    # ------------------------------------------------------------ sensors
    def read_sensors(self, now):
        s, hw = self.sensors, self.hw
        s["distance"] = hw.distance_cm()
        s["motion"] = hw.motion()
        if now - self.last_dht >= 3:                         # (the DHT22 can only be read every 2 seconds or so)
            self.last_dht = now
            t, h = hw.dht()
            if t is not None:
                s["temp"], s["humidity"] = t, h
        if now - self.last_slow >= 1:
            self.last_slow = now
            pct = hw.light()
            if pct is not None:
                s["light"] = round(max(0, min(100, pct if self.cfg["ldr_bright_is_high"] else 100 - pct)))
                s["dark"] = s["light"] < self.cfg["dark_below"]
            air = hw.air_volts()
            if air is not None:
                self.update_air(air, now)
        if now - self.last_minute >= 60:
            self.last_minute = now
            self.history.append([round(now), s["temp"], s["humidity"], s["air"], s["light"]])

    def update_air(self, volts, now):
        """The MQ-135 can't give real gas amounts without careful calibration, so this compares the air to the cleanest
        air it has seen: 100 = as clean as the cleanest, bigger = dirtier. It needs a few minutes to warm up."""
        s = self.sensors
        s["air_v"] = round(volts, 2)
        self.air_avg = volts if self.air_avg is None else 0.98 * self.air_avg + 0.02 * volts   # (smoothed)
        if now - self.started < 180:
            s["air_label"] = "warming up"
            return
        if self.air_base is None or self.air_avg < self.air_base:
            self.air_base = self.air_avg
        s["air"] = round(100 * volts / max(0.05, self.air_base))
        s["air_label"] = "good" if s["air"] < 130 else "okay" if s["air"] < 180 else "poor"

    # ------------------------------------------------------------ the joystick
    def joystick(self, now):
        x, y = self.hw.joystick()                          # each 0 to 1, with 0.5 in the middle
        d = "center"
        if x is not None and y is not None:
            if self.cfg["joystick_swap"]:
                x, y = y, x
            if self.cfg["joystick_flip_x"]:
                x = 1 - x
            if self.cfg["joystick_flip_y"]:
                y = 1 - y
            if x < 0.25:
                d = "left"
            elif x > 0.75:
                d = "right"
            elif y < 0.25:
                d = "up"
            elif y > 0.75:
                d = "down"
        self.sensors["joy"] = d
        if d != "center" and self.joy_last == "center":     # one move per flick (it has to go back to the middle)
            self.on_move(d, now)
        self.joy_last = d
        pressed = self.hw.button_pressed()
        if pressed and not self.button_was:
            self.on_press(now)
        self.button_was = pressed
        if self.mode == "code" and now - self.typed_at > 12:   # gave up typing
            self.mode, self.typed = "menu", []

    def on_move(self, d, now):
        self.beep((2200, 0.015))
        if self.mode == "code":
            self.typed.append(d)
            self.typed_at = now
        elif self.mode == "game":
            self.game["row"] = 0 if d == "up" else 1 if d == "down" else self.game["row"]
        elif d in ("left", "right"):
            self.page = (self.page + (1 if d == "right" else -1)) % len(PAGES)

    def on_press(self, now):
        self.beep((1800, 0.03))
        if self.mode == "code":
            result = self.code_entered(self.typed) if self.typed else "cancelled"
            self.mode, self.typed = "menu", []
            self.flash = (result, now + 2)
        elif self.mode == "game":
            self.mode, self.game = "menu", None
        elif PAGES[self.page] == "game" and self.security["state"] == "disarmed":
            self.mode, self.game = "game", {"row": 1, "rocks": [], "step": 0, "score": 0, "over": 0}
        else:
            self.mode, self.typed, self.typed_at = "code", [], now

    # ------------------------------------------------------------ security
    def update_security(self, now):
        sec, s = self.security, self.sensors
        st = sec["state"]
        if st == "leaving" and now >= sec["until"]:
            self._set_state("armed")
            self.log("security", "Armed")
            self.say("Armed")
        elif st == "armed" and s["motion"]:                   # every motion is checked, even right after a safe face
            just_seen = now - sec.get("safe_at", 0) < self.cfg["safe_face_greet_every"]
            self._set_state("checking", until=now + self.cfg["entry_delay"])
            self.log("security", "Motion! Checking for a safe face (%d s to enter the code)" % self.cfg["entry_delay"])
            if not just_seen:                                 # don't keep announcing a safe face walking around
                self.say("Motion detected.")
            self.start_face_check()
        elif st == "checking":
            face = sec.get("face") or {}
            if face.get("result") in SAFE:
                self.safe_face_seen(face, now)
            elif now >= sec["until"]:
                self.start_alarm(now, face)
            else:
                self._look_again(sec["until"] - now)
        elif st == "alarm":
            face = sec.get("face") or {}
            if face.get("result") in SAFE:
                self.safe_face_seen(face, now)
            else:
                self._look_again(10)

    def _look_again(self, left):
        """The last look found no face to go by (maybe their back was turned, in clothes it hasn't seen): look again, so
        turning round to face the camera still works, until the countdown runs out, or while the alarm is going off.
        Not after an unknown or fake face: those stay."""
        face = self.security.get("face") or {}
        if not self._looking and face.get("result") in ("no face", "person, no face") and left >= 3:
            self.start_face_check(min(10, left - 1), again=True)

    def start_face_check(self, seconds=None, again=False):
        """The camera looks for a safe face while the countdown runs (in the background, so nothing else waits)."""
        self._looking, self._check_n = True, self._check_n + 1
        n = self._check_n

        def check():
            try:
                result = self.faces.identify(seconds or max(3, min(10, self.cfg["entry_delay"] - 2)))
            except Exception as e:
                result = {"result": "camera error", "why": str(e)[:80]}
            with self.lock:
                old = self.security.get("face") or {}
                if n == self._check_n:                       # (an older check finishing late doesn't count)
                    self._looking = False
                    if self.security["state"] in ("checking", "alarm"):
                        self.security["face"] = result
            if again and result["result"] == old.get("result"):
                return                                       # the same as last time: don't fill the log
            text = {"safe face": "Safe face: %s" % result.get("name"), "unknown face": "Unknown face",
                    "safe body": "Safe body: %s, from behind (clothes it has seen them in)" % result.get("name"),
                    "person, no face": "Someone, but no face showing, and their body doesn't match a safe person",
                    "no face": "No face seen", "fake face": "A fake face (photo or screen)"}.get(result["result"], result["result"])
            score = " (%.0f%% match)" % (100 * result["score"]) if result.get("score") is not None else ""
            self.log("camera", text + score + (", using " + result["engine"] if result.get("engine") else ""))
        threading.Thread(target=check, daemon=True).start()

    def start_alarm(self, now, face):
        self._set_state("alarm", until=now + 60 * self.cfg["siren_minutes"], why=face.get("result") or "no code entered")
        self.security["face"] = face
        seen = {"unknown face": "an unknown face", "no face": "no face", "fake face": "a FAKE face (photo or screen)",
                "camera not working": "nothing (the camera isn't working!)"}.get(face.get("result"), "nothing yet")
        self.log("security", "ALARM! No code was entered. The camera saw %s." % seen)
        self.say("Intruder detected. The police have been notified.")      # (they haven't: it's a bluff!)
        self.notify("🚨 Intruder alarm!", "Motion at home and no code entered. Camera: %s. %s" % (
            seen, time.strftime("%H:%M:%S")), urgent=True)

    # ------------------------------------------------------------ the trash can
    def update_trash(self, now):
        d, lid = self.sensors["distance"], self.lid
        if self.security["state"] not in ("disarmed", "leaving"):
            if lid["open"]:                                  # (armed: the ultrasonic watches for intruders instead)
                self.set_lid(False, "the alarm")
            return
        near = d is not None and d < self.cfg["trash_open_cm"]
        if near:
            lid["hand_seen"] += 1
            lid["close_at"] = now + self.cfg["trash_close_after"]
            if lid["hand_seen"] >= 2 and not lid["open"]:    # 2 close readings in a row, so it doesn't open by mistake
                self.set_lid(True)
        else:
            lid["hand_seen"] = 0
            if lid["open"] and now >= lid["close_at"]:
                self.set_lid(False)

    # ------------------------------------------------------------ lights
    def update_lights(self, now):
        st, s, L = self.security["state"], self.sensors, self.lights
        blink = int(now * 4) % 2 == 0
        # your Arduino's LEDs: green = armed, blinking red = countdown, solid red = alarm
        self.hw.led("green", st == "armed" or (st == "leaving" and blink))
        self.hw.led("red", st == "alarm" or (st == "checking" and blink))
        # night light: on when it's dark (or as you set it on the website)
        night = L["manual_night"] if L["manual_night"] is not None else (self.cfg["auto_night_light"] and s["dark"])
        if night != L["night"]:
            L["night"] = night
            self.hw.led("night", night)
        # floodlight (relay + 12 V LED strip): the alarm, a face check in the dark (so the camera can see), or by hand.
        # "Dark" is the LDR or the camera itself, decided when the check starts (once the light is on, the camera
        # sees a bright room, and that mustn't switch the light back off in the middle of the check).
        looking = st == "checking" or getattr(self.faces, "busy", False)
        if not looking:
            L["dark_check"] = False
        elif not L["flood"] and not L.get("dark_check"):
            L["dark_check"] = bool(s["dark"] or getattr(self.faces, "dark", False))
        flood = st == "alarm" or (looking and L.get("dark_check")) or L["manual_flood"]
        if flood != L["flood"]:
            L["flood"] = flood
            self.hw.relay(flood)
        # RGB LED: how close someone is, while it's checking or in the alarm
        if st == "alarm":
            self.hw.rgb(1 if blink else 0, 0, 0)
        elif st == "checking" and s["distance"] is not None:
            far, near = self.cfg["near_cm"]
            d = s["distance"]
            self.hw.rgb(*((0, 1, 0) if d > far else (1, 0.6, 0) if d > near else (1, 0, 0)))
        elif L["lamp_on"] and L["brightness"] > 0:          # your light, in your color and brightness
            self.hw.rgb(*lamp_rgb(L["color"], L["brightness"]))
        elif st == "armed":
            self.hw.rgb(0, 0, 0.25)
        else:
            self.hw.rgb(0, 0, 0)

    # ------------------------------------------------------------ sound
    def update_sound(self, now):
        st, sec = self.security["state"], self.security
        if now < self.sound_until:
            return
        if self.sounds:
            freq, length = self.sounds.popleft()
            self.hw.tone(freq)
            self.sound_until = now + length
            return
        if st == "alarm" and now < sec["until"]:             # the siren: sweeping 600 to 1600 Hz, like the Arduino
            phase = (now % 1.2) / 1.2
            self.hw.tone(int(600 + 1000 * (phase * 2 if phase < 0.5 else 2 - phase * 2)))
            return
        gap = None
        if st == "leaving":
            gap = 1.0 if sec["until"] - now > 5 else 0.4
        elif st == "checking":
            left = sec["until"] - now
            gap = 1.0 if left > 8 else 0.5 if left > 4 else 0.25   # speeding up, like the Arduino
        if gap and now - self.last_beep >= gap:
            self.last_beep = now
            self.hw.tone(1000)
            self.sound_until = now + 0.06
            return
        self.hw.tone(0)

    # ------------------------------------------------------------ the LCD
    flash = (None, 0)

    def update_lcd(self, now):
        st, s, sec = self.security["state"], self.sensors, self.security
        msg, until = self.flash
        if msg and now < until:
            lines = {"armed": ("Code OK", "Arming..."), "disarmed": ("Code OK", "Door unlocked"),
                     "wrong": ("Wrong code", "Try again"), "locked": ("Too many tries", "Wait a bit"),
                     "cancelled": ("Cancelled", "")}.get(msg, ("Welcome home!", msg.replace("welcome ", "")[:16]))
        elif st == "alarm":
            lines = ("!! INTRUDER !!", "Enter code" if int(now) % 2 else "Alarm on")
        elif self.mode == "code":
            wait = sec["locked_until"] - now
            lines = ("Enter code:", ("Locked %ds" % wait) if wait > 0 else "".join(DIRS[d] for d in self.typed) + "_")
        elif st == "checking":
            face = (sec.get("face") or {}).get("result", "looking...")
            face = {"unknown face": "stranger", "camera not working": "not working"}.get(face, face)   # (16 letters max)
            lines = ("Motion! Code %2ds" % max(0, sec["until"] - now), "Cam: " + face)
        elif st == "leaving":
            lines = ("Arming in %ds" % max(0, sec["until"] - now), "Door locked")
        elif self.mode == "game":
            lines = self.update_game(now)
        else:
            page = PAGES[self.page]
            if page == "home":
                lines = ("%-10s%s" % (st.capitalize(), time.strftime("%H:%M")), "Door " + self.door)
            elif page == "weather":
                t, h = s["temp"], s["humidity"]
                lines = ("Temp %s" % ("%.1fC %.0fF" % (t, t * 9 / 5 + 32) if t is not None else "--"),
                         "Humidity %s" % ("%.0f%%" % h if h is not None else "--"))
            elif page == "air":
                lines = ("Air: " + s["air_label"], "Light %s" % ("%d%% %s" % (s["light"], "dark" if s["dark"] else "day")
                                                                if s["light"] is not None else "--"))
            elif page == "trash":
                lines = ("Trash can", "Opened %d today" % self.trash["today"])
            else:
                lines = ("Robo Dodge  best", "Press! %d" % self.best_score)
        self.lcd_lines = [lines[0][:16], lines[1][:16]]
        self.hw.show(*self.lcd_lines)

    # ------------------------------------------------------------ Robo Dodge: a tiny game on the LCD
    def update_game(self, now):
        g = self.game
        if g["over"]:
            if now > g["over"]:
                self.mode, self.game = "menu", None
            return ("GAME OVER", "Score %d best %d" % (g["score"], self.best_score))
        g["step"] += 1
        speed = max(2, 6 - g["score"] // 10)                  # it gets faster as you score
        if g["step"] % speed == 0:
            g["rocks"] = [[c - 1, r] for c, r in g["rocks"] if c > 0]
            g["score"] += 1
            if random.random() < 0.45 and not any(c >= 13 for c, _ in g["rocks"]):
                g["rocks"].append([15, random.randint(0, 1)])
        if any(c == 1 and r == g["row"] for c, r in g["rocks"]):
            g["over"] = now + 3
            self.best_score = max(self.best_score, g["score"])
            self.beep((300, 0.15), (200, 0.3))
            return ("GAME OVER", "Score %d" % g["score"])
        rows = [[" "] * 16, [" "] * 16]
        for c, r in g["rocks"]:
            rows[r][c] = "#"
        rows[g["row"]][1] = "R"
        return ("".join(rows[0]), "".join(rows[1]))

    # ------------------------------------------------------------ for the website
    def status(self):
        with self.lock:
            sec = dict(self.security)
            now = time.time()
            return {
                "security": {"state": sec["state"], "left": max(0, round(sec["until"] - now)) if sec["until"] else None,
                             "face": sec.get("face"), "locked_for": max(0, round(sec["locked_until"] - now)),
                             "safe": sec.get("safe"), "safe_ago": round(now - sec["safe_at"]) if sec.get("safe_at") else None,
                             "wrong": sec["wrong"]},
                "door": self.door, "lid": self.lid["open"], "trash": self.trash, "lights": dict(self.lights),
                "sensors": dict(self.sensors), "lcd": getattr(self, "lcd_lines", ["", ""]), "page": PAGES[self.page],
                "mode": self.mode, "events": list(self.events)[:60], "best_score": self.best_score,
                "history": list(self.history)[::max(1, len(self.history) // 360)],
                "parts": self.hw.parts, "test": self.hw.test,
                "outputs": getattr(self.hw, "out", None),
                "settings": {k: self.cfg[k] for k in ("exit_delay", "entry_delay", "trash_open_cm", "voice", "ntfy_topic",
                                                      "face_engine", "dark_below", "auto_night_light")},
                "code_length": len(self.cfg["code"]),
            }
