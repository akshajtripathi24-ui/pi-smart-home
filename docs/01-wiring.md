# 1. Wiring

Two boards do the work, and **you don't need to buy anything:**
- **The T-Cobbler** (the Pi's pins) on the breadboard: every part that's just on or off. The T-Cobbler's labels (like `GPIO17`, `#17` or `G17`) are the pin numbers used everywhere in this project. One pin may be labeled by its other job instead: **GPIO7 is the pin marked `CE1`** (not `CE0`, which is GPIO8).
- **The Arduino Uno** from your security system, plugged into the Pi with its USB cable. It handles the parts the Pi can't: the **LDR**, the **MQ-135**, the **joystick**, the **DHT22** and the **LCD**.

![How it all connects](images/how-it-works.svg)

**The whole wiring on one page:** power, the three boards, and a card for every part with each wire ([open it full size](images/wiring-full.svg)). If you take the build apart, put it back together card by card.

![The whole wiring: power, the Pi breadboard, the HW-131 breadboard and every part](images/wiring-full.svg)

**Before you start:** unplug the Pi's power whenever you change wiring. Do the 12 V parts (the relay and the LED strip) with a parent.

## 0. The T-Cobbler, the Arduino and power
- **The ribbon cable has to go in the right way round.** The colored stripe marks **pin 1** (3.3 V). On the Pi, pin 1 is the end of the 40-pin header farthest from the USB ports. On the T-Cobbler, it's the end marked **3V3**. Backwards, it puts power on the wrong pins.
- **And it has to cover all 40 pins.** The Pi's header has no notch, so the plug also fits **one row off**, with 2 bare pins showing at one end. Then every label on the T-Cobbler is wrong by one row, and its **GND** pin carries the Pi's **5V**. Inside a case you can't see it, so put a dot of tape on the plug and on the case at pin 1, and check they line up whenever the Pi has been moved.
- Connect the T-Cobbler's **5V** to one red rail of the breadboard, **3V3** to the other red rail, and **GND** to both blue rails. Label them: mixing up 5 V and 3.3 V is the most common mistake.
- **The Arduino:** plug its USB cable into the Pi 5. That cable powers it *and* carries the data.
  - Its parts sit on the **HW-131's breadboard** and get their 5 V from the HW-131 (section 4). Only the Uno's **GND** goes to that breadboard: into a hole by the **blue** line.
  - **The Uno's 5V pin isn't used.** Two power supplies on one rail fight each other, and the parts would also pull their current through the Pi's USB.
- **Every GND joins together**: the Pi's, the Arduino's, the servo supply's and the 12 V battery's. Run one wire from the HW-131 breadboard's blue rail to the Pi breadboard's blue rail. Signals need a shared "zero" to make sense.

**If a cable gets hot, or the Pi restarts by itself, unplug it straight away.** A hot cable means far too much current is flowing, usually because 5V touches GND somewhere. Then check the Pi's power in a Terminal:
- `vcgencmd get_throttled` should say `throttled=0x0`. Anything else means the voltage dropped.
- `vcgencmd pmic_read_adc EXT5V_V` should show about 5.0–5.2 V. Below 4.8 V is too low.

**If the Pi switches off the moment you plug a wire in,** that wire is joining 5V to GND somewhere. Check the ribbon first (all 40 pins covered), then use `python3 wiring-check.py probe` to measure the rails: a hole by the blue line must say GND everywhere, including the T-Cobbler's own GND pins.

**If the Pi switches off by itself,** run `bash power-log.sh` in a second Terminal before it happens. It saves the voltage every second, so after the Pi starts again, `tail -20 power-log.txt` shows what the power did just before it switched off.

To find a short, pull the Uno's GND wire off the breadboard and plug in just the Arduino. If its cable stays cool, unplug it, put one part back, plug it in again and feel the cable. The part that makes it warm is the one with the short.

**A 3 A power supply** (the boot screen says `max-current 3000`) is enough, as long as the servos have their own power. But the Pi then limits all its USB ports together to 600 mA, so if a USB part won't turn on, unplug one you don't need yet, like the webcam.

![Wiring cards for every part on the T-Cobbler](images/wiring-pi.svg)

## 1. HC-SR04 ultrasonic sensor (trash can and "how close")
| HC-SR04 | Goes to |
|---|---|
| VCC | 5V rail |
| GND | GND |
| Trig | GPIO23 |
| Echo | **10 kΩ** → GPIO24, and GPIO24 → **20 kΩ** → GND |

**Why the two resistors?** The echo pin sends back **5 V**, but the Pi's pins only take **3.3 V**. The resistors make a *voltage divider*: 5 V × 20 / (10 + 20) = **3.3 V**. These are the same 10k + 20k you used on the weather station. (No 20 kΩ? Two 10 kΩ in a row make one.)

**Put them on the Pi's breadboard, not in the wires.** A divider needs a middle joint that also goes to GND. Two resistors hanging in a line of jumper wires have no middle joint, so they can't turn 5 V into 3.3 V, and their bare legs can touch other wires. Use two empty rows, A and B, past the end of the T-Cobbler. The rows right next to the T-Cobbler aren't empty: each one belongs to a pin (GND, GPIO25, CE0…), so a resistor leg there connects to that pin.
1. **Echo** (a plain long wire from the trash can) → **row A**.
2. **10 kΩ**: one leg in row A, the other in row B.
3. **GPIO24** → **row B**.
4. **20 kΩ**: one leg in row B, the other in the **GND rail**.
   No 20 kΩ? Use two 10 kΩ with a third empty row, C, between them: row B → 10 kΩ → row C → 10 kΩ → GND. That's three 10 kΩ in total.

Row B is the middle joint: the 10 kΩ comes in, GPIO24 goes out, and the 20 kΩ goes to GND. Swapped, GPIO24 only gets about 1.7 V and misses the echo. Blue resistors have 5 stripes: 10 kΩ is brown-black-black-red, 20 kΩ is red-black-black-red (the last stripe, brown, is the tolerance). Only plain wires go down to the trash can.

![The Echo divider on the breadboard](images/echo-divider.svg)

It's mounted at the trash can. When the alarm is off, it opens the lid. When the alarm is armed, it becomes a "how close" radar instead (put the trash can by the door of your model house).

## 2. PIR motion sensor (HC-SR501)
| PIR | Goes to |
|---|---|
| VCC | 5V rail |
| OUT | GPIO17 (it sends 3.3 V, so no divider needed) |
| GND | GND |

It has two orange knobs: **sensitivity** (how far it sees) and **time** (how long it stays "on"). Turn *time* all the way down. It needs about 30–60 seconds to settle after power-on.

## 3. The Arduino's parts
**Why an Arduino?** The Pi can only tell on from off. The LDR, the MQ-135 and the joystick give *any* voltage in between, and the Arduino can measure that (0 to 5 V becomes a number from 0 to 1023). The DHT22 needs very exact timing, which is easy for an Arduino. And the LCD runs on 5 V: too much for the Pi's pins, but exactly what the Arduino uses. So there's no level converter and no extra chip to buy.

The Arduino doesn't decide anything. It measures, shows text on the LCD, and sends everything to the Pi 20 times a second. The Pi is still the brain.

![Wiring cards for every part on the Arduino Uno](images/wiring-arduino.svg)

**"5V" and "GND" below mean the HW-131 breadboard's rails:** a hole by the **red** line is 5V, a hole by the **blue** line is GND. They're right next to each other, so look before you push. If the lines have a gap in the middle, the rail is cut there, and the half away from the HW-131 gets nothing.

| Part | Pin | Goes to |
|---|---|---|
| **16×2 LCD** (I2C backpack) | GND | GND |
| | VCC | 5V |
| | SDA | **A4** |
| | SCL | **A5** |
| **DHT22** module | + | 5V |
| | out | **D2** |
| | − | GND |
| **Joystick** | GND | GND |
| | +5V | 5V |
| | VRx | **A2** |
| | VRy | **A3** |
| | SW | **D3** |
| **LDR** | one leg | 5V |
| | other leg | **A0**, and A0 → **10 kΩ** → GND |
| **MQ-135** | VCC | 5V |
| | GND | GND |
| | AO | **A1**, straight in: no resistors |
| | DO | not used |

- **The LCD:** the Arduino finds its address by itself (0x27 or 0x3F), so you don't have to. On an Uno, A4 and A5 are also the two pins marked SDA and SCL next to AREF. They're the same pins, so use either.
- **The LDR:** brighter light makes a higher number. Its 5V leg needs a rail with real 5V on it: if the test says it hardly changes even with a flashlight, that rail isn't powered. The 10k's other leg must be in a hole by the **blue** line: by the red one, A0 is stuck near 100 %. If yours is a module with an **AO** pin, connect VCC to 5V, GND to GND and AO to A0 instead.
- **The MQ-135:** its little heater pulls about 150 mA, too much to add to the Pi's USB power next to the webcam, so the HW-131 powers it. **AO needs no divider anymore**, because the Arduino takes 5 V.

**Check it:** once the helper program is on the Arduino ([2. Setup](02-setup.md)), the LCD says **"Pi Smart Home / Waiting for Pi"** even before the Pi talks to it. When the Pi does, the Uno's little **L** light blinks. The website's Home tab then shows the light, the air and the joystick live: cover the LDR with your hand, and push the joystick around.

## 4. Servos (trash lid and door lock)
| SG90 wire | Goes to |
|---|---|
| Brown | GND |
| Red | **The servo power rail** (5 V, not the Pi!) |
| Orange | GPIO12 (lid) / GPIO13 (door) |

**The trash lid opens to 150°**, the same as your original automatic trash can, so its mount works as it is. While the lid is open, the servo keeps holding it up. (Does your lid need a different angle? Run `python3 angles.py lid 0 165`: closed first, then open. It saves them in `config.json` and opens the lid once so you can watch. If the servo buzzes or strains at an angle, that angle is too far.)

**Give the servos their own 5 V.** Moving servos pull big bursts of current, which can crash the Pi. Your **HW-131** breadboard power module (from the weather station), plugged into a USB phone charger, makes a separate 5 V rail. **Join its GND to the Pi's GND.** If you have a big capacitor (470–1000 µF, Arduino kits often have one), put it across the servo rail to smooth the bursts. The **−** stripe goes to GND.

**The HW-131 powers its whole breadboard:** the servos and the Arduino's parts. It plugs into the rails on both sides, and each side has its own yellow jumper: put **both on 5V**. Check the tiny **+** and **−** by its pins: + goes in the holes by the red line. The Uno's 5V pin stays unused, so the HW-131 is the only 5 V supply on that board.

Its GND joins the Uno's GND (the Uno's GND wire) and the Pi's (one wire to the Pi breadboard's blue rail).

