"""Talks to the parts. There are two versions with exactly the same functions:

  RealHardware: the real parts on a Raspberry Pi 5 (gpiozero + lgpio for the pins), plus the Arduino helper
  TestHardware: pretend parts, so you can try the whole smart home on any computer (python3 server.py --test)

Why not RPi.GPIO? It doesn't work on a Pi 5 (the Pi 5's pins are run by a new chip called RP1).
gpiozero with the lgpio library does, and comes with Raspberry Pi OS.

The Arduino helper: the Pi can only tell on from off, so an Arduino Uno (plugged into the Pi's USB) measures the LDR,
the MQ-135 and the joystick, reads the DHT22 and runs the LCD. It sends everything here 20 times a second.
Its program is in arduino/smarthome_helper.

If a part isn't plugged in (or isn't found), the smart home still runs: the part is just marked as missing on the
website, so you can build it one part at a time.
"""
import glob
import math
import os
import random
import termios
import threading
import time

# The pins (BCM numbers, the ones printed on the T-board as GPIOxx). Change them in config.json if you wire differently.
PINS = {"trig": 23, "echo": 24, "pir": 17, "buzzer": 26, "green": 5, "red": 6, "night": 25,
        "rgb": [16, 20, 7], "relay": 22, "lid": 12, "door": 13}
# GPIO 18, 19 and 21 are kept free for a speaker amplifier (a MAX98357A), in case you get one later.


# ---------------------------------------------------------------- the Arduino helper, over USB
def open_serial(path):
    """Opens a USB serial port (like /dev/ttyACM0) at 115200 baud, with Python's own termios: no extra library."""
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        attrs = termios.tcgetattr(fd)
        attrs[0] = 0                                            # input: no changes to the bytes
        attrs[1] = 0                                            # output: no changes either
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL  # 8 bits, no parity, 1 stop bit
        attrs[3] = 0                                            # "raw": no echo, no line editing
        attrs[4] = attrs[5] = termios.B115200
        attrs[6][termios.VMIN], attrs[6][termios.VTIME] = 0, 2  # a read waits at most 0.2 s
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        os.set_blocking(fd, True)
        termios.tcflush(fd, termios.TCIFLUSH)
    except (OSError, termios.error):
        os.close(fd)
        raise
    return fd


def lcd_text(text):
    """16 letters the LCD has (it only knows normal letters, numbers and symbols)."""
    return "".join(c if 32 <= ord(c) < 127 else "?" for c in str(text).ljust(16)[:16])


