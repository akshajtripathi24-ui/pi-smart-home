#!/usr/bin/env python3
"""Wiring check: tests the smart home's parts one at a time, and says what to fix.

    python3 wiring-check.py           check every part (it asks you what you see and hear)
    python3 wiring-check.py pi        only the parts on the Pi
    python3 wiring-check.py arduino   only the parts on the Arduino
    python3 wiring-check.py probe     a voltmeter: is a breadboard strip 5V, 3.3V or GND?
    python3 wiring-check.py camera    the webcam: takes a photo and looks for a face
    python3 wiring-check.py green     only one part (list shows them all):
    python3 wiring-check.py list        green red white rgb buzzer relay pir ultrasonic servos
                                        lcd dht ldr joystick air camera

A program can't see your wires, so it checks what it can:
  - it switches each part on and asks you if it worked;
  - it reads every Pi pin back with pinctrl, which catches a pin shorted to GND or with power on it;
  - the Arduino measures voltages, so in probe mode it works like a multimeter.

Stop the smart home program first, because it uses the same pins: Ctrl+C in its window, or
    sudo systemctl stop smarthome
"""
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import hardware  # noqa: E402  (the pin numbers and the Arduino helper, shared with the smart home)

GREEN, RED, YELLOW, BOLD, END = "\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[0m"
results = []                                         # (status, part, message)


# ---------------------------------------------------------------- talking to the person
def head(title):
    print("\n" + BOLD + "== " + title + " ==" + END, flush=True)


def say(text):
    print("  " + text, flush=True)


def ask(question):
    """y = True, n = False, s = None (skip)."""
    while True:
        try:
            a = input("  " + YELLOW + question + " [y/n, s = skip] " + END).strip().lower()
        except EOFError:
            return None
        if a in ("y", "yes"):
            return True
        if a in ("n", "no"):
            return False
        if a in ("s", "skip"):
            return None


def ok(part, msg=""):
    results.append(("ok", part, msg))
    say(GREEN + "OK" + END + (": " + msg if msg else ""))


def bad(part, msg):
    results.append(("problem", part, msg))
    say(RED + "PROBLEM: " + END + msg.replace("\n", "\n  "))


def skipped(part, msg):
    results.append(("skipped", part, msg))
    say("skipped: " + msg)


# ---------------------------------------------------------------- reading the Pi's pins (pinctrl reads the chip itself)
def pinctrl(*args):
    return subprocess.run(["pinctrl"] + [str(a) for a in args], capture_output=True, text=True, timeout=5).stdout


def level(pin):
    """'hi' or 'lo': the voltage that's really on the pin now (pinctrl says e.g. "25: op dh pd | hi // GPIO25")."""
    s = pinctrl("get", pin)
    return "hi" if "| hi" in s else "lo" if "| lo" in s else None


def drive(pin, on):
    """Switch a pin on (3.3 V) or off (0 V), then read back what's really on it."""
    pinctrl("set", pin, "op", "dh" if on else "dl")
    time.sleep(0.02)
    return level(pin)


def free_test(pin):
    """Before switching anything on: the Pi's weak pull-down, then its weak pull-up. Nothing connected follows them.
      'power'  it's high even with the pull-down: something puts 3.3 V or 5 V on it
      'low'    it's low even with the pull-up: something holds it at GND
      'free'   it follows the pulls: nothing is driving it"""
    pinctrl("set", pin, "ip", "pd")
    time.sleep(0.02)
    with_down = level(pin)
    pinctrl("set", pin, "ip", "pu")
    time.sleep(0.02)
    with_up = level(pin)
    pinctrl("set", pin, "ip", "pd")
    if with_down == "hi":
        return "power"
    return "low" if with_up == "lo" else "free"


def power_on_pin(part, pin):
    bad(part, "GPIO%d has power on it, even when it's off: something in its row goes to 3.3V or 5V.\n"
              "Fix this first: 5 V on a pin can damage the Pi. Turn the Pi off before you move wires." % pin)


