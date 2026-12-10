# Third Eye — Project Information (learning & interview guide)

This file helps you **understand, demo and defend** the project. For how to
install and run it, see `README.md`.

---

## 1. Elevator pitch

**30 seconds:** "Third Eye is a forensic web application for police
investigators. An officer converts an eyewitness description into a composite
sketch, either on a drag-and-drop canvas of facial features or with a Hugging
Face text-to-image model. The sketch is then matched against a criminal
records database. Matching uses a local OpenCV pipeline (YuNet detection,
SFace embeddings and HOG/LBP texture features) alongside AWS Rekognition, with
photos stored in S3. The app is built in Python with Streamlit. It has
two-step login, role-based access, an audit trail and PDF reports, and it is
covered by pytest."

**Resume bullets:**
* Built **Third Eye**, a role-based forensic web app in **Python/Streamlit**.
  Officers create composite sketches on a custom **drag-resize-rotate canvas
  component (HTML/JS)** or generate them from text with **Hugging Face
  FLUX.1**.
* Designed a **sketch-to-photo matcher**: OpenCV **YuNet + SFace**
  embeddings fused with **HOG/LBP** descriptors and photo "sketchification".
  It is integrated with **AWS Rekognition and S3** for scalable cloud face
  search.
* Implemented production-grade security: **scrypt hashing, e-mail OTP 2FA,
  account lockout, hashed session tokens, RBAC and an append-only audit
  log**. Covered by **34 pytest tests**, with AWS mocked using botocore
  Stubber.

---

## 2. Demo script (3 minutes)

1. Run `run.bat` and open `http://localhost:8501`.
2. Sign in. Point out the **two-step code**: "in production this is
   e-mailed; here it is shown because SMTP is in development mode".
3. **Criminal Records → Add record**: upload a photo. "On save, the face is
   detected, aligned, and its features are stored. With AWS enabled the
   photo also goes to S3 and is indexed in Rekognition."
4. **Sketch Studio**: click *Starter face*, swap the nose, then drag, resize
   and rotate it. "Every feature is a layer with a fixed z-order. The final
   image is re-rendered on the server from the layer JSON."
5. **Identify this sketch**: show the ranked candidates, the score breakdown
   (deep / HOG / LBP) and the **PDF report**.
6. **AI Sketch**: fill the description form and click Generate (needs the HF
   token).
7. As admin: **Audit Log** ("every search is recorded: who, when, what"),
   **User Management**, and **Cloud & System**.

---

## 3. Architecture in one picture

```
Browser ──HTTP/WebSocket──► Streamlit server (app.py)
                               │  auth gate + role-based navigation
                               ▼
                        views/*.py  (pages: UI only)
                               │ call
                               ▼
                    third_eye/services/*  (business rules, audit, transactions)
                   ┌───────────┼──────────────┬───────────────┐
                   ▼           ▼              ▼               ▼
              db.py (SQLite)  vision/*      cloud/aws_*     cloud/huggingface_*
                             (OpenCV)      (S3+Rekognition) (Inference API)
```

The code is **layered**: pages never touch SQL or OpenCV directly, and
services hold all the rules. That is why the services can be tested without
a browser.

---

## 4. File-by-file guide

