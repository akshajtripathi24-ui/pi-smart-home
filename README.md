# 🏠 Pi Smart Home

**A smart home system on a Raspberry Pi 5:** an automatic trash can, a security system that recognizes safe faces, a servo door lock, a weather and air station, a color-changing light, and a joystick for a secret code and a game. All of it is controlled from a website in a robot control-panel style.

**🌐 Project page, with a simulator you can play with: https://akshajtripathi24-ui.github.io/pi-smart-home/**

![The Pi Smart Home website: the alarm, a live copy of the LCD, every sensor and what every part is doing](docs/images/website-home.jpg)

It grew out of three of my earlier projects, starting with my very first one, the **automatic trash can**. They all move onto one Raspberry Pi 5, with a lot more added (see [where it came from](#where-it-came-from)).

## How it all connects
![The Pi 5 is the brain, the Arduino Uno is its helper on USB, and the other parts connect through the T-Cobbler](docs/images/how-it-works.svg)

## What it does
| | Feature | How |
|---|---|---|
| 🗑️ | **Automatic trash can** | My first project, upgraded. A hand within 15 cm of the ultrasonic sensor opens the lid (a servo). It stays open while your hand is there, and closes 5 seconds after it's gone. The website counts how often it's used. |
| 🚨 | **Security system** | Arm it, and the PIR watches for motion. Then the camera looks for a **safe face** (ArcFace face recognition, with a night mode), or, from behind, a **safe body** (it remembers the outfits it has seen your face in, so different clothes you've worn before still work). A safe person stops the alarm and the house stays armed. Otherwise you have 15 seconds to type the code, or: siren, floodlight, "INTRUDER" on the LCD, a spoken warning and a phone alert. |
| 🙂 | **Face recognition** | **ArcFace** (InsightFace's SCRFD + ArcFace R50) with a **night mode** that cleans up dark photos: in our dark-room test it recognized 94% of faces at 3% light, where DeepFace (Facenet512) got 7%. **DeepFace** and **OpenCV YuNet + SFace** are still there, and a page compares all three. It learns from checks it's sure about, and from "✅ That was me". Face fingerprints are saved **encrypted**, and never leave the Pi. |
| 🎥 | **Live camera view** | The webcam is on all the time. The Security tab shows what it sees, live, with boxes: people (named, if it knows their face) and 80 kinds of things (YOLOX-S). Behind your password, never saved, and it can be switched off. |
| 🚪 | **Door lock** | A second servo. It locks when you arm, and unlocks with your joystick code or the website. A safe face stops the alarm, but the door still needs the code: two steps, like real security systems. |
| 🌦️ | **Weather and air** | Temperature and humidity (DHT22), air quality (MQ-135), and how dark it is (LDR), with 24-hour charts. |
| 💡 | **Lights** | A night light that turns on when it's dark. A **floodlight** (relay + 12 V RGBW LED strip) for the alarm. An **RGB light** where the website picks any color and brightness. While the alarm checks, it shows how close someone is: green, yellow, red. |
| 🕹️ | **Joystick** | Flick through the LCD's pages. Type a **secret code** like a game cheat code (↑ ↑ ↓ ↓ ← →). Or play **Robo Dodge** on the LCD. |
| 📟 | **16×2 LCD** | The time, the alarm state, the weather, the trash count, the countdown, "!! INTRUDER !!" |
| 📱 | **Phone alerts** | Through the free ntfy app, text only (pictures of people at home never leave the Pi). |
| 🧪 | **Test mode** | `python3 server.py --test` runs everything with pretend parts on any computer, with a test panel: wave a hand, walk up to the door, make it dark, show the camera a safe face or a stranger. |

## Where it came from
| | Earlier project | What came along |
|---|---|---|
| 🗑️ | **Automatic trash can**, my very first project (Arduino Uno, ultrasonic sensor and a servo) | The self-opening lid. It opens to the same **150°** and stays open **5 seconds**, like the original. The original opened at 5 cm; here it's 15 cm, so it's easier to trigger (change it in ⚙️ Settings). |
| 🚨 | [Arduino security system](https://github.com/akshajtripathi24-ui/arduino-security-system) | The LED meanings (green = armed, blinking red = countdown, solid red = alarm), the sweeping 600–1600 Hz siren, the exit and entry delays, the lockouts after wrong codes (10 s, 30 s, then 60 s), and the **Arduino Uno** itself, now the Pi's helper |
| 🌦️ | [ESP32 weather station](https://github.com/akshajtripathi24-ui/esp32-s3-weather-station) | The DHT22, MQ-135 and LDR, the 10 kΩ + 20 kΩ divider, and the HW-131 power module |

## See it
<table>
<tr>
<td width="50%"><img src="docs/images/website-alarm.jpg" alt="The Home tab during an alarm"><br><b>🚨 An intruder.</b> Siren, floodlight, a red LED, "!! INTRUDER !!" on the LCD and a phone alert.</td>
<td width="50%"><img src="docs/images/website-security.jpg" alt="The Security tab while someone walks up"><br><b>📏 Someone walks up.</b> How close they are, what the camera saw, and the RGB light's color and brightness.</td>
</tr>
<tr>
<td width="50%"><img src="docs/images/website-weather.jpg" alt="The Weather tab with 24-hour charts"><br><b>🌦️ 24 hours of weather.</b> Temperature, humidity, air (the spike is cooking dinner) and light.</td>
<td width="50%"><img src="docs/images/website-faces.jpg" alt="The Faces tab"><br><b>🙂 Safe faces.</b> Add someone only with their yes, and race the two face engines.</td>
</tr>
</table>

<p align="center"><img src="docs/images/website-phone.jpg" width="300" alt="The website on a phone"><br><b>📱 It works on a phone too.</b></p>

*The screenshots are from test mode (pretend parts), so the readings are made up.*

## How the security system decides
![Disarmed, leaving, armed, checking, then a safe face or the alarm](docs/images/security-flow.svg)

## What the LCD shows
![Ten real LCD screens: home, weather, air, trash can, the secret code, arming, motion, the alarm, a safe face and the Robo Dodge game](docs/images/lcd-screens.svg)

## The parts
| Part | Used for | Where to get it |
|---|---|---|
| Raspberry Pi 5 + **T-Cobbler** (GPIO breakout) + breadboard | The brain. The on/off parts plug into the T-Cobbler. | [Raspberry Pi 5 ↗](https://www.raspberrypi.com/products/raspberry-pi-5/) · [T-Cobbler Plus ↗](https://www.adafruit.com/product/2028) · [Breadboard ↗](https://www.amazon.com/s?k=830+point+solderless+breadboard) |
| **128GB microSD card** | Raspberry Pi OS (64-bit), the code and the encrypted face data | [Raspberry Pi SD cards ↗](https://www.raspberrypi.com/products/sd-cards/) |
| **Active Cooler** | The official fan and heatsink for the Pi 5: face recognition works it hard | [Active Cooler ↗](https://www.raspberrypi.com/products/active-cooler/) |
| Case with a fan | Protects the Pi and helps keep it cool | [Official Pi 5 case ↗](https://www.raspberrypi.com/products/raspberry-pi-5-case/) |
| **Official 15 W power supply** | Mine is the official 15 W (3 A) one, and it works. The official 27 W one gives the 5 A a Pi 5 likes best. | [15 W power supply ↗](https://www.raspberrypi.com/products/type-c-power-supply/) · [27 W power supply ↗](https://www.raspberrypi.com/products/27w-power-supply/) |
| Micro-HDMI cable | To plug the Pi 5 into a screen | [Micro-HDMI cable ↗](https://www.raspberrypi.com/products/micro-hdmi-to-standard-hdmi-a-cable/) |
| **Arduino Uno** + its USB cable + a small breadboard | The Pi's helper: reads the LDR, MQ-135, joystick and DHT22, and runs the LCD | [Arduino Uno Rev3 ↗](https://store-usa.arduino.cc/products/arduino-uno-rev3) · [Breadboard ↗](https://www.amazon.com/s?k=830+point+solderless+breadboard) |
| HC-SR04 ultrasonic sensor | Trash can (disarmed) / "how close" radar (armed) | [HC-SR04 ↗](https://www.amazon.com/s?k=HC-SR04+ultrasonic+sensor) · [Resistor kit ↗](https://www.amazon.com/s?k=resistor+assortment+kit) |
| HC-SR501 PIR motion sensor | Security | [HC-SR501 ↗](https://www.amazon.com/s?k=HC-SR501+PIR+motion+sensor) |
| 2 × SG90 servos | Trash can lid, door lock | [SG90 servo ↗](https://www.amazon.com/s?k=SG90+micro+servo) |
| 16×2 LCD with I2C backpack | Messages | [16×2 I2C LCD ↗](https://www.amazon.com/s?k=16x2+I2C+LCD+module) |
| DHT22 | Temperature, humidity | [DHT22 ↗](https://www.amazon.com/s?k=DHT22+temperature+humidity+sensor) |
| MQ-135 | Air quality | [MQ-135 ↗](https://www.amazon.com/s?k=MQ-135+air+quality+sensor+module) |
| LDR (light sensor) | Day or night | [LDR ↗](https://www.amazon.com/s?k=photoresistor+LDR+5mm) · [Resistor kit ↗](https://www.amazon.com/s?k=resistor+assortment+kit) |
| Joystick module | Menu, secret code, game | [Joystick module ↗](https://www.amazon.com/s?k=KY-023+joystick+module) |
| Buzzer (passive) | Siren, beeps | [Passive buzzer ↗](https://www.amazon.com/s?k=passive+buzzer+module) |
| Red, green and white LEDs + 1 RGB LED | Status, night light, RGB light | [LED kit ↗](https://www.amazon.com/s?k=5mm+LED+assortment+kit) · [RGB LED (common anode) ↗](https://www.amazon.com/s?k=common+anode+RGB+LED+5mm) · [Resistor kit ↗](https://www.amazon.com/s?k=resistor+assortment+kit) |
| 1-channel relay, **12 V coil** (SRD-12VDC-SL-C) | Switches the floodlight | [12 V relay ↗](https://www.amazon.com/s?k=SRD-12VDC-SL-C+relay+module) |
| 12 V RGBW LED strip (**+ R G B W**) + 12 V battery pack | Floodlight | [My RGBW LED strip ↗](https://www.amazon.com/dp/B0BJ751G3Z) · [8 × AA holder ↗](https://www.amazon.com/s?k=8+AA+battery+holder+with+switch) |
| Logitech USB webcam | Face recognition | [Logitech webcam ↗](https://www.amazon.com/s?k=Logitech+USB+webcam) |
| HW-131 power module + a USB phone charger | Separate 5 V for the servos and the Arduino's parts | [HW-131 ↗](https://www.amazon.com/s?k=HW-131+breadboard+power+supply+module) |

*Links: the official page for Raspberry Pi, Arduino and Adafruit parts. The small modules are made by lots of brands, so those links are a store search: any brand with the same part number works.*

### 🧰 Or buy it as a kit
- [RasTech Raspberry Pi 5 16GB Kit (64GB edition) ↗](https://www.amazon.com/dp/B0DSP2FVY8): a Raspberry Pi 5 with 16 GB (like mine), a 64GB microSD card, the Active Cooler, a Pi 5 case, a 27 W power supply and two micro-HDMI cables. The card is smaller than my 128GB one, but 64GB is plenty.
- [ELEGOO UNO R3 Most Complete Starter Kit ↗](https://www.amazon.com/dp/B01CZTLHGE): an Uno-compatible board, breadboards, jumper wires, LEDs, resistors, buttons, an ultrasonic sensor, a servo, a PIR sensor, a joystick, a keypad, buzzers, a relay, photoresistors and a breadboard power module, and more.

**Still to get on top of the kits:** a 16×2 LCD *with an I2C backpack* (the kit's LCD doesn't have one); a DHT22 (the kit has the less accurate DHT11); an MQ-135; a second SG90 servo; a relay with a *12 V* coil (the kit's is 5 V); the RGBW LED strip and an 8 × AA battery holder; a USB webcam; the T-Cobbler Plus; a common-anode RGB LED (the kit's may be common cathode: check before wiring).

*Kits change what's inside from time to time, so check the listing before you buy.*

**Nothing to buy.** The Arduino does the jobs that would otherwise need new parts: it measures the analog sensors (instead of an ADS1115) and runs the LCD at 5 V (instead of a level converter). The 8 Ω speaker waits, since it needs an amplifier. The buzzer does the siren, and the voice can come out of your monitor's speakers.

## Pins
**On the T-Cobbler** (BCM numbers, printed on it):

| Part | Pin |
|---|---|
| Trash lid servo / Door servo | **GPIO12** / **GPIO13** |
| HC-SR04 | TRIG = **GPIO23**, ECHO = **GPIO24** (through a divider!) |
| PIR | **GPIO17** |
| Buzzer | **GPIO26** |
| Green / red / night-light LED | **GPIO5** / **GPIO6** / **GPIO25** |
| RGB LED (R, G, B) | **GPIO16**, **GPIO20**, **GPIO7** (marked **CE1** on some T-Cobblers) |
| Relay (jumper on **H**) | **GPIO22** |
| Arduino Uno | Any **USB** port |

**On the Arduino:**

| Part | Pin |
|---|---|
| LDR / MQ-135 (AO) | **A0** / **A1** |
| Joystick X / Y / button | **A2** / **A3** / **D3** |
| DHT22 | **D2** |
| LCD (I2C) | SDA = **A4**, SCL = **A5** |

![The whole wiring: power, the Pi breadboard, the HW-131 breadboard and every part](docs/images/wiring-full.svg)

![Wiring cards for every part on the T-Cobbler](docs/images/wiring-pi.svg)

![Wiring cards for every part on the Arduino Uno](docs/images/wiring-arduino.svg)

All the details, with the safety notes, are in **[1. Wiring](docs/01-wiring.md)**.

## Quick start
**Try it on your computer first** (no parts needed):

```bash
git clone https://github.com/akshajtripathi24-ui/pi-smart-home
```

```bash
cd pi-smart-home && python3 server.py --test
```

Open http://localhost:8200, make a house password, and use the 🧪 test panel.

**On the Raspberry Pi 5:** see [2. Setup](docs/02-setup.md).

## Guides
| # | Guide | What's in it |
|---|---|---|
| 1 | [Wiring](docs/01-wiring.md) | Every part through the T-Cobbler, power, and safety |
| 2 | [Setup on the Pi 5](docs/02-setup.md) | Install, test, start automatically, phone alerts |
| 3 | [Face recognition](docs/03-face-recognition.md) | DeepFace and OpenCV, adding safe faces, body recognition from behind, privacy, honest limits |
| 4 | [Build log](docs/04-build-log.md) | Every problem we hit, and how it was fixed |

## Files
| File | What it does |
|---|---|
| `server.py` | The website and the program that runs everything (port 8200) |
| `home.py` | The brain: trash can, security, door, weather, lights, sounds, joystick, LCD, game |
| `hardware.py` | Talks to the parts on a Pi 5 (gpiozero + lgpio) and to the Arduino over USB, or pretends to (test mode) |
| `arduino/smarthome_helper/` | The Arduino's program: measures, reads the DHT22, runs the LCD |
| `vision.py` | Face and body recognition, the always-on camera and the live view: ArcFace (night mode), DeepFace, OpenCV, YOLOX, NanoDet and Youtu ReID, encrypted fingerprints |
| `index.html` | The website |
| `setup.sh` / `setup-autostart.sh` | Install everything / start automatically |
| `power-log.sh` | Logs the Pi's voltage every second, so you can see what happened if it switches off by itself |
| `upload-arduino.sh` | Puts the helper program on the Arduino, from the Pi |
| `wiring-check.py` | Tests every part one at a time and says what to fix (or just one: `wiring-check.py green`, `wiring-check.py camera`); `probe` turns the Arduino into a voltmeter |
| `link-test.py` | Tests that the Pi and the Arduino can talk to each other over USB, both ways, and says what to fix |
| `angles.py` | Changes how far a servo turns (`angles.py lid 0 165`: closed at 0°, open at 165°), saves it in `config.json` and tries it |

## Safety
- **12 V must never touch a Pi or Arduino pin.** Only the grounds join.
- **5 V signals need a divider** before a Pi pin (the Pi's pins take 3.3 V). Here that's only the HC-SR04's echo: the Arduino handles the other 5 V parts.
- **Never connect the Arduino's 5V to the Pi's 5V.** Join their GNDs only.
- **Give the servos their own 5 V supply**, so the Pi doesn't crash when they move.
- **Only add someone's face with their permission**, and point the camera inside your home.
- Do the 12 V wiring with a parent.

MIT License. A student project.