# ---------------------------------------------------------------- the parts on the Pi
def check_led(part, pin, colour):
    head("%s (GPIO%d)" % (part, pin))
    if free_test(pin) == "power":
        return power_on_pin(part, pin)
    if drive(pin, True) == "lo":
        drive(pin, False)
        return bad(part, "GPIO%d can't switch on: its row is shorted to GND.\n"
                         "Look for a wire from that row to GND, or an LED there with no resistor." % pin)
    seen = ask("Is the %s LED on now?" % colour)
    drive(pin, False)
    if seen is None:
        return skipped(part, "you skipped it")
    if seen:
        return ok(part)
    bad(part, "GPIO%d switches on fine (the Pi read it back: 3.3 V), so it's the LED's own wiring:\n"
              "1. GPIO%d's row -> 220 ohm resistor -> the LED's LONG leg (the resistor's legs in those two rows)\n"
              "2. the LED may be in backwards: swap its legs\n"
              "3. the SHORT leg's row must go to a real GND. Measure it:  python3 wiring-check.py probe" % (pin, pin))


def check_rgb(pins, cathode):
    head("RGB LED (red GPIO%d, green GPIO%d, blue GPIO%d)" % tuple(pins))
    on, off = (True, False) if cathode else (False, True)
    if cathode:
        for pin in pins:
            if free_test(pin) == "power":
                return power_on_pin("RGB LED", pin)
    for pin in pins:
        drive(pin, off)
    wrong = []
    for name, pin in zip(("RED", "GREEN", "BLUE"), pins):
        if drive(pin, on) == ("lo" if cathode else "hi"):
            drive(pin, off)
            wrong.append("%s: GPIO%d can't switch on, its row is shorted to %s" % (name.lower(), pin, "GND" if cathode else "3.3V"))
            continue
        seen = ask("Is the RGB LED %s now?" % name)
        drive(pin, off)
        if seen is False:
            wrong.append("%s: check GPIO%d -> 220 ohm -> the %s leg" % (name.lower(), pin, name.lower()))
        elif seen is None:
            return skipped("RGB LED", "you skipped it")
    if not wrong:
        return ok("RGB LED")
    msg = "\n".join(wrong)
    if len(wrong) == 3 and cathode:
        msg += ("\nNo colour worked. Either its longest leg isn't reaching GND, or it's a common-anode RGB LED:\n"
                "that kind does nothing at all with its longest leg on GND. To tell which, turn the Pi off,\n"
                "move the longest leg's wire to the 3.3V rail, and move the red wire from GPIO%d's row to GND.\n"
                "Turn the Pi on: if it glows red, it's common anode. Keep the longest leg on 3.3V (not 5V),\n"
                "put the red wire back in GPIO%d's row, and add  \"rgb_common_cathode\": false  to config.json."
                % (pins[0], pins[0]))
    elif len(wrong) == 3:
        msg += ("\nNo colour worked. config.json says it's common anode, so its longest leg goes to 3.3V.\n"
                "If it does, maybe it's common cathode after all: longest leg to GND, and take\n"
                "\"rgb_common_cathode\": false out of config.json.")
    else:
        msg += "\nIf it showed a different colour, two of its wires are swapped."
    bad("RGB LED", msg)


def check_buzzer(pin):
    head("Buzzer (GPIO%d)" % pin)
    if free_test(pin) == "power":
        return power_on_pin("Buzzer", pin)
    from gpiozero import PWMOutputDevice
    bz = PWMOutputDevice(pin, frequency=1000, initial_value=0)
    try:
        for f in (1000, 1500, 2000):
            bz.frequency = f
            bz.value = 0.5
            time.sleep(0.25)
            bz.value = 0
            time.sleep(0.15)
    finally:
        bz.close()
    heard = ask("Did you hear 3 beeps?")
    if heard is None:
        return skipped("Buzzer", "you skipped it")
    if heard:
        return ok("Buzzer")
    bad("Buzzer", "Its + goes to GPIO%d's row and its - to a real GND (measure that row with the probe).\n"
                  "Some buzzers have + printed on top: that leg goes to GPIO%d." % (pin, pin))


