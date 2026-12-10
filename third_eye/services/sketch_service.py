"""Saved sketches (composites built in the studio, AI-generated, or uploaded)."""

from __future__ import annotations

import uuid
from pathlib import Path

from PIL import Image

from third_eye.config import get_settings
from third_eye.db import connect, utc_now
from third_eye.models import User
from third_eye.services.audit import record_event

KINDS = ("composite", "ai", "upload")


def save_sketch(image: Image.Image, title: str, kind: str, layers_json: str | None = None,
                actor: User | None = None, db_path: Path | None = None) -> int:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    title = (title or "").strip() or "Untitled sketch"
    relative = f"sketches/{uuid.uuid4().hex}.png"
    image.convert("RGB").save(get_settings().data_dir / relative, format="PNG")
    with connect(db_path) as conn:
        sketch_id = conn.execute(
            "INSERT INTO sketches (title, kind, image_path, layers_json, created_by, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (title, kind, relative, layers_json, actor.id if actor else None, utc_now()),
        ).lastrowid
    record_event("sketch.save", f"#{sketch_id} {kind}: {title}", actor, db_path=db_path)
    return int(sketch_id)


def list_sketches(limit: int = 60, db_path: Path | None = None) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT s.*, u.full_name AS author FROM sketches s LEFT JOIN users u ON u.id = s.created_by "
            "ORDER BY s.id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def sketch_path(sketch: dict) -> Path:
    return get_settings().data_dir / sketch["image_path"]


def delete_sketch(sketch_id: int, actor: User | None = None, db_path: Path | None = None) -> None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM sketches WHERE id = ?", (sketch_id,)).fetchone()
        if row is None:
            return
        conn.execute("DELETE FROM sketches WHERE id = ?", (sketch_id,))
    sketch_path(dict(row)).unlink(missing_ok=True)
    record_event("sketch.delete", f"#{sketch_id} {row['title']}", actor, db_path=db_path)
