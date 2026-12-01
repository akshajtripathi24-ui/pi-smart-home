#!/bin/bash
# Puts the helper program (arduino/smarthome_helper) on the Arduino Uno, straight from the Pi.
# Plug the Uno into one of the Pi's USB ports first, then:
#   bash upload-arduino.sh                 finds the Uno by itself
#   bash upload-arduino.sh /dev/ttyUSB0    or tell it which port
# The first time, it downloads arduino-cli (the Arduino IDE without the windows) and the Uno's tools: a few minutes.
# Run it again after a "git pull" that changes the Arduino program.
set -e
cd "$(dirname "$0")"
export PATH="$HOME/.local/bin:$PATH"

if ! command -v arduino-cli > /dev/null; then
  echo "== Downloading arduino-cli"
  mkdir -p "$HOME/.local/bin"
  curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | BINDIR="$HOME/.local/bin" sh
fi
echo "== Getting the Arduino Uno's tools (slow only the first time)"
arduino-cli core update-index
arduino-cli core install arduino:avr

PORT="${1:-$(ls /dev/ttyACM* /dev/ttyUSB* 2> /dev/null | head -n 1)}"
if [ -z "$PORT" ]; then
  echo "I can't find the Arduino. Plug it into one of the Pi's USB ports, then run this again."
  exit 1
fi

# The smart home talks to the Arduino on the same port, so it pauses while the new program goes on.
RUNNING=no
if systemctl is-active --quiet smarthome 2> /dev/null; then
  RUNNING=yes
  sudo systemctl stop smarthome
fi

echo "== Uploading to the Arduino on $PORT"
if ! arduino-cli compile --upload --fqbn arduino:avr:uno --port "$PORT" arduino/smarthome_helper; then
  echo
  echo "The upload didn't work. Is server.py still running in another window? Press Ctrl + C there, then try again."
  [ "$RUNNING" = yes ] && sudo systemctl start smarthome
  exit 1
fi

[ "$RUNNING" = yes ] && sudo systemctl start smarthome
echo
echo "Done! The LCD should say \"Waiting for Pi\". If it's lit but blank, turn the little contrast knob on its back."
