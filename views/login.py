"""Two-step sign-in: password, then a one-time code sent by e-mail."""

import streamlit as st

from third_eye.config import get_settings
from third_eye.services import user_service
from third_eye.ui import session

settings = get_settings()

_, center, _ = st.columns([1, 1.3, 1])
with center:
    if settings.logo_path.exists():
        st.image(str(settings.logo_path), width=96)
    st.markdown("## Third Eye")
    st.caption("Forensic Face Sketch Construction & Recognition · Authorised personnel only")

    if (notice := session.pop_notice()) is not None:
        st.info(notice)

    pending = session.pending_user()
    if pending is None:
        with st.form("login", border=True):
            st.markdown("#### Step 1 of 2 · Credentials")
            email = st.text_input("E-mail")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Continue", type="primary", width="stretch")
        if submitted:
            result = user_service.authenticate(email, password)
            if result.ok and result.user:
                with st.spinner("Sending verification code..."):
                    session.begin_second_factor(result.user)
                st.rerun()
            else:
                st.error(result.message)
    else:
        with st.form("otp", border=True):
            st.markdown("#### Step 2 of 2 · Verification code")
            if session.dev_code():
                st.markdown(
                    "<div class='te-dev-otp'><b>Development mode</b> - SMTP is not configured, so the code is shown "
                    f"here instead of being e-mailed:<br/><code>{session.dev_code()}</code></div>",
                    unsafe_allow_html=True,
                )
            else:
                st.caption(f"A 6-digit code was sent to {pending.email}. It expires in "
                           f"{settings.otp_ttl_seconds // 60} minutes.")
            code = st.text_input("6-digit code", max_chars=6)
            verify = st.form_submit_button("Verify and sign in", type="primary", width="stretch")
        col1, col2 = st.columns(2)
        if col1.button("Send a new code", width="stretch"):
            session.begin_second_factor(pending)
            st.rerun()
        if col2.button("Use another account", width="stretch"):
            session.cancel_login()
            st.rerun()
        if verify:
            result = user_service.complete_login(pending, code)
            if result.ok and result.user:
                session.finish_login(result.user)
                st.rerun()
            else:
                st.error(result.message)