class ArduinoHelper:
    """Finds the Arduino on a USB port, reads what it sends, and sends it the LCD's text. All in a background thread,
    and it reconnects by itself if the cable is unplugged and plugged back in."""

    def __init__(self, port=None):
        self.port_wanted = port                                 # (from config.json, or None to look for it)
        self.fd = self.port = self.values = None
        self.ok = False                                         # True once it has said HELLO on this connection
        self.lcd = None                                         # the LCD's address, as the Arduino found it
        self.status = "looking for it..."
        self.connected_at = self.seen = 0
        self.buf = b""
        self.text, self.sent, self.sent_at = (lcd_text(""), lcd_text("")), None, 0
        self.presses, self.last_count, self.lock = 0, None, threading.Lock()
        self.stop = False
        self.searched = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    # ---- what the rest of the program uses
    def get(self):
        """The newest readings (a dict), or None if the Arduino isn't connected or has gone quiet."""
        if self.ok and self.values and time.time() - self.seen < 1:
            return self.values
        return None

    def take_press(self):
        """True once for every press of the joystick's button."""
        with self.lock:
            if self.presses > 0:
                self.presses -= 1
                return True
            return False

    def show(self, line1, line2):
        self.text = (lcd_text(line1), lcd_text(line2))

    def close(self, line1, line2):
        self.show(line1, line2)
        self.stop = True
        self.thread.join(1)
        if self.fd is not None:
            try:
                os.write(self.fd, ("L%s\t%s\n" % self.text).encode("ascii"))
                time.sleep(0.05)
            except OSError:
                pass
            self._disconnect("closed")

    # ---- the background thread
    def _candidates(self):
        if self.port_wanted:
            return [self.port_wanted]
        found = []
        for path in sorted(glob.glob("/dev/serial/by-id/*")) + sorted(glob.glob("/dev/ttyACM*")) + sorted(glob.glob("/dev/ttyUSB*")):
            real = os.path.realpath(path)
            if real not in found:
                found.append(real)
        return found

    def _connect(self):
        ports = self._candidates()
        if not ports:
            self.status = "not found: plug the Arduino into the Pi's USB"
            return False
        why = "not answering: is the helper program on it? (bash upload-arduino.sh)"
        for port in ports:
            try:
                fd = open_serial(port)
            except OSError as e:
                if e.errno == 13:
                    why = "no permission for %s: run  sudo usermod -aG dialout $USER  and restart" % port
                elif e.errno == 2:
                    why = "not found: there's no %s" % port
                continue
            # Opening the port restarts an Uno (it takes about 2 s), then it says HELLO. If it doesn't, ask.
            self.fd, self.buf, self.values, self.lcd = fd, b"", None, None
            start, asked = time.time(), False
            while time.time() - start < 5 and self.lcd is None:
                try:
                    self._read()
                    if not asked and time.time() - start > 2.5:
                        os.write(fd, b"?\n")
                        asked = True
                except OSError:
                    break
            if self.lcd is not None:
                self.port, self.connected_at, self.seen = port, time.time(), time.time()
                self.ok, self.status = True, "ok"
                return True
            self.fd = None
            os.close(fd)
        self.status = why
        return False

    def _disconnect(self, why):
        if self.fd is not None:
            try:
                os.close(self.fd)
            except OSError:
                pass
        self.fd, self.values, self.ok = None, None, False
        self.status = why

    def _read(self):
        data = os.read(self.fd, 512)
        if data:
            self.buf += data
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                self._line(line.decode("ascii", "replace").strip())
            if len(self.buf) > 1000:                            # (rubbish with no line endings)
                self.buf = b""
        return data

    def _line(self, line):
        parts = line.split()
        if line.startswith("HELLO PISMARTHOME") and len(parts) >= 5:
            self.lcd = parts[4]                                 # "27", "3F" or "none"
            self.last_count = None                              # (it restarted: its press counter starts again at 0)
            self.seen, self.sent = time.time(), None            # (and its screen needs our text again)
        elif len(parts) == 8 and parts[0] == "S":
            try:
                light, air, jx, jy, count = (int(v) for v in parts[1:6])
                temp = int(parts[6]) / 10 if parts[6] != "-" else None
                hum = int(parts[7]) / 10 if parts[7] != "-" else None
            except ValueError:
                return                                          # (a garbled line: the next one comes in 50 ms)
            with self.lock:
                if self.last_count is not None and count > self.last_count:
                    self.presses = min(3, self.presses + count - self.last_count)
                self.last_count = count
            self.values = {"light": light, "air": air, "x": jx, "y": jy, "temp": temp, "humidity": hum}
            self.seen = time.time()

    def _run(self):
        while not self.stop:
            if self.fd is None:
                ok = self._connect()
                self.searched.set()
                if not ok:
                    time.sleep(3)
                continue
            try:
                got = self._read()
                if not got and time.time() - self.seen > 3:
                    raise OSError(0, "it stopped answering")
                if self.text != self.sent or time.time() - self.sent_at > 2:   # (again every 2 s, in case it missed one)
                    os.write(self.fd, ("L%s\t%s\n" % self.text).encode("ascii"))
                    self.sent, self.sent_at = self.text, time.time()
            except OSError as e:
                self._disconnect("lost it (%s): check the USB cable" % (e.strerror or e))


