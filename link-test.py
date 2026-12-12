#!/usr/bin/env python3
"""Link test: checks that the Pi and the Arduino can talk to each other over the USB cable.

    python3 link-test.py                  the full test, about 30 seconds
    python3 link-test.py --minutes 5      then keeps listening for 5 minutes, to catch a link that drops now and then
    python3 link-test.py --port /dev/ttyACM0    use this port instead of looking for the Arduino

It goes one step at a time, and stops at the first step that fails, with what to fix:
  1. Is the Arduino plugged in?          (does the Pi see it on USB?)
  2. May this program use the port?      (the dialout group)
  3. Is the helper program on it?        (after a restart, the Arduino says HELLO)
  4. Pi -> Arduino -> Pi                 (the Pi asks "?", the Arduino answers HELLO: how fast, and every time?)
  5. Arduino -> Pi                       (20 readings a second: do they all arrive, and are they whole?)
  6. Pi -> Arduino                       (the Pi writes on the LCD, and the Uno's L light blinks)
  7. Both ways, live                     (press the joystick button: does the Pi see each press?)

It needs no extra libraries, and it doesn't use any wiring: only the USB cable.
Stop the smart home program first, because it uses the same port: Ctrl+C in its window, or
    sudo systemctl stop smarthome
"""
import glob
import os
import socket
import subprocess
import sys
import termios
import time

HERE = os.path.dirname(os.path.abspath(__file__))
GREEN, RED, YELLOW, BOLD, END = "\033[32m", "\033[31m", "\033[33m", "\033[1m", "\033[0m"
results = []                                         # (status, step, message)


# ---------------------------------------------------------------- talking to the person
def head(title):
    print("\n" + BOLD + "== " + title + " ==" + END, flush=True)


def say(text):
    print("  " + text.replace("\n", "\n  "), flush=True)


def ok(step, msg):
    results.append(("ok", step, msg))
    say(GREEN + "OK" + END + ": " + msg)


def bad(step, msg):
    results.append(("problem", step, msg))
    say(RED + "PROBLEM" + END + ": " + msg)


def warn(step, msg):
    results.append(("warning", step, msg))
    say(YELLOW + "WARNING" + END + ": " + msg)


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


# ---------------------------------------------------------------- the USB serial port
def open_serial(path):
    """Opens the port at 115200 baud, raw (the same settings as hardware.py)."""
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        attrs = termios.tcgetattr(fd)
        attrs[0] = attrs[1] = attrs[3] = 0
        attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        attrs[4] = attrs[5] = termios.B115200
        attrs[6][termios.VMIN], attrs[6][termios.VTIME] = 0, 1  # a read waits at most 0.1 s
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
        os.set_blocking(fd, True)
        termios.tcflush(fd, termios.TCIFLUSH)
    except (OSError, termios.error):
        os.close(fd)
        raise
    return fd


class Link:
    """Reads whole lines from the Arduino, and remembers how many bytes and lines came in."""

    def __init__(self, fd):
        self.fd, self.buf = fd, b""
        self.bytes = 0

    def send(self, text):
        os.write(self.fd, text.encode("ascii"))

    def lines(self, seconds):
        """Every line that arrives in the next few seconds, as (time, text)."""
        out, end = [], time.time() + seconds
        while time.time() < end:
            data = os.read(self.fd, 512)
            if not data:
                continue
            self.bytes += len(data)
            self.buf += data
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                out.append((time.time(), line.decode("ascii", "replace").strip()))
            if len(self.buf) > 1000:                    # rubbish with no line endings
                out.append((time.time(), self.buf[:60].decode("ascii", "replace")))
                self.buf = b""
        return out

    def wait_for(self, test, seconds):
        """The first line that passes the test, or None. Lines that don't pass are kept in self.skipped."""
        end, self.skipped = time.time() + seconds, []
        while time.time() < end:
            for t, line in self.lines(0.05):
                if test(line):
                    return t, line
                self.skipped.append(line)
        return None


def parse_s(line):
    """An 'S' line: S light air x y presses temp humidity. Returns a dict, or None if it's garbled."""
    parts = line.split()
    if len(parts) != 8 or parts[0] != "S":
        return None
    try:
        light, air, x, y, presses = (int(v) for v in parts[1:6])
        temp = None if parts[6] == "-" else int(parts[6]) / 10
        hum = None if parts[7] == "-" else int(parts[7]) / 10
    except ValueError:
        return None
    if not all(0 <= v <= 1023 for v in (light, air, x, y)):
        return None
    return {"light": light, "air": air, "x": x, "y": y, "presses": presses, "temp": temp, "humidity": hum}


