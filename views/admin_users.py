"""Administrator: create officers/admins, change roles, disable accounts, reset passwords."""

import pandas as pd
import streamlit as st

from third_eye.models import ROLES
from third_eye.services import user_service
from third_eye.services.user_service import UserError
from third_eye.ui import session
from third_eye.ui.theme import page_header

admin = session.require_admin()
page_header("User Management", "Only people with an account can sign in. Officers investigate; administrators "
            "also manage records, users and system settings.", "👥")

users = user_service.list_users()
frame = pd.DataFrame([{"Name": u.full_name, "E-mail": u.email, "Role": u.role,
                       "Active": u.is_active, "Last sign-in (UTC)": u.last_login_at or "never",
                       "Created (UTC)": u.created_at} for u in users])
st.dataframe(frame, hide_index=True, width="stretch")

add_col, edit_col = st.columns(2, gap="large")
with add_col, st.container(border=True):
    st.markdown("##### Add a user")
    with st.form("add_user", clear_on_submit=True, border=False):
        name = st.text_input("Full name")
        email = st.text_input("Official e-mail")
        role = st.selectbox("Role", ROLES, index=1)
        password = st.text_input("Temporary password", type="password",
                                 help="Share it securely; the user can change it under My Account.")
        if st.form_submit_button("Create user", type="primary"):
            try:
                created = user_service.create_user(email, name, password, role, actor=admin)
                st.success(f"Created {created.email} ({created.role}).")
                st.rerun()
            except UserError as exc:
                st.error(str(exc))

with edit_col, st.container(border=True):
    st.markdown("##### Edit a user")
    target = st.selectbox("User", users, format_func=lambda u: f"{u.full_name} · {u.email}")
    if target:
        c1, c2 = st.columns(2)
        new_role = c1.selectbox("Role", ROLES, index=ROLES.index(target.role), key=f"role_{target.id}")
        active = c2.toggle("Account active", value=target.is_active, key=f"active_{target.id}")
        if st.button("Apply changes", key=f"apply_{target.id}"):
            try:
                user_service.update_user(target.id, role=new_role, is_active=active, actor=admin)
                st.success("Updated.")
                st.rerun()
            except UserError as exc:
                st.error(str(exc))
        new_password = st.text_input("New password", type="password", key=f"pw_{target.id}")
        if st.button("Reset password", key=f"reset_{target.id}", disabled=not new_password):
            try:
                user_service.set_password(target.id, new_password, actor=admin)
                st.success("Password reset. Lock-out (if any) was cleared.")
            except UserError as exc:
                st.error(str(exc))
