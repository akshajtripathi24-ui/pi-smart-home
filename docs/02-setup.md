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
- turns on I2C and the DHT22 reader;
- puts DeepFace in its own Python environment (`venv`);
- downloads OpenCV's face models.

Then restart once:

```bash
sudo reboot
```

## 2. Check the I2C parts
```bash
i2cdetect -y 1
```

You should see **27** (the LCD) and **48** (the ADS1115) in the grid. If the LCD shows up as **3f** instead, add `"lcd_address": 63` to `config.json` (63 is 0x3F written in normal numbers).

## 3. Try it
```bash
cd ~/smarthome && venv/bin/python server.py
```

It prints a **parts check**: `ok` for every part it found, and why it couldn't use the others. Open `http://pi5.local:8200` (or the Pi's IP address with `:8200`). The first time, it asks you to make a **house password**.

The website's ⚙️ Settings tab has the same parts check. Build it one part at a time: missing parts are just skipped.

Press **Ctrl + C** to stop it.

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

## Updating
```bash
cd ~/smarthome && git pull && sudo systemctl restart smarthome
```

## If something goes wrong
| Problem | Try |
|---|---|
| What is it doing? | `journalctl -u smarthome -n 40` |
| A part says "missing" | Check its wiring with the [wiring guide](01-wiring.md), then restart |
| DHT22 "not answering" | Did you restart after `setup.sh`? Is its data pin on GPIO4? |
| LCD lit, but no text | Turn the contrast knob on its back |
| LCD not found at all | Run `i2cdetect -y 1`. Nothing at all? Check SDA/SCL and the level converter. |
| Servos jitter, or the Pi restarts when they move | Give them their own 5 V and join the GNDs |
| DeepFace "missing" | Run `bash setup.sh` again. The face check falls back to OpenCV meanwhile. |
| Camera "not found" | Plug the webcam in, then restart |
