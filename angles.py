#!/usr/bin/env python3
"""Change how far the servos turn: saves a servo's closed and open angles in config.json, then tries them.

    python3 angles.py               shows the angles now
    python3 angles.py lid 0 165     the lid: closed at 0°, open at 165°. Then it opens the lid for 3 seconds.
    python3 angles.py door 0 90     the same for the door lock

The servos get their power from the HW-131, so plug in its charger first. Stop the smart home program before you
use this (it moves the same servos). It uses the new angles the next time it starts.
"""
import importlib.util
import json
import os
import sys
import time

import hardware

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "config.json")
DEFAULT = {"lid": [0, 150], "door": [0, 90]}            # (the same as in hardware.py)


def load():
    if not os.path.exists(CONFIG):
        return {}
    with open(CONFIG) as f:
        return json.load(f)


def save(cfg):
    """Like server.py: write a new file, then swap it in, so a crash halfway can't leave half a config.json."""
    tmp = CONFIG + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(cfg, f, indent=2)
    os.replace(tmp, CONFIG)


def smarthome_running():
    spec = importlib.util.spec_from_file_location("wiring_check", os.path.join(HERE, "wiring-check.py"))
    wc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(wc)
    return wc.smarthome_running()


def main(args):
    try:
        cfg = load()
    except ValueError as e:
        print("config.json has a mistake in it (%s), so I won't change it. Fix it first, or send it to me." % e)
        return 1
    angles = {k: list(v) for k, v in dict(DEFAULT, **cfg.get("angles", {})).items()}
    if not args:
        for name, (closed, opened) in angles.items():
            print("%-5s closed %3d°, open %3d°" % (name, closed, opened))
        return 0
    if len(args) != 3 or args[0] not in angles:
        print(__doc__)
        return 2
    name = args[0]
    try:
        closed, opened = int(args[1]), int(args[2])
    except ValueError:
        print("The angles are whole numbers, like:  python3 angles.py lid 0 165")
        return 2
    if not (0 <= closed <= 180 and 0 <= opened <= 180) or closed == opened:
        print("Each angle goes from 0 to 180, and closed and open must be different.")
        return 2
    if smarthome_running():
        print("The smart home program is running, and it moves the same servos. Stop it first: Ctrl+C in its window,\n"
              "or  sudo systemctl stop smarthome")
        return 1

    angles[name] = [closed, opened]
    cfg["angles"] = angles
    save(cfg)
    print("Saved in config.json: %s closed at %d°, open at %d°." % (name, closed, opened))

    pin = dict(hardware.PINS, **cfg.get("pins", {}))[name]
    print("Now trying it on GPIO%d (the HW-131 must be on). Watch: if it buzzes or strains, that angle is too far." % pin)
    from gpiozero import AngularServo
    s = AngularServo(pin, min_angle=0, max_angle=180, min_pulse_width=0.0005, max_pulse_width=0.0024)  # (like hardware.py)
    try:
        s.angle = closed
        time.sleep(0.8)
        print("  open (%d°)..." % opened)
        s.angle = opened
        time.sleep(3)
        print("  closed (%d°)." % closed)
        s.angle = closed
        time.sleep(1)
        s.detach()
    finally:
        s.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
