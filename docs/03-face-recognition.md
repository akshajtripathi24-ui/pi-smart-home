# 3. Face recognition

## How it decides
![Disarmed, leaving, armed, checking, then a safe face or the alarm](images/security-flow.svg)

1. The alarm is armed and the **PIR** sees motion.
2. The **webcam** looks for faces for up to about 10 seconds, while the countdown runs. It only runs then, so it doesn't slow down the Pi the rest of the time.
3. Each face becomes a **face fingerprint**: a list of numbers (an *embedding*). The same person's fingerprints are close together, and different people's are far apart.
4. The fingerprint is compared with every safe face. Closeness is measured by **cosine similarity** (1 = identical).
5. **Close enough** (above the engine's limit) means **a safe face**: the countdown stops, it says "Welcome home, Akshaj. The alarm stays on.", and the house **stays armed** with the door locked, watching for the next motion. **Every motion is checked**, even right after a safe face: if the camera sees you again, there's no alarm and it keeps going. So that it doesn't keep talking while you walk around, it only says "Motion detected." and "Welcome home" once a minute for the same person (change it with `"safe_face_greet_every"` in `config.json`, in seconds). **Not close enough, or no face**, means the countdown continues: type the code, or the alarm goes off.
   - A safe face seen **during the alarm** stops the siren and goes back to armed too, and your phone gets a second alert saying who it was.
   - To switch the alarm **off**, use your code (joystick or website).
6. **At night**, the LDR notices it's dark and the floodlight turns on first, so the camera can see.

## The two engines
| | DeepFace (the main one) | OpenCV (the backup) |
|---|---|---|
| Finds faces with | YuNet | YuNet |
| Recognizes faces with | **Facenet512** (a fingerprint of 512 numbers) | **SFace** (128 numbers) |
| Safe-face limit | similarity above **0.70** (DeepFace's recommended cosine distance of 0.30) | similarity above **0.363** (OpenCV's recommendation) |
| Speed on a Pi 5 | Slower | Faster |
| Needs | TensorFlow (64-bit OS) | Just OpenCV |

If DeepFace isn't ready (still loading, or not installed), it uses OpenCV instead. Pick the engine on the **Faces** tab. **🆚 Compare them** runs both on the same photos: how long each took, and who each thought you were. It's your own experiment.

## Adding a safe face
![The Faces tab: safe faces, the engine choice and the comparison](images/website-faces.jpg)

On the **Faces** tab:
1. Type the person's name.
2. **Tick the box confirming they said yes.**
3. Have them look at the camera, alone and in good light, for 6 seconds.

It saves up to 12 fingerprints per person for each engine. More photos in different light make it more reliable, so add someone twice (day and evening) if it doesn't recognize them well.

## Privacy
- **Only add someone's face with their permission.** Talk it over with your parents.
- The Pi saves **fingerprints, not photos**, **encrypted** (AES-GCM), in `data/faces.bin`.
  - The key is in `data/faces.key`, readable only by your user.
  - The house must recognize faces even when nobody's signed in, so the key has to live on the Pi. The encryption protects the files if they're ever copied or shared by mistake.
- Snapshots from the camera are encrypted too. The last 20 are kept, and you can see them on the website, behind the house password.
- **Nothing is uploaded.** Phone alerts are text only.
- `data/` is never put on GitHub.
- Point the camera inside your home, not at the street or the neighbors.

## Honest limits
- **A photo of a safe person can fool a normal camera.** That's why a safe face only stops the alarm: the house stays armed and **the door still needs your code**.
- **While you're home and it's armed, the camera has to see your face each time the PIR sees motion.** If you walk past with your back to the camera, the countdown runs: face it, or type the code. That's on purpose, so a stranger right behind you still sets off the alarm.
  - DeepFace can also try to spot photos and screens (**anti-spoofing**). Install PyTorch (`venv/bin/pip install torch`) and add `"anti_spoofing": true` to `config.json`.
- **Bodies don't work for recognizing *who* someone is.** Clothes change and bodies look alike. Faces decide who it is.
- **It needs light**, and works best facing the camera. Glasses, hats and masks make it harder.
- **Twins and close relatives** can look alike to it too.
- **The website won't guess race or gender**, even though DeepFace can try. Those guesses are often wrong, and it isn't okay to label people that way.
