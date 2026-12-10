"""Fill the database with fictional demo data so the app can be demonstrated.

Creates officer accounts, criminal records whose "photos" are composite faces
built from the feature library (no real person's image is used), saved
sketches that resemble some of those records, and a few weeks of activity
(logins, searches) spread over the past days.

Every demo record says "Fictional demo profile" in its description, demo
accounts use the reserved @thirdeye.demo domain, and everything can be
removed again with --remove.

    python scripts/seed_demo.py            # add demo data (once)
    python scripts/seed_demo.py --remove   # delete all demo data (also from AWS)

The existing administrator account is used as the creator and is not changed.
"""

from __future__ import annotations

import argparse
import io
import random
import secrets
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from third_eye.db import connect, init_db  # noqa: E402
from third_eye.services import record_service, recognition_service, sketch_service, user_service  # noqa: E402
from third_eye.services.audit import record_event  # noqa: E402
from third_eye.vision.composer import add_or_replace, layers_to_json, render  # noqa: E402
from third_eye.vision.elements import list_elements  # noqa: E402

DEMO_DOMAIN = "@thirdeye.demo"
DEMO_NOTE = "Fictional demo profile."
SKETCH_TAG = "(demo)"
DAYS = 45

OFFICERS = [
    ("anita.kulkarni", "Insp. Anita Kulkarni"),
    ("rohit.deshmukh", "SI Rohit Deshmukh"),
    ("farhan.shaikh", "ASI Farhan Shaikh"),
]

# name, alias, gender, age, crime, status, description
PEOPLE = [
    ("Vikram Rathod", "Vicky", "male", 34, "Chain snatching", "wanted",
     "Operates on two-wheelers near bus stands; usually wears a dark cap."),
    ("Sunil Gaikwad", "Pappu", "male", 41, "House burglary", "arrested",
     "Targets locked flats during daytime; arrested after CCTV identification."),
    ("Imran Qureshi", None, "male", 29, "Mobile phone theft", "under investigation",
     "Linked to thefts at railway stations; scar above left eyebrow."),
    ("Meena Pawar", None, "female", 37, "Cheating / fraud", "wanted",
     "Posed as a bank agent to collect card details from senior citizens."),
    ("Rakesh Yadav", "Rocky", "male", 45, "Vehicle theft", "convicted",
     "Part of an inter-district two-wheeler theft ring."),
    ("Sameer Khan", None, "male", 23, "Assault", "released",
     "Released on bail; must report to the station every Monday."),
    ("Deepak Shinde", "Bunty", "male", 31, "ATM skimming", "wanted",
     "Installs skimming devices at unattended ATMs; travels between cities."),
    ("Kavita Joshi", None, "female", 26, "Missing person", "missing person",
     "Last seen near the central market wearing a blue kurta."),
    ("Arjun Patil", None, "male", 38, "Extortion", "under investigation",
     "Threatened shop owners for weekly payments; heavy build."),
    ("Nikhil More", "Nicks", "male", 27, "Cyber fraud", "wanted",
     "Runs fake job-offer websites; uses multiple SIM cards."),
    ("Ramesh Chavan", None, "male", 52, "Illegal liquor trade", "arrested",
     "Seized with 120 bottles of unlicensed liquor."),
    ("Salim Ansari", "Salu", "male", 33, "Robbery", "wanted",
     "Armed robbery at a petrol pump; moustache, medium height."),
]

SEARCH_NOTES = ["eyewitness at bus stand", "victim description", "CCTV still", "witness at market",
                "follow-up with complainant"]


def _pick(rng: random.Random, category: str) -> str:
    return rng.choice(list_elements(category)).asset_id


# Hairstyles in the library that suit each gender without hiding the eyes.
HAIR = {"male": ["hair/06", "hair/07", "hair/08", "hair/09", "hair/10", "hair/11"],
        "female": ["hair/05", "hair/12"]}


def _face(rng: random.Random, gender: str) -> list[str]:
    assets = [_pick(rng, c) for c in ("head", "eyes", "eyebrows", "nose", "lips", "neck")]
    assets.append(rng.choice(HAIR.get(gender, HAIR["male"])))
    if gender == "male" and rng.random() < 0.55:
        assets.append(_pick(rng, "facial_hair"))
    ear = _pick(rng, "ears")
    return assets + [ear, ear]


def _build(assets: list[str], jitter: random.Random | None = None):
    layers = []
    for asset in assets:
        layers, _ = add_or_replace(layers, asset)
    if jitter:  # an eyewitness sketch is never pixel-perfect
        for layer in layers:
            layer.x += jitter.uniform(-6, 6)
            layer.y += jitter.uniform(-5, 5)
    return layers


def _png(image) -> bytes:
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _spread(rng: random.Random, n: int) -> list[str]:
    now = datetime.now(timezone.utc)
    stamps = sorted(now - timedelta(days=rng.uniform(0.5, DAYS), hours=rng.uniform(0, 10)) for _ in range(n))
    return [s.isoformat() for s in stamps]