# ---------------------------------------------------------------- the real parts
class RealHardware:
    test = False

    def __init__(self, cfg):
        from gpiozero import AngularServo, DigitalInputDevice, DistanceSensor, LED, OutputDevice, PWMOutputDevice, RGBLED
        p = dict(PINS, **cfg.get("pins", {}))
        self.cfg, self.pin_parts, self.pins = cfg, {}, p
        # [closed, open] in degrees. The lid opens to 150, like the original automatic trash can (myServo.write(150)).
        self.angles = cfg.get("angles", {"lid": [0, 150], "door": [0, 90]})
        self.detach_timers = {}

        def part(name, make):
            try:
                obj = make()
                self.pin_parts[name] = "ok"
                return obj
            except Exception as e:                          # (missing or wrongly wired: keep going without it)
                self.pin_parts[name] = "missing: %s" % str(e)[:80]
                return None
        class Sonar(DistanceSensor):
            """gpiozero's DistanceSensor waits for its first 9 echoes before it gives any distance. If the sensor never
            answers (a loose wire), that wait is forever, and it froze the whole smart home: no LCD text, no readings,
            no buttons (build log #21). This one never waits (partial=True), and it notes when the last echo came."""
            heard = 0.0

            def _read(self):                                # (one ping; None means no echo came back)
                v = super()._read()
                if v is not None:
                    self.heard = time.time()
                return v
        self.sonar = part("ultrasonic", lambda: Sonar(echo=p["echo"], trigger=p["trig"], max_distance=3, partial=True))
        self.pir = part("pir", lambda: DigitalInputDevice(p["pir"]))
        self.leds = {k: part(k + " LED", lambda k=k: LED(p[k])) for k in ("green", "red", "night")}
        self.rgb_led = part("RGB LED", lambda: RGBLED(*p["rgb"], active_high=cfg.get("rgb_common_cathode", True)))
        self.relay_dev = part("relay", lambda: OutputDevice(p["relay"], active_high=True))   # jumper on H!
        self.buzzer = part("buzzer", lambda: PWMOutputDevice(p["buzzer"], frequency=1000, initial_value=0))
        self.servos = {k: part(k + " servo", lambda k=k: AngularServo(p[k], min_angle=0, max_angle=180,
                                                                       min_pulse_width=0.0005, max_pulse_width=0.0024))
                       for k in ("lid", "door")}
        self.arduino = ArduinoHelper(cfg.get("arduino_port"))
        self.arduino.searched.wait(8)                       # (give it a moment, so the first parts check is right)
        for _ in range(10):                                 # (and the ultrasonic up to 1 s for its first echo)
            if not self.sonar or self.sonar.heard:
                break
            time.sleep(0.1)

    @property
    def parts(self):
        """Every part and how it's doing (for the parts check on the website). The Arduino's parts are checked live."""
        a = self.arduino
        parts = dict(self.pin_parts)
        if self.sonar and time.time() - self.sonar.heard > 3:
            parts["ultrasonic"] = ("not answering: check its 4 wires (VCC to 5V, GND, Trig to GPIO%d, "
                                   "Echo through the divider to GPIO%d)" % (self.pins["trig"], self.pins["echo"]))
        parts["Arduino helper"] = a.status
        if not a.ok:
            parts["LCD"] = parts["DHT22"] = "waiting for the Arduino"
        else:
            parts["LCD"] = "ok" if a.lcd not in (None, "none") else "missing: the Arduino can't see it (SDA to A4, SCL to A5)"
            v = a.get() or {}
            if v.get("temp") is not None:
                parts["DHT22"] = "ok"
            elif time.time() - a.connected_at < 6:
                parts["DHT22"] = "starting up..."
            else:
                parts["DHT22"] = "not answering (its data pin goes to the Arduino's D2)"
        return parts

    # ---- sensors
    def distance_cm(self):
        if not self.sonar or time.time() - self.sonar.heard > 1:   # (no echo lately: an old reading could be wrong)
            return None
        d = self.sonar.distance * 100
        return None if d >= 299 else round(d, 1)            # (3 m means "nothing there")

    def motion(self):
        return bool(self.pir and self.pir.value)

    def dht(self):
        """(temperature in C, humidity in %) from the Arduino, or (None, None)."""
        v = self.arduino.get()
        return (v["temp"], v["humidity"]) if v else (None, None)

    def light(self):
        """How bright it is, 0-100 % (the LDR), or None."""
        v = self.arduino.get()
        return v["light"] / 1023 * 100 if v else None

    def air_volts(self):
        """The MQ-135's output in volts (the Arduino measures 0-5 V as 0-1023), or None."""
        v = self.arduino.get()
        return v["air"] * 5 / 1023 if v else None

    def joystick(self):
        """Where the joystick is: (x, y), each from 0 to 1 (0.5 = the middle), or (None, None)."""
        v = self.arduino.get()
        return (v["x"] / 1023, v["y"] / 1023) if v else (None, None)

    def button_pressed(self):
        """True once for every press of the joystick's button (the Arduino counts them, so none are missed)."""
        return self.arduino.take_press()

    # ---- outputs
    def servo(self, name, position):
        """position: 0 = closed / locked, 1 = open / unlocked. After moving, it lets go so it doesn't buzz and jitter,
        except the trash lid while it's open: a servo that has let go can't hold the lid up, and it would fall shut."""
        s = self.servos.get(name)
        if not s:
            return
        old = self.detach_timers.pop(name, None)
        if old:
            old.cancel()                                    # (a quick close-then-open mustn't let go of an open lid)
        a, b = self.angles[name]
        s.angle = a + (b - a) * position
        if name != "lid" or position == 0:
            self.detach_timers[name] = threading.Timer(0.8, s.detach)
            self.detach_timers[name].start()

    def led(self, name, on):
        if self.leds.get(name):
            self.leds[name].value = 1 if on else 0

    def rgb(self, r, g, b):
        if self.rgb_led:
            self.rgb_led.color = (r, g, b)

    def relay(self, on):
        if self.relay_dev:
            self.relay_dev.value = 1 if on else 0

    def tone(self, freq):
        """A sound from the (passive) buzzer: freq in Hz, or 0 for quiet."""
        if not self.buzzer:
            return
        if freq:
            self.buzzer.frequency = freq
            self.buzzer.value = 0.5
        else:
            self.buzzer.value = 0

    def show(self, line1, line2):
        """Text for the LCD. The Arduino only redraws the letters that changed."""
        self.arduino.show(line1, line2)

    def close(self):
        self.tone(0)
        self.relay(False)
        self.arduino.close("Smart home", "is off")


