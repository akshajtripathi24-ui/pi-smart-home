# 4. Build log: problems we hit

Every problem that came up while planning and building Pi Smart Home, what caused it, and how it was fixed.

### 1. Planning from videos of the parts
**Goal:** plan the build from what's really on the desk.
**How:** two short videos of the parts were turned into still frames, a photo every 1.5 seconds, and checked one by one.
**What they showed that changed the plan:**
- **The relay has a 12 V coil** (SRD-**12**VDC-SL-C), so the 12 V battery pack powers it, not the Pi.
- **The "12 V battery" is an AA battery holder** with a switch. That's safer than a lead-acid battery, but it can't power a whole reel of LED strip, so the guide says to cut a short piece.
- **The speaker is a bare 8 Ω speaker,** so it needs an amplifier.
- **The LED strip is RGBW** ("+ R G B W"). Its separate **white** channel makes a perfect security floodlight, with the relay and no extra parts.

### 2. `RPi.GPIO` doesn't work on a Raspberry Pi 5
**Problem:** most Raspberry Pi tutorials use the `RPi.GPIO` library, but the Pi 5's pins are run by a new chip called **RP1**, and `RPi.GPIO` can't talk to it.
**Fix:** `gpiozero` with the `lgpio` library, which comes with Raspberry Pi OS and supports the Pi 5.

### 3. The DHT22 needs timing Python can't do
**Problem:** the DHT22 sends its data as very short pulses (tens of microseconds). Python on a Pi 5 isn't precise enough to read them.
**Fix:** Linux has its own DHT reader built in (the `dht11` overlay, which also reads DHT22s). `setup.sh` turns it on, and the program just reads the numbers from a file.

### 4. The Pi can't read analog sensors
**Problem:** the LDR, the MQ-135 and the joystick give *any* voltage between 0 and 3.3 V. An Arduino or ESP32 can measure that, but a Raspberry Pi can only tell on from off.
**Fix:** an **ADS1115**: an I2C chip with exactly 4 inputs, one for each of those 4 readings (the joystick uses 2). The program reads it directly over I2C, with no extra library.

### 5. 5 V signals would damage the Pi
**Problem:** the Pi's pins take 3.3 V at most, but three parts can send 5 V: the HC-SR04's echo, the MQ-135's analog pin, and the LCD backpack's I2C lines.
**Fix:**
- 10 kΩ + 20 kΩ voltage dividers for the echo and the MQ-135 (the same ones as the weather station);
- a level converter for the LCD;
- the joystick powered from 3.3 V instead of 5 V.

### 6. The relay could have pushed 12 V into the Pi
**Problem:** on its **L** (low-level trigger) setting, the relay's input sits at its supply voltage, which here is **12 V**. Connected to a Pi pin, that would push 12 V into a 3.3 V pin.
**Fix:** the jumper goes on **H** (high-level trigger). Then the Pi's 3.3 V turns it on, and nothing flows back.

### 7. One ultrasonic sensor, two jobs
**Problem:** the trash can and the "how close is the intruder" light both need the only ultrasonic sensor.
**Fix:** when the alarm is off, it opens the trash can. When it's armed, the lid stays shut and the sensor becomes a radar. In a model house, the trash can sits by the door.

### 8. The house tried to say two things at once
**Problem:** when a safe face disarmed the alarm, the code said "Disarmed. Welcome home." and then "Welcome home, Akshaj." The second one was cut off.
**Fix:** a safe face now gets one message: "Welcome home, Akshaj. Use your code to unlock the door."

### 9. A broken camera looked like "no face"
**Problem:** testing the real OpenCV engine on a computer with no webcam, the log said "No face seen", and adding a face said "I couldn't see one clear face". Both hid the real problem.
**Fix:** if the camera gives no photos at all, it now says **"camera not working"**, and the alarm's phone alert says "the camera isn't working!".

### 10. Brightness that looks even
**Goal:** a brightness slider for the RGB light.
**Problem:** eyes don't see brightness in a straight line. Half the power looks much more than half as bright, so a normal slider barely changes anything at the top.
**Fix:** the slider is squared. 50% sends a quarter of the power, which *looks* about half as bright.

### 11. The website scrolled sideways on a phone
**Problem:** the status line under the logo ("SMART HOME · ARMING… · TEST MODE · clock") couldn't wrap onto a second line on a narrow screen.
**Fix:** on phones it wraps. Checked on every tab at phone size.

**Tested** (with pretend parts and the real OpenCV face engine):
- **18 of 18** checks on the brain: the trash can, arming with the joystick code, a stranger setting off the alarm (siren, floodlight, "INTRUDER" on the LCD, phone alert), disarming with the code, a safe face disarming it while the door stays locked, wrong-code lockouts, the night light, and Robo Dodge.
- **21 checks** through the real website:
  - the house password: someone without it can't disarm;
  - the RGB light's color and brightness;
  - adding a face (only with a yes), changing the code, arming, an alarm, disarming;
  - comparing the two face engines.

  3 of my test's own mistakes were found and fixed along the way.
- **The real OpenCV face models** (YuNet + SFace) loading and turning a face into a 128-number fingerprint, encrypted saving, and a missing camera.
- **A click-through of every tab in a browser**, at computer and phone sizes, with no page errors.
