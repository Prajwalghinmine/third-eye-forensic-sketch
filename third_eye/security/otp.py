"""One-time passwords for two-step verification (report section 3.1.2 / 5.2).

* 6-digit codes from a cryptographically secure RNG.
* Only a SHA-256 hash of the code is stored, never the code itself.
* Each code expires (default 5 minutes), is single-use, and allows a limited
  number of wrong guesses. Issuing a new code invalidates older ones.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from third_eye.config import get_settings
from third_eye.db import connect, utc_now


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


@dataclass(frozen=True)
class OtpCheck:
    ok: bool
    message: str


def issue_otp(user_id: int, db_path: Path | None = None) -> str:
    """Create a fresh OTP for the user and return the plain code for delivery."""
    settings = get_settings()
    code = generate_code()
    expires = datetime.now(timezone.utc) + timedelta(seconds=settings.otp_ttl_seconds)
    with connect(db_path) as conn:
        conn.execute("UPDATE otp_codes SET consumed = 1 WHERE user_id = ? AND consumed = 0", (user_id,))
        conn.execute(
            "INSERT INTO otp_codes (user_id, code_hash, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (user_id, _hash_code(code), expires.replace(microsecond=0).isoformat(), utc_now()),
        )
    return code


def verify_otp(user_id: int, code: str, db_path: Path | None = None) -> OtpCheck:
    """Check a submitted code against the user's latest active OTP."""
    settings = get_settings()
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM otp_codes WHERE user_id = ? AND consumed = 0 ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if row is None:
            return OtpCheck(False, "No active code. Please request a new one.")
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(timezone.utc):
            conn.execute("UPDATE otp_codes SET consumed = 1 WHERE id = ?", (row["id"],))
            return OtpCheck(False, "The code has expired. Please request a new one.")
        if row["attempts"] >= settings.otp_max_attempts:
            conn.execute("UPDATE otp_codes SET consumed = 1 WHERE id = ?", (row["id"],))
            return OtpCheck(False, "Too many wrong attempts. Please request a new code.")
        if not hmac.compare_digest(row["code_hash"], _hash_code(code.strip())):
            conn.execute("UPDATE otp_codes SET attempts = attempts + 1 WHERE id = ?", (row["id"],))
            remaining = settings.otp_max_attempts - row["attempts"] - 1
            return OtpCheck(False, f"Incorrect code. {max(remaining, 0)} attempt(s) left.")
        conn.execute("UPDATE otp_codes SET consumed = 1 WHERE id = ?", (row["id"],))
    return OtpCheck(True, "Verified.")
