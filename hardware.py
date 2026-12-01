"""Talks to the parts. There are two versions with exactly the same functions:

  RealHardware: the real parts on a Raspberry Pi 5 (gpiozero + lgpio for the pins, smbus2 for I2C)
  TestHardware: pretend parts, so you can try the whole smart home on any computer (python3 server.py --test)

Why not RPi.GPIO? It doesn't work on a Pi 5 (the Pi 5's pins are run by a new chip called RP1).
gpiozero with the lgpio library does, and comes with Raspberry Pi OS.

If a part isn't plugged in (or isn't found), the smart home still runs: the part is just marked as missing on the
website, so you can build it one part at a time.
"""
import glob
import math
import os
import random
import threading
import time

# The pins (BCM numbers, the ones printed on the T-board as GPIOxx). Change them in config.json if you wire differently.
PINS = {"trig": 23, "echo": 24, "pir": 17, "dht": 4, "buzzer": 26, "green": 5, "red": 6, "night": 25,
        "rgb": [16, 20, 7], "relay": 22, "joy_button": 27, "lid": 12, "door": 13}
# GPIO 18, 19 and 21 are kept free for a MAX98357A speaker amplifier (its I2S sound pins).


# ---------------------------------------------------------------- the 16x2 LCD (with a PCF8574 "I2C backpack")
class LCD:
    """The backpack turns 2 wires (I2C) into the 8 the LCD needs. Its pins: P0 = RS, P1 = RW, P2 = EN (enable),
    P3 = backlight, P4-P7 = the 4 data lines. Each character is sent as two halves of 4 bits."""
    RS, EN, LIGHT = 0x01, 0x04, 0x08

    def __init__(self, bus, address=0x27):
        self.bus, self.address = bus, address
        for cmd in (0x33, 0x32, 0x28, 0x0C, 0x06, 0x01):   # wake up, 4-bit mode, 2 lines, display on, clear
            self._send(cmd, 0)
            time.sleep(0.005)

    def _pulse(self, data):
        self.bus.write_byte(self.address, data | self.LIGHT | self.EN)
        time.sleep(0.0005)
        self.bus.write_byte(self.address, (data | self.LIGHT) & ~self.EN)
        time.sleep(0.0001)

    def _send(self, value, rs):
        self._pulse((value & 0xF0) | rs)
        self._pulse(((value << 4) & 0xF0) | rs)

    def show(self, line1, line2):
        for row, text in ((0x80, line1), (0xC0, line2)):
            self._send(row, 0)
            for ch in text.ljust(16)[:16]:
                self._send(ord(ch) if 32 <= ord(ch) < 127 else ord("?"), self.RS)


# ---------------------------------------------------------------- the ADS1115: lets the Pi read "analog" voltages
class ADS1115:
    """The Pi can only tell on (3.3 V) from off (0 V). Sensors like the LDR, the MQ-135 and the joystick give any voltage
    in between, so this chip measures it (16 bits: 0 to 32767) and sends the number over I2C."""

    def __init__(self, bus, address=0x48):
        self.bus, self.address = bus, address
        self.volts(0)                                       # (fails here if it isn't plugged in)

    def volts(self, channel):
        # start one measurement of input `channel` against GND, range +-4.096 V, 128 measurements a second
        config = 0x8000 | ((4 + channel) << 12) | (1 << 9) | (1 << 8) | (4 << 5) | 0x3
        self.bus.write_i2c_block_data(self.address, 0x01, [config >> 8, config & 0xFF])
        time.sleep(0.009)                                   # one measurement takes about 8 ms
        hi, lo = self.bus.read_i2c_block_data(self.address, 0x00, 2)
        raw = (hi << 8) | lo
        if raw > 32767:
            raw -= 65536
        return max(0.0, raw * 4.096 / 32768)


def read_dht22():
    """The DHT22 is read by Linux itself (the "dht11" overlay, which also reads DHT22s): it's a fussy sensor that needs
    exact timing, which Python can't do on a Pi 5. Returns (temperature in C, humidity in %), or (None, None)."""
    for dev in glob.glob("/sys/bus/iio/devices/iio:device*"):
        try:
            with open(os.path.join(dev, "name")) as f:
                if "dht" not in f.read():
                    continue
            with open(os.path.join(dev, "in_temp_input")) as f:
                temp = int(f.read()) / 1000
            with open(os.path.join(dev, "in_humidityrelative_input")) as f:
                hum = int(f.read()) / 1000
            return round(temp, 1), round(hum, 1)
        except (OSError, ValueError):                       # the DHT22 often misses a reading: try again next time
            return None, None
    return None, None


