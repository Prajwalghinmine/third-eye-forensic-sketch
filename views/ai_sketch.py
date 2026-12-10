"""Text-to-sketch: turn a structured eyewitness description into a pencil
sketch with a Hugging Face hosted diffusion model."""

import streamlit as st

from third_eye.cloud.huggingface_sketch import SketchGenerationError, SuspectDescription, generate_sketch
from third_eye.config import get_settings
from third_eye.services import sketch_service
from third_eye.services.audit import record_event
from third_eye.ui import session
from third_eye.ui.theme import page_header
from third_eye.ui.widgets import send_to_identify
from third_eye.vision.imaging import pil_to_png_bytes

user = session.require_user()
settings = get_settings()
RESULT = "ai_sketch_result"

page_header("AI Sketch Generator", "Describe the suspect as the witness did. The description is converted into a "
            "prompt and rendered as a forensic pencil sketch by a Hugging Face model.", "🤖")

if not settings.hf_configured:
    st.warning("Hugging Face is not configured. Add `HF_API_KEY` to `.env` and restart the app.")

ANY = ""
form_col, result_col = st.columns([1.1, 1], gap="large")
with form_col:
    with st.form("describe"):
        c1, c2, c3 = st.columns(3)
        gender = c1.selectbox("Gender", ["man", "woman", "person"])
        age = c2.selectbox("Age", [ANY, "young adult", "man in his thirties", "middle-aged", "elderly"],
                           format_func=lambda v: v or "Not specified")
        complexion = c3.selectbox("Complexion", [ANY, "fair-skinned", "wheatish", "dark-skinned"],
                                  format_func=lambda v: v or "Not specified")
        c4, c5 = st.columns(2)
        face_shape = c4.selectbox("Face shape", [ANY, "oval", "round", "square", "long", "heart-shaped"],
                                  format_func=lambda v: v or "Not specified")
        hair = c5.text_input("Hair", placeholder="short curly black / bald / receding")
        c6, c7 = st.columns(2)
        eyes = c6.text_input("Eyes", placeholder="narrow, deep-set")
        eyebrows = c7.text_input("Eyebrows", placeholder="thick, joined")
        c8, c9 = st.columns(2)
        nose = c8.text_input("Nose", placeholder="broad, hooked")
        lips = c9.text_input("Lips", placeholder="thin")
        facial_hair = st.text_input("Facial hair", placeholder="thick moustache, stubble")
        marks = st.text_input("Scars / marks", placeholder="scar over left eyebrow, mole on right cheek")
        accessories = st.multiselect("Accessories", ["spectacles", "sunglasses", "cap", "turban", "earring"])
        extra = st.text_area("Anything else the witness said", height=70)
        with st.expander("Generation settings"):
            model = st.text_input("Hugging Face model", value=settings.hf_model)
            seed = st.number_input("Seed (same seed + same description = same sketch)", 0, 2**31 - 1, 42)
        submitted = st.form_submit_button("Generate sketch", type="primary", icon=":material/auto_awesome:",
                                          disabled=not settings.hf_configured)

    if submitted:
        description = SuspectDescription(
            gender=gender, age_range=age, complexion=complexion, face_shape=face_shape, hair=hair, eyes=eyes,
            eyebrows=eyebrows, nose=nose, lips=lips, facial_hair=facial_hair, marks=marks, extra=extra,
            accessories=accessories,
        )
        with st.spinner("Generating on Hugging Face (usually 5-30 seconds)..."):
            try:
                image, prompt = generate_sketch(description, model=model.strip() or None, seed=int(seed))
            except SketchGenerationError as exc:
                st.error(f"Generation failed: {exc}")
                record_event("ai_sketch.failed", str(exc)[:200], user)
            else:
                st.session_state[RESULT] = {"image": image, "prompt": prompt, "model": model}
                record_event("ai_sketch.generate", f"model={model}", user)

with result_col:
    result = st.session_state.get(RESULT)
    if result is None:
        st.info("The generated sketch will appear here.")
    else:
        st.image(result["image"], caption=f"Generated with {result['model']}", width="stretch")
        with st.expander("Prompt sent to the model"):
            st.write(result["prompt"])
        title = st.text_input("Sketch title", value="AI sketch", max_chars=80)
        c1, c2 = st.columns(2)
        if c1.button("Save to library", icon=":material/save:", width="stretch"):
            sketch_id = sketch_service.save_sketch(result["image"], title, "ai", actor=user)
            st.toast(f"Saved as sketch #{sketch_id}", icon="✅")
        c2.download_button("Download PNG", pil_to_png_bytes(result["image"]), file_name="third_eye_ai_sketch.png",
                           mime="image/png", width="stretch", icon=":material/download:")
        if st.button("Identify this sketch", type="primary", icon=":material/person_search:", width="stretch"):
            send_to_identify(result["image"], "ai")