def seed() -> None:
    init_db()
    admin = next((u for u in user_service.list_users() if u.role == "admin" and u.is_active), None)
    if admin is None:
        sys.exit("Create the administrator account in the app first, then run this script.")
    if any(u.email.endswith(DEMO_DOMAIN) for u in user_service.list_users()):
        sys.exit("Demo data already exists. Run with --remove first to recreate it.")
    rng = random.Random(2026)
    with connect() as conn:
        first_audit = conn.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()[0]

    officers = []
    for handle, name in OFFICERS:  # random passwords: an admin can reset them in User Management
        password = secrets.token_urlsafe(12) + "7a"
        officers.append(user_service.create_user(handle + DEMO_DOMAIN, name, password, "officer", actor=admin))
    print(f"Created {len(officers)} officer accounts")

    faces, records = {}, []
    for person in PEOPLE:
        name, alias, gender, age, crime, status, description = person
        assets = _face(rng, gender)
        result = record_service.create_record(
            {"full_name": name, "alias": alias, "gender": gender, "age": age, "crime": crime,
             "status": status, "description": f"{description} {DEMO_NOTE}"},
            _png(render(_build(assets))), actor=rng.choice([admin, *officers]))
        faces[result.record.record_code] = assets
        records.append(result.record)
        aws = f" | AWS: {result.aws_message}" if result.aws_message else ""
        print(f"  {result.record.record_code} {name} (face found: {result.face_found}){aws}")

    # Eyewitness sketches: a record's face with one feature remembered differently.
    sketches = []
    for record in rng.sample(records, 7):
        assets = list(faces[record.record_code])
        swap = rng.choice(["nose", "lips", "eyebrows"])
        assets = [_pick(rng, swap) if a.startswith(swap + "/") else a for a in assets]
        layers = _build(assets, jitter=rng)
        officer = rng.choice(officers)
        title = f"{rng.choice(SEARCH_NOTES).capitalize()} - {record.crime.lower()} {SKETCH_TAG}"
        image = render(layers)
        sketch_service.save_sketch(image, title, "composite", layers_to_json(layers), actor=officer)
        sketches.append((image, officer))
    print(f"Saved {len(sketches)} composite sketches")

    for image, officer in sketches:
        record_event("auth.login", "two-step verification complete", officer)
        recognition_service.search(_png(image), ["local"], actor=officer, source="sketch studio")
    for officer in officers:
        record_event("auth.login", "two-step verification complete", officer)
    print(f"Ran {len(sketches)} identification searches")

    # Spread the activity over the past weeks so the dashboard and audit log look realistic.
    with connect() as conn:
        rows = conn.execute("SELECT id FROM audit_log WHERE id > ? ORDER BY id", (first_audit,)).fetchall()
        for (audit_id,), ts in zip(rows, _spread(rng, len(rows))):
            conn.execute("UPDATE audit_log SET ts = ? WHERE id = ?", (ts, audit_id))
        for record, ts in zip(records, _spread(rng, len(records))):
            conn.execute("UPDATE records SET created_at = ?, updated_at = ? WHERE id = ?", (ts, ts, record.id))
        demo_sketches = conn.execute("SELECT id FROM sketches WHERE title LIKE ? ORDER BY id",
                                     (f"%{SKETCH_TAG}",)).fetchall()
        for (sketch_id,), ts in zip(demo_sketches, _spread(rng, len(demo_sketches))):
            conn.execute("UPDATE sketches SET created_at = ? WHERE id = ?", (ts, sketch_id))
        for officer, ts in zip(officers, _spread(rng, len(officers))):
            conn.execute("UPDATE users SET created_at = ?, last_login_at = ? WHERE id = ?",
                         (_spread(rng, 1)[0], ts, officer.id))
    print("Done. Open the app to see the demo data.")


def remove() -> None:
    init_db()
    admin = next((u for u in user_service.list_users() if u.role == "admin"), None)
    demo_records = [r for r in record_service.list_records() if DEMO_NOTE in (r.description or "")]
    for record in demo_records:
        message = record_service.delete_record(record.id, actor=admin)
        if message:
            print(f"  {record.record_code}: {message}")
    demo_sketches = [s for s in sketch_service.list_sketches(limit=10_000) if s["title"].endswith(SKETCH_TAG)]
    for sketch in demo_sketches:
        sketch_service.delete_sketch(sketch["id"], actor=admin)
    with connect() as conn:
        ids = [row[0] for row in conn.execute("SELECT id FROM users WHERE email LIKE ?", (f"%{DEMO_DOMAIN}",))]
        for user_id in ids:
            conn.execute("DELETE FROM audit_log WHERE user_id = ?", (user_id,))
            conn.execute("UPDATE records SET created_by = NULL WHERE created_by = ?", (user_id,))
            conn.execute("UPDATE sketches SET created_by = NULL WHERE created_by = ?", (user_id,))
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        # Erase every log line about demo data (creation and this clean-up), keeping real activity.
        conn.execute("DELETE FROM audit_log WHERE user_email LIKE ? OR detail LIKE ? OR detail LIKE ?",
                     (f"%{DEMO_DOMAIN}", f"%{DEMO_DOMAIN}%", f"%{SKETCH_TAG}"))
        for name, *_ in PEOPLE:
            conn.execute("DELETE FROM audit_log WHERE action LIKE 'record.%' AND detail LIKE ?", (f"% {name}",))
        if conn.execute("SELECT COUNT(*) FROM records").fetchone()[0] == 0:  # restart numbering at TE-00001
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'records'")
    print(f"Removed {len(demo_records)} records, {len(demo_sketches)} sketches and {len(ids)} demo accounts.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--remove", action="store_true", help="delete all demo data")
    remove() if parser.parse_args().remove else seed()