def check_relay(pin):
    head("Relay for the floodlight (GPIO%d)" % pin)
    if free_test(pin) == "power":
        return bad("Relay", "GPIO%d has power on it. Switch the battery pack off and turn the Pi off now, then check:\n"
                            "  - the relay's jumper is on H (on L, the relay pushes its 12 V back into the Pi's pin)\n"
                            "  - the battery's red wire is in DC+, not IN (read the tiny letters by each screw)\n"
                            "  - the wire from IN is in GPIO%d's row, not one row off (the 3.3V row is right next to it)\n"
                            "Then run this test again with the battery still off. If it still says power, it's the wire\n"
                            "on the breadboard. If it doesn't, check the jumper and DC+ again before the battery goes on."
                            % (pin, pin))
    if drive(pin, True) == "lo":
        drive(pin, False)
        return bad("Relay", "GPIO%d can't switch on: its row is shorted to GND." % pin)
    say("The relay's coil runs on the 12 V battery pack, so it only clicks if the battery is in.")
    clicked = ask("Did the relay click (and its little light change)?")
    drive(pin, False)
    if clicked is None:
        return skipped("Relay", "you skipped it")
    if clicked:
        return ok("Relay")
    bad("Relay", "Check: the battery pack is in and switched on, DC+ goes to the battery's +, DC- to GND,\n"
                 "IN -> GPIO%d, and its jumper is on H. Still nothing? It may need more than 3.3 V on IN:\n"
                 "see docs/01-wiring.md, part 6." % pin)


def check_pir(pin):
    head("PIR motion sensor (GPIO%d)" % pin)
    if free_test(pin) == "free":
        return bad("PIR", "Nothing is driving GPIO%d: the PIR's OUT doesn't reach GPIO%d's row,\n"
                          "or the PIR has no power (VCC -> 5V, GND -> GND)." % (pin, pin))
    say("Now wave your hand in front of it. You have 15 seconds...")
    end = time.time() + 15
    while time.time() < end:
        if level(pin) == "hi":
            return ok("PIR", "it saw you")
        time.sleep(0.1)
    bad("PIR", "It didn't see you. Right after power-on it needs about a minute to warm up, so try again.\n"
               "Otherwise check VCC -> 5V, OUT -> GPIO%d, GND -> GND, and turn its sensitivity knob up." % pin)


def check_ultrasonic(trig, echo):
    head("Ultrasonic sensor (Trig GPIO%d, Echo GPIO%d)" % (trig, echo))
    echo_row = free_test(echo)
    if echo_row == "power":
        return bad("Ultrasonic", "GPIO%d has power on it. Echo gives 5 V, so it must go through the divider\n"
                                 "(Echo -> 10k -> GPIO%d's row -> 20k -> GND). Turn the Pi off before you fix it." % (echo, echo))
    from gpiozero import DistanceSensor

    class Sonar(DistanceSensor):                     # (like the smart home's: never waits forever for an echo)
        heard = 0.0

        def _read(self):
            v = super()._read()
            if v is not None:
                self.heard = time.time()
            return v
    s = Sonar(echo=echo, trigger=trig, max_distance=3, partial=True)
    try:
        time.sleep(2)
        if not s.heard:
            msg = ("It doesn't answer. Check its 4 wires: VCC -> 5V, GND -> GND, Trig -> GPIO%d,\n"
                   "Echo -> 10k -> GPIO%d's row -> 20k -> GND." % (trig, echo))
            if echo_row == "free":
                msg += "\nGPIO%d's row isn't held at GND by the divider's 20k resistor: is the divider in that row?" % echo
            return bad("Ultrasonic", msg)
        say("It answers. Hold your hand about 10 cm in front of it...")
        end = time.time() + 6
        while time.time() < end:
            d = s.distance * 100 if time.time() - s.heard < 1 else None
            print("\r  Distance: %s     " % ("%.0f cm" % d if d is not None and d < 299 else "nothing in front"), end="", flush=True)
            time.sleep(0.25)
        print()
        right = ask("Did it say about 10 cm while your hand was there?")
        if right is None:
            return skipped("Ultrasonic", "you skipped it")
        if right:
            return ok("Ultrasonic")
        bad("Ultrasonic", "It answers, but the distance looked wrong. Point it straight at your hand, with nothing\n"
                          "closer in front of it (a wire in front of it can echo).")
    finally:
        s.close()


