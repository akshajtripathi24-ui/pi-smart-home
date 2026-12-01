/*
  Pi Smart Home: the Arduino helper
  =================================
  The Raspberry Pi can only tell "on" from "off", so this Arduino Uno does the jobs the Pi can't:
    - it measures the LDR, the MQ-135 and the joystick (any voltage from 0 to 5 V),
    - it reads the DHT22 (it needs exact timing, which is easy for an Arduino),
    - it runs the 16x2 I2C LCD (at 5 V, so no level converter is needed).
  It talks to the Pi through its USB cable, 20 times a second. The Pi still makes every decision.

  Put it on the Uno once, from the Pi (bash upload-arduino.sh) or with the Arduino IDE (Board: Arduino Uno).
  It needs no extra libraries.

  Wiring (docs/01-wiring.md has the details):
    A0 = LDR (5V -> LDR -> A0, and A0 -> 10k -> GND)    A1 = MQ-135 AO
    A2 = joystick VRx     A3 = joystick VRy              D3 = joystick SW
    D2 = DHT22 data       A4 = LCD SDA     A5 = LCD SCL

  What it sends to the Pi, 20 times a second:
    S <light> <air> <joyX> <joyY> <presses> <temp x10> <humidity x10>
    (light, air, joyX and joyY are 0-1023; presses counts the joystick button's presses;
     the temperature and humidity are "-" until the DHT22 answers)
  What the Pi sends to it:
    L<line 1><TAB><line 2>     show this on the LCD
    ?                          "are you there?" (it answers HELLO)
*/
#include <Wire.h>

const byte LDR_PIN = A0, AIR_PIN = A1, JOY_X_PIN = A2, JOY_Y_PIN = A3;
const byte DHT_PIN = 2, BUTTON_PIN = 3;


// ------------------------------------------------------------------ the LCD (16x2, with a PCF8574 "I2C backpack")
// The backpack turns 2 wires into the 8 the LCD needs. Its pins: P0 = RS (0 = a command, 1 = a letter),
// P1 = RW, P2 = EN (enable: the LCD reads when it goes low), P3 = the backlight, P4-P7 = the LCD's 4 data lines.
byte lcdAddress = 0;                  // found at startup: usually 0x27, sometimes 0x3F (0 = no LCD found)
char shown[2][16];                    // what's on the screen now
char wanted[2][16];                   // what should be on it

void lcdWrite4(byte bits) {           // 4 bits: put them out with EN high, then EN low
  Wire.beginTransmission(lcdAddress);
  Wire.write(bits | 0x08 | 0x04);     // (0x08 = backlight on, 0x04 = EN)
  Wire.write(bits | 0x08);
  Wire.endTransmission();
}

void lcdSend(byte value, byte rs) {   // a whole byte goes as two halves: the top 4 bits, then the bottom 4
  lcdWrite4((value & 0xF0) | rs);
  lcdWrite4((byte)(value << 4) | rs);
}

void lcdBegin() {
  const byte addresses[] = {0x27, 0x3F, 0x20, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26,
                            0x38, 0x39, 0x3A, 0x3B, 0x3C, 0x3D, 0x3E};
  for (byte i = 0; i < sizeof(addresses) && !lcdAddress; i++) {
    Wire.beginTransmission(addresses[i]);
    if (Wire.endTransmission() == 0) lcdAddress = addresses[i];    // something answered: that's the backpack
  }
  if (!lcdAddress) return;
  delay(50);                          // the LCD needs a moment after power-on
  lcdWrite4(0x30); delay(5);          // "8-bit mode" three times: a reset that works whatever state it was in
  lcdWrite4(0x30); delay(1);
  lcdWrite4(0x30); delay(1);
  lcdWrite4(0x20); delay(1);          // then 4-bit mode
  lcdSend(0x28, 0);                   // 2 lines
  lcdSend(0x0C, 0);                   // screen on, no cursor
  lcdSend(0x06, 0);                   // write left to right
  lcdSend(0x01, 0); delay(2);         // clear it
  memset(shown, ' ', sizeof(shown));
}

void lcdUpdate() {                    // only rewrite the letters that changed (it's quicker)
  if (!lcdAddress) return;
  for (byte row = 0; row < 2; row++) {
    for (byte col = 0; col < 16; col++) {
      if (shown[row][col] == wanted[row][col]) continue;
      lcdSend(0x80 | (row ? 0x40 : 0x00) | col, 0);                 // move to this spot
      while (col < 16 && shown[row][col] != wanted[row][col]) {      // and write until it matches again
        lcdSend(wanted[row][col], 1);
        shown[row][col] = wanted[row][col];
        col++;
      }
    }
  }
}

void setLine(byte row, const char *text, byte length) {
  for (byte i = 0; i < 16; i++) {
    char c = i < length ? text[i] : ' ';
    wanted[row][i] = (c >= 32 && c < 127) ? c : '?';               // (the LCD only knows normal letters)
  }
}


// ------------------------------------------------------------------ the DHT22 (temperature and humidity)
int temp10 = 0, humidity10 = 0;       // the last good reading, x10 (so 21.5 C is 215)
unsigned long dhtGoodAt = 0;          // when that was (millis)
bool dhtEver = false;

// How long (in microseconds) the DHT22's wire stays at `level`. 0 means far too long (no DHT22 there?).
unsigned int dhtPulse(byte level) {
  unsigned long start = micros();
  while (digitalRead(DHT_PIN) == level) {
    if (micros() - start > 250) return 0;
  }
  return micros() - start + 1;
}