# ---------------------------------------------------------------- the real parts
class RealHardware:
    test = False

    def __init__(self, cfg):
        from gpiozero import (AngularServo, Button, DigitalInputDevice, DistanceSensor, LED, OutputDevice,
                              PWMOutputDevice, RGBLED)
        p = dict(PINS, **cfg.get("pins", {}))
        self.cfg, self.parts, self.lock = cfg, {}, threading.Lock()
        self.angles = cfg.get("angles", {"lid": [0, 100], "door": [0, 90]})

        def part(name, make):
            try:
                obj = make()
                self.parts[name] = "ok"
                return obj
            except Exception as e:                          # (missing or wrongly wired: keep going without it)
                self.parts[name] = "missing: %s" % str(e)[:80]
                return None
        self.sonar = part("ultrasonic", lambda: DistanceSensor(echo=p["echo"], trigger=p["trig"], max_distance=3))
        self.pir = part("pir", lambda: DigitalInputDevice(p["pir"]))
        self.leds = {k: part(k + " LED", lambda k=k: LED(p[k])) for k in ("green", "red", "night")}
        self.rgb_led = part("RGB LED", lambda: RGBLED(*p["rgb"], active_high=cfg.get("rgb_common_cathode", True)))
        self.relay_dev = part("relay", lambda: OutputDevice(p["relay"], active_high=True))   # jumper on H!
        self.buzzer = part("buzzer", lambda: PWMOutputDevice(p["buzzer"], frequency=1000, initial_value=0))
        self.button = part("joystick button", lambda: Button(p["joy_button"], pull_up=True))
        self.servos = {k: part(k + " servo", lambda k=k: AngularServo(p[k], min_angle=0, max_angle=180,
                                                                       min_pulse_width=0.0005, max_pulse_width=0.0024))
                       for k in ("lid", "door")}
        self.lcd = self.adc = None
        try:
            from smbus2 import SMBus
            self.bus = SMBus(1)
            self.lcd = part("LCD", lambda: LCD(self.bus, cfg.get("lcd_address", 0x27)))
            self.adc = part("ADS1115", lambda: ADS1115(self.bus, cfg.get("adc_address", 0x48)))
        except Exception as e:
            self.parts["I2C"] = "missing: %s (turn on I2C: sudo raspi-config)" % e
        t, h = read_dht22()
        self.parts["DHT22"] = "ok" if t is not None else "not answering yet (needs the dht11 overlay, see docs)"
        self._lcd_text = None

    # ---- sensors
    def distance_cm(self):
        if not self.sonar:
            return None
        d = self.sonar.distance * 100
        return None if d >= 299 else round(d, 1)            # (3 m means "nothing there")

    def motion(self):
        return bool(self.pir and self.pir.value)

    def dht(self):
        return read_dht22()

    def analog(self, channel):
        """Volts on an ADS1115 input (A0 = LDR, A1 = MQ-135, A2 = joystick X, A3 = joystick Y), or None."""
        if not self.adc:
            return None
        try:
            with self.lock:
                return round(self.adc.volts(channel), 3)
        except OSError:
            return None

    def button_pressed(self):
        return bool(self.button and self.button.is_pressed)

    # ---- outputs
    def servo(self, name, position):
        """position: 0 = closed / locked, 1 = open / unlocked. After moving it lets go, so it doesn't buzz and jitter."""
        s = self.servos.get(name)
        if not s:
            return
        a, b = self.angles[name]
        s.angle = a + (b - a) * position
        threading.Timer(0.8, s.detach).start()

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
        if self.lcd and (line1, line2) != self._lcd_text:   # (only when it changes: I2C is slow)
            try:
                with self.lock:
                    self.lcd.show(line1, line2)
                self._lcd_text = (line1, line2)
            except OSError:
                pass

    def close(self):
        self.tone(0)
        self.relay(False)
        self.show("Smart home", "is off")


# ---------------------------------------------------------------- pretend parts, for trying it without a Pi
class TestHardware:
    """Pretends to be every part. The website's test panel can wave a hand at the trash can, walk a person up to the
    door, make it dark, make the air smoky or move the joystick. The website also shows what every output is doing."""
    test = True

    def __init__(self, cfg):
        self.cfg = cfg
        self.parts = {k: "pretend" for k in ("ultrasonic", "pir", "green LED", "red LED", "night LED", "RGB LED", "relay",
                                             "buzzer", "joystick button", "lid servo", "door servo", "LCD", "ADS1115", "DHT22")}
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

    def analog(self, channel):
        now = time.time()
        if channel == 0:                                     # LDR: bright = high volts
            return round((0.3 if self.sim["dark"] else 2.6) + random.uniform(-0.05, 0.05), 3)
        if channel == 1:                                     # MQ-135 (after the 10k/20k divider)
            return round((1.9 if now < self.sim["smoke_until"] else 0.75) + random.uniform(-0.02, 0.02), 3)
        if channel in (2, 3):                                # joystick: 1.65 V in the middle
            d = self.sim["joy"] if now < self.sim["joy_until"] else "center"
            x = {"left": 0.1, "right": 3.2}.get(d, 1.65)
            y = {"up": 0.1, "down": 3.2}.get(d, 1.65)
            return x if channel == 2 else y
        return None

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
