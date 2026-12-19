#!/bin/bash
# Installs everything Pi Smart Home needs, on a Raspberry Pi 5 with 64-bit Raspberry Pi OS.
# It takes about 15-20 minutes (mostly DeepFace and TensorFlow). Run it from the pi-smart-home folder:  bash setup.sh
set -e
cd "$(dirname "$0")"
echo "== 1/4  Raspberry Pi OS packages (the pins, encryption, the voice)"
sudo apt update
sudo apt install -y python3-gpiozero python3-lgpio python3-cryptography python3-venv espeak-ng libgl1 unzip
sudo usermod -aG dialout "$USER"     # lets the program talk to the Arduino over USB (you're probably allowed already)

echo "== 2/5  DeepFace and ONNX Runtime (face recognition) in their own Python environment"
# --system-site-packages: so it can still use gpiozero and the other packages from step 1
python3 -m venv --system-site-packages venv
venv/bin/pip install --upgrade pip
venv/bin/pip install deepface tf-keras onnxruntime

echo "== 3/5  OpenCV's models: YuNet finds faces, SFace recognizes them, NanoDet finds people, Youtu ReID recognizes bodies, YOLOX labels the live view"
mkdir -p data/models
for m in face_detection_yunet/face_detection_yunet_2023mar.onnx face_recognition_sface/face_recognition_sface_2021dec.onnx \
         object_detection_nanodet/object_detection_nanodet_2022nov.onnx person_reid_youtureid/person_reid_youtu_2021nov.onnx \
         object_detection_yolox/object_detection_yolox_2022nov.onnx; do
  f="data/models/$(basename "$m")"
  if [ ! -s "$f" ]; then
    wget -q -O "$f" "https://huggingface.co/opencv/$(dirname "$m")/resolve/main/$(basename "$m")" ||
      wget -q -O "$f" "https://github.com/opencv/opencv_zoo/raw/main/models/$m"
  fi
done

echo "== 4/5  ArcFace with night mode: SCRFD finds faces, ArcFace R50 recognizes them (from InsightFace's buffalo_l pack, 288 MB)"
if [ ! -s data/models/w600k_r50.onnx ] || [ ! -s data/models/det_10g.onnx ]; then
  wget -q --show-progress -O data/models/buffalo_l.zip https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip
  unzip -o -j data/models/buffalo_l.zip det_10g.onnx w600k_r50.onnx -d data/models   # (only the 2 models it needs: 190 MB)
  rm data/models/buffalo_l.zip
fi
ls -la data/models

echo "== 5/5  Is the Arduino plugged in?"
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null || echo "Not yet: plug the Arduino Uno into one of the Pi's USB ports."
echo
echo "Done! Next, put the helper program on the Arduino:  bash upload-arduino.sh"
echo "Then try it:  cd ~/smarthome && venv/bin/python server.py"