## 5. Buzzer, LEDs and the RGB LED
- **Buzzer** (passive): + → GPIO26, − → GND.
- **LEDs**: GPIO → **220 Ω** → long leg. Short leg → GND. Green = GPIO5, red = GPIO6, white night light = GPIO25. Every LED needs its own resistor.
- **RGB LED** (4 legs; the longest is the shared one): R → 220 Ω → GPIO16, G → 220 Ω → GPIO20, B → 220 Ω → GPIO7 (marked **CE1** on some T-Cobblers). The longest leg goes to:
  - **GND** if it's *common cathode* (the usual kind);
  - **3V3** if it's *common anode*. Then add `"rgb_common_cathode": false` to `config.json`.

  If the colors come out backwards (white when it should be off), it's the other kind. If **nothing** lights at all with the longest leg on GND, it may be common anode: that kind does nothing that way round. Test it without the Pi's pins: longest leg → the **3.3V** rail, and the red leg's wire (after its resistor) → GND. If it glows red, it's common anode. Keep the longest leg on 3.3V, never 5V: with 5V, the Pi's 3.3V can't switch it fully off, and current flows back into its pins.

## 6. Floodlight: the relay, the 12 V battery and the RGBW strip ⚠️ with a parent
Your relay has a **12 V coil** (it says SRD-**12**VDC-SL-C), so the 12 V battery pack powers it.

