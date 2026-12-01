#!/bin/bash
# Makes Pi Smart Home start by itself whenever the Pi turns on, and restart if it ever crashes.
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/venv/bin/python"
[ -x "$PY" ] || PY="$(command -v python3)"          # (without setup.sh's environment, faces stay off)

sudo tee /etc/systemd/system/smarthome.service > /dev/null << SERVICE
[Unit]
Description=Pi Smart Home
After=network.target

[Service]
User=$USER
WorkingDirectory=$DIR
ExecStart=$PY $DIR/server.py
Restart=always
RestartSec=10
TimeoutStopSec=20
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
SERVICE

sudo systemctl daemon-reload
sudo systemctl enable smarthome
sudo systemctl restart smarthome
echo
echo "Done! Pi Smart Home is running, and starts by itself when the Pi turns on."
echo "Open:  http://$(hostname).local:8200    (or the Pi's IP address with :8200)"
echo "See what it's doing:  journalctl -u smarthome -n 30"