def check_servos(pins, angles):
    head("Servos (lid GPIO%d, door GPIO%d)" % (pins["lid"], pins["door"]))
    say("The servos get their power from the HW-131, not the Pi.")
    powered = ask("Is the HW-131 plugged into its own wall charger, with its green light on?")
    if not powered:
        for name in ("lid", "door"):
            skipped(name.capitalize() + " servo", "they need the HW-131 powered by its wall charger")
        return
    from gpiozero import AngularServo
    for name in ("lid", "door"):
        pin = pins[name]
        closed, opened = angles[name]
        s = AngularServo(pin, min_angle=0, max_angle=180, min_pulse_width=0.0005, max_pulse_width=0.0024)
        try:
            for a in (closed, (closed + opened) / 2, closed):
                s.angle = a
                time.sleep(0.7)
            s.detach()
        finally:
            s.close()
        moved = ask("Did the %s servo move a little and come back?" % name)
        part = name.capitalize() + " servo"
        if moved is None:
            skipped(part, "you skipped it")
        elif moved:
            ok(part)
        else:
            bad(part, "Its orange (signal) wire -> GPIO%d, red -> the HW-131's 5V strip, brown -> GND.\n"
                      "The HW-131's GND must also join the Pi's GND, or the signal has nothing to compare to." % pin)


# ---------------------------------------------------------------- the parts on the Arduino
def connect_arduino(cfg):
    head("Arduino helper (on the Pi's USB)")
    say("Looking for it (it restarts when the Pi opens its port, so this takes a few seconds)...")
    a = hardware.ArduinoHelper(cfg.get("arduino_port"))
    a.searched.wait(9)
    if not a.ok:
        bad("Arduino helper", a.status)
        a.stop = True
        return None
    ok("Arduino helper", "found on " + a.port)
    return a


def readings(a, seconds):
    """The Arduino's readings for a while: a list of dicts."""
    got, end = [], time.time() + seconds
    while time.time() < end:
        v = a.get()
        if v:
            got.append(dict(v))
        time.sleep(0.05)
    return got


def check_arduino_parts(a, only=None):
    fails = 0

    def want(part):
        return only is None or only == part

    if want("lcd"):
        check_lcd(a)
    if want("dht"):
        fails += check_dht(a)
    if want("ldr"):
        fails += check_ldr(a)
    if want("joystick"):
        fails += check_joystick(a)
    if want("air"):
        fails += check_air(a)
    if fails >= 3:
        results.append(("problem", "Arduino parts' power",
                        "Several Arduino parts failed together. They share the same 5V and GND strips, so check those\n"
                        "first: is the HW-131 plugged in with both jumpers on 5V, and is the Uno's GND wire in a hole by\n"
                        "the blue line? Measure the strips with the probe."))


def check_lcd(a):
    head("LCD (on the Arduino: SDA -> A4, SCL -> A5)")
    if a.lcd in (None, "none"):
        bad("LCD", "The Arduino can't see it. Check SDA -> A4, SCL -> A5, VCC -> 5V and GND -> GND, all on the Arduino.")
    else:
        a.show("Wiring check", "Can you read me?")
        time.sleep(1)
        seen = ask("Can you read 'Wiring check' on the LCD?")
        if seen is None:
            skipped("LCD", "you skipped it")
        elif seen:
            ok("LCD")
        else:
            bad("LCD", "The Arduino talks to it fine, so its wires are right. Turn the little contrast knob on its\n"
                       "back slowly until letters appear. Not lit at all? Check the jumper on its back.")


def check_dht(a):
    """These return 1 when the part shows no sign of life (to spot a dead 5V or GND strip), else 0."""
    head("DHT22 temperature and humidity (data -> D2)")
    say("Waiting for a reading (it's read every 2.5 seconds)...")
    vals = [v for v in readings(a, 7) if v["temp"] is not None]
    if vals:
        ok("DHT22", "%.1f C, %.0f %% humidity" % (vals[-1]["temp"], vals[-1]["humidity"]))
        return 0
    bad("DHT22", "It doesn't answer. Check data -> D2, + -> 5V, - -> GND. A bare DHT22 with 4 legs (not on\n"
                 "a little board) also needs a 10k resistor from data to 5V.")
    return 1


