"""Append-only audit trail of security-relevant and investigative actions."""

from __future__ import annotations

from pathlib import Path

from third_eye.db import connect, utc_now
from third_eye.logging_setup import get_logger
from third_eye.models import User

log = get_logger("audit")


def record_event(action: str, detail: str = "", user: User | None = None, *,
                 email: str | None = None, db_path: Path | None = None) -> None:
    """Write one audit entry. `email` is used when no User object exists (e.g. failed login)."""
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO audit_log (ts, user_id, user_email, action, detail) VALUES (?, ?, ?, ?, ?)",
            (utc_now(), user.id if user else None, user.email if user else email, action, detail),
        )
    log.info("AUDIT %s | %s | %s", action, user.email if user else email, detail)


def list_events(limit: int = 500, action: str | None = None, db_path: Path | None = None) -> list[dict]:
    query = "SELECT ts, user_email, action, detail FROM audit_log"
    params: tuple = ()
    if action:
        query += " WHERE action = ?"
        params = (action,)
    query += " ORDER BY id DESC LIMIT ?"
    with connect(db_path) as conn:
        return [dict(row) for row in conn.execute(query, (*params, limit)).fetchall()]


def distinct_actions(db_path: Path | None = None) -> list[str]:
    with connect(db_path) as conn:
        return [r[0] for r in conn.execute("SELECT DISTINCT action FROM audit_log ORDER BY action")]
