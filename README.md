# Third Eye — Forensic Face Sketch Construction & Recognition

A secure, role-based **web application** for police investigators. An officer
turns an eyewitness description into a **composite sketch**, either by
assembling facial features on a drag-and-drop canvas or with a **Hugging Face**
text-to-image model. The sketch is then **matched against a database of known
people**, using a local computer-vision engine and **AWS Rekognition**.

It is a full Python rebuild of the 7th-semester project, which was written in
Java/JavaFX. The full report is in the `mini project final year (7th sem) ...`
folder.

| | |
|---|---|
| Language | Python 3.11 only; no Java |
| UI | Streamlit multipage web app, with a custom HTML/JS canvas component |
| Vision | OpenCV YuNet (face detection) + SFace (deep embeddings) + HOG/LBP descriptors |
| Cloud | AWS S3 (photo storage) + Amazon Rekognition (face search) |
| Generative AI | Hugging Face Inference API (FLUX.1-schnell, text to sketch) |
| Data | SQLite in WAL mode, with foreign keys |
| Security | scrypt passwords, e-mail OTP two-step login, RBAC, lockout, idle timeout, audit log |
| Output | PDF identification report (fpdf2) |
| Tests | pytest, 34 tests, AWS mocked with botocore `Stubber` |

---

## Is this an application or a website?

It is a **web application**. One Python process (Streamlit) is the server.
Users open it in any browser and never install anything.

* **On your laptop:** run `run.bat` and open `http://localhost:8501`.
* **On the same Wi-Fi or police LAN:** other people open
  `http://<your-ip>:8501`. Windows Firewall must allow port 8501.
* **On the internet:** deploy on an AWS EC2 instance (or Streamlit Community
  Cloud or Docker) behind HTTPS. Everyone then uses one URL, for example
  `https://thirdeye.example.org`.

Nobody can register themselves. The **first person** to open a fresh install
creates the administrator account. After that, only an administrator can
create accounts.

## What each role can do

| Capability | Officer | Admin |
|---|:-:|:-:|
| Sign in with password + e-mail code, change own password | ✅ | ✅ |
| Dashboard: statistics, service health, recent activity | ✅ | ✅ |
| **Sketch Studio**: build composites (drag, resize, rotate, swap features), save, download PNG | ✅ | ✅ |
| **AI Sketch**: describe a suspect and generate a pencil sketch with Hugging Face | ✅ | ✅ |
| **Identify Suspect**: search a sketch or photo with the local engine and/or AWS, download the PDF report | ✅ | ✅ |
| Saved sketches: browse, re-open in the studio, identify | ✅ | ✅ |
| Criminal records: search and view, **add** new records (photo is enrolled automatically) | ✅ | ✅ |
| **Edit / delete** records, delete saved sketches | | ✅ |
| **User management**: create officers or admins, change role, disable account, reset password | | ✅ |
| **Audit log**: every login, search and data change, filterable, CSV export | | ✅ |
| **Cloud & System**: check AWS and HF status, create the Rekognition collection, index all records to AWS, rebuild local features | | ✅ |

The app has built-in safeguards. An admin cannot demote or disable themselves,
and the system always keeps at least one active admin. Disabling a user or
resetting their password signs that user out at once.

---

## How it works

```
 Eyewitness description
        │
        ├──► Sketch Studio (canvas)      ─┐
        └──► AI Sketch (Hugging Face)    ─┤  composite sketch (PNG)
                                          ▼
                              Identify Suspect
                     ┌────────────────┴────────────────┐
              Local engine                      AWS Rekognition
   YuNet detect → align → SFace embedding     S3 photo + IndexFaces
   + HOG + LBP texture, sketch-aware fusion   SearchFacesByImage
                     └────────────────┬────────────────┘
                     Ranked candidates (records DB) → PDF report
```

### 1. Sketch construction
* **Feature library:** 88 transparent PNG features in 9 categories:
  head, hair, eyebrows, eyes, nose, lips, moustache/beard, ears, neck. They
  are stored in `assets/elements/`.
* **Canvas:** a custom Streamlit component (`third_eye/ui/sketch_canvas`).
  * Drag a feature to move it.
  * The blue corner handle resizes (aspect ratio locked).
  * The orange handle rotates (hold Shift to snap to 15°).
  * Arrow keys nudge, and Delete removes the feature.
  * Clicks are hit-tested on the actual pixels, so the hair layer does not
    block the eyes under it.