def check_ldr(a):
    head("LDR light sensor (A0)")
    start = readings(a, 1)
    if not start:
        bad("LDR", "the Arduino stopped sending readings")
        return 0
    v0 = sum(v["light"] for v in start) / len(start)
    if v0 < 5:
        bad("LDR", "A0 reads 0: nothing reaches it. 5V -> LDR -> A0's row, and A0's row -> 10k -> GND.")
        return 1
    if v0 > 1018:
        bad("LDR", "A0 reads full all the time: A0's row goes straight to 5V, or the 10k resistor to GND is missing.")
    else:
        # In a dim room the LDR may start low, so covering it can't lower it much: a flashlight works either way.
        say("Light now: %.0f %%. Cover the LDR with your hand, then shine your phone's flashlight on it (10 s)..."
            % (v0 / 1023 * 100))
        seen = [v["light"] for v in readings(a, 10)] + [v0]
        low, high = min(seen), max(seen)
        span = "it changed between %.0f %% and %.0f %%" % (low / 1023 * 100, high / 1023 * 100)
        if high - low >= 40:
            ok("LDR", span)
        elif high < 103:
            bad("LDR", span + ", even with the flashlight. That's far too dark for a working LDR.\n"
                       "Check that the LDR's other leg really gets 5V, and that the resistor from A0's row to GND\n"
                       "is 10k (brown, black, orange, or on a blue resistor brown, black, black, red). A smaller one,\n"
                       "like 1k or 220, pulls A0 down too hard.")
        else:
            bad("LDR", span + ": it hardly changed. Check the LDR's legs: one in a 5V row, one in A0's row,\n"
                       "and the 10k resistor from A0's row to GND.")
    return 0


def check_joystick(a):
    fails = 0
    head("Joystick (VRx -> A2, VRy -> A3, SW -> D3)")
    start = readings(a, 0.5)
    x0 = sum(v["x"] for v in start) / max(1, len(start))
    y0 = sum(v["y"] for v in start) / max(1, len(start))
    say("Push it all the way left and right, then up and down. You have 8 seconds...")
    got = readings(a, 8)
    dx = max([abs(v["x"] - x0) for v in got] or [0])
    dy = max([abs(v["y"] - y0) for v in got] or [0])
    if dx > 250 and dy > 250:
        ok("Joystick", "both directions work")
    elif dx > 250 or dy > 250:
        bad("Joystick", "Only %s works. Check %s." % (("left-right", "VRy -> A3") if dx > 250 else ("up-down", "VRx -> A2")))
    else:
        fails += 1
        bad("Joystick", "It didn't move at all. Check its +5V -> 5V and GND -> GND first, then VRx -> A2 and VRy -> A3.")
    while a.take_press():
        pass
    say("Now press it straight down, like a button. You have 5 seconds...")
    end, pressed = time.time() + 5, False
    while time.time() < end and not pressed:
        pressed = a.take_press()
        time.sleep(0.05)
    if pressed:
        ok("Joystick button")
    else:
        bad("Joystick button", "The press didn't arrive. Check SW -> D3 (and the joystick's GND).")
    return fails


def check_air(a):
    head("Air sensor MQ-135 (AO -> A1)")
    got = readings(a, 1)
    volts = sum(v["air"] for v in got) / max(1, len(got)) * 5 / 1023
    if volts < 0.05:
        bad("MQ-135", "A1 reads 0 V. Check AO -> A1, VCC -> 5V and GND -> GND. (It gets warm: that's normal.)")
        return 1
    if volts > 4.95:
        bad("MQ-135", "A1 reads 5 V all the time: is AO's wire in a 5V row?")
    else:
        ok("MQ-135", "%.2f V (the number only means something after about 3 minutes of warming up)" % volts)
    return 0


