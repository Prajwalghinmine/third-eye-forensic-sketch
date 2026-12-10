"""Login state, role checks and session persistence for Streamlit.

Streamlit keeps `st.session_state` per browser tab on the server, which is lost
on a page refresh. To survive refreshes, a random session token is stored in a
`SameSite=Strict` cookie; the server keeps only its hash (table `sessions`)
and enforces the idle timeout, sign-out and account deactivation on it.
"""

from __future__ import annotations

import json

import streamlit as st
import streamlit.components.v1 as components

from third_eye.config import get_settings
from third_eye.models import User
from third_eye.services import user_service
from third_eye.services.audit import record_event

COOKIE = "third_eye_session"
_TOKEN = "auth_token"
_PENDING = "auth_pending_user_id"
_DEV_CODE = "auth_dev_code"
_NOTICE = "auth_notice"
_COOKIE_ACTION = "auth_cookie_action"
_SIGNED_OUT = "auth_signed_out"  # cookies seen by this tab are stale after sign-out


def _token() -> str | None:
    if _TOKEN not in st.session_state and not st.session_state.get(_SIGNED_OUT):
        cookie = st.context.cookies.get(COOKIE)
        if cookie:
            st.session_state[_TOKEN] = cookie
    return st.session_state.get(_TOKEN)


def current_user() -> User | None:
    """The signed-in user (re-validated on every run, so revocations apply immediately)."""
    token = _token()
    if not token:
        return None
    user = user_service.resolve_session(token)
    if user is None:
        st.session_state.pop(_TOKEN, None)
        st.session_state[_COOKIE_ACTION] = "clear"
        st.session_state[_SIGNED_OUT] = True
        if not st.session_state.get(_NOTICE):
            st.session_state[_NOTICE] = "Your session has ended. Please sign in again."
    return user


def require_user() -> User:
    user = current_user()
    if user is None:
        st.rerun()
    assert user is not None
    return user


def require_admin() -> User:
    user = require_user()
    if not user.is_admin:
        st.error("This page is restricted to administrators.")
        st.stop()
    return user


# --------------------------------------------------------------------------- cookie handling

def sync_cookie() -> None:
    """Write or clear the session cookie in the browser when a change is pending.
    Must be called once per run (from app.py)."""
    action = st.session_state.pop(_COOKIE_ACTION, None)
    if action is None:
        return
    max_age = get_settings().session_timeout_minutes * 60 * 16  # server-side idle timeout still applies
    value = st.session_state.get(_TOKEN, "") if action == "set" else ""
    age = max_age if action == "set" else 0
    script = f"""
    <script>
      const secure = window.parent.location.protocol === "https:" ? "; Secure" : "";
      window.parent.document.cookie = {json.dumps(COOKIE)} + "=" + {json.dumps(value)}
        + "; Max-Age={age}; Path=/; SameSite=Strict" + secure;
    </script>"""
    components.html(script, height=0)


# --------------------------------------------------------------------------- login flow state

def pending_user() -> User | None:
    user_id = st.session_state.get(_PENDING)
    return user_service.get_user(user_id) if user_id else None


def begin_second_factor(user: User) -> None:
    delivery = user_service.start_second_factor(user)
    st.session_state[_PENDING] = user.id
    st.session_state[_DEV_CODE] = delivery.dev_code


def dev_code() -> str | None:
    return st.session_state.get(_DEV_CODE)


def cancel_login() -> None:
    for key in (_PENDING, _DEV_CODE):
        st.session_state.pop(key, None)


def finish_login(user: User) -> None:
    cancel_login()
    st.session_state.pop(_SIGNED_OUT, None)
    st.session_state[_TOKEN] = user_service.create_session(user)
    st.session_state[_COOKIE_ACTION] = "set"


def logout(reason: str | None = None) -> None:
    token = st.session_state.get(_TOKEN)
    user = user_service.resolve_session(token) if token else None
    user_service.revoke_session(token)
    if user:
        record_event("auth.logout", "", user)
    for key in list(st.session_state.keys()):
        del st.session_state[key]
    st.session_state[_COOKIE_ACTION] = "clear"
    st.session_state[_SIGNED_OUT] = True
    if reason:
        st.session_state[_NOTICE] = reason


def pop_notice() -> str | None:
    return st.session_state.pop(_NOTICE, None)
