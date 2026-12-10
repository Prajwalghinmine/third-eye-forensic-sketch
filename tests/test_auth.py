from datetime import datetime, timedelta, timezone

import pytest

from third_eye.db import connect
from third_eye.security.passwords import hash_password, validate_password_strength, verify_password
from third_eye.services import user_service
from third_eye.services.user_service import UserError

GOOD = "Secret123"


def test_password_hash_roundtrip():
    stored = hash_password(GOOD)
    assert stored.startswith("scrypt$")
    assert verify_password(GOOD, stored)
    assert not verify_password("secret123", stored)
    assert hash_password(GOOD) != stored  # random salt
    assert not verify_password(GOOD, "garbage")


@pytest.mark.parametrize("password,ok", [("short1", False), ("lettersonly", False), ("12345678", False),
                                         ("Abcdefg1", True)])
def test_password_strength(password, ok):
    assert (validate_password_strength(password) is None) is ok


def test_create_user_validation(fresh_db):
    user_service.create_user("Admin@Police.gov", "Asha Rao", GOOD, "admin")
    with pytest.raises(UserError):
        user_service.create_user("admin@police.gov", "Dup", GOOD)  # case-insensitive duplicate
    with pytest.raises(UserError):
        user_service.create_user("not-an-email", "X Y", GOOD)
    with pytest.raises(UserError):
        user_service.create_user("a@b.co", "X Y", "weak")
    assert user_service.count_users() == 1


def test_full_two_step_login(fresh_db):
    user_service.create_user("officer@police.gov", "Ravi K", GOOD)
    assert not user_service.authenticate("officer@police.gov", "wrong").ok
    result = user_service.authenticate("OFFICER@police.gov", GOOD)
    assert result.ok and result.user
    delivery = user_service.start_second_factor(result.user)
    assert not delivery.emailed and delivery.dev_code and len(delivery.dev_code) == 6
    assert not user_service.complete_login(result.user, "000000" if delivery.dev_code != "000000" else "111111").ok
    final = user_service.complete_login(result.user, delivery.dev_code)
    assert final.ok and final.user.last_login_at
    assert not user_service.complete_login(result.user, delivery.dev_code).ok  # single use


def test_otp_expiry_and_attempt_limit(fresh_db):
    user = user_service.create_user("o@police.gov", "O P", GOOD)
    code = user_service.start_second_factor(user).dev_code
    with connect() as conn:
        past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        conn.execute("UPDATE otp_codes SET expires_at = ?", (past,))
    assert "expired" in user_service.complete_login(user, code).message

    code = user_service.start_second_factor(user).dev_code
    wrong = "123456" if code != "123456" else "654321"
    for _ in range(5):
        user_service.complete_login(user, wrong)
    assert not user_service.complete_login(user, code).ok  # locked after 5 wrong tries


def test_new_code_invalidates_old(fresh_db):
    user = user_service.create_user("o@police.gov", "O P", GOOD)
    first = user_service.start_second_factor(user).dev_code
    second = user_service.start_second_factor(user).dev_code
    if first != second:
        assert not user_service.complete_login(user, first).ok
    assert user_service.complete_login(user, second).ok


def test_lockout_after_repeated_failures(fresh_db):
    user_service.create_user("o@police.gov", "O P", GOOD)
    for _ in range(5):
        user_service.authenticate("o@police.gov", "nope")
    locked = user_service.authenticate("o@police.gov", GOOD)
    assert not locked.ok and "locked" in locked.message


def test_disabled_account_cannot_sign_in(fresh_db):
    admin = user_service.create_user("a@police.gov", "A D", GOOD, "admin")
    officer = user_service.create_user("o@police.gov", "O P", GOOD)
    user_service.update_user(officer.id, is_active=False, actor=admin)
    assert "disabled" in user_service.authenticate("o@police.gov", GOOD).message


def test_last_admin_is_protected(fresh_db):
    admin = user_service.create_user("a@police.gov", "A D", GOOD, "admin")
    other = user_service.create_user("b@police.gov", "B D", GOOD, "officer")
    with pytest.raises(UserError):
        user_service.update_user(admin.id, role="officer", actor=admin)  # cannot demote self
    with pytest.raises(UserError):
        user_service.update_user(admin.id, is_active=False, actor=other)  # would leave no admin
    assert user_service.get_user(admin.id).is_admin


def test_browser_sessions_expire_and_revoke(fresh_db):
    admin = user_service.create_user("a@police.gov", "A D", GOOD, "admin")
    officer = user_service.create_user("o@police.gov", "O P", GOOD)
    token = user_service.create_session(officer)
    assert user_service.resolve_session(token).id == officer.id
    assert user_service.resolve_session("forged-token") is None

    with connect() as conn:  # idle for longer than the timeout
        conn.execute("UPDATE sessions SET last_seen = ?",
                     ((datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(),))
    assert user_service.resolve_session(token) is None

    token = user_service.create_session(officer)
    user_service.update_user(officer.id, is_active=False, actor=admin)  # deactivation signs out
    assert user_service.resolve_session(token) is None

    token = user_service.create_session(admin)
    user_service.revoke_session(token)
    assert user_service.resolve_session(token) is None
    with connect() as conn:
        stored = conn.execute("SELECT token_hash FROM sessions").fetchall()
    assert all(row[0] != token for row in stored)  # only hashes are stored