# ---------------------------------------------------------------- the webcam
def check_camera(cfg):
    head("Webcam (USB)")
    os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")     # (no WARN lines for each video device that isn't a camera)
    try:
        import cv2
    except ImportError:
        venv = os.path.join(HERE, "venv", "bin", "python")
        # (venv/bin/python is a link to the same python3, so compare sys.prefix, the venv's own folder)
        in_venv = os.path.realpath(sys.prefix) == os.path.realpath(os.path.join(HERE, "venv"))
        if os.path.exists(venv) and not in_venv and not os.environ.get("WIRING_CHECK_IN_VENV"):
            say("(OpenCV is in the smart home's venv: running this part there.)")
            sys.stdout.flush()
            os.environ["WIRING_CHECK_IN_VENV"] = "1"
            os.execv(venv, [venv, os.path.abspath(__file__), "camera"])
        if in_venv or os.environ.get("WIRING_CHECK_IN_VENV"):
            return bad("Webcam", "OpenCV isn't in the smart home's venv. Install it:\n    venv/bin/pip install opencv-python")
        return bad("Webcam", "OpenCV isn't installed. Run  bash setup.sh  first: it installs it.")
    try:
        usb = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=5).stdout
        cams = [l.split(" ", 6)[-1] for l in usb.splitlines() if "046d:" in l or "camera" in l.lower() or "webcam" in l.lower()]
        for c in cams:
            say("USB: " + c)
        if not cams:
            say("(lsusb doesn't show a Logitech camera. Carrying on anyway.)")
    except (OSError, subprocess.SubprocessError):
        pass
    # The Pi 5 has many /dev/video devices of its own (for its video chips), so find the one that gives photos.
    wanted = int(cfg.get("camera", 0))
    found = None
    for index in [wanted] + [i for i in range(0, 40) if i != wanted and os.path.exists("/dev/video%d" % i)]:
        cam = cv2.VideoCapture(index, cv2.CAP_V4L2)
        if cam.isOpened():
            cam.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cam.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            got, frame = cam.read()
            if got and frame is not None:
                found = (index, cam)
                break
        cam.release()
    if not found:
        return bad("Webcam", "No camera gives a picture. Check:\n"
                             "- it's plugged into the Pi (try a different USB port);\n"
                             "- nothing else is using it: stop the smart home first (sudo systemctl stop smarthome);\n"
                             "- the Pi's USB has enough power: unplug USB parts you don't need right now.")
    index, cam = found
    if index != wanted:
        say(YELLOW + "The webcam is camera %d, not %d. Add  \"camera\": %d  to config.json, so the smart home finds it."
            % (index, wanted, index) + END)
        results.append(("problem", "Webcam number", 'add  "camera": %d  to config.json' % index))
    try:
        for _ in range(8):                                  # (the first photos are dark while it adjusts its light)
            cam.read()
        got, frame = cam.read()
        if not got:
            return bad("Webcam", "It opened, then stopped giving pictures. Try another USB port or cable.")
        h, w = frame.shape[:2]
        light = float(frame.mean())
        say("It gives pictures: %d x %d, brightness %.0f out of 255" % (w, h, light))
        detector, models = None, os.path.join(HERE, "data", "models", "face_detection_yunet_2023mar.onnx")
        if os.path.exists(models):
            detector = cv2.FaceDetectorYN.create(models, "", (w, h), 0.8, 0.3, 50)
        best = 0
        if detector and light >= 20:                         # (a black picture can't show a face)
            say("Now look straight at the camera for 5 seconds...")
            end = time.time() + 5
            while time.time() < end:
                got, f = cam.read()
                if not got:
                    continue
                _, faces = detector.detect(f)
                n = 0 if faces is None else len(faces)
                if n >= best:
                    best, frame = n, f
                    for x, y, fw, fh in ([] if faces is None else faces[:, :4].astype(int)):
                        cv2.rectangle(frame, (x, y), (x + fw, y + fh), (0, 255, 0), 2)
        photo = os.path.join(HERE, "camera-test.jpg")
        cv2.imwrite(photo, frame)
    finally:
        cam.release()
    say("Saved its photo in camera-test.jpg (it stays on the Pi: open it to see what the camera sees).")
    if light < 20:
        return bad("Webcam", "The picture is almost black. Is something covering the lens, or is the room dark?")
    if not detector:
        return ok("Webcam", "it works (no face test: run  bash setup.sh  to download the face finder)")
    if best:
        return ok("Webcam", "it works, and it found your face (a green box in camera-test.jpg)")
    bad("Webcam", "It gives pictures, but found no face. Face it from about 50 cm away, in good light, and try again.\n"
                  "Open camera-test.jpg to see what it sees.")