| File | What it does | What to say about it |
|---|---|---|
| `app.py` | Starts the app, creates the DB, decides which pages a user can see | "Single entry point; role-based `st.navigation`" |
| `third_eye/config.py` | Reads `.env` into a frozen `Settings` dataclass | "12-factor config; no secrets in code" |
| `third_eye/db.py` | SQLite schema (users, otp_codes, sessions, records, record_features, sketches, audit_log) | "WAL mode for concurrency, foreign keys, transactions via a context manager" |
| `security/passwords.py` | scrypt hash/verify, password policy | "Memory-hard KDF, constant-time compare" |
| `security/otp.py` | 6-digit codes: hashed, 5-min expiry, 5 attempts, single use | "Same idea as the original e-mail OTP, but hardened" |
| `security/mailer.py` | Sends the code over SMTP + STARTTLS | "Falls back to dev mode when not configured" |
| `services/user_service.py` | Accounts, login, lockout, 2-step login, browser sessions | "Business rules: always keep one admin, revoke sessions on disable" |
| `services/record_service.py` | Create/update/delete records; enrol features; sync to AWS | "Never fails the save if AWS is down; logs and reports instead" |
| `services/recognition_service.py` | Runs the selected engines and audits each search | "Strategy pattern: local and AWS engines behind one call" |
| `services/report_service.py` | Builds the PDF identification report | "Evidence trail with a disclaimer" |
| `services/audit.py` | Writes and reads the audit log | "Accountability, required for police software" |
| `vision/imaging.py` | Safe decoding, resizing, JPEG encoding, `sketchify`, `is_sketch_like` | "All uploads are re-encoded; EXIF orientation fixed" |
| `vision/face_engine.py` | YuNet detection (with upscale + CLAHE retry), alignment, SFace embedding | "ONNX models via OpenCV DNN; no TensorFlow needed" |
| `vision/descriptors.py` | HOG and LBP feature vectors | "Classic hand-crafted features that survive the sketch/photo gap" |
| `vision/matcher.py` | Score calibration + weighted fusion + ranking | "Explainable score breakdown per candidate" |
| `vision/elements.py` | Feature library: categories, default positions, layer order | |
| `vision/composer.py` | Layer model + Pillow renderer + JSON save/load | "Server-side rendering, so output is identical everywhere" |
| `ui/sketch_canvas/` | Custom Streamlit component: drag, resize, rotate, pixel hit-testing | "Bidirectional component protocol with event IDs for idempotency" |
| `ui/session.py` | Login state, cookie session, role checks | "Survives page refresh; idle timeout enforced on the server" |
| `cloud/aws_rekognition.py` | S3 upload, IndexFaces, SearchFacesByImage, DeleteFaces | "Clients are injectable, so tests use botocore Stubber" |
| `cloud/huggingface_sketch.py` | Description → prompt → FLUX image → pencil sketch | "Prompt engineering + clear error messages for 401/429/503" |
| `scripts/bulk_import.py` | Imports a folder of photos as records | |
| `scripts/seed_demo.py` | Adds (or removes) fictional demo records, sketches, officers and activity | "Synthetic, clearly labelled demo data; no real faces" |
| `scripts/evaluate.py` | Rank-1 / rank-5 accuracy on a photo+sketch dataset | "How I measure, instead of guessing, accuracy" |
| `tests/` | 34 tests: auth, sessions, composer, recognition, cloud (mocked), report | |

---

## 5. Libraries and why each was chosen

| Library | Used for | Why this one |
|---|---|---|
| **Streamlit** | Whole web UI | Pure Python, fast to build, multipage + auth-gated navigation |
| **OpenCV** (`opencv-python-headless` 4.14) | YuNet, SFace, HOG, CLAHE, image ops | Runs ONNX face models on CPU without TensorFlow/PyTorch |
| **NumPy** | Feature vectors, cosine similarity, LBP | |
| **Pillow** | Layer compositing, rotation, thumbnails | |
| **boto3** | AWS S3 + Rekognition | Official AWS SDK |
| **huggingface_hub** | `InferenceClient.text_to_image` | Official HF client; no GPU needed locally |
| **fpdf2** | PDF report | Pure Python, no system dependencies |
| **python-dotenv** | Loads `.env` | |
| **pandas** | Tables (audit log, users) + CSV export | |
| **pytest** | Tests | |
| `hashlib.scrypt`, `secrets`, `sqlite3`, `smtplib` | Security, DB, e-mail | Standard library: fewer dependencies to audit |

---

## 6. AWS explained (be ready for this)

* **S3 (Simple Storage Service):** object storage, where the record photos
  are kept as `records/TE-00012.jpg` with server-side AES-256 encryption.
  * Why: durable (11 nines), cheap, and shareable across servers.
* **Amazon Rekognition:** a managed face-recognition service.
  * **Collection:** a server-side index of face vectors. We create one called
    `third_eye_face_collection`.
  * **IndexFaces:** detects the face in an S3 image, stores its vector in the
    collection and returns a `FaceId`. We set `ExternalImageId` to the record
    code, so results map back to our database, and we save the `FaceId` in
    `records.aws_face_id`.
  * **SearchFacesByImage:** takes a query image and returns the most similar
    faces with *Similarity* from 0 to 100. We keep those above
    `AWS_MATCH_THRESHOLD`.
  * **DeleteFaces:** removes the face when a record is deleted. This matters
    for data protection.
* **IAM:** the app uses an IAM user with *least privilege*, limited to only
  the S3 and Rekognition actions it needs (policy in the README). Keys live
  only in `.env` and are never committed.
* **Cost:** Rekognition charges per image processed. New AWS accounts get a limited free tier (check current AWS pricing), which is
  enough for a demo.
* **Why both local and AWS?** The local engine works offline, is free and is
  tuned for sketches. AWS scales to millions of faces with no infrastructure.
  The officer chooses which engines to run.

## 7. Hugging Face explained

* **Hugging Face Hub** hosts open models. The **Inference API / Inference
  Providers** run a model on their servers and return the result over HTTPS,
  so no GPU is needed locally.
