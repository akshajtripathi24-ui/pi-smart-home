# 2. Setup on the Raspberry Pi 5

You need **64-bit Raspberry Pi OS**, because DeepFace's TensorFlow only installs on 64-bit. The Pi 5 also runs the Self-Learning AI on port 8100; this project uses port **8200**, so they don't clash.

## 1. Download and install
```bash
git clone https://github.com/akshajtripathi24-ui/pi-smart-home ~/smarthome
```

```bash
cd ~/smarthome && bash setup.sh
```

It takes about 15–20 minutes, mostly downloading DeepFace and TensorFlow. It:
- installs the Raspberry Pi OS packages;
- lets the program talk to the Arduino over USB;
- puts DeepFace and ONNX Runtime in their own Python environment (`venv`);
- downloads OpenCV's face models, and ArcFace's (InsightFace's `buffalo_l` pack: 288 MB to download, 190 MB kept).

## 2. Put the helper program on the Arduino
Plug the Arduino Uno into one of the Pi's USB ports, then:

```bash
cd ~/smarthome && bash upload-arduino.sh
```

The first time, it downloads `arduino-cli` (the Arduino IDE without the windows) and the Uno's tools, which takes a few minutes. Then the LCD should say **"Pi Smart Home / Waiting for Pi"**. If the LCD is lit but blank, turn the little contrast knob on its back.

**Or with the Arduino IDE on your computer:** open `arduino/smarthome_helper/smarthome_helper.ino` from this project (on GitHub: **Code → Download ZIP**), pick **Board: Arduino Uno** and the port, and click **Upload**. It needs no extra libraries. Then plug the Uno into the Pi.

The program stays on the Arduino, even when it's unplugged. You only do this again if the Arduino program changes.

## 3. Try it
```bash
cd ~/smarthome && venv/bin/python server.py
```

It prints a **parts check**: `ok` for every part it found, and why it couldn't use the others. Finding the Arduino takes a few seconds, because opening its USB port restarts it. Then the LCD switches to the home page, and the Uno's **L** light blinks every time the Pi sends it something.

The ultrasonic sensor is checked live: if it doesn't answer, the parts check says `not answering` and names its 4 wires. Everything else keeps working without it (build log #21).

Open `http://pi5.local:8200` (or the Pi's IP address with `:8200`). The first time, it asks you to make a **house password**.

**The LDR, the MQ-135 and the joystick can't be checked automatically,** so check them yourself on the website's **Home** tab:
- Cover the LDR with your hand: **Light** should drop.
- Push the joystick each way: **Joystick** should say up, down, left and right.
  - Wrong way round? Add `"joystick_flip_x": true` (left and right swapped) or `"joystick_flip_y": true` (up and down swapped) to `config.json`.
  - Up and down acting as left and right? Add `"joystick_swap": true`.
- **Air** says "warming up" for 3 minutes while the MQ-135's heater warms up.

The website's ⚙️ Settings tab has the same parts check (here in test mode, where every part is "pretend"):

![The Settings tab: the joystick code, the settings and the parts check](images/website-settings.jpg) Build it one part at a time: missing parts are just skipped.

Press **Ctrl + C** to stop it.

## Check the wiring, one part at a time
```bash
cd ~/smarthome && python3 wiring-check.py
```

It switches each part on and asks you what you see and hear (y, n, or s to skip). It also reads every Pi pin back, which catches a pin shorted to GND or with power on it. At the end it lists what to fix, and saves the list in `wiring-report.txt`. Only the Pi's parts: `python3 wiring-check.py pi`. Only the Arduino's: `python3 wiring-check.py arduino`. Stop `server.py` first, because it uses the same pins.

**Just one part?** `python3 wiring-check.py green` tests only the green LED. `python3 wiring-check.py list` shows every part's name. **The webcam:** `python3 wiring-check.py camera` takes a photo, saves it in `camera-test.jpg` (open it to see what the camera sees), and looks for your face. If the webcam isn't camera 0, it tells you which number to put in `config.json`.

**Can the Pi and the Arduino talk to each other?** Test the USB link on its own, with no wiring needed:
```bash
cd ~/smarthome && python3 link-test.py
```
It checks, one step at a time, that the Pi sees the Arduino, that the helper program is on it, that the Pi's questions get answers, that all 20 readings a second arrive whole, that the Pi's text reaches the LCD, and that the Pi sees each joystick press. It stops at the first step that fails and says what to fix. Does the link drop now and then? `python3 link-test.py --minutes 5` keeps listening and counts every time the Arduino goes quiet.

**Is a strip 5V, 3.3V or GND?** `python3 wiring-check.py probe` turns the Arduino into a voltmeter, using its A3 pin (the joystick's VRy wire comes out for it). It tells you how to make the probe wire, with a resistor to protect the Arduino.

## 4. Start by itself
```bash
cd ~/smarthome && bash setup-autostart.sh
```

## 5. Phone alerts
1. Install the free **ntfy** app on your phone.
2. Subscribe to the topic shown on the website (**Security → Phone alerts**). It's random, so nobody can guess it. **Don't show it in videos.**

Alerts are text only: pictures of people at home never leave the Pi.

## 6. Change the joystick code!
The starting code is ↑ ↑ ↓ ↓ ← → (and it's published here), so change it in ⚙️ Settings.

## 7. The voice (if you have a speaker)
The house talks through whatever speaker the Pi has: your **monitor's speakers** (over HDMI), or a USB or Bluetooth speaker. Try it:

```bash
espeak-ng "Hello, I am your smart home"
```

Nothing? Then turn off 🔊 Talk in ⚙️ Settings: the buzzer still does the siren and beeps.

## Updating
```bash
cd ~/smarthome && git pull && sudo systemctl restart smarthome
```

If the update changed the Arduino program (I'll tell you), run `bash upload-arduino.sh` too.

## If something goes wrong
| Problem | Try |
|---|---|
| What is it doing? | `journalctl -u smarthome -n 40` |
| Not sure what's wrong? | `python3 wiring-check.py` tests every part and says what to fix |
| A part says "missing" | Check its wiring with the [wiring guide](01-wiring.md), then restart |
| Arduino helper "not found" | Is the Uno plugged into the Pi? Some USB cables only charge: try the one from your security system. Then `python3 link-test.py` |
| Arduino helper "not answering" | The helper program isn't on it yet: `bash upload-arduino.sh` |
| Arduino helper "no permission" | Restart the Pi once (setup.sh gave you permission, and it starts after a restart) |
| `upload-arduino.sh` fails | Is `server.py` still running in another window? Press Ctrl + C there first. |
| LCD "missing" | Check SDA → A4, SCL → A5, VCC → 5V and GND on the **Arduino** |
| LCD lit, but no text | Turn the contrast knob on its back |
| DHT22 "not answering" | Its data pin goes to the Arduino's **D2** |
| Light always 0% or 100% | Check the LDR and its 10 kΩ resistor on **A0** |
| Servos jitter, or the Pi restarts when they move | Give them their own 5 V and join the GNDs |
| ArcFace or DeepFace "missing" | Run `bash setup.sh` again. The face check uses the next engine that works meanwhile. |
| "Add … again" on the Faces tab | After the ArcFace update: add each safe face again (same name). Until then, checks use the old engine. |
| Camera "not found" | Plug the webcam in, then restart |