# ---------------------------------------------------------------- probe mode: the Arduino as a voltmeter
def probe(cfg):
    head("Probe: the Arduino measures a strip's voltage")
    print("""  It uses the Arduino's A3 pin (normally the joystick's VRy) as the probe:
  1. Take a battery out of the 12 V pack: the probe is only for the 5 V parts.
  2. Unplug the joystick's VRy wire from the Arduino's A3.
  3. Plug a new wire into A3, and its other end into an empty breadboard row.
  4. Put a resistor (10k is best, anything from 1k to 10k is fine) from that row to another empty row,
     and plug one more wire into that second row. Its free end is your probe.
     (The resistor protects the Arduino if the probe touches something wrong.)
  5. First touch the probe to the T-cobbler's GND row: it must say GND.
     Then its 5V row: it must say 5 V. Then test any strip or row you like.
  The USB cable joins the Arduino's GND to the Pi's, so "GND" here means the same as the Pi's GND.""")
    try:
        input("  " + YELLOW + "Press Enter when the probe is ready (Ctrl+C stops it)." + END)
    except EOFError:
        pass
    a = hardware.ArduinoHelper(cfg.get("arduino_port"))
    a.searched.wait(9)
    if not a.ok:
        say(RED + "The Arduino helper: " + a.status + END)
        a.stop = True
        return
    a.show("Probe mode", "A3 = voltmeter")
    last, heard = [], time.time()
    try:
        while True:
            v = a.get()
            if not v and time.time() - heard > 2:
                print("\r  The Arduino stopped answering: %s          " % a.status, end="", flush=True)
            if v:
                heard = time.time()
                last = (last + [v["y"]])[-5:]                # (the last second)
                volts = sum(last[-3:]) / len(last[-3:]) * 5 / 1023
                if max(last) - min(last) > 40:
                    what = "jumping around: not touching anything?"
                elif volts < 0.3:
                    what = GREEN + "GND (0 V)" + END
                elif 2.9 <= volts <= 3.7:
                    what = YELLOW + "3.3 V" + END
                elif volts >= 4.5:
                    what = RED + "5 V" + END
                else:
                    what = "in between: not connected to anything?"
                print("\r  Probe: %.2f V  = %s          " % (volts, what), end="", flush=True)
            time.sleep(0.2)
    except KeyboardInterrupt:
        print("\n  Stopped. Put the joystick's VRy wire back into A3.")
    finally:
        a.close("Pi Smart Home", "Waiting for Pi")


# ---------------------------------------------------------------- the start
def smarthome_running():
    """Is THIS project's server.py running? (Other projects on the Pi have a server.py too, like the Self-Learning AI,
    so it checks which folder the server.py is in, and whether the smart home's website port answers.)"""
    import socket
    try:
        socket.create_connection(("127.0.0.1", int(os.environ.get("HOME_PORT", "8200"))), timeout=0.5).close()
        return True
    except OSError:
        pass
    mine = os.path.realpath(os.path.join(HERE, "server.py"))
    for d in os.listdir("/proc"):
        if d.isdigit() and int(d) != os.getpid():
            try:
                args = open("/proc/%s/cmdline" % d, "rb").read().decode("utf-8", "replace").split("\0")
                cwd = os.readlink("/proc/%s/cwd" % d)
            except OSError:
                continue
            if "python" in os.path.basename(args[0]):
                if any(a.endswith("server.py") and os.path.realpath(os.path.join(cwd, a)) == mine for a in args[1:]):
                    return True
    return False


def summary():
    head("What to fix")
    problems = [r for r in results if r[0] == "problem"]
    for _, part, msg in problems:
        print("  " + RED + BOLD + part + END + "\n    " + msg.replace("\n", "\n    "))
    if not problems:
        say(GREEN + "Nothing! Every part that was checked works." + END)
    skips = [r[1] for r in results if r[0] == "skipped"]
    if skips:
        say("Skipped: " + ", ".join(skips))
    say("Working: " + (", ".join(r[1] for r in results if r[0] == "ok") or "none yet"))
    with open(os.path.join(HERE, "wiring-report.txt"), "w") as f:
        f.write(time.strftime("Wiring check, %Y-%m-%d %H:%M\n\n"))
        for status, part, msg in results:
            f.write("%-8s %s: %s\n" % (status.upper(), part, msg.replace("\n", "\n" + " " * 9)))
    say("(Also saved in wiring-report.txt.)")