def is_hello(line):
    return line.startswith("HELLO PISMARTHOME")


# ---------------------------------------------------------------- the steps
def find_port(wanted):
    head("1. Is the Arduino plugged in?")
    if wanted:
        if os.path.exists(wanted):
            ok("USB", "using " + wanted)
            return wanted
        bad("USB", "there's no " + wanted + ". Leave --port out and the test looks for the Arduino by itself.")
        return None
    found = []
    for path in sorted(glob.glob("/dev/serial/by-id/*")) + sorted(glob.glob("/dev/ttyACM*")) + sorted(glob.glob("/dev/ttyUSB*")):
        real = os.path.realpath(path)
        if real not in found:
            found.append(real)
            say("found " + real + ("  (" + os.path.basename(path) + ")" if path != real else ""))
    try:
        usb = subprocess.run(["lsusb"], capture_output=True, text=True, timeout=5).stdout
        for line in usb.splitlines():
            if any(k in line.lower() for k in ("arduino", "2341:", "2a03:", "1a86:", "ch340", "0403:", "ftdi")):
                say("lsusb: " + line.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    if not found:
        bad("USB", "The Pi doesn't see the Arduino at all. Check:\n"
            "- the Uno's USB cable is pushed all the way in at both ends;\n"
            "- the cable carries data: some cables only charge. Try the cable that worked with the Arduino IDE;\n"
            "- try another USB port on the Pi;\n"
            "- the Uno's green ON light is on. If it's off, it has no power: unplug its 5V and GND wires from\n"
            "  its breadboard and try again (a short there switches its USB off).")
        return None
    if len(found) > 1:
        say("more than one: trying " + found[0] + " first (use --port to pick another)")
    ok("USB", "the Pi sees it as " + found[0])
    return found[0]


def check_permission(port):
    head("2. May this program use the port?")
    if os.access(port, os.R_OK | os.W_OK):
        ok("Permission", "yes")
        return True
    bad("Permission", "No. Run this once, then restart the Pi:\n    sudo usermod -aG dialout $USER")
    return False


def connect(port):
    head("3. Is the helper program on the Arduino?")
    try:
        fd = open_serial(port)
    except OSError as e:
        bad("Helper program", "can't open %s: %s" % (port, e.strerror or e))
        return None
    link = Link(fd)
    say("Opening the port restarts the Uno. It takes about 2 seconds, then it should say HELLO...")
    got = link.wait_for(is_hello, 3)
    if not got:
        link.send("?\n")                                 # (maybe it didn't restart: ask)
        got = link.wait_for(is_hello, 2)
    if got:
        parts = got[1].split()
        lcd = parts[4] if len(parts) >= 5 else "?"
        ok("Helper program", "it said: " + got[1] + ("  (LCD found at 0x%s)" % lcd if lcd not in ("none", "?") else
                                                    "  (it didn't find an LCD)"))
        return link, lcd
    other = list(dict.fromkeys(l for l in link.skipped if l))   # (each different line once)
    text = "".join(other)
    if link.bytes == 0:
        bad("Helper program", "The Arduino sent nothing at all. Either the helper program isn't on it, or the\n"
            "port belongs to something else. Put the program on it:\n    bash upload-arduino.sh")
    elif not other or sum(c.isascii() and c.isprintable() for c in text) < 0.8 * len(text):
        bad("Helper program", "It sends, but only scrambled letters. That's a different speed (baud rate): another\n"
            "program is on it. Put the smart home's helper program on it:\n    bash upload-arduino.sh")
    else:
        bad("Helper program", "It's running a different program. It said:\n    " + "\n    ".join(other[:3]) +
            "\nPut the smart home's helper program on it:\n    bash upload-arduino.sh")
    os.close(fd)
    return None


def ping(link, n=10):
    head("4. Pi -> Arduino -> Pi: the Pi asks, the Arduino answers")
    times = []
    for _ in range(n):
        start = time.time()
        link.send("?\n")
        got = link.wait_for(is_hello, 1)
        if got:
            times.append((got[0] - start) * 1000)
        time.sleep(0.1)
    if not times:
        bad("Ping", "The Arduino talks, but never answered the Pi. So messages from the Pi don't reach it.\n"
            "Unplug its USB cable, plug it back in, and run this again. If it still fails, put the program on\n"
            "again (bash upload-arduino.sh).")
        return False
    msg = "%d of %d answered, in %.0f ms on average (slowest %.0f ms)" % (len(times), n, sum(times) / len(times), max(times))
    if len(times) == n:
        ok("Ping", msg)
    else:
        warn("Ping", msg + ". Some questions got lost: try another USB cable or port.")
    return True


def stream(link, seconds=5):
    head("5. Arduino -> Pi: readings, 20 a second")
    lines = [(t, l) for t, l in link.lines(seconds) if not is_hello(l)]
    good = [(t, parse_s(l)) for t, l in lines if parse_s(l)]
    broken = [l for t, l in lines if not parse_s(l)]
    expected = seconds * 20
    gaps = [b[0] - a[0] for a, b in zip(good, good[1:])]
    long_gaps = [g for g in gaps if g > 0.25]
    say("%d whole readings in %d seconds (expected about %d), %d broken" % (len(good), seconds, expected, len(broken)))
    if good:
        v = good[-1][1]
        say("newest: light %d, air %d, joystick x %d y %d, button presses %d, temperature %s, humidity %s" % (
            v["light"], v["air"], v["x"], v["y"], v["presses"],
            "-" if v["temp"] is None else "%.1f C" % v["temp"], "-" if v["humidity"] is None else "%.1f %%" % v["humidity"]))
    if not good:
        bad("Readings", "No readings came. The Arduino answers HELLO but doesn't send readings: put the program on\n"
            "again (bash upload-arduino.sh).")
        return False
    if broken:
        say("broken lines look like: " + " | ".join(broken[:3]))
    if len(good) < expected * 0.8 or len(broken) > len(good) * 0.05 or long_gaps:
        warn("Readings", "Some readings were lost or broken%s. A loose or long USB cable, or a\n"
             "weak power supply, can do this. Try another cable or port, and unplug USB parts you don't need yet." %
             (" (%d pauses longer than a quarter second)" % len(long_gaps) if long_gaps else ""))
    else:
        ok("Readings", "all arriving, all whole")
    return True


def lcd_and_light(link, lcd):
    head("6. Pi -> Arduino: the Pi writes on the LCD")
    say("For 5 seconds the Pi sends text 10 times. Watch the LCD, and the little L light on the Uno (it blinks")
    say("each time a message arrives).")
    for i in range(10):
        link.send("LLink test OK\tPi -> Arduino %d\n" % (i + 1))
        link.lines(0.5)
    if lcd in ("none", "?"):
        say("(The Arduino didn't find an LCD, so only the L light can show it.)")
        seen = ask("Did the L light on the Uno blink?")
    else:
        seen = ask('Does the LCD say "Link test OK" and count up to "Pi -> Arduino 10"?')
    if seen is None:
        results.append(("skipped", "Pi -> Arduino", "you skipped it"))
    elif seen:
        ok("Pi -> Arduino", "the Arduino gets the Pi's messages")
    elif lcd in ("none", "?"):
        bad("Pi -> Arduino", "The L light didn't blink, so the Pi's messages don't arrive. Put the program on again\n"
            "(bash upload-arduino.sh).")
    else:
        warn("Pi -> Arduino", "The ping in step 4 worked, so messages do arrive. If the LCD shows nothing or boxes,\n"
             "turn the little contrast knob on its back. If it shows old text, check its 4 wires (SDA -> A4, SCL -> A5).\n"
             "Did the L light blink? Then the link is fine and it's the LCD: python3 wiring-check.py arduino")


def button(link):
    head("7. Both ways, live: the joystick button")
    say("Press the joystick's button (push the stick straight down) 3 times in the next 10 seconds.")
    say("(Press Ctrl+C to skip this step.)")
    try:
        first = last = None
        end = time.time() + 10
        while time.time() < end:
            for _, line in link.lines(0.1):
                v = parse_s(line)
                if v:
                    if first is None:
                        first = v["presses"]
                    if last is not None and v["presses"] != last:
                        say("press %d seen" % (v["presses"] - first))
                    last = v["presses"]
            if first is not None and last is not None and last - first >= 3:
                break
    except KeyboardInterrupt:
        print()
        results.append(("skipped", "Button", "you skipped it"))
        return
    if first is None:
        bad("Button", "no readings came during this step")
    elif last - first >= 3:
        ok("Button", "the Pi saw every press")
    elif last > first:
        warn("Button", "the Pi saw %d of 3 presses. Press firmly, straight down. (The link is fine: presses arrive.)" % (last - first))
    else:
        warn("Button", "the Pi saw no presses. The link is fine (readings arrive), so it's the wiring: SW -> D3 and GND.\n"
             "Check it with: python3 wiring-check.py arduino")


def soak(link, minutes):
    head("Listening for %g minutes" % minutes)
    say("Every reading is counted. Wiggle the USB cable gently: if the link drops, you'll see it here.")
    good = broken = silences = 0
    end, last_seen, silent = time.time() + minutes * 60, time.time(), False
    try:
        while time.time() < end:
            for _, line in link.lines(0.5):
                if parse_s(line):
                    good += 1
                elif not is_hello(line):
                    broken += 1
                last_seen = time.time()
            if time.time() - last_seen > 1 and not silent:
                silences, silent = silences + 1, True
                print()
                say(RED + "the Arduino went quiet at " + time.strftime("%H:%M:%S") + END)
            elif time.time() - last_seen <= 1:
                silent = False
            print("\r  %s left: %d readings, %d broken, %d times it went quiet   " % (
                time.strftime("%M:%S", time.gmtime(max(0, end - time.time()))), good, broken, silences), end="", flush=True)
    except KeyboardInterrupt:
        pass
    except OSError as e:
        print()
        bad("Long test", "the port disappeared (%s): the USB connection dropped. Check the cable and the Pi's power\n"
            "(vcgencmd get_throttled should say throttled=0x0)." % (e.strerror or e))
        return
    print()
    if silences or broken > good * 0.02:
        warn("Long test", "%d readings, %d broken, quiet %d times. Try another USB cable or port." % (good, broken, silences))
    else:
        ok("Long test", "%d readings, %d broken, never went quiet" % (good, broken))


def smarthome_running():
    try:
        socket.create_connection(("127.0.0.1", int(os.environ.get("HOME_PORT", "8200"))), timeout=0.5).close()
        return True
    except OSError:
        return False


def summary():
    head("Result")
    problems = [r for r in results if r[0] == "problem"]
    warnings = [r for r in results if r[0] == "warning"]
    for status, step, msg in problems + warnings:
        colour = RED if status == "problem" else YELLOW
        print("  " + colour + BOLD + step + END + "\n    " + msg.replace("\n", "\n    "))
    if not problems and not warnings:
        say(GREEN + "The Pi and the Arduino talk to each other both ways, with nothing lost." + END)
    say("Working: " + (", ".join(r[1] for r in results if r[0] == "ok") or "nothing yet"))
    with open(os.path.join(HERE, "link-test-report.txt"), "w") as f:
        f.write(time.strftime("Link test, %Y-%m-%d %H:%M\n\n"))
        for status, step, msg in results:
            f.write("%-8s %s: %s\n" % (status.upper(), step, msg.replace("\n", "\n" + " " * 9)))
    say("(Also saved in link-test-report.txt.)")


def main():
    args, port, minutes = sys.argv[1:], None, 0
    try:
        while args:
            a = args.pop(0)
            if a == "--port":
                port = args.pop(0)
            elif a == "--minutes":
                minutes = float(args.pop(0))
            else:
                raise ValueError(a)
    except (IndexError, ValueError):
        print(__doc__)
        return 2
    if smarthome_running():
        print("The smart home program is running, and it uses the same port. Stop it first: Ctrl+C in its window,\n"
              "or  sudo systemctl stop smarthome")
        return 1
    print(BOLD + "Link test" + END + ": can the Pi and the Arduino talk to each other? Ctrl+C stops it.")
    link = None
    try:
        port = find_port(port)
        if port and check_permission(port):
            got = connect(port)
            if got:
                link, lcd = got
                if ping(link) and stream(link):
                    lcd_and_light(link, lcd)
                    button(link)
                    if minutes:
                        soak(link, minutes)
    except KeyboardInterrupt:
        print("\n  Stopped.")
    except OSError as e:
        print()
        bad("USB", "the port stopped working (%s): the Arduino was unplugged or lost power." % (e.strerror or e))
    finally:
        if link:
            try:
                link.send("LPi Smart Home\tWaiting for Pi\n")
                time.sleep(0.05)
                os.close(link.fd)
            except OSError:
                pass
    summary()
    return 0 if not [r for r in results if r[0] == "problem"] else 1


if __name__ == "__main__":
    sys.exit(main())