bool readDHT22() {
  byte data[5] = {0, 0, 0, 0, 0};
  Serial.flush();                     // finish sending first, so nothing interrupts the timing
  pinMode(DHT_PIN, OUTPUT);           // "wake up": hold the wire low for 2 ms...
  digitalWrite(DHT_PIN, LOW);
  delay(2);
  pinMode(DHT_PIN, INPUT_PULLUP);     // ...then let go
  delayMicroseconds(10);
  if (!dhtPulse(HIGH)) return false;  // it answers by pulling the wire low for 80 us, then high for 80 us
  if (!dhtPulse(LOW)) return false;
  if (!dhtPulse(HIGH)) return false;
  for (byte i = 0; i < 40; i++) {     // then 40 bits: each is low for 50 us, then high for 27 us (a 0) or 70 us (a 1)
    if (!dhtPulse(LOW)) return false;
    unsigned int high = dhtPulse(HIGH);
    if (!high) return false;
    data[i / 8] <<= 1;
    if (high > 48) data[i / 8] |= 1;
  }
  if (data[4] != (byte)(data[0] + data[1] + data[2] + data[3])) return false;   // the 5th byte is a check
  humidity10 = (data[0] << 8) | data[1];
  temp10 = ((data[2] & 0x7F) << 8) | data[3];
  if (data[2] & 0x80) temp10 = -temp10;                                          // (below freezing)
  return true;
}


// ------------------------------------------------------------------ the joystick's button
bool buttonDown = false;
unsigned long buttonChangedAt = 0;
unsigned int presses = 0;             // counted here, so the Pi never misses a quick press

void checkButton() {
  bool down = digitalRead(BUTTON_PIN) == LOW;                       // pressing it connects the pin to GND
  if (down != buttonDown && millis() - buttonChangedAt > 30) {      // (ignore the button's 30 ms of "bouncing")
    buttonChangedAt = millis();
    buttonDown = down;
    if (down) presses++;
  }
}


// ------------------------------------------------------------------ talking to the Pi
char line[48];
byte lineLength = 0;
bool lineTooLong = false;
bool piTalking = false;
unsigned long piHeardAt = 0;

void hello() {
  Serial.print(F("HELLO PISMARTHOME 1 LCD "));
  if (lcdAddress) Serial.println(lcdAddress, HEX);
  else Serial.println(F("none"));
}

void handleLine() {
  if (lineLength == 1 && line[0] == '?') {
    hello();
  } else if (lineLength > 1 && line[0] == 'L') {
    byte tab = 0;
    for (byte i = 1; i < lineLength && !tab; i++) {
      if (line[i] == '\t') tab = i;
    }
    if (!tab) return;                 // a broken message (a lost letter?): skip it, the Pi sends it again soon
    byte length1 = tab - 1, length2 = lineLength - tab - 1;
    setLine(0, line + 1, length1 > 16 ? 16 : length1);
    setLine(1, line + tab + 1, length2 > 16 ? 16 : length2);
    piTalking = true;
    piHeardAt = millis();
    digitalWrite(LED_BUILTIN, !digitalRead(LED_BUILTIN));           // the Uno's "L" light blinks while the Pi talks
  }
}

void readPi() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      if (!lineTooLong) handleLine();
      lineLength = 0;
      lineTooLong = false;
    } else if (c != '\r') {
      if (lineLength < sizeof(line)) line[lineLength++] = c;
      else lineTooLong = true;
    }
  }
}

int readAverage(byte pin) {           // 4 readings averaged, to calm down the jitter
  long sum = 0;
  for (byte i = 0; i < 4; i++) sum += analogRead(pin);
  return sum / 4;
}

void sendSensors() {
  bool dhtFresh = dhtEver && millis() - dhtGoodAt < 10000;
  Serial.print(F("S "));
  Serial.print(readAverage(LDR_PIN));   Serial.print(' ');
  Serial.print(readAverage(AIR_PIN));   Serial.print(' ');
  Serial.print(readAverage(JOY_X_PIN)); Serial.print(' ');
  Serial.print(readAverage(JOY_Y_PIN)); Serial.print(' ');
  Serial.print(presses);                Serial.print(' ');
  if (dhtFresh) Serial.print(temp10); else Serial.print('-');
  Serial.print(' ');
  if (dhtFresh) Serial.println(humidity10); else Serial.println('-');
}


// ------------------------------------------------------------------ setup and loop
unsigned long lastSend = 0, lastDHT = 0;

void waitingForPi() {
  setLine(0, "Pi Smart Home", 13);
  setLine(1, "Waiting for Pi", 14);
}

void setup() {
  Serial.begin(115200);
  pinMode(BUTTON_PIN, INPUT_PULLUP);
  pinMode(DHT_PIN, INPUT_PULLUP);
  pinMode(LED_BUILTIN, OUTPUT);
  Wire.begin();
#if defined(ARDUINO_ARCH_AVR)
  Wire.setWireTimeout(25000, true);   // if the LCD comes loose, don't freeze (Uno, Nano and Mega)
#endif
  waitingForPi();
  lcdBegin();
  hello();
}

void loop() {
  unsigned long now = millis();
  readPi();
  checkButton();
  if (piTalking && now - piHeardAt > 10000) {   // the Pi stopped talking (the smart home program isn't running)
    piTalking = false;
    waitingForPi();
  }
  lcdUpdate();
  if (now - lastDHT >= 2500) {                  // the DHT22 can only be read every 2 seconds or so
    lastDHT = now;
    if (readDHT22()) {
      dhtGoodAt = millis();
      dhtEver = true;
    }
  }
  if (now - lastSend >= 50) {
    lastSend = now;
    sendSensors();
  }
}