* **Layering:** each category has a fixed z-order, so the eyes always sit
  above the head and the hair sits on top. Picking a new nose *swaps* the
  old one and keeps its position.
* **Rendering:** the server re-renders the final image with Pillow
  (`vision/composer.py`) from the layer JSON. The saved PNG therefore does
  not depend on the browser, and a saved sketch can be re-opened for editing.

### 2. AI sketch generation (Hugging Face)
`cloud/huggingface_sketch.py` builds a forensic prompt from the description
form. The form covers gender, age, face shape, hair, eyes, nose, scars and
similar details. The prompt goes to `InferenceClient.text_to_image`; the
default model is `black-forest-labs/FLUX.1-schnell`, set by `HF_MODEL`. The
result is converted to a graphite-pencil look and can be saved, downloaded,
or sent straight to identification. The seed is shown, so a sketch can be
reproduced.

### 3. Recognition: local engine (works offline, free)
`vision/matcher.py` combines three signals:

| Signal | What it captures | Why |
|---|---|---|
| **SFace embedding** (128-d), after YuNet detection and 5-landmark alignment | identity | strong on photos |
| **HOG** (gradient orientation) | shape and outline of features | survives the photo→sketch gap |
| **LBP grid histograms** | local texture / tone layout | robust to lighting |

*Sketch-aware fusion*:
* If the query looks like a sketch (low colour saturation, bright
  background), each gallery photo is also compared in its *sketchified*
  (pencil-filter) form. The photo is brought into the sketch domain, the idea
  behind Tang & Wang's photo-sketch synthesis.
* Each raw score is calibrated to 0–1.
* The scores are fused: 55/30/15 when landmarks are found; 30/45/25 when no
  face is detected and the whole crop is used.
* Results are ranked; candidates above `MATCH_THRESHOLD` (default 0.65) are
  marked *Possible match*.

### 4. Recognition: AWS (cloud, scalable)
`cloud/aws_rekognition.py`:
* **Enrolment:** when a record is saved (and `ENABLE_AWS=true`):
  1. the photo is uploaded to **S3** (`records/<TE-code>.jpg`, AES-256
     server-side encryption);
  2. **Rekognition `IndexFaces`** adds the face to a collection, with the
     record code as `ExternalImageId`.
* **Search:** `SearchFacesByImage` returns similarity scores from 0 to 100,
  which are mapped back to records.
* **Delete:** deleting a record also deletes its face from the collection
  and its photo from S3.
* AWS failures are logged and shown to the user, but they never block the
  local workflow.

Minimum IAM policy for the app's user:
```json
{ "Version": "2012-10-17", "Statement": [
  { "Effect": "Allow", "Action": ["s3:PutObject","s3:GetObject","s3:DeleteObject"],
    "Resource": "arn:aws:s3:::YOUR_BUCKET/records/*" },
  { "Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": "arn:aws:s3:::YOUR_BUCKET" },
  { "Effect": "Allow", "Action": ["rekognition:CreateCollection","rekognition:DescribeCollection",
      "rekognition:IndexFaces","rekognition:SearchFacesByImage","rekognition:DeleteFaces"],
    "Resource": "*" } ] }
```

### 5. Security model
The original desktop version locked the app to one machine and used an OTP.
As a web app, that becomes:

* **Password storage:** scrypt with a per-user salt, from the Python
  standard library.
* **Two-step login:** a 6-digit code is e-mailed over SMTP STARTTLS.
  * Only its SHA-256 hash is stored.
  * It expires after 5 minutes, allows 5 attempts and works once.
  * If SMTP is not configured, the app runs in **development mode** and shows
    the code on screen.
* **Brute-force lockout:** 5 wrong passwords lock the account for 15 minutes.
* **Session cookie:** holds a random token, `SameSite=Strict`.
  * Only its hash is stored on the server.
  * It expires after 30 minutes idle.
  * It is revoked on sign-out, account disable and password reset.
* **Role checks** run on the server for every page and every action.
* **Audit log:** records every login, search, record change and admin action.
* **Uploads:** 10 MB limit, decoded and re-encoded (EXIF stripped); XSRF
  protection is on. Secrets live only in `.env`, which is git-ignored.

