"""Criminal records: CRUD, photo storage, feature extraction and AWS sync."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from pathlib import Path

from third_eye.config import get_settings
from third_eye.db import connect, utc_now
from third_eye.logging_setup import get_logger
from third_eye.models import RECORD_STATUSES, Record, User
from third_eye.services.audit import record_event
from third_eye.vision.imaging import decode_image, encode_jpeg, limit_size
from third_eye.vision.matcher import GalleryFeatures, LocalRecognitionEngine

log = get_logger("records")

_EDITABLE = ("full_name", "alias", "gender", "age", "crime", "status", "description")


class RecordError(ValueError):
    """Invalid record request; message is safe to show."""


@dataclass(frozen=True)
class SaveResult:
    record: Record
    face_found: bool
    aws_message: str | None = None  # None when AWS is disabled


def _clean_fields(fields: dict) -> dict:
    data = {k: fields.get(k) for k in _EDITABLE}
    data["full_name"] = (data["full_name"] or "").strip()
    if len(data["full_name"]) < 2:
        raise RecordError("Full name is required.")
    data["status"] = data["status"] or "wanted"
    if data["status"] not in RECORD_STATUSES:
        raise RecordError("Invalid status.")
    if data["age"] in ("", None):
        data["age"] = None
    else:
        try:
            data["age"] = int(data["age"])
        except (TypeError, ValueError) as exc:
            raise RecordError("Age must be a number.") from exc
        if not 0 < data["age"] < 120:
            raise RecordError("Age must be between 1 and 119.")
    for key in ("alias", "gender", "crime", "description"):
        data[key] = (data[key] or "").strip() or None
    return data


def photo_file(record: Record) -> Path:
    return get_settings().data_dir / record.photo_path


# ----------------------------------------------------------------------------- queries

def get_record(record_id: int, db_path: Path | None = None) -> Record | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM records WHERE id = ?", (record_id,)).fetchone()
    return Record.from_row(row) if row else None


def get_record_by_code(code: str, db_path: Path | None = None) -> Record | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM records WHERE record_code = ?", (code,)).fetchone()
    return Record.from_row(row) if row else None


def list_records(search: str = "", status: str | None = None, db_path: Path | None = None) -> list[Record]:
    query, params = "SELECT * FROM records WHERE 1=1", []
    if search:
        like = f"%{search.strip()}%"
        query += " AND (full_name LIKE ? OR alias LIKE ? OR record_code LIKE ? OR crime LIKE ?)"
        params += [like, like, like, like]
    if status:
        query += " AND status = ?"
        params.append(status)
    query += " ORDER BY updated_at DESC"
    with connect(db_path) as conn:
        return [Record.from_row(r) for r in conn.execute(query, params)]


def gallery(db_path: Path | None = None) -> list[tuple[Record, GalleryFeatures]]:
    """All records with their stored recognition features (search input)."""
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT r.*, f.face_found, f.deep_photo, f.deep_sketch, f.hog, f.lbp "
            "FROM records r JOIN record_features f ON f.record_id = r.id"
        ).fetchall()
    return [(Record.from_row(r), GalleryFeatures.from_row(r)) for r in rows]


def stats(db_path: Path | None = None) -> dict:
    with connect(db_path) as conn:
        total = conn.execute("SELECT COUNT(*) FROM records").fetchone()[0]
        by_status = dict(conn.execute("SELECT status, COUNT(*) FROM records GROUP BY status").fetchall())
        on_aws = conn.execute("SELECT COUNT(*) FROM records WHERE aws_face_id IS NOT NULL").fetchone()[0]
        sketches = conn.execute("SELECT COUNT(*) FROM sketches").fetchone()[0]
        searches = conn.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'search.run'").fetchone()[0]
    return {"total": total, "by_status": by_status, "on_aws": on_aws, "sketches": sketches, "searches": searches}


# ----------------------------------------------------------------------------- AWS sync

def _sync_to_aws(record: Record, jpeg: bytes, db_path: Path | None) -> str | None:
    """Index the record in Rekognition when AWS is enabled. Never raises."""
    if not get_settings().aws_enabled:
        return None
    from third_eye.cloud.aws_rekognition import AwsError, get_aws_service

    try:
        service = get_aws_service()
        if record.aws_face_id:
            service.remove_record(record.record_code, record.aws_face_id)
        face_id = service.index_record(record.record_code, jpeg)
    except AwsError as exc:
        log.warning("AWS sync failed for %s: %s", record.record_code, exc)
        return f"Saved locally, but AWS indexing failed: {exc}"
    with connect(db_path) as conn:
        conn.execute("UPDATE records SET aws_face_id = ? WHERE id = ?", (face_id, record.id))
    return "Indexed in AWS Rekognition."


def sync_all_to_aws(actor: User | None = None, db_path: Path | None = None,
                    progress=None) -> tuple[int, list[str]]:
    """(Re-)index every record in Rekognition. Returns (ok_count, error_messages)."""
    records = list_records(db_path=db_path)
    ok, errors = 0, []
    for index, record in enumerate(records, start=1):
        message = _sync_to_aws(record, photo_file(record).read_bytes(), db_path)
        if message and message.startswith("Indexed"):
            ok += 1
        elif message:
            errors.append(f"{record.record_code}: {message}")
        if progress:
            progress(index / max(len(records), 1), record.record_code)
    record_event("aws.sync_all", f"{ok}/{len(records)} indexed", actor, db_path=db_path)
    return ok, errors


# ----------------------------------------------------------------------------- mutations

def _store_features(conn, record_id: int, features: GalleryFeatures) -> None:
    blobs = features.to_blobs()
    conn.execute(
        "INSERT INTO record_features (record_id, face_found, deep_photo, deep_sketch, hog, lbp, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(record_id) DO UPDATE SET face_found=excluded.face_found, "
        "deep_photo=excluded.deep_photo, deep_sketch=excluded.deep_sketch, hog=excluded.hog, lbp=excluded.lbp, "
        "updated_at=excluded.updated_at",
        (record_id, blobs["face_found"], blobs["deep_photo"], blobs["deep_sketch"], blobs["hog"], blobs["lbp"],
         utc_now()),
    )


def _prepare_photo(photo_bytes: bytes) -> tuple[bytes, GalleryFeatures]:
    image = limit_size(decode_image(photo_bytes), 1024)
    features = LocalRecognitionEngine().gallery_features(image)
    return encode_jpeg(image), features


def create_record(fields: dict, photo_bytes: bytes, actor: User | None = None,
                  db_path: Path | None = None) -> SaveResult:
    data = _clean_fields(fields)
    jpeg, features = _prepare_photo(photo_bytes)
    settings = get_settings()
    now = utc_now()
    temp_code = f"TMP-{uuid.uuid4().hex[:12]}"
    with connect(db_path) as conn:
        cursor = conn.execute(
            "INSERT INTO records (record_code, full_name, alias, gender, age, crime, status, description, "
            "photo_path, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (temp_code, data["full_name"], data["alias"], data["gender"], data["age"], data["crime"],
             data["status"], data["description"], "", actor.id if actor else None, now, now),
        )
        record_id = cursor.lastrowid
        code = f"TE-{record_id:05d}"
        relative = f"records/{code}.jpg"
        (settings.data_dir / relative).write_bytes(jpeg)
        conn.execute("UPDATE records SET record_code = ?, photo_path = ? WHERE id = ?", (code, relative, record_id))
        _store_features(conn, record_id, features)
    record = get_record(record_id, db_path)
    assert record is not None
    record_event("record.create", f"{code} {record.full_name}", actor, db_path=db_path)
    aws_message = _sync_to_aws(record, jpeg, db_path)
    return SaveResult(get_record(record_id, db_path) or record, features.face_found, aws_message)


def update_record(record_id: int, fields: dict, photo_bytes: bytes | None = None,
                  actor: User | None = None, db_path: Path | None = None) -> SaveResult:
    record = get_record(record_id, db_path)
    if record is None:
        raise RecordError("Record not found.")
    data = _clean_fields(fields)
    jpeg = features = None
    if photo_bytes:
        jpeg, features = _prepare_photo(photo_bytes)
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE records SET full_name=?, alias=?, gender=?, age=?, crime=?, status=?, description=?, "
            "updated_at=? WHERE id=?",
            (data["full_name"], data["alias"], data["gender"], data["age"], data["crime"], data["status"],
             data["description"], utc_now(), record_id),
        )
        if jpeg is not None and features is not None:
            photo_file(record).write_bytes(jpeg)
            _store_features(conn, record_id, features)
    record_event("record.update", record.record_code + (" (new photo)" if jpeg else ""), actor, db_path=db_path)
    updated = get_record(record_id, db_path)
    assert updated is not None
    aws_message = _sync_to_aws(updated, jpeg, db_path) if jpeg else None
    face_found = features.face_found if features else True
    return SaveResult(get_record(record_id, db_path) or updated, face_found, aws_message)


def delete_record(record_id: int, actor: User | None = None, db_path: Path | None = None) -> str | None:
    record = get_record(record_id, db_path)
    if record is None:
        raise RecordError("Record not found.")
    aws_message = None
    if get_settings().aws_enabled and record.aws_face_id:
        from third_eye.cloud.aws_rekognition import AwsError, get_aws_service

        try:
            get_aws_service().remove_record(record.record_code, record.aws_face_id)
        except AwsError as exc:
            aws_message = f"Removed locally, but AWS clean-up failed: {exc}"
    with connect(db_path) as conn:
        conn.execute("DELETE FROM records WHERE id = ?", (record_id,))
    photo_file(record).unlink(missing_ok=True)
    record_event("record.delete", f"{record.record_code} {record.full_name}", actor, db_path=db_path)
    return aws_message


def rebuild_features(actor: User | None = None, db_path: Path | None = None) -> int:
    """Recompute recognition features for all records (after a model/algorithm change)."""
    engine = LocalRecognitionEngine()
    count = 0
    for record in list_records(db_path=db_path):
        image = decode_image(photo_file(record).read_bytes())
        with connect(db_path) as conn:
            _store_features(conn, record.id, engine.gallery_features(image))
        count += 1
    record_event("record.rebuild_features", f"{count} records", actor, db_path=db_path)
    return count
