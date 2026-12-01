#!/bin/bash
# Installs everything Pi Smart Home needs, on a Raspberry Pi 5 with 64-bit Raspberry Pi OS.
# It takes about 15-20 minutes (mostly DeepFace and TensorFlow). Run it from the pi-smart-home folder:  bash setup.sh
set -e
cd "$(dirname "$0")"
echo "== 1/5  Raspberry Pi OS packages (the pins, I2C, encryption, the voice)"
sudo apt update
sudo apt install -y python3-gpiozero python3-lgpio python3-smbus2 python3-cryptography python3-venv i2c-tools espeak-ng libgl1

echo "== 2/5  Turning on I2C (the LCD and the ADS1115) and the DHT22 reader"
sudo raspi-config nonint do_i2c 0
CONFIG=/boot/firmware/config.txt
if ! grep -q "^dtoverlay=dht11" "$CONFIG"; then
  echo "dtoverlay=dht11,gpiopin=4" | sudo tee -a "$CONFIG"      # (the "dht11" reader also reads DHT22s)
fi

echo "== 3/5  DeepFace (face recognition) in its own Python environment"
# --system-site-packages: so it can still use gpiozero and the other packages from step 1
python3 -m venv --system-site-packages venv
venv/bin/pip install --upgrade pip
venv/bin/pip install deepface tf-keras

echo "== 4/5  OpenCV's face models (YuNet finds faces, SFace recognizes them)"
mkdir -p data/models
for m in face_detection_yunet/face_detection_yunet_2023mar.onnx face_recognition_sface/face_recognition_sface_2021dec.onnx; do
  f="data/models/$(basename "$m")"
  if [ ! -s "$f" ]; then
    wget -q -O "$f" "https://huggingface.co/opencv/$(dirname "$m")/resolve/main/$(basename "$m")" ||
      wget -q -O "$f" "https://github.com/opencv/opencv_zoo/raw/main/models/$m"
  fi
done
ls -la data/models

echo "== 5/5  Which I2C parts can the Pi see? (27 = the LCD, 48 = the ADS1115)"
i2cdetect -y 1 || true
echo
echo "Done! Restart the Pi once, so I2C and the DHT22 reader turn on:  sudo reboot"
echo "Then try it:  cd ~/smarthome && venv/bin/python server.py"
