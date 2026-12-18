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

## Body recognition: when your back is to the camera
A face only works when you face the camera. So the house also learns what the **rest of you** looks like:
1. Each time it recognizes a safe face, it finds that person's whole body in the same photo (**NanoDet**, which finds people) and turns it into a **body fingerprint** of 768 numbers (**Youtu ReID**). That's mostly your clothes, plus your shape.
2. Later, if the PIR sees motion and no face is showing, it compares each body it sees with the average of the safe people's body fingerprints.
3. A body counts as a safe person only if it's **close enough** (similarity above **0.75**) **in 2 photos**. Then there's no alarm, and the house stays armed, like with a safe face. The log says "Safe body (today's clothes)".

The rules that keep it safe:
- **Clothes change, so body fingerprints only last 12 hours.** After that, it has to see your face again. (Change it with `"body_hours"` in `config.json`.)
- **A face beats a body.** If a face is showing and it isn't a safe face, that body is never checked, and if it saw an unknown face during the check, a body can't stop the countdown.
- It needs your face first: on the Faces tab, each person says "🧍 body: learned 2 h ago", or "not yet".
- To switch it off, add `"body_recognition": false` to `config.json`.

**How well it works:** I tested it on Market-1501 (photos of 1,501 people from 6 cameras). Comparing photos from one camera with the average of 4 photos from another camera: at 0.75, **82%** of the same person's photos matched, and **0.03%** of strangers' photos did (3 in 10,000). Then, through the real code with up to 4 photos per check, it recognized the same person from a different camera **47 times out of 60**, and wrongly recognized a stranger **0 times out of 60**.

## Adding a safe face
![The Faces tab: safe faces, the engine choice and the comparison](images/website-faces.jpg)

On the **Faces** tab:
1. Type the person's name.
2. **Tick the box confirming they said yes.**
3. Have them look at the camera, alone and in good light, for 6 seconds.

It saves up to 12 fingerprints per person for each engine. More photos in different light make it more reliable, so add someone twice (day and evening) if it doesn't recognize them well.

## Privacy
- **Only add someone's face with their permission.** Talk it over with your parents.
- The Pi saves **fingerprints, not photos**, **encrypted** (AES-GCM), in `data/faces.bin`. Body fingerprints are kept there too, only for people already added with their yes, and are forgotten after 12 hours.
  - The key is in `data/faces.key`, readable only by your user.
  - The house must recognize faces even when nobody's signed in, so the key has to live on the Pi. The encryption protects the files if they're ever copied or shared by mistake.
- Snapshots from the camera are encrypted too. The last 20 are kept, and you can see them on the website, behind the house password.
- **Nothing is uploaded.** Phone alerts are text only.
- `data/` is never put on GitHub.
- Point the camera inside your home, not at the street or the neighbors.

## Honest limits
- **A photo of a safe person can fool a normal camera.** That's why a safe face only stops the alarm: the house stays armed and **the door still needs your code**.
- **While you're home and it's armed, the camera has to recognize you each time the PIR sees motion**: your face, or (from behind) your body, once it has seen your face that day. If it can't, the countdown runs: face it, or type the code. That's on purpose, so a stranger right behind you still sets off the alarm.
  - DeepFace can also try to spot photos and screens (**anti-spoofing**). Install PyTorch (`venv/bin/pip install torch`) and add `"anti_spoofing": true` to `config.json`.
- **A body is weaker proof than a face.** Someone wearing clothes very like yours, from behind, could be taken for you. That's why it needs 2 matching photos, only lasts 12 hours, and never overrules an unknown face. If that worries you, switch it off with `"body_recognition": false`.
- **Body recognition needs most of the body in view**, standing or walking. Sitting down, very close to the camera, or in the dark, it may not find a body at all.
- **It needs light**, and works best facing the camera. Glasses, hats and masks make it harder.
- **Twins and close relatives** can look alike to it too.
- **The website won't guess race or gender**, even though DeepFace can try. Those guesses are often wrong, and it isn't okay to label people that way.