**First, set its jumper to H (high-level trigger).** On L, the relay's input sits at 12 V, which would push 12 V back into the Pi's pin and damage it. On H, the Pi's 3.3 V turns it on, and nothing comes back.

| Relay | Goes to |
|---|---|
| DC+ | Battery **+** (12 V) |
| DC− | A jumper to the **GND** rail (the blue − rail on the Pi's breadboard) |
| IN | GPIO22 |
| COM | Battery **+** |
| NO | LED strip **+** |

**LED strip:** **+** → the relay's NO, and **W** (white) → battery **−**. **On most RGBW strips, the black wire is +** (yours is labeled `DC12V+`), and there's no ground wire: the white wire is where the white light's current comes back. So **black → NO** and **white → battery −**.

**Joining the minus wires:** three wires won't fit in the DC− screw. So twist the battery's **−** and the strip's **white** wire together, wrap them tightly around the metal pin of a jumper wire, and tape over the whole joint so no metal shows. Plug that jumper into the **GND** rail. DC− gets its own jumper to the same rail. Now the battery, the strip, the relay and the Pi all share GND. Keep the taped joint off the relay board, so it can't touch the pins by the jumper. **Keep the strip's wires off the breadboard.** They're thin and stranded, so their ends fray, and a loose strand can reach the next row. Leave R, G and B unconnected, and tape each of their ends on its own so they can't touch anything. When the relay clicks, the strip lights up white, like a real security floodlight.

- **Cut a short piece of strip** (30–50 cm, only at the marked cut lines). A whole reel pulls more current than AA batteries can give.
- **Check it says 12V.** A 24 V strip would barely glow on 12 V.
- **12 V must never touch any Pi pin or Arduino pin.** Only GND is shared.
- **Never use NC.** When the relay is off, NC is the one that's connected to COM, so it carries 12 V.
- **If the test says `GPIO22 has power on it`, switch the battery off right away.** Check that the jumper is on H, that the battery's red wire is in **DC+** and not **IN** (read the tiny letters by each screw), and that the wire from IN is in GPIO22's row, not the 3.3V row right next to it.
- **Keep the battery pack's switch off** until all of this is wired and checked. If anything gets warm, switch it off. (A 2–3 A fuse between the battery's + and COM is extra protection, if you ever have one.)
- If the relay doesn't click when the website turns the floodlight on, its input may need more than 3.3 V. Tell me, and we'll see what's in your kit (a small NPN transistor would fix it).

## 7. Webcam
Plug the Logitech webcam into any USB port on the Pi 5.

## 8. Sound (no speaker amplifier)
- **The buzzer** does the siren and the beeps.
- **The voice** ("Arming. You have 15 seconds to leave.") comes out of whatever speaker the Pi already has: **your monitor's speakers** over HDMI, or any USB or Bluetooth speaker. With none, turn off 🔊 Talk in ⚙️ Settings.
- **Don't connect the bare 8 Ω speaker to a Pi pin.** It pulls far more current than a pin can give, and could damage it. It needs an amplifier (a MAX98357A), so it waits for now. GPIO18, 19 and 21 stay free for one.

## Free pins
GPIO2, 3, 4 and 27 are free now that the Arduino does those jobs, so there's room to add more later.
