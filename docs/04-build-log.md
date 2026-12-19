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
**Fix:** Linux has its own DHT reader built in (the `dht11` overlay, which also reads DHT22s). `setup.sh` turned it on, and the program read the numbers from a file. *(Later the Arduino took over this job: see #12.)*

### 4. The Pi can't read analog sensors
**Problem:** the LDR, the MQ-135 and the joystick give *any* voltage between 0 and 3.3 V. An Arduino or ESP32 can measure that, but a Raspberry Pi can only tell on from off.
**Fix:** an **ADS1115**: an I2C chip with exactly 4 inputs, one for each of those 4 readings (the joystick uses 2). *(We couldn't buy one, so the Arduino does this instead: see #12.)*

### 5. 5 V signals would damage the Pi
**Problem:** the Pi's pins take 3.3 V at most, but three parts can send 5 V: the HC-SR04's echo, the MQ-135's analog pin, and the LCD backpack's I2C lines.
**Fix:**
- 10 kΩ + 20 kΩ voltage dividers for the echo and the MQ-135 (the same ones as the weather station);
- a level converter for the LCD;
- the joystick powered from 3.3 V instead of 5 V.

*(Since #12, only the echo's divider is left: the Arduino handles the other 5 V parts.)*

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

### 12. We couldn't buy the extra parts
**Problem:** the plan needed three new parts: an **ADS1115** (to read the analog sensors), a **level converter** (for the LCD) and a **MAX98357A** amplifier (for the speaker). Buying them wasn't possible.
**Fix:** the **Arduino Uno** from the security system becomes the Pi's helper, plugged in with its USB cable:
- it measures the LDR, the MQ-135 and the joystick (0 to 5 V becomes 0 to 1023), instead of the ADS1115;
- it runs the LCD at 5 V, so the Pi's 3.3 V pins never see 5 V and no level converter is needed;
- it reads the DHT22 too. That sensor needs exact timing (#3), which is easy for an Arduino, so the special Linux setting isn't needed anymore;
- it sends everything to the Pi 20 times a second. The Pi still makes every decision.

**Bonus:** the MQ-135 doesn't need its divider anymore (the Arduino takes 5 V), and four of the Pi's pins are free again.
**The speaker** waits for an amplifier. A speaker can't go straight on a Pi pin: it pulls far more current than a pin can give. The buzzer still does the siren and beeps, and the voice can come out of a monitor's speakers over HDMI.

### 13. Testing the Arduino program without an Arduino
**Goal:** make sure the Arduino program works before it goes on the real Uno.
**How:**
- It was compiled for a real Uno with the official Arduino tools: 7.9 KB of the Uno's 32 KB, and 609 bytes of its 2 KB of memory, with no warnings.
- The same program ran on a computer with pretend parts:
  - a virtual LCD that decodes everything the Uno sends it, so the test can read the screen;
  - a pretend DHT22 sending real pulse timings, including below freezing and a broken reading;
  - a bouncy button, and broken or too-long messages from the Pi.

  **25 of 25** checks passed.

**Problem found:** the "don't freeze if the LCD comes loose" timeout was being skipped. The check looked for a flag that this version of the Arduino's Wire library doesn't set.
**Fix:** it checks whether the board is an AVR one (the Uno is) instead.

### 14. Unplugging the Arduino
**Problem (found by testing):** while the Pi was reconnecting after the USB cable was pulled out, the parts check said "LCD missing" for a moment. That would send you to check the wrong wires.
**Fix:** until the Arduino says HELLO again, the LCD and the DHT22 say "waiting for the Arduino".

### 15. Pictures that found bugs
**Goal:** add diagrams and screenshots to GitHub. The LCD picture uses the real screens, recorded by running the smart home's own code in test mode.
**Problems the pictures showed:**
- **Two LCD messages were too long** for its 16 letters. The countdown showed "Motion! Code:  3" with its "s" cut off, and the camera's answer would have shown "Cam: unknown fac". **Fix:** "Motion! Code  3s", and short answers like "Cam: stranger".
- **The light chart's scale went down to −7.6 %**, which can't happen. **Fix:** percentages stay between 0 and 100, and only temperatures can go below 0.
- **The time at the right edge of each chart was cut off.** **Fix:** the first and last times line up inside the edges.
- **A screenshot showed the phone alert topic.** It was a throwaway test one, but the guide says never to show it, so it's blurred in the pictures.

### 16. The original trash can, and a lid that would have fallen shut
**Goal:** keep the smart home's trash can true to the original automatic trash can, my very first project. That one opened the lid to 150° (`myServo.write(150)`) and kept it open for 5 seconds.
**Problems:**
- The smart home only opened the lid to **100°**, which might not lift the original lid far enough.
- **The lid would have fallen shut.** To stop the servos buzzing, the smart home let go of each servo 0.8 seconds after it moved. That's fine for the door lock, but a servo that has let go can't hold a lid up. The original trash can held on the whole time, which is why it worked.

**Fix:**
- The lid opens to 150° and stays open 5 seconds after your hand is gone, like the original.
- The lid servo keeps holding while the lid is open, and only lets go once it's closed. A quick close-then-open can't make it let go of an open lid by mistake.

**Tested:** 5 of 5 checks.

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
- **30 of 30 checks with a pretend Arduino** on a virtual USB port, with the real `hardware.py` and the real brain:
  - finding it, every reading, and the parts check;
  - **arming the alarm with joystick moves and button presses sent over "USB"**, with the code showing on the LCD;
  - garbled messages, unplugging it and plugging it back in (with no pretend button press from its restart), and shutting down.
- **`upload-arduino.sh`** tried out with pretend tools: it pauses the smart home while uploading and starts it again, even when the upload fails.
- **The 21 website checks again** after the Arduino change.

### 17. Wiring day: labels that didn't match the guide
**Problems (found while wiring the real parts, from photos):**
- **GPIO7 wasn't on the T-Cobbler.** Mine prints that pin by its other name, **CE1**. **Fix:** the guide and the wiring card now say "GPIO7 / CE1" (not CE0, which is GPIO8).
- **The LED strip's black wire is +12V, not ground.** The guide only said "+", and black usually means ground. The strip's listing says black is `DC12V+` and white is the white LEDs, and there's no ground wire at all. **Fix:** the guide now says black → the relay's NO, and white → battery −.
- **The HW-131 sat on the Arduino's breadboard,** where it plugs into the same rails as the Uno's 5V. Two supplies on one rail can fight each other. **Fix:** the guide now says to pull the HW-131's jumper on the Uno's side, and use the other side for the servos only.

### 18. The relay's DC+ ended up in the ground row
**Problem (found from a photo):** the relay needs +12V in two places: **DC+** powers its coil, and **COM** is what it passes on to the strip. The battery pack only has one red wire, and the jumper from DC+ had been plugged into the ground row, so the relay would never have turned on.
**Fix:** the DC+ jumper shares the COM screw with the battery's red wire, so there's no 12V on the breadboard at all.
**Tested:** with the battery switched on, the relay's power light comes on and the strip stays off, as it should until the relay clicks.

### 19. The Echo resistors were hanging in the wires
**Problem (found from a photo):** the trash can sits on the floor, so the sensor's wires run down the desk leg, and the two Echo resistors had been plugged into the ends of those jumper wires, in one line. A voltage divider needs a middle joint that also goes to GND. In a straight line there isn't one, so GPIO24 would never get the safe 3.3 V. The bare legs could also touch other wires. The guide only listed the connections, not where the resistors go.
**Fix:** the resistors go on the Pi's breadboard: Echo → row A, 10 kΩ from row A to row B, GPIO24 → row B, 20 kΩ from row B to GND. Only plain wires go down to the trash can. The guide now has these steps and a picture.
**Checked (from photos, then by hand):** there was no 20 kΩ, so it's three 10 kΩ in a chain of empty rows: GND row → 10 kΩ → row 40 → 10 kΩ → row 31 → 10 kΩ → row 25. Echo goes into row 25, and a short wire joins row 31 to GPIO24's row, so GPIO24 gets 5 V × 20 / 30 = 3.3 V. The real test is the first distance reading, once the program is running.

### 20. The Pi restarted by itself, and the Arduino's cable got hot
**Problem (found while wiring):** the Pi's screen went black and it started up again on its own, the RGB light flashed at random times, and a low power alert came up. The Arduino wouldn't turn on, and its USB cable was **very hot**, which means far more current was flowing through it than an Arduino ever needs. The boot screen also showed that my power supply gives 3 A (`max-current 3000`), not the 5 A a Pi 5 wants, so the Pi limits all its USB ports together to 600 mA.
**Fix:** unplugged the Arduino straight away, then checked the Pi's power: **5.09 V** coming in (`vcgencmd pmic_read_adc EXT5V_V`) and `throttled=0x0`, so the voltage hadn't dropped. `dmesg` showed no low-voltage or USB over-current messages either. Plugged back in, the cable stays cool and the Arduino's parts get power properly. What pulled the extra current isn't known yet, so if the cable ever gets warm again, it gets unplugged at once. The wiring guide now says how to check the power and how to find a short.
**It happened again:** the Pi turned off by itself, and only came back after its power was unplugged and plugged back in.
**Found:** the LED strip's white wire was pushed into the Arduino's breadboard, the same one whose cable got hot, and its end was frayed, so loose strands could reach the next row. A second wire from the strip also went into the T-Cobbler's GND, so the strip's light current would have come back through the Pi's ground. Once the white wire was unplugged, the Pi stopped turning off.
**Fix:** the strip's wires stay off the breadboard. The white wire is twisted together with the battery's − and screwed into the relay's DC−, and the strip's R, G and B ends are taped. The relay's DC− screw holds three wires: the battery's −, the strip's white wire and the jumper to the T-Cobbler's GND. The wiring guide now says so.
**Tested:** rewired like that, with none of the strip's wires on a breadboard, the Pi stays on.

### 21. Everything had power, but nothing worked and the LCD was blank
**Problem (found on the real Pi):** the program started and its parts check said every part was ok. But the LCD lit up with no text, the website showed no readings, and its buttons did nothing. The program had also warned `DistanceSensorNoEcho('no echo received')`: the ultrasonic sensor wasn't answering.
**Found:** gpiozero's `DistanceSensor` waits until it has 9 echoes before it gives any distance. A sensor that never answers never gets there, so the very first reading waited forever. The smart home reads the distance first, 20 times a second, so its whole loop stopped right there. Nothing after it ran: no LCD text (the Pi kept sending the Arduino 2 blank lines), no sensor readings, and the website's buttons changed settings that nothing ever used. My tests on a PC had missed it, because their stand-in for gpiozero always gave a distance straight away. With the real gpiozero library and its pretend pins, it froze the same way. There was a second bug too: if the sensor stopped answering, the old distance stayed forever, so a hand that was over the bin at that moment would keep the lid open.
**Fix:** the sensor no longer waits for 9 echoes (`partial=True`), and the program notes when the last echo came. With no echo in the last second, the distance is empty instead of an old number. After 3 seconds with no echo, the parts check (in the terminal and on the website's Settings tab) says `not answering: check its 4 wires (VCC to 5V, GND, Trig to GPIO23, Echo through the divider to GPIO24)`, instead of `ok`. The Green LED on the website's "What every part is doing" panel now says on or off as well.
**Tested on a PC:** with the real gpiozero library and a pretend sensor: no echo, then an echo at about 50 cm, then about 10 cm (the lid opens), then no echo again. 11 of 11 checks pass, and the old code fails 4 of them. The website, at desktop and phone width: 12 of 12. The older tests still pass. The next step is the real Pi.

### 22. The wiring check said the wrong resistors for the Echo divider
**Problem (found while adding one-part tests):** when the ultrasonic sensor didn't answer, `wiring-check.py` told you to check "Echo → 1k → GPIO24 → 2k → GND". The guide, the wiring card and the real breadboard all use **10 kΩ and 20 kΩ**. 1k + 2k also makes 3.3 V, but it isn't what's on the breadboard, so it could send you hunting for resistors you don't have.
**Fix:** the messages now say 10k and 20k, the same as the guide.
**Also new, to test the parts one at a time after taking the build apart:** `python3 wiring-check.py green` (or any part: `python3 wiring-check.py list` shows them all) tests just that part. `python3 wiring-check.py camera` tests the webcam: it finds which camera number gives a picture (a Pi 5 has many video devices of its own), saves a photo in `camera-test.jpg`, and looks for a face with YuNet.
**Found on the Pi:** `python3 wiring-check.py camera` said "OpenCV isn't installed", but OpenCV was there, in the smart home's `venv`. The test should switch to the venv by itself, but it compared the two Pythons' files, and `venv/bin/python` is only a link to the same `python3`, so it thought it was already in the venv. **Fix:** it now checks the venv's own folder (`sys.prefix`). Tested both ways on a PC: with OpenCV in the venv it switches over, and without it, it says how to install it.
**Tested on a PC:** with a pretend webcam (a photo with a face, a black picture, a grey picture with no face, and no camera at all), each gives the right message, and with a pretend Arduino, `dht`, `air` and `lcd` each test only that part. The real test is on the Pi.

### 23. The RGB LED did nothing at all
**Problem (found while testing each part on its own):** `python3 wiring-check.py rgb` switched on red, green and blue one at a time, and none of them lit. The Pi's pins were fine: none of them was shorted. The check said "if it glows when it should be off, it's common anode", but mine didn't glow at all, so that hint didn't fit.
**Found:** I tested the LED without the Pi's pins. With the longest leg on GND and the red leg (through its resistor) on 3.3V, nothing happened. The other way round, longest leg on 3.3V and the red leg on GND, it glowed red. So my RGB LED is **common anode**, and its longest leg had been on GND. A common-anode LED wired like that does nothing at all, so it looked broken.
**Fix:** the longest leg goes to the **3.3V** rail (not 5V: with 5V, a pin at 3.3V can't switch it fully off), and `"rgb_common_cathode": false` is in `config.json`, so the code turns a colour on by pulling its pin low. When no colour works, `wiring-check.py` now says it could be common anode and how to test it, and the wiring guide says the same.
**Tested on the Pi:** `python3 wiring-check.py rgb` shows red, green and blue, each one right.

### 24. The ultrasonic sensor never answered
**Problem (found while testing each part on its own):** `python3 wiring-check.py ultrasonic` said `It doesn't answer` and `GPIO24's row isn't held at GND by the divider's 20k resistor`. Before the test, it gently pulls GPIO24 up: if the divider were connected, its resistors to GND would hold the pin low, and they didn't. So GPIO24's wire wasn't reaching the divider's middle joint. That would also explain the `no echo received` in #21. Then, with the sensor's 4 wires straight to the board instead of through the extensions under the desk, it still failed. Those direct wires were still two jumpers joined together, because one wasn't long enough, and every joint can be loose.
**Fix:** no long or joined wires for the test. The HC-SR04's pins plug **straight into the breadboard**, in column e next to the middle gap, with its eyes over the gap: Vcc in row 27, Trig 26, **Echo 25** (the end of the divider, so Echo needs no wire at all) and Gnd 24. Short wires go from row 27 to the 5V rail, from row 24 to GND, from row 26 to GPIO23's row, and from GPIO24's row to row 31, the divider's middle joint. I didn't pin down which old wire was the bad one, because they all got replaced at once.
**Tested on the Pi:** it answers, and it read about 10 cm with my hand in front of it. For the real trash can, the sensor goes back under the desk on long wires. Each wire keeps one colour all the way, its joints get taped, and the test runs again after.

### 25. The relay's minus screw was too full, and the test found power on GPIO22
**Problem (found while testing each part on its own):** the guide said to put three wires in the relay's DC− screw: the battery's −, the strip's white wire and a jumper to GND. They didn't fit, and I don't have any connectors. Then the first `python3 wiring-check.py relay` gave no click, and the next three runs each said `GPIO22 has power on it`. That means voltage was reaching the Pi's pin from the relay side, which can damage the Pi if it's the 12 V.
**Fix for the wires:** the battery's − and the strip's white wire are twisted together, wrapped around the pin of a jumper wire and taped, and that jumper plugs into the GND rail. DC− gets its own jumper to the same rail. The taped joint stays off the relay board, and the strip's R, G and B ends are each taped.
**Fix for the power on GPIO22:** battery off and Pi off first. Then I checked the three things that can put power on that pin: the jumper must be on H, the battery's red wire must be in DC+ and not IN, and the wire from IN must be in GPIO22's row, not the 3.3V row right next to it. After that, the test passed. I didn't write down which one was wrong. `wiring-check.py` now lists all three checks when it finds power on the pin, not only the jumper, and says to switch the battery off first. The wiring guide says the same, and that NC must never be used, because it carries 12 V while the relay is off.
**Tested on the Pi:** `python3 wiring-check.py relay`: the relay clicks and the strip lights up white.

### 26. The LDR read 0, then hardly reacted to light
**Problem (found while testing each part on its own):** first, the Arduino helper didn't answer at all. Uploading it again with `bash upload-arduino.sh` fixed that. Then `python3 wiring-check.py ldr` said `A0 reads 0: nothing reaches it`. After the LDR's 5V wire moved to a different hole, it read about 7 %, and even a phone flashlight only moved it between 6 % and 9 %. A working LDR jumps to 50 % or more in bright light.
**Found:** with a jumper from A0's row straight to the Uno's 3.3V pin, A0 read 67 %, which is 3.3 V out of 5 V. So the A0 wire, the 10k resistor and the Arduino were fine. The problem was the LDR's 5V side: the rail it was on wasn't getting real 5V, only a little power leaking in from somewhere, so the light hardly mattered. I didn't find out why that rail had no 5V.
**Fix:** the LDR's 5V wire now goes to a rail powered by the HW-131 (the 5 V board that also powers the servos), and that works. The grounds are all joined, so the Arduino measures it properly. Also, in a dim room the LDR starts low, so covering it can't lower the reading much. The test now asks you to cover it **and** shine a flashlight on it, and passes on a big enough change either way. If it stays dark even with the flashlight, it says to check the 5V leg and that the resistor is 10k.
**Then, in the full wiring check:** the LDR got stuck at about 50 %, even fully covered and under a flashlight. Its wire meant for **A0** was in the Uno's **3.3V** pin, right next to it on the same header. So the A0 pin had nothing on it and sat at a steady number, and the 3.3V pin held the LDR's row still. With the wire moved to A0, it works.
**Tested on the Pi:** `python3 wiring-check.py ldr`: OK, it changed between 46 % and 100 %, and again between 62 % and 100 %. Because the servos share the HW-131's 5 V, the light reading may dip a little when a servo moves.

### 27. The Pi switched itself off when the Arduino's GND wire went in
**Problem (found the morning after everything worked together):** the night before, the whole smart home ran with every part. The next morning, plugging in the Arduino switched the Pi off, and later it switched off once by itself too. With only the Uno's 5V wire on the breadboard, the Pi stayed on. The moment the Uno's GND wire went into the blue rail, it switched off. `power-log.sh` showed about 4.93 V and `throttled=0x0`, and the system journal ended with ordinary lines: the power wasn't slowly dropping, it was cut all at once, like a short.
**Found, step by step:**
- With the A0 wire going through a 10k to one rail hole at a time, the HW-131 breadboard's rail read 99 % (5 V) at row 30, and wandered between 13 % and 66 % at row 40. Its rails are cut in the middle at row 30, and the far half isn't connected to anything. The LDR's own 10k was also in a hole by the **red** line, so A0 sat at 99–100 %.
- At the RGB LED, a GND wire was plugged into 5V.
- With `python3 wiring-check.py probe` (the Arduino as a voltmeter), the holes by the **blue** line read 4.5 V or more. The Uno's own GND read 0 V, so the probe was right. But the T-Cobbler's GND pin read 5 V too, and a GND pin can only do that if it isn't connected to the Pi's ground.
- **The ribbon cable was shifted by one row on the Pi's 40 pins.** The Pi's header has no notch, so the plug fits one row off, and inside the case it didn't show. Every label on the T-Cobbler was one row off, and its GND pin carried the Pi's 5V. The Uno's GND is the Pi's real ground (through the USB cable), so its GND wire joined that 5V straight to ground: a short, and the Pi switched off to protect itself. The ribbon was probably pushed when the case was moved after the night it all worked.
- With the ribbon fixed, the full wiring check passed except the PIR and the ultrasonic sensor: the only two parts on the Pi breadboard's 5V rail. The wire from the T-Cobbler's 5V pin to that rail wasn't plugged in, after all the wires moved during the hunt.

**Fix:** the ribbon covers all 40 pins, with the red stripe at pin 1, and a dot of tape on the plug and the case shows that it lines up. The LDR's 10k is in a hole by the blue line, the RGB's wire is out of 5V, and the T-Cobbler's 5V wire is back in its rail. The wiring guide now says the ribbon can go on one row off, what to check when the Pi switches off the moment a wire goes in, and that the rails are cut in the middle. It also has a new diagram of the whole wiring on one page ([wiring-full.svg](images/wiring-full.svg)). In it, the HW-131 powers all of the Arduino's parts as well as the servos, and the Uno's 5V pin isn't used, so only one 5 V supply is on that breadboard and less current goes through the Pi's USB.
**Tested on the Pi:** the full `python3 wiring-check.py`: every part works (green, red and white LEDs, RGB, buzzer, relay, PIR, ultrasonic, both servos, LCD, DHT22, LDR, joystick and its button, MQ-135), and the Pi stays on.

### 28. A safe face switched the whole alarm off
**Problem (found on the Pi, after adding my face with DeepFace):** recognition worked, but when the camera saw me, it **disarmed** the whole system. I want the house to stay armed: a safe face should only stop the alarm from going off.
**Fix:** a safe face now stops the countdown (or the siren, if the alarm is already going off) and goes **back to armed**, with the door still locked. It says "Welcome home, Akshaj. The alarm stays on." and keeps watching: **every motion is checked**, and each time the camera sees me there's no alarm. (My first fix ignored motion for 2 minutes after a safe face. That was wrong: someone walking in right behind me wouldn't have set off the alarm, so I took it out.) To stop it talking every few seconds while I walk around, "Motion detected." and "Welcome home" are only said once a minute for the same person (`"safe_face_greet_every"` in `config.json`). The website's Home tab shows "Still armed and watching. Akshaj was seen 12 s ago." If the alarm was already going off, the phone gets a second alert saying it was a safe face. Only the code (joystick or website) switches the alarm off. The face guide and the security diagram now say so.
**Tested on a PC:** with pretend parts, 21 of 21 checks pass: a safe face keeps it armed and the door locked, the very next motion is checked again without repeating the greeting, a stranger right after me still sets off the alarm, a safe face during the alarm stops it and sends the second alert, and the code still disarms. The website in test mode, at phone and desktop width, shows "Still armed and watching. Akshaj was seen … s ago." The next test is on the real Pi.

### 29. The small body model thought everyone was the same person
**Problem (found on a PC, while adding body recognition):** OpenCV's Youtu ReID body model comes in two sizes: the full one (107 MB) and a small "int8" one (27 MB). The small one is 2 times faster, so I tried it first. But it gave almost every pair of people a similarity of about 0.95. Over 1,699 pairs of the same person and 391,634 pairs of different people from Market-1501, the two groups were mixed together, so it couldn't tell anyone apart.
**Fix:** use the full model. It gives the same person a median similarity of 0.77 and different people 0.12, so they're easy to tell apart. setup.sh downloads the full one.
**Lesson:** a smaller, faster model is only better if it still works. Test it on real data first.

### 30. OpenCV 5 gave the people-finder's answers in a different order
**Problem (found on a PC):** NanoDet (the model that finds people) gives 6 lists of numbers: for 3 sizes of grid, how sure it is of each kind of thing, and where the boxes are. OpenCV's example code expects them in the order *sure, boxes, sure, boxes...*. OpenCV 5 gave them as *sure, sure, sure, boxes, boxes, boxes*, so the code crashed: "boolean index did not match".
**Fix:** match them by their shape instead of their order: the "sure" lists have 80 numbers per spot (80 kinds of things), and the box lists have 32. That works with OpenCV 4 and 5. Tested on the people in OpenCV's sample street video: it found 3 to 7 people per frame, with the boxes right on them, in 19 ms per frame on the PC.

### 31. Different clothes meant it didn't know me from behind
**Problem:** body recognition only kept one list of body fingerprints, for 12 hours: "today's clothes". In clothes it hadn't seen that day, it didn't know me from behind. And while fixing that, I found a second problem: if I changed clothes during the day, it averaged both outfits together, and the average looked like neither of them.
**Why it can't simply ignore clothes:** the body fingerprint is mostly clothes. Models made for recognizing people in different clothes (by shape or walk) only pick the right person about half the time in published tests. For an alarm that's not good enough.
**Fix:** it now remembers **outfits**. Each time it recognizes my face, what I'm wearing joins the outfit it matches, or becomes a new one. From behind, a body only has to match one of my outfits. It keeps the 10 most recent, each for 30 days, so clothes I've worn before work any day. New clothes still need my face once (or adding my face again on the Faces tab).
**Tested:** on Market-1501, with 10 people standing in for 10 outfits: it recognized me in any of them from other cameras 26 times out of 29, and a stranger 0 times out of 49. But each outfit is one more chance for a stranger to match: 0.3% of strangers' photos matched one of 10 outfits, 0.8% with 20, and 1.1% with 30. That's why it stops at 10.

### 32. Turning round during the countdown didn't help
**Problem (found while testing #31 in test mode):** the camera looked once per motion. In the real code that look lasts 10 of the 15 seconds, so if I walked in with my back turned (in new clothes) and only faced the camera near the end, or after the alarm started, it never saw my face.
**Fix:** if the last look found no face to go by, it looks again, until the countdown runs out, and while the alarm is going off, so facing the camera stops it. It doesn't fill the log with the same answer each time. It still stops looking after an unknown face or a fake one. 6 new checks pass (turning round during the countdown, during the alarm, never turning round, and a stranger).

### 33. The phone alert crashed on the 🚨
**Problem (found on the Pi):** when the alarm went off, the log said "Couldn't send the phone alert ('latin-1' codec can't encode character '\U0001f6a8')". The alert's title, "🚨 Intruder alarm!", was sent in an HTTP **header**, and headers can only hold latin-1 letters, not emoji. So the most important alert never reached my phone. Test mode didn't catch it, because test mode doesn't really send.
**Fix:** alerts are now sent to ntfy as **JSON** (which is UTF-8, so emoji are fine), with the title, message, priority and tags inside it.
**Tested on a PC:** sent to a small pretend ntfy server: the title arrived with the 🚨, and there was no "Couldn't send" in the log.

### 34. It didn't recognize me (64% match)
**Problem (found on the Pi):** standing in front of the camera, it said "Unknown face (64% match)" and set off the alarm. DeepFace's limit is 70%, so 64% was close, but not enough. Before that, one check said "No face seen". Three reasons:
- The camera was only opened when the PIR saw motion. The first pictures from a webcam are dark while it adjusts, so a check had fewer good pictures.
- It took pictures at 640×480, so a face across the room was small.
- It only compared me with the photos from adding my face: close-ups, looking straight at the camera. In the room, the camera sees me farther away, from the side, in other light.
**Fix:**
- The webcam is **on all the time**, at 1280×720, so a check starts instantly with pictures that are already used to the light. (It can be switched off on the website.)
- It **learns from real checks**: when a check is sure it's me (5 points above the limit), that fingerprint is kept too, and after an "unknown face" that was really me, the Security tab has a **✅ That was me** button. It keeps the last 20 per person.
- The limit is **not** lowered. That would have fixed my 64%, but it would let strangers through too.
**Tested on a PC:** with a pretend webcam (a looping video and a test face), 14 of 14 checks pass: the camera stays on at 1280×720, a check gets 5 pictures in 1 second, a sure match is learned, "That was me" turns an unknown face into a safe one next time, and with the camera switched off a check still works. The website in test mode, at phone and desktop width, shows the button and the learned count. The next test is on the real Pi.

### 35. A live view of the room, and NanoDet called a bag a bird
**New:** the Security tab now shows what the camera sees, live, with boxes: people (with their name, if it knows their face), and things like chairs, cups, phones and laptops, and a list under it: "I see: 1 person (Akshaj), 1 chair". It's only worked out while someone is watching, so it doesn't slow down the alarm. It's never saved, and it's behind the password.
**Problem (found on a PC):** I first used NanoDet, the model that already finds people for body recognition. On OpenCV's sample street video it missed people who were small or far away, and called a bag a "bird".
**Fix:** the live view uses **YOLOX-S** (from OpenCV's model zoo) instead. On the same picture it found all 5 people and no bird. It's slower (90 ms instead of 22 ms per picture on the PC), but the live view only needs about 2 pictures a second. setup.sh downloads it (36 MB). Body recognition still uses NanoDet, which is fast enough and was tested in #30.
**Bug while building it:** the new website code reused a variable name (`lv`) that was already used in the same function. That one mistake stopped the **whole** page's script, so even the tabs stopped working. Found by the Playwright test before it reached the Pi, and fixed by giving the new names a `cam` start.

### 36. Much worse in the dark (DeepFace), so it now uses ArcFace with a night mode
**Problem (found on the Pi):** in the dark, it was much less accurate than in the light. I thought DeepFace would be good in both.
**What I found:** I tested every engine the same way: 260 people's photos from LFW (a public set of face photos), made dark the way a webcam does (less light, so more grain; the camera turns its brightness up; then JPEG). 200 people were "safe faces" (3 normal photos each) and 60 were strangers.
- **DeepFace's Facenet512 was the weakest**, even in the light: 73% recognized in normal light, 58% in dim light (10%), 7% in the dark (3%).
- In the dark, the hardest part is **finding** the face, not recognizing it: YuNet missed a third of the faces at 3% light.
- My first try, brightening dark photos (gamma and CLAHE), made it **worse**: it brightens the grain too, and YuNet missed even more faces.
**Fix:** a new main engine, **ArcFace with night mode**:
- If the camera's picture is dark, it first smooths away the grain (OpenCV's non-local means denoising).
- **SCRFD-10G** finds the faces, and **ArcFace R50** (trained on 600,000 people) recognizes them. Both are from InsightFace's buffalo_l pack, run with ONNX Runtime. setup.sh downloads them.
- The floodlight now comes on for **any** check in the dark (also adding a face), and "dark" is the LDR **or** the camera's own picture. It stays on until the check ends, even though the camera then sees a bright room.
- ArcFace has no official safe-face line, so I measured one: **0.35**. In about 240,000 stranger comparisons, no stranger got through (the closest was 0.33). At its 0.70 line, Facenet512 let 57 through.
- Old face prints don't work with a new engine, so the Faces tab says who to **add again**. Until everyone is, checks keep using the old engine, so nobody gets an alarm by surprise.
**Tested on a PC:** the Pi's own code on the dark LFW photos: 99.5% recognized in normal light, 99.3% in dim light, **93.7% in the dark** (was 7%), 25% in very dark (1%) light (was 0%), and no strangers let in. Nearly black (0.4%) is still 0% for every model: that's what the floodlight is for. With a pretend webcam, 23 of 23 checks pass (the old engine is used until a face is added again, a safe face at 3% light, a stranger stays unknown, the live view, and the floodlight). The earlier 48 checks still pass. It's slower than SFace: about 0.4 s per picture on my PC (0.6 s when it's dark); the Pi 5 will be slower, and 🆚 Compare shows how much.
**Not tried:** AdaFace, a model made for low-quality photos, might be even better, but using it means running code downloaded with the model, so I didn't. These were famous people's photos made dark on a computer, not my room at night: the real test is at home.

### 37. Lights switching off and on mustn't matter
**Question:** it should work just as well in the dark and the light, even if the lights are off one second and on the next.
**What happens:** when the lights change, the webcam takes about half a second to catch up, so right after the lights go off its pictures are much too dark, and right after they come on they're washed out.
**Tested:** the same LFW people (120 safe, 40 strangers), with the lights switching every second and a pretend webcam whose brightness catches up like a real one. Checks recognized the person **99.2%** of the time, the same as with the lights on all the time, even when "off" was nearly black, and no stranger got in. A check looks about 8 times and only needs one good picture, and ArcFace still recognized 94% of the washed-out pictures and 84% of the too-dark ones. In real life, the floodlight also comes on as soon as it's dark and stays on for the whole check.
**Tried, and took out:** evening out each picture's brightness (darkening washed-out ones, brightening dark ones). It made no difference, so it's not in the code.
**Fixed:**
- **The live view could flash "unknown face"** for one unsure picture. Now a face in the same spot as someone it named in the last 3 seconds keeps the name, marked "(1 s ago)". Only on the live view: the alarm's checks never do this.
- **A bug I found while testing:** the live view and a check shared one "was that picture dark?" setting, so one could clean up (or not) the other's picture by mistake. Now each picture carries its own.
- The camera now checks if the room is dark **twice a second**, instead of every 15 pictures (in the dark, a webcam sends fewer pictures, so that was slower just when it mattered).
**Tested on a PC:** with the real `vision.py` and a pretend webcam switching every second: 5 of 5 checks said safe face, a stranger was never safe, and the live view kept the name all 20 times. All the earlier checks (23, 14, 28 and 6) still pass. The real test is the Pi with the room lights.
