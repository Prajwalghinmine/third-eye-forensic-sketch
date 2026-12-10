"""Third Eye - Forensic Face Sketch Construction and Recognition System.

Entry point:  streamlit run app.py

Routing (role-based, via st.navigation):
  * no users yet      -> one-time administrator setup
  * not signed in     -> login (password + e-mailed OTP)
  * officer           -> investigation pages + records (read-only)
  * admin             -> everything, plus user management, audit log, system
"""

from __future__ import annotations

import streamlit as st

from third_eye.config import get_settings
from third_eye.db import init_db
from third_eye.logging_setup import configure_logging
from third_eye.services import user_service
from third_eye.ui import session
from third_eye.ui.theme import apply_theme, badge

settings = get_settings()
st.set_page_config(
    page_title=f"{settings.app_name} · Forensic Sketch & Recognition",
    page_icon=str(settings.favicon_path) if settings.favicon_path.exists() else "👁️",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource
def _bootstrap() -> bool:
    """Runs once per server process."""
    configure_logging()
    init_db()
    return True


_bootstrap()
apply_theme()

if settings.logo_path.exists():
    st.logo(str(settings.logo_path), size="large")

if user_service.count_users() == 0:
    navigation = st.navigation([st.Page("views/setup.py", title="Initial setup", icon=":material/admin_panel_settings:")])
else:
    user = session.current_user()
    if user is None:
        navigation = st.navigation([st.Page("views/login.py", title="Sign in", icon=":material/login:")],
                                   position="hidden")
    else:
        pages = {
            "Investigation": [
                st.Page("views/dashboard.py", title="Dashboard", icon=":material/dashboard:", default=True),
                st.Page("views/sketch_studio.py", title="Sketch Studio", icon=":material/draw:"),
                st.Page("views/ai_sketch.py", title="AI Sketch (Hugging Face)", icon=":material/auto_awesome:"),
                st.Page("views/identify.py", title="Identify Suspect", icon=":material/person_search:"),
                st.Page("views/sketches.py", title="Saved Sketches", icon=":material/photo_library:"),
            ],
            "Records": [
                st.Page("views/records.py", title="Criminal Records", icon=":material/folder_shared:"),
            ],
        }
        if user.is_admin:
            pages["Administration"] = [
                st.Page("views/admin_users.py", title="User Management", icon=":material/manage_accounts:"),
                st.Page("views/audit_log.py", title="Audit Log", icon=":material/policy:"),
                st.Page("views/system.py", title="Cloud & System", icon=":material/cloud:"),
            ]
        pages["Account"] = [st.Page("views/account.py", title="My Account", icon=":material/person:")]
        navigation = st.navigation(pages)

        with st.sidebar:
            st.markdown(f"**{user.full_name}**")
            st.caption(user.email)
            st.markdown(badge(user.role, user.role), unsafe_allow_html=True)
            if st.button("Sign out", icon=":material/logout:", width="stretch"):
                session.logout()
                st.rerun()
            st.caption(f"{settings.app_name} v{settings.app_version}")

session.sync_cookie()
navigation.run()
