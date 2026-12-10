"""The signed-in user's own profile and password."""

import streamlit as st

from third_eye.services import user_service
from third_eye.services.user_service import UserError
from third_eye.ui import session
from third_eye.ui.theme import page_header

user = session.require_user()
page_header("My Account", "", "👤")

c1, c2 = st.columns(2, gap="large")
with c1, st.container(border=True):
    st.markdown(f"**{user.full_name}**")
    st.caption(user.email)
    st.caption(f"Role: {user.role} · member since {user.created_at[:10]} · last sign-in {(user.last_login_at or '')[:16]}")

with c2, st.container(border=True):
    st.markdown("##### Change password")
    with st.form("change_password", clear_on_submit=True, border=False):
        current = st.text_input("Current password", type="password")
        new = st.text_input("New password", type="password")
        confirm = st.text_input("Confirm new password", type="password")
        if st.form_submit_button("Update password", type="primary"):
            if new != confirm:
                st.error("New passwords do not match.")
            else:
                try:
                    user_service.change_own_password(user, current, new)
                    st.success("Password updated.")
                except UserError as exc:
                    st.error(str(exc))