* We call `InferenceClient(token).text_to_image(prompt, model=..., width=768,
  height=1024, seed=...)`.
  * The default model is **FLUX.1-schnell** by Black Forest Labs, a fast
    diffusion model with good portraits in 4 steps.
* **Prompt engineering:** the form fields are turned into a forensic prompt
  ("police composite sketch, graphite pencil, front view, neutral expression,
  plain white background, male, about 30 years old, oval face, ..."). The
  output is then converted to grayscale pencil style so it looks like a
  composite.
* **Token:** a free *read* token from huggingface.co/settings/tokens, set as
  `HF_API_KEY` in `.env`.
* **Seed:** the same description with the same seed gives the same image.
  This makes a sketch reproducible, which matters as evidence.

## 8. Recognition maths (in simple words)

1. **Detect:** YuNet finds the face and 5 landmarks (eyes, nose, mouth
   corners). If it fails, the image is upscaled and contrast-equalised
   (CLAHE), then detection is tried again.
2. **Align:** the face is rotated and scaled so the eyes always land at the
   same pixel positions (112×112).
3. **Embed:** SFace turns the aligned face into a 128-number vector. The
   same person gives nearby vectors (cosine similarity).
4. **Texture:** HOG captures *edge directions*, the outlines a sketch artist
   draws. LBP captures *local patterns*.
5. **Domain gap:** a sketch is not a photo. So we also compare the sketch
   against a **sketchified** version of every gallery photo (grayscale →
   invert → blur → colour-dodge).
6. **Calibrate + fuse:** each raw similarity is mapped to 0–1 and the three
   are combined with weights. Deep features count more when landmarks were
   found, texture counts more when they were not.
7. **Rank:** results are sorted and the top 5 shown. A score of at least
   0.65 is labelled *Possible match*.

## 9. Mapping to the original 7th-semester report

| Original (Java) | This version (Python) |
|---|---|
| JavaFX desktop app | Streamlit web app (any browser) |
| Face sketch construction with drag-and-drop elements | Sketch Studio canvas with the same element sets, plus rotate, resize, swap |
| Sketch → photo matching | Local YuNet/SFace/HOG/LBP engine **and** AWS Rekognition |
| SQLite database | SQLite (WAL) with a normalised schema |
| Machine locking (MAC/IP) | Not meaningful for a web app; replaced by server-side sessions, two-step login, RBAC, lockout |
| E-mail OTP | Kept and hardened (hashed, expiring, attempt-limited) |
| — | **New:** Hugging Face AI sketch, audit log, PDF report, admin console, tests |

## 10. Likely interview questions

* **Why Streamlit and not Django/React?** It is fast to build and pure
  Python, so I could spend the time on vision and security. The layered
  design means a REST API (FastAPI) could replace the UI without touching
  the services.
* **How accurate is it?** Sketch-to-photo matching is an open research
  problem. I built `scripts/evaluate.py` to report rank-1 and rank-5
  accuracy on a dataset such as CUHK CUFS rather than claim a number. The
  app shows ranked leads, not verdicts.
* **How do you store passwords?** scrypt with a random salt, compared in
  constant time. OTPs and session tokens are stored only as SHA-256 hashes.
* **What if AWS is down?** Saves and searches continue with the local
  engine. The AWS error is logged and shown, and an admin can re-sync later
  with *Index all records*.
* **How would you scale it?** Move from SQLite to PostgreSQL/RDS, keep
  photos only in S3, run several app containers behind a load balancer, and
  use Rekognition (or a vector database) for search.
* **How did you test cloud code without paying?** botocore `Stubber`
  replays fake AWS responses, so the S3/Rekognition logic is tested offline.
* **Privacy / ethics?** Access is limited to accounts an admin creates.
  Every search is audited. Deleting a record also removes the face from
  Rekognition and the photo from S3. Results carry a "lead, not evidence"
  disclaimer.

## 11. Known limitations / future work
* Train or fine-tune a sketch–photo model (for example on CUFS/CUFSF) to
  close the domain gap.
* Use PostgreSQL + S3-only storage for multi-server deployment, plus Docker
  and CI.
* Add an HTTPS reverse proxy (nginx / AWS ALB) and SSO (Azure AD / Cognito)
  for real departments.
* Add sketch version history and case management (link sketches and
  searches to a case file).
* Measured on the fictional demo data: a demo sketch ranked its true record
  first (99.2%), but two wrong records also scored about 91%, because all demo
  faces come from the same feature library. The 0.65 threshold is therefore
  not a proven cut-off; fit it on a real labelled dataset.
* Raise the scrypt cost (2^14 today; OWASP recommends at least 2^17) or move
  to Argon2id.
