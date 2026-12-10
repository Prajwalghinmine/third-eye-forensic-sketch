"""One-time setup: create the first administrator account."""

import streamlit as st

from third_eye.services import user_service
from third_eye.ui.theme import page_header

page_header("Welcome to Third Eye", "No accounts exist yet. Create the first administrator to secure the system.",
            "👁️")

if user_service.count_users() > 0:  # someone finished setup in another tab
    st.rerun()

with st.form("setup_admin", border=True):
    full_name = st.text_input("Full name")
    email = st.text_input("Official e-mail (used for sign-in codes)")
    col1, col2 = st.columns(2)
    password = col1.text_input("Password", type="password", help="At least 8 characters with letters and digits.")
    confirm = col2.text_input("Confirm password", type="password")
    submitted = st.form_submit_button("Create administrator", type="primary")

if submitted:
    if password != confirm:
        st.error("Passwords do not match.")
    else:
        try:
            user_service.create_user(email, full_name, password, role="admin")
        except user_service.UserError as exc:
            st.error(str(exc))
        else:
            st.success("Administrator created. Redirecting to sign-in...")
            st.rerun()
