"""SQLite persistence layer: connection handling and schema.

SQLite was chosen because the original design (project report, section 3.4)
specifies it, it needs no separate server, and it is more than fast enough for
a departmental records database of tens of thousands of entries.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from third_eye.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    email            TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    full_name        TEXT    NOT NULL,
    role             TEXT    NOT NULL CHECK (role IN ('admin', 'officer')),
    password_hash    TEXT    NOT NULL,
    is_active        INTEGER NOT NULL DEFAULT 1,
    failed_attempts  INTEGER NOT NULL DEFAULT 0,
    locked_until     TEXT,
    last_login_at    TEXT,
    created_at       TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS otp_codes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    code_hash   TEXT    NOT NULL,
    expires_at  TEXT    NOT NULL,
    attempts    INTEGER NOT NULL DEFAULT 0,
    consumed    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT    PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT    NOT NULL,
    last_seen   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS records (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    record_code   TEXT    NOT NULL UNIQUE,
    full_name     TEXT    NOT NULL,
    alias         TEXT,
    gender        TEXT,
    age           INTEGER,
    crime         TEXT,
    status        TEXT    NOT NULL DEFAULT 'wanted',
    description   TEXT,
    photo_path    TEXT    NOT NULL,
    aws_face_id   TEXT,
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TEXT    NOT NULL,
    updated_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS record_features (
    record_id     INTEGER PRIMARY KEY REFERENCES records(id) ON DELETE CASCADE,
    face_found    INTEGER NOT NULL,
    deep_photo    BLOB    NOT NULL,
    deep_sketch   BLOB    NOT NULL,
    hog           BLOB    NOT NULL,
    lbp           BLOB    NOT NULL,
    updated_at    TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS sketches (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    title        TEXT    NOT NULL,
    kind         TEXT    NOT NULL CHECK (kind IN ('composite', 'ai', 'upload')),
    image_path   TEXT    NOT NULL,
    layers_json  TEXT,
    created_by   INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at   TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT    NOT NULL,
    user_id     INTEGER,
    user_email  TEXT,
    action      TEXT    NOT NULL,
    detail      TEXT
);

CREATE INDEX IF NOT EXISTS idx_records_name ON records(full_name);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
CREATE INDEX IF NOT EXISTS idx_otp_user ON otp_codes(user_id);
"""


def utc_now() -> str:
    """Current UTC time as an ISO-8601 string (seconds precision)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def parse_ts(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _db_path(path: Path | None) -> Path:
    return path or get_settings().db_path


@contextmanager
def connect(path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, always close."""
    conn = sqlite3.connect(_db_path(path), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(path: Path | None = None) -> None:
    """Create all tables if they do not exist (idempotent)."""
    with connect(path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
