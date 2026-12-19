# 3. Face recognition

## How it decides
![Disarmed, leaving, armed, checking, then a safe face or the alarm](images/security-flow.svg)

1. The alarm is armed and the **PIR** sees motion.
2. The **webcam** looks for faces for up to about 10 seconds, while the countdown runs. The webcam is **on all the time** (1280×720), so the check starts instantly with a picture that's already used to the room's light. The face models only run during a check (and the live view only while you're watching it), so the Pi isn't busy the rest of the time.
3. Each face becomes a **face fingerprint**: a list of numbers (an *embedding*). The same person's fingerprints are close together, and different people's are far apart.
4. The fingerprint is compared with every safe face. Closeness is measured by **cosine similarity** (1 = identical).
5. **Close enough** (above the engine's limit) means **a safe face**: the countdown stops, it says "Welcome home, Akshaj. The alarm stays on.", and the house **stays armed** with the door locked, watching for the next motion. **Every motion is checked**, even right after a safe face: if the camera sees you again, there's no alarm and it keeps going. So that it doesn't keep talking while you walk around, it only says "Motion detected." and "Welcome home" once a minute for the same person (change it with `"safe_face_greet_every"` in `config.json`, in seconds). **Not close enough, or no face**, means the countdown continues: type the code, or the alarm goes off.
   - A safe face seen **during the alarm** stops the siren and goes back to armed too, and your phone gets a second alert saying who it was.
   - To switch the alarm **off**, use your code (joystick or website).
6. **In the dark**, the floodlight turns on for the check, so the camera can see. "Dark" is the LDR **or** the camera itself (its picture's average brightness is under 90 out of 255). It also turns on when you add a face or press 🆚 Compare in the dark. And the ArcFace engine has a **night mode** for whatever light there is (below).

## The three engines
| | ArcFace (the main one) | DeepFace (the old main one) | OpenCV (the backup) |
|---|---|---|---|
| Finds faces with | **SCRFD-10G** | YuNet | YuNet |
| Recognizes faces with | **ArcFace R50** (512 numbers) | **Facenet512** (512 numbers) | **SFace** (128 numbers) |
| Night mode | **Yes**: cleans up dark photos first | No | No |
| Safe-face limit | similarity above **0.35** (measured, below) | above **0.70** (DeepFace's recommendation) | above **0.363** (OpenCV's recommendation) |
| Needs | ONNX Runtime + 190 MB of models | TensorFlow (64-bit OS) | Just OpenCV |

ArcFace's two models come from InsightFace's `buffalo_l` pack (`setup.sh` downloads it). If an engine isn't ready, it uses the next one. Pick the engine on the **Faces** tab. **🆚 Compare them** runs them all on the same photos: how long each took, and who each thought you were.

### Why ArcFace: the dark-room test
DeepFace (Facenet512) was much worse in the dark, so we tested all the engines the same way. We took 260 people's photos from **LFW** (a public set of face photos), used 3 normal photos of 200 of them as their "added faces", and made their other photos dark the way a webcam does: less light, so more grain (shot noise and sensor noise), the camera turning its brightness up as far as it can, then JPEG. The other 60 people were the strangers. Then: was each dark photo recognized as the right person, above the engine's line?

| Light (of a normal room) | Facenet512 (old) | SFace | ArcFace, no night mode | **ArcFace + night mode** |
|---|---|---|---|---|
| 100% | 73% | 99.8% | 99.8% | **99.5%** |
| 10% (dim) | 58% | 96% | 99.5% | **99.3%** |
| 3% (dark) | 7% | 40% | 65% | **93.7%** |
| 1% (very dark) | 0% | 0% | 0% | **25%** |
| 0.4% (nearly black) | 0% | 0% | 0% | 0% |

(The last column is the Pi's own `vision.py` code. The others are at a line that lets 1 in 10,000 strangers through. ArcFace's real line is 0.35: in about 240,000 stranger comparisons, **no stranger got through**; the closest got 0.33. At its 0.70 line, Facenet512 let 57 of them through.)

What made the difference:
- **Finding the face is the hard part in the dark**, not recognizing it. At 3% light, YuNet didn't find a third of the faces. **Night mode** first smooths away the grain (OpenCV's *non-local means* denoising), and **SCRFD** is a stronger face finder: together they found 99.3%.
- Just brightening a dark photo (we tried it first) made it **worse**: it brightens the grain too.
- **ArcFace** (trained on 600,000 people) recognized 98% of the dark faces that YuNet could find. SFace recognized 61% of the same faces.
- At 0.4% light there's nothing left to see, for any model. That's what the **floodlight** is for.

Speed: on a 4-core PC, ArcFace takes about 0.4 s per picture (0.6 s when it's dark, because of the cleaning). The Pi 5 is slower: press **🆚 Compare** to see its real time. A check looks for up to 10 seconds, so that's still several pictures.

Honest notes: these are famous people's photos made dark on a computer, not your room at night. Real dark rooms also have moving shadows and colored light, so test it at home. AdaFace (a model made for low-quality photos) might be even better, but using it means running code downloaded with the model, so we didn't.

### Lights switching off and on
When the lights change, a webcam takes a moment (about half a second) to turn its brightness up or down. So right after the lights go **off**, its pictures are much too dark, and right after they come **on**, they're washed out. We tested that too: the same LFW people, with the lights switching between on and off **every second**, and a pretend webcam that catches up the way a real one does.

| Lights | Checks that recognized the person | Strangers let in |
|---|---|---|
| On all the time | 99.2% | 0 of 40 |
| Switching every second (off = dark room) | **99.2%** | 0 of 40 |
| Switching every second (off = nearly black) | **99.2%** | 0 of 40 |
| Dark (3%) all the time | 95.8% | 0 of 40 |

Switching lights didn't change the result, for two reasons:
- **A check looks about 8 times** over 6 seconds, and only needs one good picture. One washed-out or black picture doesn't decide anything: a stranger's face has to fail the line in every picture, and a safe face only has to pass in one.
- **ArcFace copes with bad pictures**: it still recognized 94% of the washed-out ones and 84% of the too-dark ones.

And in real life, once the lights go off during a check, the camera notices within half a second and the **floodlight comes on and stays on** until the check is done.

I also tried evening out each picture's brightness (darkening washed-out ones, brightening dark ones), but it made no difference in this test, so it's not in the code.

**The live view** shows every picture, so one unsure picture could flash "unknown face" for a moment. Now a face in the same spot as someone it named in the last 3 seconds keeps the name, marked "(1 s ago)". That's only on the live view: the alarm's checks never do it.

### After updating: add your faces again
Face prints from one engine don't work with another, so after the update the **Faces** tab says who to add again. Type the same name and look at the camera for 6 seconds (their outfits and learned checks are kept). **Until everyone is added again, checks keep using the old engine**, so nobody who was a safe face yesterday sets the alarm off today.

## Body recognition: when your back is to the camera
A face only works when you face the camera. So the house also learns what the **rest of you** looks like:
1. Each time it recognizes a safe face, it finds that person's whole body in the same photo (**NanoDet**, which finds people) and turns it into a **body fingerprint** of 768 numbers (**Youtu ReID**). That's mostly your clothes, plus your shape.
2. It keeps those fingerprints as **outfits**: if you're wearing clothes it has seen you in before, they join that outfit; new clothes start a new outfit. It remembers your **10 most recent outfits**, each for **30 days** after it last saw your face in them.
3. Later, if the PIR sees motion and no face is showing, it compares each body it sees with every outfit of every safe person.
4. A body counts as a safe person only if it's **close enough** to one of their outfits (similarity above **0.75**) **in 2 photos**. Then there's no alarm, and the house stays armed, like with a safe face. The log says "Safe body (clothes it has seen you in)".

### Different clothes
**Clothes you've worn before work from behind**, even on another day. **Clothes it has never seen you in don't**, until it sees your face in them once: then it learns that outfit too. To teach it an outfit straight away, add your face again on the Faces tab (same name): that also saves what you're wearing.

So in new clothes, walking in with your back to the camera starts the countdown. **Turn round and face the camera**: it keeps looking until the countdown runs out (and while the alarm is going off), so your face stops it, and from then on it knows that outfit. (It stops looking after an unknown face or a fake one.)

Why it can't just ignore clothes: the body fingerprint is mostly clothes. Models that try to recognize people **in different clothes** (by body shape, hair, or the way they walk) exist, but in published tests they pick the right person only about half the time. For an alarm, that would mean false alarms, or worse, letting a stranger of your build through. Your face is the part that doesn't change, so that's what it learns new clothes from.

The rules that keep it safe:
- **Only 10 outfits, for 30 days.** Each outfit it remembers is one more thing a stranger could look like (tested below). Change them with `"body_outfits"` and `"body_days"` in `config.json`.
- **A face beats a body.** If a face is showing and it isn't a safe face, that body is never checked, and if it saw an unknown face during the check, a body can't stop the countdown.
- It needs your face first: on the Faces tab, each person says "🧍 3 outfits remembered (last seen 2 h ago)", or "no outfits yet".
- To switch it off, add `"body_recognition": false` to `config.json`.

**How well it works:** I tested it on Market-1501 (photos of 1,501 people from 6 cameras). Comparing photos from one camera with the average of 4 photos from another camera: at 0.75, **82%** of the same person's photos matched, and **0.03%** of strangers' photos did (3 in 10,000). Then, through the real code with up to 4 photos per check, it recognized the same person from a different camera **47 times out of 60**, and wrongly recognized a stranger **0 times out of 60**.

**With many outfits:** each saved outfit gives a stranger one more chance to match. Using 10 Market-1501 people as one person's 10 outfits: **0.3%** of strangers' photos matched one of the 10 (with 20 outfits, 0.8%; with 30, 1.1%). That's why it keeps 10. Through the real code, it recognized that person in any of their 10 outfits from other cameras **26 times out of 29**, and wrongly recognized a stranger **0 times out of 49**.

## Adding a safe face
![The Faces tab: safe faces, the engine choice and the comparison](images/website-faces.jpg)

On the **Faces** tab:
1. Type the person's name.
2. **Tick the box confirming they said yes.**
3. Have them look at the camera, alone and in good light, for 6 seconds.

It saves up to 12 fingerprints per person for each engine. More photos in different light make it more reliable, so add someone twice (day and evening) if it doesn't recognize them well.

### It gets better at recognizing you
The photos from adding a face are close-ups, straight on. The camera in the room sees you farther away, from the side, in other light, so a real check can score lower than you'd expect. So it also **learns from real checks**:
- When a check is **sure** it's you (at least 0.05 above the engine's limit), that fingerprint is kept too.
- When it says **unknown face** but it was really you, open the **Security** tab and press **✅ That was me** (it works for 30 minutes after the check). Only do this when you're sure: it teaches the house that face is safe.

It keeps the last 20 of these per person for each engine, on top of the ones from adding your face. The Faces tab shows how many it has learned. The limit itself is **not** lowered: that would let strangers through too.

## The live view
The **Security** tab shows what the camera sees, live, about twice a second, with boxes and names:
- **People**, and the name of anyone whose face it knows (green), or "unknown face" (red).
- **Things**: 80 kinds, like chairs, cups, phones, laptops, TVs, bags, books, dogs and cats (the COCO list), found by **YOLOX-S**. Under the picture, it lists what it sees: "I see: 1 person (Akshaj), 1 chair, 1 laptop".

It only works out the live view **while someone is watching it** (then stops 15 seconds after you leave the page), so it doesn't slow down the alarm the rest of the time. On a Pi 5, YOLOX takes a few tenths of a second per picture. If `object_detection_yolox_2022nov.onnx` isn't in `models/` (setup.sh downloads it), it uses the faster but less accurate NanoDet.

In `config.json`:
| Setting | What it does |
|---|---|
| `"camera_always_on": true` | Keep the webcam on (the website's **Turn the camera off** button changes this). Off, it only opens the camera for a check. |
| `"camera_size": [1280, 720]` | The camera's picture size |
| `"live_view": true` | `false` switches the live view off |
| `"live_model": "yolox"` | `"nanodet"` for the faster, less accurate model |
| `"live_sure": 0.45` | How sure it must be to show a thing (0 to 1) |
| `"live_every": 0.6` | Seconds between live pictures |

## Privacy
- **Only add someone's face with their permission.** Talk it over with your parents.
- The Pi saves **fingerprints, not photos**, **encrypted** (AES-GCM), in `data/faces.bin`. Body fingerprints (up to 10 outfits each) are kept there too, only for people already added with their yes, and each outfit is forgotten 30 days after it was last seen.
  - The key is in `data/faces.key`, readable only by your user.
  - The house must recognize faces even when nobody's signed in, so the key has to live on the Pi. The encryption protects the files if they're ever copied or shared by mistake.
- **The live view is never saved.** It's kept in memory only (the latest picture), and shown only behind the house password. The webcam's light stays on while the camera is on all the time: that's honest, and you can switch it off on the Security tab.
- Snapshots from the camera are encrypted too. The last 20 are kept, and you can see them on the website, behind the house password.
- **Nothing is uploaded.** Phone alerts are text only.
- `data/` is never put on GitHub.
- Point the camera inside your home, not at the street or the neighbors.

## Honest limits
- **A photo of a safe person can fool a normal camera.** That's why a safe face only stops the alarm: the house stays armed and **the door still needs your code**.
- **While you're home and it's armed, the camera has to recognize you each time the PIR sees motion**: your face, or (from behind) your body, in clothes it has seen you in. If it can't, the countdown runs: face it, or type the code. That's on purpose, so a stranger right behind you still sets off the alarm.
  - DeepFace can also try to spot photos and screens (**anti-spoofing**). Install PyTorch (`venv/bin/pip install torch`) and add `"anti_spoofing": true` to `config.json`.
- **A body is weaker proof than a face.** Someone wearing clothes very like yours, from behind, could be taken for you. That's why it needs 2 matching photos, keeps only 10 outfits for 30 days, and never overrules an unknown face. If that worries you, switch it off with `"body_recognition": false`.
- **Body recognition needs most of the body in view**, standing or walking. Sitting down, very close to the camera, or in the dark, it may not find a body at all.
- **It still needs some light.** Night mode helps a lot in a dim room, but in a nearly black room no camera model can see a face: that's what the floodlight is for. A normal webcam can't see in the dark; an infrared ("NoIR") camera with infrared lights could. It works best facing the camera. Glasses, hats and masks make it harder.
- **Anti-spoofing only works with the DeepFace engine.**
- **Twins and close relatives** can look alike to it too.
- **The live view's labels are guesses.** YOLOX is good, but it can miss small or half-hidden things, or call something by the wrong name. Only faces (and bodies) decide the alarm, never the object labels.
- **The website won't guess race or gender**, even though DeepFace can try. Those guesses are often wrong, and it isn't okay to label people that way.