# ---------------------------------------------------------------- pretend parts, for trying it without a Pi
class TestHardware:
    """Pretends to be every part. The website's test panel can wave a hand at the trash can, walk a person up to the
    door, make it dark, make the air smoky or move the joystick. The website also shows what every output is doing."""
    test = True

    def __init__(self, cfg):
        self.cfg = cfg
        self.parts = {k: "pretend" for k in ("ultrasonic", "pir", "green LED", "red LED", "night LED", "RGB LED", "relay",
                                             "buzzer", "lid servo", "door servo", "Arduino helper", "LCD", "DHT22")}
        self.out = {"lid": 0, "door": 0, "green": False, "red": False, "night": False, "rgb": [0, 0, 0], "relay": False,
                    "tone": 0, "lcd": ["", ""]}
        self.sim = {"distance": 150.0, "motion_until": 0, "dark": False, "smoke_until": 0, "joy": "center",
                    "joy_until": 0, "press_until": 0, "walk": None}
        self.t0 = time.time()

    # the test panel's buttons
    def poke(self, what):
        now = time.time()
        if what == "hand":                                   # a hand over the trash can for 2 seconds
            self.sim["walk"] = [(now, 150), (now + 0.2, 10), (now + 2.2, 10), (now + 2.4, 150)]
        elif what == "person":                               # someone walks up to the door, then away
            self.sim["walk"] = [(now, 250), (now + 6, 30), (now + 12, 30), (now + 16, 250)]
            self.sim["motion_until"] = now + 14
        elif what == "motion":
            self.sim["motion_until"] = now + 4
        elif what == "dark":
            self.sim["dark"] = not self.sim["dark"]
        elif what == "smoke":
            self.sim["smoke_until"] = now + 90
        elif what in ("up", "down", "left", "right"):
            self.sim["joy"], self.sim["joy_until"] = what, now + 0.25
        elif what == "press":
            self.sim["press_until"] = now + 0.25

    def distance_cm(self):
        w = self.sim["walk"]
        if w:
            now = time.time()
            if now >= w[-1][0]:
                self.sim["walk"] = None
            else:
                for (t1, d1), (t2, d2) in zip(w, w[1:]):
                    if t1 <= now < t2:
                        return round(d1 + (d2 - d1) * (now - t1) / (t2 - t1) + random.uniform(-1, 1), 1)
        return round(150 + random.uniform(-1, 1), 1)

    def motion(self):
        return time.time() < self.sim["motion_until"]

    def dht(self):
        t = time.time() - self.t0
        return round(21.5 + 1.5 * math.sin(t / 300), 1), round(45 + 5 * math.sin(t / 420), 1)

    def light(self):
        return (9 if self.sim["dark"] else 79) + random.uniform(-1.5, 1.5)

    def air_volts(self):
        return (2.85 if time.time() < self.sim["smoke_until"] else 1.12) + random.uniform(-0.03, 0.03)

    def joystick(self):
        d = self.sim["joy"] if time.time() < self.sim["joy_until"] else "center"
        return {"left": 0.03, "right": 0.97}.get(d, 0.5), {"up": 0.03, "down": 0.97}.get(d, 0.5)

    def button_pressed(self):
        return time.time() < self.sim["press_until"]

    def servo(self, name, position):
        self.out[name] = position

    def led(self, name, on):
        self.out[name] = bool(on)

    def rgb(self, r, g, b):
        self.out["rgb"] = [round(r, 2), round(g, 2), round(b, 2)]

    def relay(self, on):
        self.out["relay"] = bool(on)

    def tone(self, freq):
        self.out["tone"] = freq

    def show(self, line1, line2):
        self.out["lcd"] = [line1.ljust(16)[:16], line2.ljust(16)[:16]]

    def close(self):
        pass


def make(cfg, test=False):
    """The real parts on a Raspberry Pi, or pretend ones (on any other computer, or with --test)."""
    if test:
        return TestHardware(cfg)
    try:
        return RealHardware(cfg)
    except ImportError:
        print("gpiozero isn't installed (not a Raspberry Pi?), so using pretend parts", flush=True)
        return TestHardware(cfg)
