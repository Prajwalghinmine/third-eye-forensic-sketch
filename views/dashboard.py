"""Landing page: key numbers, quick actions and recent activity."""

import pandas as pd
import streamlit as st

from third_eye.config import get_settings
from third_eye.services import record_service
from third_eye.services.audit import list_events
from third_eye.ui import session
from third_eye.ui.theme import badge, page_header

user = session.require_user()
settings = get_settings()

page_header(f"Welcome, {user.full_name.split()[0]}", "Build a composite sketch from an eyewitness description, "
            "or identify a suspect from a sketch or photograph.", "👁️")

stats = record_service.stats()
c1, c2, c3, c4 = st.columns(4)
c1.metric("Criminal records", stats["total"])
c2.metric("Wanted", stats["by_status"].get("wanted", 0))
c3.metric("Saved sketches", stats["sketches"])
c4.metric("Searches run", stats["searches"])

st.markdown("#### Quick actions")
a1, a2, a3, a4 = st.columns(4)
if a1.button("Build a composite sketch", icon=":material/draw:", width="stretch", type="primary"):
    st.switch_page("views/sketch_studio.py")
if a2.button("Generate sketch from description", icon=":material/auto_awesome:", width="stretch"):
    st.switch_page("views/ai_sketch.py")
if a3.button("Identify from sketch / photo", icon=":material/person_search:", width="stretch"):
    st.switch_page("views/identify.py")
if a4.button("Browse criminal records", icon=":material/folder_shared:", width="stretch"):
    st.switch_page("views/records.py")

left, right = st.columns([1, 2])
with left:
    st.markdown("#### Services")
    st.markdown(f"Local recognition engine {badge('online', 'ok')}", unsafe_allow_html=True)
    st.markdown("AWS Rekognition " + (badge("enabled", "ok") if settings.aws_enabled else badge("disabled", "off")),
                unsafe_allow_html=True)
    st.markdown("Hugging Face AI sketch "
                + (badge("configured", "ok") if settings.hf_configured else badge("no token", "warn")),
                unsafe_allow_html=True)
    st.markdown("E-mail OTP delivery "
                + (badge("SMTP", "ok") if settings.smtp_configured else badge("dev mode", "warn")),
                unsafe_allow_html=True)
    if stats["total"] == 0:
        st.info("The records database is empty. "
                + ("Add records under **Criminal Records**." if user.is_admin else "Ask an administrator to add records."))
with right:
    st.markdown("#### Recent activity")
    events = list_events(limit=200)
    if not user.is_admin:
        events = [e for e in events if e["user_email"] == user.email]
    if events:
        frame = pd.DataFrame(events[:12]).rename(columns={"ts": "Time (UTC)", "user_email": "User",
                                                          "action": "Action", "detail": "Detail"})
        st.dataframe(frame, hide_index=True, width="stretch")
    else:
        st.caption("No activity yet.")
