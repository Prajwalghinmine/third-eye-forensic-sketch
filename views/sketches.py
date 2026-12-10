"""Library of saved sketches: reopen composites, identify, download, delete."""

import streamlit as st
from PIL import Image

from third_eye.services import sketch_service
from third_eye.ui import session
from third_eye.ui.theme import page_header
from third_eye.ui.widgets import send_to_identify
from third_eye.vision.composer import layers_from_json

user = session.require_user()
page_header("Saved Sketches", "Composites from the studio, AI-generated sketches and uploads.", "🗂️")

sketches = sketch_service.list_sketches(limit=120)
if not sketches:
    st.info("No sketches saved yet. Build one in the Sketch Studio.")
    st.stop()

kinds = st.pills("Filter", ["composite", "ai"], selection_mode="multi", default=["composite", "ai"])
sketches = [s for s in sketches if s["kind"] in (kinds or [])]

for start in range(0, len(sketches), 4):
    for column, sketch in zip(st.columns(4), sketches[start:start + 4]):
        with column, st.container(border=True):
            path = sketch_service.sketch_path(sketch)
            if path.exists():
                st.image(str(path), width="stretch")
            st.markdown(f"**#{sketch['id']} · {sketch['title']}**")
            st.caption(f"{sketch['kind']} · {sketch['author'] or 'unknown'} · {sketch['created_at'][:16]}")
            c1, c2 = st.columns(2)
            if c1.button("Identify", key=f"id_{sketch['id']}", width="stretch") and path.exists():
                with Image.open(path) as image:
                    send_to_identify(image.copy(), "composite" if sketch["kind"] == "composite" else "ai")
            if sketch["kind"] == "composite" and sketch["layers_json"]:
                if c2.button("Edit", key=f"edit_{sketch['id']}", width="stretch"):
                    st.session_state["ss_layers"] = layers_from_json(sketch["layers_json"])
                    st.session_state["ss_selected"] = None
                    st.session_state["ss_version"] = st.session_state.get("ss_version", 0) + 1
                    st.switch_page("views/sketch_studio.py")
            can_delete = user.is_admin
            if can_delete and st.button("Delete", key=f"del_{sketch['id']}", width="stretch", type="tertiary"):
                sketch_service.delete_sketch(sketch["id"], actor=user)
                st.rerun()
