"""User accounts and the two-step login flow.

Login flow (report section 4.1, adapted for the web):
1. `authenticate()` checks e-mail + password, with lock-out after repeated failures.
2. An OTP is issued and delivered by e-mail (`start_second_factor()`).
3. `complete_login()` verifies the OTP and returns the signed-in User.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from third_eye.config import get_settings
from third_eye.db import connect, utc_now
from third_eye.models import ROLES, User
from third_eye.security.mailer import send_otp_email
from third_eye.security.otp import issue_otp, verify_otp
from third_eye.security.passwords import hash_password, validate_password_strength, verify_password
from third_eye.services.audit import record_event

_EMAIL_RULE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class UserError(ValueError):
    """Raised for invalid user-management requests; message is safe to show."""


@dataclass(frozen=True)
class AuthResult:
    ok: bool
    message: str
    user: User | None = None


@dataclass(frozen=True)
class OtpDelivery:
    emailed: bool
    dev_code: str | None  # only set when SMTP is not configured (development mode)


# ----------------------------------------------------------------------------- queries

def count_users(db_path: Path | None = None) -> int:
    with connect(db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def get_user(user_id: int, db_path: Path | None = None) -> User | None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return User.from_row(row) if row else None


def list_users(db_path: Path | None = None) -> list[User]:
    with connect(db_path) as conn:
        return [User.from_row(r) for r in conn.execute("SELECT * FROM users ORDER BY created_at")]


# ----------------------------------------------------------------------------- management

def create_user(email: str, full_name: str, password: str, role: str = "officer",
                actor: User | None = None, db_path: Path | None = None) -> User:
    email = (email or "").strip().lower()
    full_name = (full_name or "").strip()
    if not _EMAIL_RULE.match(email):
        raise UserError("Enter a valid e-mail address.")
    if len(full_name) < 2:
        raise UserError("Enter the user's full name.")
    if role not in ROLES:
        raise UserError(f"Role must be one of: {', '.join(ROLES)}.")
    if (problem := validate_password_strength(password)) is not None:
        raise UserError(problem)
    with connect(db_path) as conn:
        if conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise UserError("A user with this e-mail already exists.")
        cursor = conn.execute(
            "INSERT INTO users (email, full_name, role, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (email, full_name, role, hash_password(password), utc_now()),
        )
        user_id = cursor.lastrowid
    record_event("user.create", f"{email} ({role})", actor, db_path=db_path)
    user = get_user(user_id, db_path)
    assert user is not None
    return user


def update_user(user_id: int, *, role: str | None = None, is_active: bool | None = None,
                actor: User | None = None, db_path: Path | None = None) -> None:
    target = get_user(user_id, db_path)
    if target is None:
        raise UserError("User not found.")
    if actor and actor.id == user_id and (is_active is False or (role and role != "admin")):
        raise UserError("You cannot deactivate or demote your own account.")
    if role is not None and role not in ROLES:
        raise UserError("Invalid role.")
    with connect(db_path) as conn:
        if role is not None:
            conn.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        if is_active is not None:
            conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (int(is_active), user_id))
            if not is_active:
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        admins = conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND is_active = 1").fetchone()[0]
        if admins == 0:
            raise UserError("At least one active administrator is required.")
    record_event("user.update", f"{target.email}: role={role} active={is_active}", actor, db_path=db_path)


def set_password(user_id: int, new_password: str, actor: User | None = None,
                 db_path: Path | None = None) -> None:
    if (problem := validate_password_strength(new_password)) is not None:
        raise UserError(problem)
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE users SET password_hash = ?, failed_attempts = 0, locked_until = NULL WHERE id = ?",
            (hash_password(new_password), user_id),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))  # sign out everywhere
    target = get_user(user_id, db_path)
    record_event("user.password_reset", target.email if target else str(user_id), actor, db_path=db_path)


def change_own_password(user: User, current: str, new_password: str, db_path: Path | None = None) -> None:
    with connect(db_path) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user.id,)).fetchone()
    if row is None or not verify_password(current, row["password_hash"]):
        raise UserError("Current password is incorrect.")
    set_password(user.id, new_password, actor=user, db_path=db_path)


# ----------------------------------------------------------------------------- login flow

def authenticate(email: str, password: str, db_path: Path | None = None) -> AuthResult:
    """Step 1 of login: verify credentials and apply brute-force lock-out."""
    settings = get_settings()
    email = (email or "").strip().lower()
    generic = "Invalid e-mail or password."
    now = datetime.now(timezone.utc)
    # Decide inside one transaction, write the audit entry after it commits
    # (SQLite allows a single writer, so nesting writes would dead-lock).
    audit: tuple[str, str] | None = None
    result: AuthResult
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            audit, result = ("auth.login_failed", "unknown account"), AuthResult(False, generic)
        elif not row["is_active"]:
            audit = ("auth.login_blocked", "account disabled")
            result = AuthResult(False, "This account is disabled. Contact your administrator.")
        elif row["locked_until"] and datetime.fromisoformat(row["locked_until"]) > now:
            audit = ("auth.login_blocked", "account locked")
            result = AuthResult(False, "Too many failed attempts. The account is temporarily locked.")
        elif not verify_password(password, row["password_hash"]):
            failures = row["failed_attempts"] + 1
            locked_until = None
            if failures >= settings.max_failed_logins:
                locked_until = (now + timedelta(minutes=settings.lockout_minutes)).replace(microsecond=0).isoformat()
                failures = 0
            conn.execute("UPDATE users SET failed_attempts = ?, locked_until = ? WHERE id = ?",
                         (failures, locked_until, row["id"]))
            audit = ("auth.login_failed", "wrong password" + (" - account locked" if locked_until else ""))
            result = AuthResult(False, generic)
        else:
            conn.execute("UPDATE users SET failed_attempts = 0, locked_until = NULL WHERE id = ?", (row["id"],))
            result = AuthResult(True, "Password accepted.", User.from_row(row))
    if audit:
        record_event(audit[0], audit[1], email=email, db_path=db_path)
    return result


def start_second_factor(user: User, db_path: Path | None = None) -> OtpDelivery:
    """Step 2 of login: issue an OTP and deliver it."""
    code = issue_otp(user.id, db_path)
    if send_otp_email(user.email, user.full_name, code):
        record_event("auth.otp_sent", "via e-mail", user, db_path=db_path)
        return OtpDelivery(emailed=True, dev_code=None)
    record_event("auth.otp_sent", "development delivery (SMTP not configured)", user, db_path=db_path)
    return OtpDelivery(emailed=False, dev_code=code)


def complete_login(user: User, code: str, db_path: Path | None = None) -> AuthResult:
    """Step 3 of login: verify the OTP."""
    check = verify_otp(user.id, code, db_path)
    if not check.ok:
        record_event("auth.otp_failed", check.message, user, db_path=db_path)
        return AuthResult(False, check.message)
    with connect(db_path) as conn:
        conn.execute("UPDATE users SET last_login_at = ? WHERE id = ?", (utc_now(), user.id))
    record_event("auth.login", "two-step verification complete", user, db_path=db_path)
    return AuthResult(True, "Signed in.", get_user(user.id, db_path))


# ----------------------------------------------------------------------------- browser sessions
# A random token is kept in a browser cookie so a page refresh does not sign the
# user out. Only its SHA-256 hash is stored; it expires after the idle timeout
# and is revoked on sign-out or when the account is disabled.

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(user: User, db_path: Path | None = None) -> str:
    token = secrets.token_urlsafe(32)
    now = utc_now()
    with connect(db_path) as conn:
        conn.execute("INSERT INTO sessions (token_hash, user_id, created_at, last_seen) VALUES (?, ?, ?, ?)",
                     (_token_hash(token), user.id, now, now))
    return token


def resolve_session(token: str, db_path: Path | None = None) -> User | None:
    """Return the user for a valid, non-idle session token and refresh its idle timer."""
    if not token:
        return None
    timeout = timedelta(minutes=get_settings().session_timeout_minutes)
    with connect(db_path) as conn:
        row = conn.execute("SELECT * FROM sessions WHERE token_hash = ?", (_token_hash(token),)).fetchone()
        if row is None:
            return None
        if datetime.fromisoformat(row["last_seen"]) + timeout < datetime.now(timezone.utc):
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (row["token_hash"],))
            return None
        conn.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (utc_now(), row["token_hash"]))
    user = get_user(row["user_id"], db_path)
    return user if user and user.is_active else None


def revoke_session(token: str | None, db_path: Path | None = None) -> None:
    if token:
        with connect(db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


def revoke_all_sessions(user_id: int, db_path: Path | None = None) -> None:
    with connect(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
