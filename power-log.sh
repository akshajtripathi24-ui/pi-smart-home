#!/usr/bin/env bash
# Power log: writes the Pi's input voltage, its throttle flags and its temperature every second,
# to the screen and to power-log.txt. Each line is saved to the card at once, so if the Pi
# switches off by itself, the last lines show what the power did just before.
#   bash power-log.sh          (Ctrl+C stops it)
#   tail -20 power-log.txt     (after a restart: the last 20 seconds before it switched off)
cd "$(dirname "$0")" || exit 1
LOG=power-log.txt
echo "== started $(date '+%Y-%m-%d %H:%M:%S') ==" >> "$LOG"
echo "Logging to $LOG every second. Ctrl+C stops it."
echo "Good: about 5.0-5.2 V and throttled=0x0. Below 4.8 V, or any other throttled value, means the power dipped."
while true; do
    volts=$(vcgencmd pmic_read_adc EXT5V_V | sed -n 's/.*=\([0-9.]*\)V.*/\1/p')
    line="$(date '+%H:%M:%S')  $(printf '%.2f' "${volts:-0}") V  $(vcgencmd get_throttled)  $(vcgencmd measure_temp)"
    echo "$line"
    echo "$line" >> "$LOG"
    sync "$LOG"
    sleep 1
done
