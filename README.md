# 🏠 Pi Smart Home

**A smart home system on a Raspberry Pi 5:** an automatic trash can, a security system that recognizes safe faces, a servo door lock, a weather and air station, a color-changing light, and a joystick for a secret code and a game. All of it is controlled from a website in a robot control-panel style.

It combines two earlier projects, the [Arduino security system](https://github.com/akshajtripathi24-ui/arduino-security-system) and the [ESP32 weather station](https://github.com/akshajtripathi24-ui/esp32-s3-weather-station), and moves them onto one Raspberry Pi 5 with a lot more added.

## What it does
| | Feature | How |
|---|---|---|
| 🗑️ | **Automatic trash can** | A hand within 15 cm of the ultrasonic sensor opens the lid (a servo). It closes 3 seconds after the hand is gone. The website counts how often it's used. |
| 🚨 | **Security system** | Arm it, and the PIR watches for motion. Then the camera looks for a **safe face** (DeepFace face recognition). A safe face stops the alarm. Otherwise you have 15 seconds to type the code, or: siren, floodlight, "INTRUDER" on the LCD, a spoken warning and a phone alert. |
| 🙂 | **Face recognition** | **DeepFace** (Facenet512) with **OpenCV YuNet + SFace** as a backup. A page compares the two engines. Face fingerprints are saved **encrypted**, and never leave the Pi. |
| 🚪 | **Door lock** | A second servo. It locks when you arm, and unlocks with your joystick code or the website. A safe face stops the alarm, but the door still needs the code: two steps, like real security systems. |
| 🌦️ | **Weather and air** | Temperature and humidity (DHT22), air quality (MQ-135), and how dark it is (LDR), with 24-hour charts. |
| 💡 | **Lights** | A night light that turns on when it's dark. A **floodlight** (relay + 12 V RGBW LED strip) for the alarm. An **RGB light** where the website picks any color and brightness. While the alarm checks, it shows how close someone is: green, yellow, red. |
| 🕹️ | **Joystick** | Flick through the LCD's pages. Type a **secret code** like a game cheat code (↑ ↑ ↓ ↓ ← →). Or play **Robo Dodge** on the LCD. |
| 📟 | **16×2 LCD** | The time, the alarm state, the weather, the trash count, the countdown, "!! INTRUDER !!" |
| 📱 | **Phone alerts** | Through the free ntfy app, text only (pictures of people at home never leave the Pi). |
| 🧪 | **Test mode** | `python3 server.py --test` runs everything with pretend parts on any computer, with a test panel: wave a hand, walk up to the door, make it dark, show the camera a safe face or a stranger. |

From your Arduino security system, it keeps the same LED meanings (green = armed, blinking red = countdown, solid red = alarm), the sweeping 600–1600 Hz siren, the exit and entry delays, and the lockouts after wrong codes (10 s, 30 s, then 60 s).

## The parts
| Part | Used for |
|---|---|
| Raspberry Pi 5 + **T-Cobbler** (GPIO breakout) + breadboard | The brain. Everything plugs into the T-Cobbler. |
| HC-SR04 ultrasonic sensor | Trash can (disarmed) / "how close" radar (armed) |
| HC-SR501 PIR motion sensor | Security |
| 2 × SG90 servos | Trash can lid, door lock |
| 16×2 LCD with I2C backpack | Messages |
| DHT22 | Temperature, humidity |
| MQ-135 | Air quality |
| LDR (light sensor) | Day or night |
| Joystick module | Menu, secret code, game |
| Buzzer (passive) | Siren, beeps |
| Red, green and white LEDs + 1 RGB LED | Status, night light, RGB light |
| 1-channel relay, **12 V coil** (SRD-12VDC-SL-C) | Switches the floodlight |
| 12 V RGBW LED strip (**+ R G B W**) + 12 V battery pack | Floodlight |
| Logitech USB webcam | Face recognition |
| 8 Ω speaker | Talking (needs the amplifier below) |

**To buy (about $15–20, ask a parent):**
- **ADS1115** analog-to-digital converter. The Pi can't read the LDR, the MQ-135 or the joystick by itself.
- **MAX98357A** amplifier, for the speaker (the Pi 5 has no headphone jack).
- A **logic level converter**, so the LCD's 5 V signals can't reach the Pi's 3.3 V pins.

Optional: 4 MOSFETs (IRLZ44N) to give the LED strip colors and brightness.

## Pins (BCM numbers, printed on the T-Cobbler)
| Part | Pin |
|---|---|
| LCD + ADS1115 (I2C) | SDA = **GPIO2**, SCL = **GPIO3** |
| Trash lid servo / Door servo | **GPIO12** / **GPIO13** |
| HC-SR04 | TRIG = **GPIO23**, ECHO = **GPIO24** (through a divider!) |
| PIR | **GPIO17** |
| DHT22 | **GPIO4** |
| Buzzer | **GPIO26** |
| Green / red / night-light LED | **GPIO5** / **GPIO6** / **GPIO25** |
| RGB LED (R, G, B) | **GPIO16**, **GPIO20**, **GPIO7** |
| Relay (jumper on **H**) | **GPIO22** |
| Joystick button | **GPIO27** |
| LDR, MQ-135, joystick X, joystick Y | ADS1115 **A0**, **A1**, **A2**, **A3** |
| Kept free for the speaker amplifier | GPIO18, 19, 21 |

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
| 3 | [Face recognition](docs/03-face-recognition.md) | DeepFace and OpenCV, adding safe faces, privacy, honest limits |
| 4 | [Build log](docs/04-build-log.md) | Every problem we hit, and how it was fixed |

## Files
| File | What it does |
|---|---|
| `server.py` | The website and the program that runs everything (port 8200) |
| `home.py` | The brain: trash can, security, door, weather, lights, sounds, joystick, LCD, game |
| `hardware.py` | Talks to the parts on a Pi 5 (gpiozero + lgpio, I2C), or pretends to (test mode) |
| `vision.py` | Face recognition: DeepFace and OpenCV, encrypted face fingerprints |
| `index.html` | The website |
| `setup.sh` / `setup-autostart.sh` | Install everything / start automatically |

## Safety
- **12 V must never touch a Pi pin.** Only the grounds join.
- **5 V signals need a divider or a level converter** before a Pi pin (the Pi's pins take 3.3 V).
- **Give the servos their own 5 V supply**, so the Pi doesn't crash when they move.
- **Only add someone's face with their permission**, and point the camera inside your home.
- Do the 12 V wiring with a parent.

MIT License. A student project.
