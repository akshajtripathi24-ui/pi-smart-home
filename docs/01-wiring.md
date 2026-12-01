# 1. Wiring

Everything plugs into the **T-Cobbler** on the breadboard, not into the Pi itself. The T-Cobbler's labels (like `GPIO17`, `#17` or `G17`) are the pin numbers used everywhere in this project.

**Before you start:** unplug the Pi's power whenever you change wiring. Do the 12 V parts (the relay and the LED strip) with a parent.

## 0. The T-Cobbler and power
- **The ribbon cable has to go in the right way round.** The colored stripe marks **pin 1** (3.3 V). On the Pi, pin 1 is the end of the 40-pin header farthest from the USB ports. On the T-Cobbler, it's the end marked **3V3**. Backwards, it puts power on the wrong pins.
- Connect the T-Cobbler's **5V** to one red rail of the breadboard, **3V3** to the other red rail, and **GND** to both blue rails. Label them: mixing up 5 V and 3.3 V is the most common mistake.
- **Every GND joins together**: the Pi's, the servo supply's and the 12 V battery's. Signals need a shared "zero" to make sense.

## 1. HC-SR04 ultrasonic sensor (trash can and "how close")
| HC-SR04 | Goes to |
|---|---|
| VCC | 5V rail |
| GND | GND |
| Trig | GPIO23 |
| Echo | **10 kΩ** → GPIO24, and GPIO24 → **20 kΩ** → GND |

**Why the two resistors?** The echo pin sends back **5 V**, but the Pi's pins only take **3.3 V**. The resistors make a *voltage divider*: 5 V × 20 / (10 + 20) = **3.3 V**. These are the same 10k + 20k you used on the weather station.

It's mounted at the trash can. When the alarm is off, it opens the lid. When the alarm is armed, it becomes a "how close" radar instead (put the trash can by the door of your model house).

## 2. PIR motion sensor (HC-SR501)
| PIR | Goes to |
|---|---|
| VCC | 5V rail |
| OUT | GPIO17 (it sends 3.3 V, so no divider needed) |
| GND | GND |

It has two orange knobs: **sensitivity** (how far it sees) and **time** (how long it stays "on"). Turn *time* all the way down. It needs about 30–60 seconds to settle after power-on.

## 3. DHT22 (temperature and humidity)
| DHT22 module | Goes to |
|---|---|
| + | 3V3 rail |
| out | GPIO4 |
| − | GND |

`setup.sh` turns on Linux's own DHT reader on GPIO4. It's a fussy sensor that needs exact timing, which Python can't do on a Pi 5.

## 4. 16×2 I2C LCD
| LCD backpack | Goes to |
|---|---|
| GND | GND |
| VCC | 5V rail (the screen needs 5 V for good contrast) |
| SDA | level converter → GPIO2 (SDA) |
| SCL | level converter → GPIO3 (SCL) |

**The level converter:** its **LV** side connects to 3.3 V and the Pi's SDA/SCL, and its **HV** side to 5 V and the LCD's SDA/SCL. Without it, the backpack pulls the Pi's I2C pins up to 5 V.

If there's no text, turn the little blue **contrast** knob on the back. Its address is usually **0x27** (sometimes 0x3F: see [2. Setup](02-setup.md)).

## 5. ADS1115 (reads the analog sensors)
The Pi can only read on or off. The LDR, the MQ-135 and the joystick give any voltage in between, so the ADS1115 measures them.

| ADS1115 | Goes to |
|---|---|
| VDD | 3V3 rail |
| GND | GND |
| SCL / SDA | GPIO3 / GPIO2 (sharing them with the LCD is fine: I2C is a bus) |
| ADDR | GND (address 0x48) |
| A0 | LDR (below) |
| A1 | MQ-135 (below) |
| A2 / A3 | Joystick VRx / VRy |

**LDR:** 3V3 → LDR → **A0**, and A0 → **10 kΩ** → GND. Brighter light makes a higher voltage. (If yours is a module with an **AO** pin: power it from 3V3 and connect AO to A0.)

**MQ-135:** VCC → **5V** (its little heater needs it), GND → GND, and **AO → 10 kΩ → A1 → 20 kΩ → GND**. That's the same divider again, because AO can reach 5 V. The website multiplies by 1.5 to undo it.

**Joystick:** +5V → **3V3** (not 5V, so it can't send more than 3.3 V), GND → GND, VRx → A2, VRy → A3, **SW → GPIO27**.

## 6. Servos (trash lid and door lock)
| SG90 wire | Goes to |
|---|---|
| Brown | GND |
| Red | **The servo power rail** (5 V, not the Pi!) |
| Orange | GPIO12 (lid) / GPIO13 (door) |

**Give the servos their own 5 V.** Moving servos pull big bursts of current, which can crash the Pi. Your **HW-131** breadboard power module (from the weather station), plugged into a USB phone charger, makes a separate 5 V rail. **Join its GND to the Pi's GND.** A 470–1000 µF capacitor across the servo rail smooths the bursts.

## 7. Buzzer, LEDs and the RGB LED
- **Buzzer** (passive): + → GPIO26, − → GND.
- **LEDs**: GPIO → **220 Ω** → long leg. Short leg → GND. Green = GPIO5, red = GPIO6, white night light = GPIO25. Every LED needs its own resistor.
- **RGB LED** (4 legs; the longest is the shared one): R → 220 Ω → GPIO16, G → 220 Ω → GPIO20, B → 220 Ω → GPIO7. The longest leg goes to:
  - **GND** if it's *common cathode* (the usual kind);
  - **3V3** if it's *common anode*. Then add `"rgb_common_cathode": false` to `config.json`.

  If the colors come out backwards (white when it should be off), it's the other kind.

## 8. Floodlight: the relay, the 12 V battery and the RGBW strip ⚠️ with a parent
Your relay has a **12 V coil** (it says SRD-**12**VDC-SL-C), so the 12 V battery pack powers it.

**First, set its jumper to H (high-level trigger).** On L, the relay's input sits at 12 V, which would push 12 V back into the Pi's pin and damage it. On H, the Pi's 3.3 V turns it on, and nothing comes back.

| Relay | Goes to |
|---|---|
| DC+ | Battery **+** (12 V) |
| DC− | Battery **−**, and the Pi's **GND** |
| IN | GPIO22 |
| COM | Battery **+** (ideally through a 2–3 A fuse) |
| NO | LED strip **+** |

**LED strip:** **+** → the relay's NO, and **W** (white) → battery **−**. Leave R, G and B unconnected for now. When the relay clicks, the strip lights up white, like a real security floodlight.

- **Cut a short piece of strip** (30–50 cm, only at the marked cut lines). A whole reel pulls more current than AA batteries can give.
- **Check it says 12V.** A 24 V strip would barely glow on 12 V.
- **12 V must never touch any Pi pin.** Only GND is shared.
- If the relay doesn't click when the website turns the floodlight on, its input may need more than 3.3 V. Tell me, and we'll add a transistor.

## 9. Webcam
Plug the Logitech webcam into any USB port on the Pi 5.

## 10. Later: the speaker (with a MAX98357A amplifier)
| MAX98357A | Goes to |
|---|---|
| VIN | 5V rail |
| GND | GND |
| BCLK | GPIO18 |
| LRC | GPIO19 |
| DIN | GPIO21 |
| + / − | The speaker's two wires |

Then add `dtoverlay=max98357a` to `/boot/firmware/config.txt` and restart. The house talks through it.