---

## Quick start (Windows)

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env        # then edit .env (all integrations are optional)
.\run.bat                     # opens http://localhost:8501
```

1. On first launch, create the **administrator** account.
2. Sign in. In development mode the e-mail code is shown on screen.
3. Add people under **Criminal Records**, or bulk-import a folder of photos
   (each file name becomes the person's name):
   ```powershell
   .venv\Scripts\python scripts\bulk_import.py "D:\photos" --status wanted --crime "Theft"
   ```
4. Build a sketch in **Sketch Studio**, then **Identify this sketch**.

### Demo data (optional)
To show the app as if it had been in use, load a set of **fictional** demo data:
* 12 criminal records, whose "photos" are composite faces built from the feature library (no real person);
* 7 eyewitness sketches;
* 3 officer accounts on the reserved `@thirdeye.demo` domain;
* about six weeks of logins and searches.

Every demo record says *Fictional demo profile*, and one command removes it all again, including from AWS:
```powershell
.venv\Scripts\python scripts\seed_demo.py            # add demo data
.venv\Scripts\python scripts\seed_demo.py --remove   # remove it
```

### Enabling the integrations (`.env`)
| Feature | Variables |
|---|---|
| AWS | `ENABLE_AWS=true`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `S3_BUCKET_NAME`, `REKOGNITION_COLLECTION_ID` |
| AWS setup | Then, as admin: **Cloud & System → Create collection → Index all records** |
| Hugging Face | `HF_API_KEY` (a free *read* token from huggingface.co/settings/tokens), optional `HF_MODEL` |
| E-mail codes | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_SENDER`. For Gmail, use a 16-character *app password* |

Restart the app after editing `.env`.

### Tests and evaluation
```powershell
.venv\Scripts\python -m pytest -q
.venv\Scripts\python scripts\evaluate.py D:\CUFS          # expects photos\ and sketches\ with matching file names
.venv\Scripts\python scripts\evaluate.py --synthetic      # self-check with generated composites
```
`evaluate.py` reports **rank-1 / rank-5 accuracy** and the landmark detection
rate. Use it to produce real numbers before quoting accuracy, for example on
the public CUHK Face Sketch database (CUFS).

---

## Project structure

```
app.py                     entry point: bootstrap, auth gate, role-based navigation
views/                     one file per page (setup, login, dashboard, sketch_studio, ai_sketch,
                           identify, sketches, records, admin_users, audit_log, system, account)
third_eye/
  config.py                typed settings from .env
  db.py                    SQLite schema + connection helper
  models.py                dataclasses: User, Record, MatchResult, SearchOutcome
  security/                passwords (scrypt), otp, mailer (SMTP)
  services/                business logic: users/sessions, records, sketches, recognition, report, audit
  vision/                  imaging, face_engine (YuNet/SFace), descriptors (HOG/LBP), matcher,
                           elements (feature library), composer (layer rendering)
  cloud/                   aws_rekognition.py, huggingface_sketch.py
  ui/                      session/auth state, theme, shared widgets, sketch_canvas component (HTML/JS)
assets/elements/           facial feature PNGs     assets/models/  YuNet + SFace ONNX models
scripts/                   bulk_import.py, evaluate.py, seed_demo.py (fictional demo data)
tests/                     pytest suite
data/                      runtime data (DB, photos, sketches, logs), git-ignored
```

## Limitations (honest notes)
* Sketch-to-photo matching is a hard research problem. Results are
  **investigative leads, not proof**, and the PDF report says so.
* The local engine has been checked only on a handful of images. Measure it
  on a real dataset with `scripts/evaluate.py` before quoting any accuracy.
* Rekognition is trained on photos. It may detect no face in a line-drawing
  sketch, so the local engine is the primary sketch matcher.
* SQLite and the local filesystem suit a single server. For multiple servers,
  move to PostgreSQL / RDS and keep photos in S3 only.
* The Hugging Face free tier has rate limits and cold starts. Generated
  faces are fictional and only reflect the description.

## Credits
Original concept and report: *Third Eye – Forensic Face Sketch Construction
and Recognition* (7th-semester mini project). Face models: OpenCV Zoo (YuNet,
SFace).
