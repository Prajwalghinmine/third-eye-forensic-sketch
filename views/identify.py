"""Suspect identification (report section 4.3): match a composite sketch,
hand-drawn sketch or photograph against the criminal records."""

import io

import streamlit as st
from PIL import Image

from third_eye.services import recognition_service, record_service, report_service, sketch_service
from third_eye.ui import session
from third_eye.ui.theme import page_header
from third_eye.ui.widgets import IDENTIFY_QUERY_KEY, render_outcome
from third_eye.vision.imaging import ImageError

user = session.require_user()
RESULTS = "identify_results"

page_header("Identify Suspect", "Upload a hand-drawn sketch or photograph, or use a sketch built in the studio. "
            "Candidates are ranked by similarity; results are investigative leads, not proof.", "🔎")

if record_service.stats()["total"] == 0:
    st.warning("There are no criminal records to search yet.")

handed = st.session_state.get(IDENTIFY_QUERY_KEY)
source_options = ["Upload an image", "Saved sketch"]
if handed:
    source_options.insert(0, f"From {'Sketch Studio' if handed['source'] == 'composite' else 'AI generator'}")

query_col, options_col = st.columns([1, 1.4], gap="large")
query_bytes: bytes | None = None
source = "upload"
with query_col:
    choice = st.radio("Query source", source_options, horizontal=True)
    if choice.startswith("From"):
        query_bytes, source = handed["bytes"], handed["source"]
    elif choice == "Upload an image":
        upload = st.file_uploader("Sketch or photograph", type=["jpg", "jpeg", "png", "webp"],
                                  help="Hand-drawn sketches are supported (backward compatibility).")
        if upload:
            query_bytes = upload.getvalue()
    else:
        sketches = sketch_service.list_sketches()
        if not sketches:
            st.caption("No saved sketches yet.")
        else:
            picked = st.selectbox("Saved sketch", sketches,
                                  format_func=lambda s: f"#{s['id']} · {s['title']} ({s['kind']})")
            query_bytes, source = sketch_service.sketch_path(picked).read_bytes(), f"saved #{picked['id']}"
    if query_bytes:
        st.image(query_bytes, caption="Query image", width=260)

with options_col:
    engines_available = recognition_service.available_engines()
    labels = {"local": "Local engine (YuNet + SFace + HOG/LBP)", "aws": "AWS Rekognition"}
    engines = st.multiselect("Recognition engines", engines_available, default=engines_available,
                             format_func=labels.get)
    if "aws" not in engines_available:
        st.caption("AWS Rekognition is disabled (ENABLE_AWS=false). An administrator can enable it in `.env`.")
    case_reference = st.text_input("Case reference (optional, printed on the report)", max_chars=60)
    run = st.button("Run identification", type="primary", icon=":material/person_search:",
                    disabled=not (query_bytes and engines), width="stretch")

if run and query_bytes:
    with st.spinner("Detecting face, extracting features and comparing with records..."):
        try:
            outcomes = recognition_service.search(query_bytes, engines, actor=user, source=source)
        except ImageError as exc:
            st.error(str(exc))
        else:
            pdf = report_service.build_report(Image.open(io.BytesIO(query_bytes)), outcomes, user, case_reference)
            st.session_state[RESULTS] = {"outcomes": outcomes, "pdf": pdf}

results = st.session_state.get(RESULTS)
if results:
    st.divider()
    outcomes = results["outcomes"]
    columns = st.columns(len(outcomes)) if len(outcomes) > 1 else [st.container()]
    for column, (engine, outcome) in zip(columns, outcomes.items()):
        with column:
            render_outcome("Local engine" if engine == "local" else "AWS Rekognition", outcome)
    st.download_button("Download identification report (PDF)", results["pdf"], file_name="third_eye_identification_report.pdf",
                       mime="application/pdf", icon=":material/picture_as_pdf:")
