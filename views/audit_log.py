"""Administrator: review the audit trail (sign-ins, searches, record changes)."""

import pandas as pd
import streamlit as st

from third_eye.services.audit import distinct_actions, list_events
from third_eye.ui import session
from third_eye.ui.theme import page_header

session.require_admin()
page_header("Audit Log", "Every sign-in attempt, search and data change is recorded here and cannot be edited "
            "from the application.", "🛡️")

c1, c2 = st.columns([1, 1])
action = c1.selectbox("Action", ["All", *distinct_actions()])
limit = c2.select_slider("Show last", [100, 500, 2000, 10000], value=500)
events = list_events(limit=limit, action=None if action == "All" else action)
frame = pd.DataFrame(events, columns=["ts", "user_email", "action", "detail"]).rename(
    columns={"ts": "Time (UTC)", "user_email": "User", "action": "Action", "detail": "Detail"})
st.dataframe(frame, hide_index=True, width="stretch", height=560)
st.download_button("Export CSV", frame.to_csv(index=False).encode("utf-8"), file_name="third_eye_audit_log.csv",
                   mime="text/csv", icon=":material/download:")