PI_PARTS = ("green", "red", "white", "rgb", "buzzer", "relay", "pir", "ultrasonic", "servos")
ARDUINO_PARTS = ("lcd", "dht", "ldr", "joystick", "air")


def check_pi_part(part, pins, cfg):
    if part == "green":
        check_led("Green LED", pins["green"], "green")
    elif part == "red":
        check_led("Red LED", pins["red"], "red")
    elif part == "white":
        check_led("White night light", pins["night"], "white")
    elif part == "rgb":
        check_rgb(pins["rgb"], cfg.get("rgb_common_cathode", True))
    elif part == "buzzer":
        check_buzzer(pins["buzzer"])
    elif part == "relay":
        check_relay(pins["relay"])
    elif part == "pir":
        check_pir(pins["pir"])
    elif part == "ultrasonic":
        check_ultrasonic(pins["trig"], pins["echo"])
    elif part == "servos":
        check_servos(pins, cfg.get("angles", {"lid": [0, 150], "door": [0, 90]}))


def main():
    what = sys.argv[1].lower() if len(sys.argv) > 1 else "all"
    what = {"night": "white", "dht22": "dht", "mq135": "air", "mq-135": "air", "webcam": "camera",
            "servo": "servos", "led": "green", "sonar": "ultrasonic"}.get(what, what)
    if what == "list":
        print("Parts on the Pi:      " + " ".join(PI_PARTS))
        print("Parts on the Arduino: " + " ".join(ARDUINO_PARTS))
        print("USB:                  camera")
        print("Test one with, for example:  python3 wiring-check.py green")
        return 0
    if what not in ("all", "pi", "arduino", "probe", "camera") + PI_PARTS + ARDUINO_PARTS:
        print(__doc__)
        return 2
    try:
        cfg = json.load(open(os.path.join(HERE, "config.json")))
    except (OSError, ValueError):
        cfg = {}
    if smarthome_running():
        print("The smart home program is running, and it uses the same pins. Stop it first: Ctrl+C in its window,\n"
              "or  sudo systemctl stop smarthome")
        return 1
    if what == "probe":
        probe(cfg)
        return 0
    if what == "camera":
        try:
            check_camera(cfg)
        except KeyboardInterrupt:
            print("\n  Stopped.")
        summary()
        return 0
    pi_side = what in ("all", "pi") + PI_PARTS
    if pi_side and not shutil.which("pinctrl"):
        print("This needs pinctrl, which comes with Raspberry Pi OS (Bookworm or newer).")
        return 1
    pins = dict(hardware.PINS, **cfg.get("pins", {}))
    print(BOLD + "Wiring check" + END + ": one part at a time. Answer y (yes), n (no) or s (skip). Ctrl+C stops it.")
    arduino = None
    try:
        if what in ("all", "pi"):
            for part in PI_PARTS:
                check_pi_part(part, pins, cfg)
        elif what in PI_PARTS:
            check_pi_part(what, pins, cfg)
        if what in ("all", "arduino") + ARDUINO_PARTS:
            arduino = connect_arduino(cfg)
            if arduino:
                check_arduino_parts(arduino, what if what in ARDUINO_PARTS else None)
    except KeyboardInterrupt:
        print("\n  Stopped.")
    finally:
        if pi_side:                                  # leave every output off
            cathode = cfg.get("rgb_common_cathode", True)
            for pin in (pins["green"], pins["red"], pins["night"], pins["relay"]):
                pinctrl("set", pin, "op", "dl")
            for pin in pins["rgb"]:
                pinctrl("set", pin, "op", "dl" if cathode else "dh")
        if arduino:
            arduino.close("Pi Smart Home", "Waiting for Pi")
    summary()
    return 0


if __name__ == "__main__":
    sys.exit(main())
